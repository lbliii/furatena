"""A fresh, single-reader snapshot for an authenticated host."""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass, replace
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory

from furatena.catalog.access import AccessPolicy, AccessSubject, can_access
from furatena.catalog.atomic_directory import AtomicDirectoryTransaction
from furatena.catalog.config import DocsConfig, load_docs_config
from furatena.catalog.exceptions import ExportError
from furatena.catalog.export import (
    catalog_graph,
    llms_full_txt,
    llms_txt,
    page_markdown,
    search_json,
)
from furatena.catalog.lifecycle import (
    check_projection_links,
    lifecycle_records,
    lint_lifecycle_record,
)
from furatena.catalog.operation_lease import OperationLease
from furatena.catalog.packaging import READER_MANIFEST
from furatena.catalog.page_assets import (
    PAGE_ASSET_MANIFEST_PATH,
    build_page_asset_manifest,
    detect_html_features,
    detect_node_features,
    record_for_features,
)
from furatena.catalog.reader_teams import (
    audience_fields,
    matches_reader_audience,
    reader_output_name,
    reader_teams,
)
from furatena.catalog.registry import CatalogRegistry, MountConfig, load_mounts
from furatena.catalog.visibility_audit import projection_canaries, scan_visibility_leaks

_PERMISSIONS = ("read", "search", "retrieve", "export")


@dataclass(frozen=True)
class _Sources:
    mounts: tuple[MountConfig, ...]


def _allowed(policy: AccessPolicy, reader: AccessSubject) -> bool:
    return all(can_access(policy, reader, permission=p) for p in _PERMISSIONS)


def _write(root: Path, relative: str, content: str) -> None:
    path = root / relative
    if not path.resolve().is_relative_to(root) or path.exists():
        raise ExportError("Unsafe or conflicting reader output path.", path=relative)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _render(
    root: Path, catalog: CatalogRegistry, config: DocsConfig, site_url: str, reader: AccessSubject
) -> int:
    pages = []
    page_asset_records = []
    for node in catalog.nodes:
        if not all(catalog.can_access_node(node, reader, permission=p) for p in _PERMISSIONS):
            raise ExportError("Reader policy changed while building the snapshot.")
        if (
            not node.url.startswith("/")
            or any(part in {".", ".."} for part in node.url.split("/"))
            or any(c in node.url for c in "\\?#%")
        ):
            raise ExportError("Unsafe reader page URL.", path=node.url)
        route = node.url.strip("/")
        prefix = route + "/" if route else ""
        body = catalog.body_html(node)
        features = set(detect_node_features(node)) | set(detect_html_features(body))
        page_asset_records.append(record_for_features(node.url, features))
        html = (
            '<!doctype html><meta charset="utf-8"><meta name="robots" content="noindex,nofollow">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{escape(node.title)}</title><main><article>{body}</article></main>"
        )
        _write(root, prefix + "index.html", html)
        _write(root, prefix + "index.fragment.html", body)
        markdown = page_markdown(node, catalog)
        for alias in {prefix + "index.md", prefix + "index.txt", (route or "index") + ".md"}:
            _write(root, alias, markdown)
        policy = catalog.node_access_policy(node)
        pages.append(
            {
                "url": node.url,
                "mount": node.mount,
                "visibility": policy.visibility,
                "access": policy.to_meta(),
                "fragment": "/" + prefix + "index.fragment.html",
            }
        )

    site = config.site
    graph = catalog_graph(catalog, subject=reader)
    search = search_json(catalog, base_url=site_url, subject=reader)
    if len(graph["pages"]) != len(pages):
        raise ExportError("Reader catalog does not match the authorized pages.")
    _write(root, "catalog.json", json.dumps(graph))
    _write(root, "search.json", json.dumps(search))
    _write(root, PAGE_ASSET_MANIFEST_PATH, build_page_asset_manifest(page_asset_records).to_json())
    _write(
        root,
        "llms.txt",
        llms_txt(catalog, site_name=site.name, site_description=site.description, subject=reader),
    )
    _write(root, "llms-full.txt", llms_full_txt(catalog, site_name=site.name, subject=reader))
    for mount in catalog.mounts:
        _write(
            root,
            f"llms/{mount.id}.txt",
            llms_txt(catalog, mount=mount.id, site_name=site.name, subject=reader),
        )
    _write(
        root,
        READER_MANIFEST,
        json.dumps(
            {
                **audience_fields(tuple(sorted(reader.teams))),
                "mounts": {mount.id: mount.access.to_meta() for mount in catalog.mounts},
                "pages": pages,
            },
            indent=2,
        ),
    )
    return len(pages)


def _build(
    config: DocsConfig, scratch: Path, output: Path, site_url: str, teams: tuple[str, ...]
) -> int:
    reader = AccessSubject.from_values(actor="reader-export", roles=["reader"], teams=teams)
    target = config.root / reader_output_name(teams)
    mounts = load_mounts(config.mounts_path or config.root / "mounts.yaml", repo_root=config.root)
    if len({m.id for m in mounts}) != len(mounts) or any(
        m.source.provider != "filesystem"
        or m.source.git
        or m.editions
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", m.id)
        for m in mounts
    ):
        raise ExportError("Reader export requires uniquely named local filesystem mounts.")
    if any(
        target.is_relative_to(m.content_root) or m.content_root.is_relative_to(target)
        for m in mounts
    ):
        raise ExportError("Reader snapshots must be outside the mounted source directories.")
    for mount in mounts:
        if not mount.content_root.is_relative_to(config.root) or any(
            path.is_symlink() for path in mount.content_root.rglob("*")
        ):
            raise ExportError(
                "Use local, symlink-free reader sources within the application.", mount=mount.id
            )
    records, errors = lifecycle_records(_Sources(mounts))
    selected = {
        m.id: replace(m, content_root=scratch / "sources" / m.id)
        for m in mounts
        if _allowed(m.access, reader)
    }
    allowed = set()
    # Stage only approved originals. Even generated child cards, namespaces, ASTs and
    # link resolution must never see a denied document or depend on a public cache.
    for record in records:
        errors.extend(lint_lifecycle_record(record)[0])
        if record.mount not in selected or not _allowed(
            AccessPolicy.from_page_meta(record.meta), reader
        ):
            continue
        path = selected[record.mount].content_root / record.source_path
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(record.path, path)
        allowed.add((record.mount, record.source_path))
    errors.extend(check_projection_links(records, reader_sources=allowed))
    if errors:
        raise ExportError("Reader source validation failed. " + errors[0])
    if not allowed:
        raise ExportError("No pages are authorized for the reader audience.")
    catalog = CatalogRegistry(
        tuple(m for m in selected.values() if m.content_root.is_dir()),
        repo_root=scratch,
        app_root=scratch,
        state_root=scratch / "state",
        include_private=True,
        autodoc=False,
        profiles=config.profiles,
        catalog_identity=config.identity.to_meta(),
    )
    if {(node.mount, node.source_path) for node in catalog.nodes} != allowed:
        raise ExportError("Reader catalog failed to load exactly the selected sources.")
    count = _render(output, catalog, config, site_url, reader)
    report = scan_visibility_leaks(output, projection_canaries(records, allowed, {}))
    if not report.ok:
        finding = report.findings[0]
        raise ExportError(
            f"Reader export blocked by a {finding.boundary} match from {finding.source_path}.",
            path=finding.artifact,
        )
    return count


def export_reader(
    docs_yaml: Path, *, site_url: str, state: Path, teams: tuple[str, ...] = ()
) -> int:
    """Atomically replace only a previously marked reader directory after a full audit."""
    config = load_docs_config(docs_yaml)
    try:
        teams = reader_teams(teams)
    except ValueError as error:
        raise ExportError(str(error)) from error
    target = config.root / reader_output_name(teams)
    if (
        target.is_symlink()
        or {"public", "frozen"} & {part.casefold() for part in config.root.parts}
        or any(
            target.is_relative_to((config.root / name).resolve()) for name in ("public", "frozen")
        )
        or any(
            (parent / marker).exists()
            for parent in (config.root, *config.root.parents)
            for marker in ("export.manifest.json", "freeze.manifest.json", READER_MANIFEST)
        )
    ):
        raise ExportError(
            "Reader exports require an isolated application outside public and frozen roots."
        )
    with OperationLease(state / "operation-leases", "deployment", resource=str(target)):
        transaction = AtomicDirectoryTransaction(target, operation="reader")
        transaction.reconcile(target, operation="reader")
        if target.exists():
            marker = target / READER_MANIFEST
            if marker.is_symlink() or not marker.is_file():
                raise ExportError(
                    "Refusing to replace a protected directory without a valid reader manifest.",
                    path=target,
                )
            try:
                previous = json.loads(marker.read_text(encoding="utf-8"))
            except (OSError, ValueError) as error:
                raise ExportError(
                    "The protected directory contains an invalid reader manifest.", path=target
                ) from error
            if not matches_reader_audience(previous, teams):
                raise ExportError(
                    "Refusing to replace a protected directory without a valid reader manifest.",
                    path=target,
                )
        try:
            transaction.staging.mkdir(mode=0o700)
            _write(transaction.staging, ".gitignore", "*\n")
            with TemporaryDirectory(prefix="fura-reader-") as work:
                count = _build(config, Path(work).resolve(), transaction.staging, site_url, teams)
            transaction.commit()
            return count
        finally:
            transaction.cleanup()
