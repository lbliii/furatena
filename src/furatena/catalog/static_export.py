"""Static site export — link frozen catalog IR into deployable HTML."""

from __future__ import annotations

import asyncio
import contextvars
import gzip
import hashlib
import json
import os
import re
import shutil
import threading
from collections.abc import Callable, Coroutine, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, replace
from html import escape
from itertools import batched
from pathlib import Path
from threading import RLock
from typing import TYPE_CHECKING, Any
from urllib.parse import urlparse

from chirp.app.lifecycle import single_worker_lifespan

if TYPE_CHECKING:
    from furatena.catalog.docs_app import DocsApp
    from furatena.catalog.models import DocNode
    from furatena.catalog.visibility_audit import VisibilityCanary

from furatena.catalog.access import AccessPermission, AccessSubject
from furatena.catalog.assets import RELEASE_PATH
from furatena.catalog.atomic_directory import AtomicDirectoryTransaction, copy_asset
from furatena.catalog.catalog_shards import catalog_shard_url
from furatena.catalog.channel_manifest import channel_manifest
from furatena.catalog.deployment_manifest import (
    DeploymentManifest,
    collect_deployment_artifacts,
    read_deployment_manifest,
    write_deployment_manifest,
)
from furatena.catalog.exceptions import ExportError
from furatena.catalog.freeze_documents import publication_date
from furatena.catalog.home_landing import search_available, static_nav_externalized
from furatena.catalog.identity import scoped_frozen_dir
from furatena.catalog.operation_lease import (
    OperationLease,
    operation_lease_seconds,
    operation_timeout_seconds,
)
from furatena.catalog.packaging import (
    PackagingLifecycleError,
    _compact_json_parts,
    _scoped_markdown_lines,
    normalize_base_path,
    prefix_manifest_urls,
    prefix_markdown_links,
    prefix_root_paths,
    prune_stale_files,
    require_public_tree,
    validate_packaging_lifecycle,
)
from furatena.catalog.page_assets import (
    PAGE_ASSET_MANIFEST_PATH,
    PageAssetManifest,
    PageAssetRecord,
    build_page_asset_manifest,
    detect_html_features,
    detect_node_features,
    record_for_features,
)
from furatena.catalog.rewrites import redirect_paths
from furatena.catalog.seo_cards import SocialCard, can_share, page_card, render_images, tool_card
from furatena.catalog.shard_discovery import robots_txt
from furatena.catalog.static_provenance import file_digest, file_digests
from furatena.catalog.version_artifacts import public_versioned_mounts, versions_mount_url

_EXPORT_LOCK = RLock()


@dataclass(frozen=True, slots=True)
class StaticExportResult:
    """Summary of a completed static export."""

    output_dir: Path
    page_count: int
    sidecar_count: int
    asset_mounts: int
    skipped_count: int = 0
    visibility_canary_count: int = 0
    visibility_scanned_artifacts: int = 0


@dataclass(frozen=True, slots=True)
class StaticExportOptions:
    """Options for ``export_static_site``.

    When serving a project under a URL prefix, check ``base_path`` and
    ``site_url`` together. Follow the [GitHub Pages deployment guide](https://furatena.dev/docs/get-started/first-github-pages-deploy/)
    to verify links and find a known heading in the published search index.
    """

    output_dir: Path
    base_path: str | None = None
    site_url: str | None = None
    frozen_dir: Path | None = None
    include_index_txt: bool = True
    include_portal: bool = True
    include_search: bool = True
    incremental: bool = False
    extra_routes: tuple[str, ...] = ()
    allow_lifecycle_errors: bool = False
    expected_build: dict[str, str] | None = None
    release_feed: bool = False
    local_receipt: str = ""
    previous_local_receipt: str = ""


class StaticExportLifecycleError(PackagingLifecycleError):
    """Backward-compatible lifecycle failure for static exports."""

    def __init__(self, errors: list[str], warnings: list[str]) -> None:
        super().__init__("static export", errors, warnings)


@dataclass(frozen=True, slots=True)
class _CapturedResponse:
    status: int
    headers: tuple[tuple[str, str], ...]
    text: str


class _ExportClient:
    """Drive the production ASGI app without importing Chirp's test extras."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def get(self, path: str, *, fragment: bool = False) -> _CapturedResponse:
        path_part, separator, query_string = path.partition("?")
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "GET",
            "path": path_part,
            "raw_path": path_part.encode("latin-1"),
            "query_string": query_string.encode("latin-1") if separator else b"",
            "root_path": "",
            "headers": [(b"hx-request", b"true")] if fragment else [],
            "server": ("export", 80),
            "client": ("127.0.0.1", 0),
        }
        body_sent = False
        status = 500
        headers: list[tuple[bytes, bytes]] = []
        body: list[bytes] = []

        async def receive() -> dict[str, Any]:
            nonlocal body_sent
            if not body_sent:
                body_sent = True
                return {"type": "http.request", "body": b"", "more_body": False}
            return {"type": "http.disconnect"}

        async def send(message: dict[str, Any]) -> None:
            nonlocal status, headers
            if message["type"] == "http.response.start":
                status = int(message["status"])
                headers = list(message.get("headers", []))
            elif message["type"] == "http.response.body":
                body.append(message.get("body", b""))

        await self.app(scope, receive, send)
        decoded_headers = tuple(
            (name.decode("latin-1"), value.decode("latin-1")) for name, value in headers
        )
        text = b"".join(body).decode("utf-8")
        # A static file has no per-request CSP header. Drop only the matching
        # response nonce, preserving authored examples and the live response.
        if "html" in _response_header(decoded_headers, "content-type"):
            policy = _response_header(decoded_headers, "content-security-policy")
            for nonce in set(re.findall(r"'nonce-([a-zA-Z0-9+/_=-]+)'", policy)):
                text = text.replace(f' nonce="{nonce}"', "").replace(f" nonce='{nonce}'", "")
        return _CapturedResponse(status=status, headers=decoded_headers, text=text)


def docs_base_path() -> str:
    """Path prefix for static hosting (e.g. ``/chirp`` on GitHub Pages project sites)."""
    configured = os.environ.get("FURA_BASE_PATH", "").strip()
    if configured:
        normalized = configured.rstrip("/")
        return "" if normalized in {"", "/"} else normalized
    site_url = os.environ.get("FURA_BASE_URL", "").strip()
    if site_url:
        path = urlparse(site_url).path.rstrip("/")
        return path if path else ""
    return ""


def url_path_to_output_file(url_path: str) -> Path:
    """Map a request path to a relative output file (``index.html`` for directories)."""
    path = url_path.split("?", 1)[0]
    if not path.startswith("/"):
        path = f"/{path}"
    path = path.rstrip("/")
    if not path:
        return Path("index.html")
    if path.endswith((".txt", ".xml", ".json", ".md", ".html")):
        return Path(path.lstrip("/"))
    return Path(path.lstrip("/")) / "index.html"


def _file_fingerprint(path: Path) -> str:
    return "sha256:" + file_digest(path)


def _file_hashes(root: Path, paths: set[Path]) -> dict[str, str]:
    hashes = file_digests({root / rel for rel in paths}, workers=_export_worker_count())
    return {
        path.relative_to(root).as_posix(): "sha256:" + digest for path, digest in hashes.items()
    }


def _load_manifest_fingerprints(
    output_dir: Path, site_url: str, base_path: str, *, verified: DeploymentManifest | None = None
) -> tuple[dict[str, str], str]:
    manifest = verified or read_deployment_manifest(
        output_dir / "export.manifest.json",
        target_hint="static",
    )
    # Source fingerprints alone cannot detect a change of deployment location.
    if (
        manifest is None
        or manifest.extensions.get("site_url") != site_url
        or manifest.extensions.get("base_path") != (base_path or "/")
    ):
        return {}, ""
    if verified is not None:
        # The complete artifact set was verified before rendering.
        return dict(manifest.route_fingerprints), str(
            manifest.fingerprints.get("reader_index") or ""
        )
    # An unchanged route is insufficient if a cached sidecar has been modified.
    # Older manifests have no file hashes, so regenerate those sidecars once.
    previous = {item.path: item.fingerprint for item in manifest.artifacts}
    reusable = {}
    candidates: dict[str, Path] = {}
    for route, fingerprint in manifest.route_fingerprints.items():
        # Image routes are not directories. _write_card derives its own safe
        # path and verifies both variants independently before reusing either.
        if route.startswith("/og/") and route.endswith((".jpg", ".png")):
            if previous.get(route[1:]) == "sha256:" + fingerprint:
                reusable[route] = fingerprint
            continue
        rel = url_path_to_output_file(route)
        if rel.suffix in {".txt", ".json", ".xml", ".html", ".md"}:
            expected = previous.get(rel.as_posix())
            target = output_dir / rel
            if not expected or rel.is_absolute() or ".." in rel.parts or not target.is_file():
                continue
            candidates[route] = rel
        reusable[route] = fingerprint
    hashes = _file_hashes(output_dir, set(candidates.values()))
    for route, rel in candidates.items():
        if hashes[rel.as_posix()] != previous[rel.as_posix()]:
            del reusable[route]
    return reusable, str(manifest.fingerprints.get("reader_index") or "")


def _source_digest(node: DocNode, frozen_dir: Path | None) -> str:
    parts = [node.slug, node.title, node.description, node.body_md, node.layout]
    parts.append(publication_date(node.meta.get("date")) or "")
    html_digest = None
    html_ref = getattr(node, "html_path", None)
    if html_ref and frozen_dir is not None:
        for base in (frozen_dir / "mounts" / node.mount / "pages", frozen_dir / "pages"):
            path = base / str(html_ref)
            if path.is_file():
                html_digest = hashlib.sha256(path.read_bytes()).hexdigest()
                break
    parts.append(html_digest or hashlib.sha256(node.body_html.encode("utf-8")).hexdigest())
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def _node_source_fingerprint(
    node: DocNode, *, renderer_fp: str, frozen_dir: Path | None, digests: dict[str, str]
) -> str:
    # One frozen document can serve HTML, text, both Markdown routes and
    # multiple fallback languages. Only their renderer inputs vary.
    if node.node_id not in digests:
        digests[node.node_id] = _source_digest(node, frozen_dir)
    return hashlib.sha256(f"{renderer_fp}:{digests[node.node_id]}".encode()).hexdigest()[:16]


def _export_source_node(docs_app: DocsApp, url_path: str) -> DocNode | None:
    """Fingerprint a fallback route against the document actually served there."""
    node = docs_app.catalog.get_path(url_path)
    config = docs_app.config.i18n
    if node is not None or not config.enabled:
        return node
    from furatena.catalog.i18n import detect_lang_from_path, resolve_localized_node

    match = resolve_localized_node(
        docs_app.catalog,
        url_path,
        requested_lang=detect_lang_from_path(url_path, config),
        config=config,
    )
    return match.node if match else None


def _navigation_fingerprint(routes: list[str], pages: dict[str, DocNode]) -> str:
    """Include shared navigation in every HTML route, without hashing peer bodies."""
    entries = [
        (
            url,
            (node.title, node.nav_title),
            node.weight,
            node.section,
            node.section_root,
            node.lang,
            node.translation_key,
            node.meta.get("main_menu", True),
            node.meta.get("journey_order"),
            redirect_paths(node),
        )
        for url, node in sorted(pages.items())
    ]
    return hashlib.sha256(json.dumps([routes, entries]).encode()).hexdigest()


def _route_fingerprint(
    docs_app: DocsApp,
    url_path: str,
    *,
    renderer_fp: str,
    frozen_dir: Path | None,
    digests: dict[str, str],
    api_digests: dict[tuple[str, ...], str],
) -> str:
    if url_path in {"/search", "/search/"}:
        return hashlib.sha256(
            f"search|{renderer_fp}|{len(docs_app.catalog.nodes)}".encode()
        ).hexdigest()[:16]
    if url_path == "/portal/":
        return hashlib.sha256(
            f"portal|{renderer_fp}|{len(docs_app.catalog.mounts)}".encode()
        ).hexdigest()[:16]
    node = _export_source_node(docs_app, url_path)
    if node is None:
        return hashlib.sha256(f"route|{renderer_fp}|{url_path}".encode()).hexdigest()[:16]
    layout = docs_app.views.reference_layout(node, docs_app.catalog)
    if layout:
        renderer_fp = json.dumps([renderer_fp, layout])
    has_examples = "api-playground" in node.body_md
    if node.meta.get("source_provider") == "openapi" or has_examples:
        service = docs_app.render_context
        lang = service.request_language(node=node)
        # The authorized peer set is invariant within one export and namespace.
        # Hash it once, keeping each operation's execution settings route-specific.
        namespace = (node.mount, node.edition, lang, service.api_index_path(node))
        if has_examples or namespace not in api_digests:
            pages = docs_app.catalog.doc_nodes(lang=lang)
            if has_examples:
                parts = service.playground_parts(node, pages)
                ops = [part["endpoint"] for part in parts if part["endpoint"]]
            else:
                ops = service.api_operations(node, pages)
            peers = [
                (
                    op.node_id,
                    op.url,
                    op.title,
                    op.description,
                    op.meta["api_operation"],
                    op.meta.get("api_try_it") if has_examples else None,
                )
                for op in ops
            ]
            digest = hashlib.sha256(repr(peers).encode()).hexdigest()
            if not has_examples:
                api_digests[namespace] = digest
        else:
            digest = api_digests[namespace]
        renderer_fp = hashlib.sha256(
            repr(
                (renderer_fp, service.playground_url, digest, node.meta.get("api_try_it"))
            ).encode()
        ).hexdigest()
    if docs_app.views.is_home_view(docs_app.views.resolve(node)):
        # Hash the bounded display model, including peer titles and order.
        # Comparing rendered bytes instead would treat a new CSP nonce as drift.
        lang = docs_app.render_context.request_language(node=node)
        landing = docs_app.render_context.homepage(node, docs_app.catalog.doc_nodes(lang=lang))
        renderer_fp = hashlib.sha256(
            repr((renderer_fp, docs_app.config.site, landing)).encode()
        ).hexdigest()
    return _node_source_fingerprint(
        node, renderer_fp=renderer_fp, frozen_dir=frozen_dir, digests=digests
    )


def _is_single_mount_catalog_alias(docs_app: DocsApp, mount_id: str) -> bool:
    """True when a site has only one public mount so /catalog/mounts/<id>.json duplicates /catalog.json."""
    public_mounts = [
        mount.id
        for mount in docs_app.catalog.mounts
        if docs_app.catalog.can_access_mount(
            mount.id,
            AccessSubject.anonymous(),
            permission=AccessPermission.EXPORT,
        )
    ]
    return len(public_mounts) == 1 and str(public_mounts[0]) == mount_id


def _single_mount_catalog_pointer(mount_id: str) -> str:
    return (
        json.dumps(
            {
                "schema_version": 3,
                "mount": mount_id,
                "alias_of": "/catalog.json",
                "canonical_url": "/catalog.json",
            },
            indent=2,
        )
        + "\n"
    )


def _catalog_shard_routes(docs_app: DocsApp) -> tuple[str, ...]:
    """Return safe public routes for every configured mount shard."""
    routes = {
        route
        for mount in docs_app.catalog.mounts
        if docs_app.catalog.can_access_mount(
            mount.id,
            AccessSubject.anonymous(),
            permission=AccessPermission.EXPORT,
        )
        if (route := catalog_shard_url(str(mount.id))) is not None
    }
    return tuple(sorted(routes))


def _versions_mount_routes(docs_app: DocsApp) -> tuple[str, ...]:
    """Return public Mike-array routes for each versioned mount."""
    return tuple(
        sorted(
            route
            for mount in public_versioned_mounts(docs_app.catalog)
            if (route := versions_mount_url(str(mount.id))) is not None
        )
    )


def _export_location(site_url: str | None, base_path: str | None) -> tuple[str, str]:
    """Use the explicit mount, or infer it from the supplied public URL."""
    from furatena.catalog.seo import docs_base_url

    url = urlparse(site_url or docs_base_url())
    if base_path is None:
        base_path = url.path if site_url else docs_base_path()
    prefix = normalize_base_path(base_path)
    return url._replace(path=prefix, params="", query="", fragment="").geturl(), prefix


@contextmanager
def export_urls(*, site_url: str | None, base_path: str | None) -> Iterator[tuple[str, str]]:
    """Apply one CLI export's URLs throughout its freeze and render phases."""
    with _EXPORT_LOCK:
        url, prefix = _export_location(site_url, base_path)
        with _export_environment(site_url=url, base_path=prefix, static=False):
            yield url, prefix


@contextmanager
def _export_environment(*, site_url: str | None, base_path: str, static: bool) -> Iterator[None]:
    """Scope export URLs to freeze and render; only the render phase selects static mode."""
    prior: dict[str, str | None] = {
        "FURA_BASE_URL": os.environ.get("FURA_BASE_URL"),
        "FURA_BASE_PATH": os.environ.get("FURA_BASE_PATH"),
    }
    if static:
        prior["FURA_STATIC"] = os.environ.get("FURA_STATIC")
        prior["CHIRP_SKIP_CONTRACT_CHECKS"] = os.environ.get("CHIRP_SKIP_CONTRACT_CHECKS")
    try:
        if site_url:
            os.environ["FURA_BASE_URL"] = site_url.rstrip("/")
        if base_path:
            os.environ["FURA_BASE_PATH"] = normalize_base_path(base_path)
        else:
            os.environ.pop("FURA_BASE_PATH", None)
        if static:
            os.environ["FURA_STATIC"] = "1"
            if os.environ.get("CHIRP_SKIP_CONTRACT_CHECKS") != "0":
                os.environ["CHIRP_SKIP_CONTRACT_CHECKS"] = "1"
        yield
    finally:
        for key, value in prior.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _response_header(headers: tuple[tuple[str, str], ...], name: str, default: str = "") -> str:
    key = name.lower()
    for header_name, value in headers:
        if header_name.lower() == key:
            return value
    return default


def _default_content_type(url_path: str) -> str:
    suffix = Path(url_path.split("?", 1)[0]).suffix
    return {
        ".html": "text/html",
        ".json": "application/json",
        ".md": "text/markdown",
        ".txt": "text/plain",
        ".xml": "application/xml",
    }.get(suffix, "application/octet-stream")


_READER_SEARCH_INDEX = Path("_search/v1.bin")


def _reader_index_fingerprint(hashes: dict[str, str], files: set[Path]) -> str:
    """Bind the versioned projection to the published, prefixed response and every chunk."""
    payload = [_READER_SEARCH_INDEX.name, hashes["search.json"]]
    for path in sorted(files):
        payload.extend((path.as_posix(), hashes[path.as_posix()]))
    return hashlib.sha256(json.dumps(payload).encode()).hexdigest()


def _reuse_reader_index(output_dir: Path, expected: str) -> set[Path]:
    # Inspect the staged output, never file names read from an old manifest.
    directory = output_dir / _READER_SEARCH_INDEX.parent
    if not expected or directory.is_symlink() or not directory.is_dir():
        return set()
    files = {
        path.relative_to(output_dir)
        for path in directory.glob("*.bin")
        if not path.is_symlink() and path.is_file()
    }
    if _READER_SEARCH_INDEX not in files:
        return set()
    hashes = {
        path.as_posix(): _file_fingerprint(output_dir / path)
        for path in files | {Path("search.json")}
    }
    return files if _reader_index_fingerprint(hashes, files) == expected else set()


def _write_reader_index(output_dir: Path) -> set[Path]:
    """Project the exact public, URL-prefixed search response into lazy browser assets."""
    records = json.loads((output_dir / "search.json").read_bytes())["entries"]
    files: set[Path] = set()
    (output_dir / _READER_SEARCH_INDEX.parent).mkdir(parents=True, exist_ok=True)

    def write(data: Any, *, directory: bool = False) -> str:
        raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
        compressed = gzip.compress(raw, compresslevel=5, mtime=0)
        digest = hashlib.sha256(compressed).hexdigest()[:24]
        rel = _READER_SEARCH_INDEX if directory else _READER_SEARCH_INDEX.with_name(f"{digest}.bin")
        (output_dir / rel).write_bytes(compressed)
        files.add(rel)
        return rel.name

    keys = ("title", "url", "description", "tags", "lang", "mount", "edition", "node_id", "section")
    entries = [{key: record[key] for key in keys if key in record} for record in records]
    headings = []
    # Keep each excerpt block independently cacheable. Array offsets preserve
    # ordering and identity even for translations with identical page titles.
    parts = []
    for start in range(0, len(records), 256):
        rows = []
        for record in records[start : start + 256]:
            sections = record.get("sections", [])
            headings.append(
                [
                    {key: item[key] for key in ("heading", "anchor", "role_terms") if key in item}
                    for item in sections
                ]
            )
            rows.append([record.get("snippet", ""), [item.get("body", "") for item in sections]])
        parts.append([start, len(rows), write(rows)])
    write({"entries": entries, "headings": write(headings), "parts": parts}, directory=True)
    return files


def _finalize_static_html(
    body: str,
    base_path: str,
    routes: frozenset[str] = frozenset(),
    search_script: str = "/docs-theme/local/js/fura-static-search.js",
    compact_search: bool = False,
) -> str:
    body = prefix_root_paths(body, base_path, routes=routes)
    prefix = normalize_base_path(base_path)
    if prefix and 'data-fura-nav-src="/' in body:
        body = body.replace('data-fura-nav-src="/', f'data-fura-nav-src="{prefix}/')
    if "data-fura-static" not in body:
        body = body.replace("<body", '<body data-fura-static="true"', 1)
    search_url = f"{prefix}/search.json" if prefix else "/search.json"
    script_src = prefix + search_script
    index = json.dumps(f"{prefix}/{_READER_SEARCH_INDEX.as_posix()}") if compact_search else "null"
    inject = (
        f"<script>window.FURA_STATIC={{basePath:{json.dumps(prefix)},"
        f"searchUrl:{json.dumps(search_url)},readerIndex:{index}}};</script>\n"
        f'<script src="{script_src}" defer></script>\n'
    )
    if inject not in body:
        body = body.replace("</head>", inject + "</head>", 1)
    return body


def _prepare_body(
    body: str,
    *,
    content_type: str,
    base_path: str,
    rel: Path,
    routes: frozenset[str],
    search_script: str,
    compact_search: bool,
) -> str:
    if "html" in content_type:
        return _finalize_static_html(body, base_path, routes, search_script, compact_search)
    if "json" in content_type:
        return prefix_root_paths(body, base_path, routes=routes)
    if ("text/plain" in content_type and rel.suffix == ".txt") or "text/markdown" in content_type:
        return prefix_markdown_links(body, base_path, routes=routes)
    return body


def _write_response(
    output_dir: Path,
    url_path: str,
    *,
    body: str,
    content_type: str,
    base_path: str,
    routes: frozenset[str] = frozenset(),
    search_script: str = "/docs-theme/local/js/fura-static-search.js",
    compact_search: bool = False,
    incremental: bool,
) -> tuple[Path, bool]:
    """Prepare once, including when the incremental comparison misses."""
    rel = url_path_to_output_file(url_path)
    target = output_dir / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    prepared = _prepare_body(
        body,
        content_type=content_type,
        base_path=base_path,
        rel=rel,
        routes=routes,
        search_script=search_script,
        compact_search=compact_search,
    )
    payload = prepared.encode("utf-8")
    if incremental and target.is_file() and target.read_bytes() == payload:
        return rel, True
    target.write_bytes(payload)
    return rel, False


def _copy_theme_assets(
    docs_app: DocsApp,
    output_dir: Path,
    written_paths: set[Path],
    base_path: str,
    *,
    page_manifest: PageAssetManifest | None = None,
    verified_files: dict[str, str],
) -> int:
    release = docs_app.asset_release
    existing: list[tuple[Path, Path]] = []
    for url, source in release.files.items():
        if page_manifest is not None and not page_manifest.should_export_asset(url):
            continue
        relative = Path(url.lstrip("/"))
        target = output_dir / relative
        written_paths.add(relative)
        prepared = _published_asset(url, source, release.transformed.get(url), base_path)
        manifest = source.suffix.lower() == ".webmanifest"
        # Compare full source digests, never truncated browser cache keys.
        if (
            verified_files
            and prepared is None
            and not manifest
            and verified_files.get(relative.as_posix()) == "sha256:" + release.source_digests[url]
        ):
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        if manifest:
            text = prepared if prepared is not None else source.read_text(encoding="utf-8")
            target.write_text(prefix_manifest_urls(text, base_path), encoding="utf-8")
        elif prepared is not None:
            target.write_text(prepared, encoding="utf-8")
        elif not target.is_file() or source.stat().st_size != target.stat().st_size:
            copy_asset(source, target)
        else:
            existing.append((source, target))
    # Read-only verification can overlap. Keep writes ordered and confined
    # to the transaction, even when multiple URLs share a source.
    hashes = file_digests(
        {path for pair in existing for path in pair}, workers=_export_worker_count()
    )
    for source, target in existing:
        if hashes[source] != hashes[target]:
            copy_asset(source, target)
    marker = Path(RELEASE_PATH.lstrip("/"))
    (output_dir / marker).parent.mkdir(parents=True, exist_ok=True)
    (output_dir / marker).write_text(release.marker, encoding="utf-8")
    written_paths.add(marker)
    return len(docs_app.theme.static_mounts)


def _copy_frozen_sidecar(
    frozen_dir: Path | None,
    name: str,
    output_dir: Path,
    base_path: str,
    routes: frozenset[str],
    *,
    compact: bool = False,
) -> bool:
    if frozen_dir is None:
        return False
    source = frozen_dir / name
    if not source.is_file():
        return False
    if compact:
        with (output_dir / name).open("wb") as stream:
            stream.writelines(_compact_json_parts(source.read_bytes(), base_path, routes))
        return True
    body = source.read_text(encoding="utf-8")
    if name.endswith(".json"):
        body = prefix_root_paths(body, base_path, routes=routes)
    (output_dir / name).write_text(body, encoding="utf-8")
    return True


def _canonical_export_path(url_path: str) -> str:
    """Map catalog URLs to routable export paths."""
    if url_path in {"/index/", "/index"}:
        return "/"
    return url_path


def _write_card(
    output_dir: Path,
    card: SocialCard,
    previous: dict[str, str],
    fingerprints: dict[str, str],
    written: set[Path],
) -> None:
    """Repair missing/corrupt variants even when the page itself is unchanged."""
    paths = {ext: Path("og") / f"{card.stem}.{ext}" for ext in ("png", "jpg")}
    missing = []
    for ext, rel in paths.items():
        key = "/" + rel.as_posix()
        written.add(rel)
        target = output_dir / rel
        if key in previous and target.is_file():
            digest = hashlib.sha256(target.read_bytes()).hexdigest()
            if digest == previous[key]:
                fingerprints[key] = digest
                continue
        missing.append(ext)
    if missing:
        (output_dir / "og").mkdir(exist_ok=True)
        for ext, payload in render_images(card, tuple(missing)).items():
            rel = paths[ext]
            (output_dir / rel).write_bytes(payload)
            fingerprints["/" + rel.as_posix()] = hashlib.sha256(payload).hexdigest()


def _collect_routes(
    docs_app: DocsApp, options: StaticExportOptions, *, pages: dict[str, DocNode] | None = None
) -> list[str]:
    from furatena.catalog.access import AccessPermission, accessible_nodes
    from furatena.catalog.i18n import collect_i18n_export_routes, collect_i18n_home_routes

    routes: set[str] = set()
    public_urls: set[str] = set()
    for edition in _export_editions(docs_app):
        with docs_app.catalog.use_edition(edition):
            public_nodes = accessible_nodes(
                docs_app.catalog,
                docs_app.catalog.nodes,
                permission=AccessPermission.EXPORT,
            )
            edition_urls = {node.url for node in public_nodes}
            public_urls.update(edition_urls)
            for node in public_nodes:
                route = docs_app.catalog.scoped_url(_canonical_export_path(node.url))
                routes.add(route)
                if pages is not None and can_share(docs_app.catalog, node):
                    pages[route] = node
    i18n = docs_app.config.i18n
    if i18n.enabled:
        routes.update(collect_i18n_home_routes(i18n))
        routes.update(
            docs_app.catalog.scoped_url(url)
            for url in collect_i18n_export_routes(docs_app.catalog, i18n)
            if _is_public_i18n_fallback(url, i18n, public_urls)
        )
    if options.include_portal and "/portal/" not in routes:
        routes.add("/portal/")
    if options.include_search:
        for path in ("/search", "/search/"):
            routes.add(path)
    if getattr(getattr(docs_app.config, "extras", None), "develop", True):
        from furatena.catalog.develop_exports import DEVELOP_EXPORTS

        routes.add("/develop/")
        routes.update(item.preview_href for item in DEVELOP_EXPORTS)
    for path in options.extra_routes:
        routes.add(path)
    return sorted(routes)


def _is_public_i18n_fallback(url: str, i18n: Any, public_urls: set[str]) -> bool:
    from furatena.catalog.i18n import strip_locale_prefix

    if url in public_urls:
        return True
    canonical = strip_locale_prefix(url, i18n)
    canonical_url = f"/{canonical}/" if canonical else "/"
    return canonical_url in public_urls


def _nav_fragment_routes(docs_app: DocsApp) -> tuple[str, ...]:
    """Shared cacheable sidebar HTML fragments, per locale and per section."""
    from furatena.catalog.registry import nav_section_key

    i18n = docs_app.config.i18n
    langs = [i18n.default_language]
    if i18n.enabled:
        for lang in i18n.languages:
            if lang.code not in langs:
                langs.append(lang.code)
    routes: list[str] = []
    seen: set[str] = set()
    for code in langs:
        root_route = f"/_nav/{code}/sidebar.html"
        if root_route not in seen:
            seen.add(root_route)
            routes.append(root_route)
        rail = list(docs_app.catalog.catalog_rail_items(active_url="", lang=code))
        rail.extend(docs_app.catalog.nav_tree(active_url="", lang=code))
        for mount in docs_app.catalog.mounts:
            shard = docs_app.catalog._active_shard(mount.id)
            if shard is not None:
                rail.extend(
                    shard.catalog_rail_items(
                        active_url="",
                        lang=code,
                        home_mark=docs_app.catalog.site_mark,
                    )
                )
                rail.extend(shard.nav_tree(active_url="", lang=code))
        for item in rail:
            href = item.get("href")
            if not isinstance(href, str) or href in ("/", "/search"):
                continue
            route = f"/_nav/{code}/{nav_section_key(href)}/sidebar.html"
            if route not in seen:
                seen.add(route)
                routes.append(route)
    return tuple(routes)


def _backlinks_fragment_routes(docs_app: DocsApp) -> tuple[str, ...]:
    """Lazy full "Linked from" lists for pages with more than 50 same-locale backlinks."""
    from furatena.catalog.access import AccessPermission, accessible_nodes
    from furatena.catalog.view_models import BACKLINKS_INLINE_MAX, backlinks_fragment_href

    routes: list[str] = []
    seen: set[str] = set()

    def add(page_url: str, lang: str, count: int) -> None:
        if count <= BACKLINKS_INLINE_MAX:
            return
        route = docs_app.catalog.scoped_url(backlinks_fragment_href(page_url, lang))
        if route not in seen:
            seen.add(route)
            routes.append(route)

    i18n = docs_app.config.i18n
    default = i18n.default_language
    nodes = accessible_nodes(
        docs_app.catalog, docs_app.catalog.nodes, permission=AccessPermission.EXPORT
    )
    counts: dict[str, int] = {}
    for node in nodes:
        count = len(docs_app.catalog.backlinks_for(node))
        counts[node.url] = count
        add(node.url, node.lang or default, count)
    if i18n.enabled and i18n.fallback_to_default:
        from furatena.catalog.i18n import collect_i18n_export_routes, strip_locale_prefix

        public_urls = {node.url for node in nodes}
        by_url = {node.url: node for node in nodes}
        for url in collect_i18n_export_routes(docs_app.catalog, i18n):
            if not _is_public_i18n_fallback(url, i18n, public_urls):
                continue
            lang = url.strip("/").split("/", 1)[0]
            canonical = strip_locale_prefix(url, i18n)
            source = by_url.get(f"/{canonical}/" if canonical else "/")
            if source is None:
                continue
            add(url, lang, counts.get(source.url, 0))
    return tuple(routes)


def _search_projections(path: Path, site_url: str, localized: tuple[str, ...]) -> dict[str, str]:
    """Partition a verified local public index before applying deployment prefixes."""
    from furatena.catalog.export import compact_json

    raw = path.read_text(encoding="utf-8")
    index = json.loads(raw)
    if index.get("version") != 1 or index.get("base_url") != site_url.rstrip("/"):
        return {}
    output = {"/search.json": raw}
    if not localized:
        return output
    groups: dict[str, list[dict[str, Any]]] = {}
    for entry in index["entries"]:
        groups.setdefault(entry.get("lang", "en"), []).append(entry)
    for route in localized:
        if not route.endswith("/search.json"):
            continue
        lang = route.rsplit("/", 2)[-2]
        entries = groups.get(lang, [])
        output[route] = compact_json(
            {
                **index,
                "page_count": len(entries),
                "facets": {
                    "section": sorted({entry["section"] for entry in entries}),
                    "tags": sorted({tag for entry in entries for tag in entry["tags"]}),
                    "lang": [lang] if entries else [],
                },
                "entries": entries,
            }
        )
    return output


def _locale_body_keys(
    docs_app: DocsApp, localized: tuple[str, ...], digests: dict[str, str]
) -> dict[str, str]:
    """Identify each language's bodies across both generations of a verified edit."""
    groups: dict[str, list[tuple[str, str]]] = {}
    for node in docs_app.catalog.nodes:
        digest = digests.get(node.node_id)
        if digest is None:
            # Routes without standalone HTML can still contribute to a catalog.
            digest = hashlib.sha256(node.body_md.encode()).hexdigest()
        groups.setdefault(node.lang, []).append((node.node_id, digest))
    keys = {
        lang: hashlib.sha256(json.dumps(values).encode()).hexdigest()
        for lang, values in groups.items()
    }
    return {
        route: keys[lang]
        for route in localized
        if (lang := route.rsplit("/", 2)[-2]) in keys
        and route.endswith(("/catalog.json", "/search.json"))
    }


def _i18n_sidecar_routes(docs_app: DocsApp) -> tuple[str, ...]:
    i18n = docs_app.config.i18n
    if not i18n.enabled:
        return ()
    routes: list[str] = []
    for lang in sorted(i18n.language_codes()):
        if lang == i18n.default_language:
            continue
        for suffix in ("catalog.json", "search.json", "llms.txt"):
            routes.append(docs_app.catalog.scoped_url(f"/{lang}/{suffix}"))
    return tuple(routes)


def _sidecar_routes() -> tuple[str, ...]:
    return (
        "/catalog.json",
        "/catalog/api-operations.json",
        "/search.json",
        "/tools.json",
        "/sitemap.xml",
        "/llms.txt",
        "/llms-full.txt",
        "/meta.json",
        "/surface.json",
        "/channels.json",
        "/versions.json",
        "/deployment-profiles.json",
        "/inventories.json",
        "/routes.json",
    )


def _export_editions(docs_app: DocsApp) -> tuple[str, ...]:
    editions = {"latest"}
    for mount in docs_app.catalog.mounts:
        editions.update(docs_app.catalog.edition_ids_for(mount.id))
    return tuple(sorted(editions, key=lambda item: (item != "latest", item)))


def _edition_sidecar_routes(docs_app: DocsApp) -> tuple[str, ...]:
    from furatena.catalog.edition_routing import edition_path

    routes: list[str] = []
    for edition in _export_editions(docs_app):
        if edition == "latest":
            continue
        for path in ("/sitemap.xml", "/llms.txt", "/llms-full.txt"):
            routes.append(docs_app.catalog.scoped_url(edition_path(path, edition)))
    return tuple(routes)


def _sharded_discovery_routes(docs_app: DocsApp) -> tuple[str, ...]:
    from furatena.catalog.edition_routing import edition_path
    from furatena.catalog.shard_discovery import discovery_mount_token, discovery_mounts

    routes: list[str] = []
    for mount in discovery_mounts(docs_app.catalog):
        token = discovery_mount_token(mount.id)
        routes.extend((f"/sitemaps/{token}.xml", f"/llms/{token}.txt"))
        for edition in _export_editions(docs_app):
            if edition == "latest":
                continue
            routes.extend(
                (
                    edition_path(f"/sitemaps/{token}.xml", edition),
                    edition_path(f"/llms/{token}.txt", edition),
                )
            )
    return tuple(routes)


def _release_feed(docs_app: DocsApp, site_url: str, base_path: str) -> bytes:
    """The active edition's exportable release notes, newest first."""
    from datetime import UTC, datetime
    from email.utils import format_datetime
    from xml.etree import ElementTree as ET

    from furatena.catalog.access import AccessPermission, accessible_nodes

    catalog = docs_app.catalog
    notes = accessible_nodes(
        catalog,
        [node for node in catalog.nodes if node.slug.startswith("releases/")],
        permission=AccessPermission.EXPORT,
    )
    rss = ET.Element("rss", version="2.0")
    channel = ET.SubElement(rss, "channel")
    name = docs_app.config.site.name
    ET.SubElement(channel, "title").text = name
    ET.SubElement(channel, "link").text = site_url.rstrip("/") + "/"
    ET.SubElement(channel, "description").text = f"{name} release notes"
    dated = [(day, node) for node in notes if (day := publication_date(node.meta.get("date")))]
    for day, node in sorted(dated, key=lambda pair: (pair[0], pair[1].url), reverse=True):
        path = catalog.scoped_url(node.url)
        item = ET.SubElement(channel, "item")
        ET.SubElement(item, "title").text = node.title
        ET.SubElement(item, "link").text = site_url.rstrip("/") + path
        ET.SubElement(item, "guid", isPermaLink="false").text = base_path + path
        ET.SubElement(item, "description").text = node.description
        published = datetime.fromisoformat(day).replace(tzinfo=UTC)
        ET.SubElement(item, "pubDate").text = format_datetime(published)
    return ET.tostring(rss, encoding="utf-8", xml_declaration=True)


def _write_hosting_files(output_dir: Path, docs_app: DocsApp, *, site_url: str) -> None:
    (output_dir / ".nojekyll").touch()
    (output_dir / "robots.txt").write_text(
        robots_txt(
            docs_app.catalog,
            base_url=site_url,
            preview=docs_app.preview_environment is not None,
        ),
        encoding="utf-8",
    )


def _index_txt_routes(docs_app: DocsApp) -> list[str]:
    from furatena.catalog.access import AccessPermission, accessible_nodes

    routes: list[str] = []
    public_urls: set[str] = set()
    for edition in _export_editions(docs_app):
        with docs_app.catalog.use_edition(edition):
            public_nodes = accessible_nodes(
                docs_app.catalog,
                docs_app.catalog.nodes,
                permission=AccessPermission.EXPORT,
            )
            public_urls.update(node.url for node in public_nodes)
            for node in public_nodes:
                url = node.url.rstrip("/")
                routes.append(docs_app.catalog.scoped_url(f"{url}/index.txt"))
    i18n = docs_app.config.i18n
    if i18n.enabled and i18n.fallback_to_default:
        from furatena.catalog.i18n import collect_i18n_export_routes

        for url in collect_i18n_export_routes(docs_app.catalog, i18n):
            if not _is_public_i18n_fallback(url, i18n, public_urls):
                continue
            routes.append(docs_app.catalog.scoped_url(f"{url.rstrip('/')}/index.txt"))
    return routes


def _markdown_routes(docs_app: DocsApp) -> list[str]:
    """Public extension and adjacent markdown aliases for every content page."""
    from furatena.catalog.access import AccessPermission, accessible_nodes

    routes: set[str] = set()
    public_urls: set[str] = set()

    def add_aliases(url: str, *, edition_landing: bool = False) -> None:
        base = url.rstrip("/")
        if not base:
            routes.add(docs_app.catalog.scoped_url("/index.md"))
            return
        # /guide/index.md is the download for /guide/, never its child /guide/index/.
        if not edition_landing and not base.endswith("/index"):
            routes.add(docs_app.catalog.scoped_url(f"{base}.md"))
        routes.add(docs_app.catalog.scoped_url(f"{base}/index.md"))

    for edition in _export_editions(docs_app):
        with docs_app.catalog.use_edition(edition):
            public_nodes = accessible_nodes(
                docs_app.catalog,
                docs_app.catalog.nodes,
                permission=AccessPermission.EXPORT,
            )
            public_urls.update(node.url for node in public_nodes)
            for node in public_nodes:
                add_aliases(
                    node.url,
                    edition_landing=node.edition != "latest" and not node.slug,
                )
    i18n = docs_app.config.i18n
    if i18n.enabled and i18n.fallback_to_default:
        from furatena.catalog.i18n import collect_i18n_export_routes

        for url in collect_i18n_export_routes(docs_app.catalog, i18n):
            if _is_public_i18n_fallback(url, i18n, public_urls):
                add_aliases(url)
    return sorted(routes)


def _effective_frozen_dir(docs_app: DocsApp, frozen_dir: Path | None) -> Path | None:
    if frozen_dir is None:
        return None
    return docs_app.catalog.frozen_root or scoped_frozen_dir(
        frozen_dir,
        docs_app.config.identity.to_meta(),
    )


async def _write_host_page(
    client: _ExportClient,
    routes: frozenset[str],
    output_dir: Path,
    base_path: str,
    search_script: str,
    compact_search: bool,
    name: str,
) -> Path:
    """Render the normal error template without inventing a public catalog route."""
    from furatena.catalog.error_experience import static_error_page

    target = Path(f"{name}.html")
    if any(url_path_to_output_file(route).parts[0] == target.name for route in routes):
        raise ExportError(
            f"The host needs /{target.name} for recovery. Rename the conflicting route."
        )
    with static_error_page.set((name, routes)):
        response = await client.get("/404.html")
    if response.status != 404 or "</head>" not in response.text:
        raise ExportError("The site must return an HTML error page for /404.html.")
    html = response.text.replace("</head>", '<meta name="robots" content="noindex">\n</head>', 1)
    (output_dir / target).write_text(
        _finalize_static_html(html, base_path, routes, search_script, compact_search),
        encoding="utf-8",
    )
    return target


def _render_batches[Job, Result](
    pool: ThreadPoolExecutor,
    render: Callable[[Job], Coroutine[Any, Any, Result]],
    jobs: Sequence[Job],
    workers: int,
) -> Iterator[Result]:
    """Bound pending futures and amortize loop setup across small, isolated requests."""
    context = contextvars.copy_context()

    def run(batch: tuple[Job, ...]) -> list[Result]:
        with asyncio.Runner() as runner:
            return [runner.run(render(job), context=context.copy()) for job in batch]

    size = min(16, max(1, len(jobs) // (4 * workers)))
    for results in pool.map(run, batched(jobs, size, strict=False), buffersize=2 * workers):
        yield from results


def _export_worker_count() -> int:
    raw = os.environ.get("FURA_EXPORT_WORKERS", "").strip()
    if raw.isdigit() and int(raw) >= 1:
        return int(raw)
    return max(1, min(8, os.cpu_count() or 4))


def _verified_features(root: Path, verified: DeploymentManifest | None) -> dict[str, list[str]]:
    """Use feature names only from a byte-verified, locally generated manifest."""
    if not verified or not any(a.path == PAGE_ASSET_MANIFEST_PATH for a in verified.artifacts):
        return {}
    data = json.loads((root / PAGE_ASSET_MANIFEST_PATH).read_bytes())
    if data.get("schema_version") != 1:
        return {}
    return {url: record["features"] for url, record in data["pages"].items()}


def _verify_local_inputs(docs_app: DocsApp, options: StaticExportOptions) -> None:
    """Bind the policy scan to the exact sources and frozen bytes being published."""
    if not options.local_receipt or options.frozen_dir is None:
        return
    from furatena.catalog.static_provenance import local_catalog_identity, local_catalog_receipt

    identity = local_catalog_identity(docs_app.config.root.resolve())
    if not identity or local_catalog_receipt(identity, options.frozen_dir) != options.local_receipt:
        raise ExportError("Site inputs changed during static export. Retry the build.")


def _validate_lifecycle(
    docs_app: DocsApp, options: StaticExportOptions
) -> tuple[VisibilityCanary, ...] | None:
    # Only local builds can prove these inputs still match at publication.
    if options.local_receipt and options.frozen_dir is not None:
        from furatena.catalog.lifecycle import _check_lifecycle_records, lifecycle_records
        from furatena.catalog.visibility_audit import _source_canaries

        records, parse_errors = lifecycle_records(docs_app.catalog)
        if not options.allow_lifecycle_errors:
            errors, warnings = _check_lifecycle_records(
                records, parse_errors, profiles=docs_app.catalog.profiles, public_only=True
            )
            if errors:
                raise StaticExportLifecycleError(errors, warnings)
        return _source_canaries(docs_app.catalog, records)
    try:
        validate_packaging_lifecycle(
            docs_app.catalog,
            target="static export",
            allow_errors=options.allow_lifecycle_errors,
        )
    except PackagingLifecycleError as exc:
        raise StaticExportLifecycleError(exc.errors, exc.warnings) from exc
    return None


async def _export_async(
    docs_app: DocsApp, options: StaticExportOptions, *, verified: DeploymentManifest | None = None
) -> StaticExportResult:
    output_dir = options.output_dir.resolve()
    site_url, base_path = _export_location(options.site_url, options.base_path)
    options = replace(options, site_url=site_url, base_path=base_path)
    frozen_dir = options.frozen_dir
    if frozen_dir is None and docs_app.serve.frozen_dir is not None:
        frozen_dir = docs_app.serve.frozen_dir
    frozen_dir = _effective_frozen_dir(docs_app, frozen_dir)
    canaries = _validate_lifecycle(docs_app, options)

    if options.incremental and output_dir.is_dir():
        pass
    else:
        if output_dir.exists():
            shutil.rmtree(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

    with (
        _export_environment(site_url=options.site_url, base_path=base_path, static=True),
        search_available.set(options.include_search),
        static_nav_externalized.set(True),
    ):
        page_count = 0
        skipped_count = 0
        sidecar_count = 0
        written_paths: set[Path] = set()
        manifest_fps, previous_reader_index = (
            _load_manifest_fingerprints(output_dir, site_url, base_path, verified=verified)
            if options.incremental
            else ({}, "")
        )
        verified_files = (
            {item.path: item.fingerprint for item in verified.artifacts if item.fingerprint}
            if verified
            else {}
        )

        def can_reuse(route: str, relative: Path, fingerprint: str) -> bool:
            if not options.incremental or manifest_fps.get(route) != fingerprint:
                return False
            if verified is not None:
                return relative.as_posix() in verified_files
            return (output_dir / relative).is_file()

        from furatena.catalog.renderer_fingerprint import (
            read_renderer_fingerprint,
            renderer_fingerprint,
        )

        docs_root = docs_app.config.root
        renderer_fp = read_renderer_fingerprint(frozen_dir) if frozen_dir else None
        if renderer_fp is None:
            renderer_fp = renderer_fingerprint(
                docs_root,
                theme_id=docs_app.config.theme.id,
                skin_pack_root=(
                    docs_app.theme.presentation.skin.root
                    if docs_app.theme.presentation.skin is not None
                    else None
                ),
                platform_root=docs_app.roots.platform,
                presentation_digest=docs_app.theme.presentation.content_digest,
            )
        renderer_fp = hashlib.sha256(
            json.dumps([renderer_fp, base_path, os.environ.get("FURA_BASE_URL", "")]).encode()
        ).hexdigest()[:16]
        if options.release_feed:
            renderer_fp += ":release-feed"
        route_fps: dict[str, str] = {}
        localized = _i18n_sidecar_routes(docs_app)
        sidecar_routes = (
            *_sidecar_routes(),
            *localized,
            *_nav_fragment_routes(docs_app),
            *_backlinks_fragment_routes(docs_app),
            *_edition_sidecar_routes(docs_app),
            *_sharded_discovery_routes(docs_app),
            *_catalog_shard_routes(docs_app),
            *_versions_mount_routes(docs_app),
        )
        export_app = docs_app.create_app()
        if os.environ.get("CHIRP_SKIP_CONTRACT_CHECKS") != "0" and not getattr(
            export_app.config, "skip_contract_checks", False
        ):
            export_app.config = replace(export_app.config, skip_contract_checks=True)
        client = _ExportClient(export_app)
        async with single_worker_lifespan(client.app):
            pages: dict[str, DocNode] = {}
            routes = _collect_routes(docs_app, options, pages=pages)
            public_routes = frozenset(routes)
            # Old URLs have no independent search, sitemap or graph entry.
            for destination, node in pages.items():
                for old_path in redirect_paths(node):
                    route = docs_app.catalog.scoped_url(old_path)
                    if route in public_routes or docs_app.catalog.get(old_path) is not node:
                        continue
                    href = escape(base_path + destination, quote=True)
                    body = (
                        '<!doctype html><meta charset="utf-8"><meta name="robots" content="noindex">'
                        f'<link rel="canonical" href="{href}"><meta http-equiv="refresh" content="0;url={href}">'
                        f'<title>Page moved</title><a href="{href}">{escape(node.title)}</a>'
                    )
                    relative = url_path_to_output_file(route)
                    (output_dir / relative).parent.mkdir(parents=True, exist_ok=True)
                    (output_dir / relative).write_text(body, encoding="utf-8")
                    written_paths.add(relative)
                    route_fps[route] = hashlib.sha256(body.encode()).hexdigest()
            # An unmounted route like /docs/ must still be prefixed on a site
            # hosted at /docs. Keep existing scoped links idempotent elsewhere.
            markdown_routes = _markdown_routes(docs_app)
            text_routes = _index_txt_routes(docs_app) if options.include_index_txt else ()
            overlap = frozenset(
                alias
                for path in (*routes, *markdown_routes, *text_routes)
                if base_path and (path == base_path or path.startswith(base_path + "/"))
                for alias in (path, path.rstrip("/"))
            )
            if overlap:
                renderer_fp += hashlib.sha256(json.dumps(sorted(overlap)).encode()).hexdigest()
            kit = docs_app.config.brand
            # Page copy can change without altering any artwork or stylesheet.
            if kit and kit.system_pages:
                renderer_fp += hashlib.sha256(repr(kit.system_pages).encode()).hexdigest()
            compact_search = len(pages) >= 128
            if compact_search:
                renderer_fp += ":reader-index-v1"
            host_pages = {"404"}
            if kit:
                host_pages.update(key for key, _ in kit.system_pages if key != "empty")
            for name in sorted(host_pages):
                written_paths.add(
                    await _write_host_page(
                        client,
                        public_routes,
                        output_dir,
                        base_path,
                        docs_app.asset_release.url("/docs-theme/local/js/fura-static-search.js"),
                        compact_search,
                        name,
                    )
                )
            workers = _export_worker_count()
            search_script_url = docs_app.asset_release.url(
                "/docs-theme/local/js/fura-static-search.js"
            )
            digests: dict[str, str] = {}
            api_digests: dict[tuple[str, ...], str] = {}
            page_jobs: list[tuple[str, Path, DocNode | None]] = []
            unique_cards: dict[str, Any] = {}
            page_asset_records: dict[str, PageAssetRecord] = {}
            previous_features = _verified_features(output_dir, verified)
            navigation = _navigation_fingerprint(routes, pages)
            html_renderer = f"{renderer_fp}:{docs_app.asset_release.identity}:{navigation}"
            for url_path in routes:
                fp = _route_fingerprint(
                    docs_app,
                    url_path,
                    renderer_fp=html_renderer,
                    digests=digests,
                    api_digests=api_digests,
                    frozen_dir=frozen_dir,
                )
                node = pages.get(url_path)
                card = None
                if getattr(getattr(docs_app.config, "extras", None), "og_images", True):
                    card = (
                        page_card(docs_app.config, node, docs_app.render_context.card_theme)
                        if node
                        else tool_card(
                            docs_app.config, url_path, docs_app.render_context.card_theme
                        )
                    )
                if card is not None:
                    unique_cards.setdefault(card.stem, card)
                    fp = hashlib.sha256(
                        json.dumps([fp, card.stem, docs_app.config.site.description]).encode()
                    ).hexdigest()
                route_fps[url_path] = fp
                rel = url_path_to_output_file(url_path)
                if can_reuse(url_path, rel, fp):
                    if url_path in previous_features:
                        feats = set(previous_features[url_path])
                    else:
                        existing_html = (output_dir / rel).read_text(
                            encoding="utf-8", errors="ignore"
                        )
                        feats = set(detect_html_features(existing_html))
                        if node is not None:
                            feats.update(detect_node_features(node))
                    page_asset_records[url_path] = record_for_features(url_path, feats)
                    skipped_count += 1
                    written_paths.add(rel)
                    continue
                page_jobs.append((url_path, rel, node))

            # Verified image pairs need neither another disk read nor a worker.
            if verified_files:
                for stem in list(unique_cards):
                    pair = (f"og/{stem}.png", f"og/{stem}.jpg")
                    if all(
                        path in verified_files
                        and verified_files[path] == "sha256:" + manifest_fps.get("/" + path, "")
                        for path in pair
                    ):
                        for path in pair:
                            written_paths.add(Path(path))
                            route_fps["/" + path] = manifest_fps["/" + path]
                        del unique_cards[stem]
            card_lock = threading.Lock()

            def _render_card_job(card_obj: Any) -> None:
                local_fps: dict[str, str] = {}
                local_written: set[Path] = set()
                _write_card(output_dir, card_obj, manifest_fps, local_fps, local_written)
                with card_lock:
                    route_fps.update(local_fps)
                    written_paths.update(local_written)

            async def _render_page_job_async(
                job: tuple[str, Path, DocNode | None],
            ) -> tuple[Path, bool]:
                # Each job carries its own node: the planning loop's node is the
                # last route by the time jobs run, possibly on worker threads.
                url_path, rel, job_node = job
                response = await client.get(url_path)
                if response.status != 200:
                    raise ExportError(
                        f"Export failed for {url_path}: HTTP {response.status}",
                        path=output_dir / rel,
                        slug=url_path,
                        operation="export_page",
                    )
                content_type = _response_header(response.headers, "content-type", "text/html")
                page_body = response.text
                if "html" in content_type:
                    feats = set(detect_html_features(page_body))
                    if job_node is not None:
                        feats.update(detect_node_features(job_node))
                    record = record_for_features(url_path, feats)
                    with card_lock:
                        page_asset_records[url_path] = record
                if options.release_feed and "html" in content_type:
                    discovery = '<link rel="alternate" type="application/rss+xml" href="/rss.xml">'
                    page_body = page_body.replace("</head>", discovery + "\n</head>", 1)
                return _write_response(
                    output_dir,
                    url_path,
                    body=page_body,
                    search_script=search_script_url,
                    compact_search=compact_search,
                    content_type=content_type,
                    base_path=base_path,
                    routes=overlap,
                    incremental=options.incremental,
                )

            if workers > 1 and (len(unique_cards) > 1 or len(page_jobs) > 1):
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    card_futures = [
                        pool.submit(contextvars.copy_context().run, _render_card_job, card_obj)
                        for card_obj in unique_cards.values()
                    ]
                    for cf in card_futures:
                        cf.result()
                    for rel_written, was_skipped in _render_batches(
                        pool, _render_page_job_async, page_jobs, workers
                    ):
                        written_paths.add(rel_written)
                        if was_skipped:
                            skipped_count += 1
                        else:
                            page_count += 1
            else:
                for card_obj in unique_cards.values():
                    _render_card_job(card_obj)
                for job in page_jobs:
                    rel_written, was_skipped = await _render_page_job_async(job)
                    written_paths.add(rel_written)
                    if was_skipped:
                        skipped_count += 1
                    else:
                        page_count += 1

            # A verified body-only edit cannot change access, routing,
            # relationships, headings or metadata. The spare tree can be
            # two edits old, so compare every locale, not just the last edit.
            body_keys = (
                _locale_body_keys(docs_app, localized, digests)
                if localized and options.local_receipt
                else {}
            )
            search_projections: dict[str, str] | None = None
            for url_path in sidecar_routes:
                name = url_path.lstrip("/")
                # A generated sidecar has no independent source file. Hash
                # its actual response below, never just its route and renderer.
                # This includes locale catalogs, live search and navigation.
                source = frozen_dir / name if frozen_dir is not None else None
                pointer = None
                if url_path.startswith("/catalog/mounts/") and url_path.endswith(".json"):
                    mount_id = url_path[len("/catalog/mounts/") : -len(".json")]
                    if _is_single_mount_catalog_alias(docs_app, mount_id):
                        pointer = _single_mount_catalog_pointer(mount_id)
                rel = url_path_to_output_file(url_path)
                fp = None
                if pointer is None and source is not None and source.is_file():
                    # The frozen bytes alone do not describe deployed links:
                    # a new renderer can change scoping without a source edit.
                    fp = _file_fingerprint(source) + "|" + renderer_fp
                elif url_path in body_keys:
                    fp = hashlib.sha256(
                        repr(
                            ("locale-body-v1", renderer_fp, url_path, body_keys[url_path])
                        ).encode()
                    ).hexdigest()
                    route_fps[url_path] = fp
                    # Store keys on full builds too, but only trust them when
                    # the edit receipt and every staged output byte match.
                    if verified is None:
                        fp = None
                elif url_path in localized and frozen_dir is not None:
                    # Localized projections use the complete public graph and
                    # their corresponding global sidecar. Never use this shortcut
                    # for live content or a partial frozen catalog.
                    parent = "/" + url_path.rsplit("/", 1)[-1]
                    if all(
                        (frozen_dir / key.lstrip("/")).is_file()
                        for key in (parent, "/catalog.json")
                    ):
                        fp = hashlib.sha256(
                            repr(
                                (
                                    renderer_fp,
                                    url_path,
                                    route_fps["/catalog.json"],
                                    route_fps[parent],
                                    docs_app.config.site,
                                    docs_app.config.i18n,
                                )
                            ).encode()
                        ).hexdigest()
                if fp is not None:
                    route_fps[url_path] = fp
                    if can_reuse(url_path, rel, fp):
                        skipped_count += 1
                        written_paths.add(rel)
                        continue
                if (
                    options.local_receipt
                    and url_path in ("/catalog.json", "/llms-full.txt")
                    and fp
                    and source
                ):
                    # These two public routes return the local freeze verbatim.
                    # Scope in staging without retaining a second corpus or
                    # widening an entire multilingual file to UTF-32.
                    target = output_dir / rel
                    if url_path == "/catalog.json":
                        with target.open("wb") as stream:
                            stream.writelines(
                                _compact_json_parts(source.read_bytes(), base_path, overlap)
                            )
                    elif not base_path:
                        shutil.copyfile(source, target)
                    else:
                        with (
                            source.open(encoding="utf-8", newline="") as reader,
                            target.open("w", encoding="utf-8", newline="") as writer,
                        ):
                            lines = (
                                part for line in reader for part in line.splitlines(keepends=True)
                            )
                            writer.writelines(_scoped_markdown_lines(lines, base_path, overlap))
                    written_paths.add(rel)
                    sidecar_count += 1
                    continue
                # Only the local CLI handoff verifies the catalog, deployment
                # settings and every frozen file. Pinned or live exports must
                # still ask the routes to project the current audience/origin.
                if (
                    options.local_receipt
                    and frozen_dir is not None
                    and url_path.endswith("/search.json")
                    and (url_path == "/search.json" or url_path in localized)
                ):
                    if search_projections is None:
                        index_path = frozen_dir / "search.json"
                        search_projections = (
                            _search_projections(index_path, site_url, localized)
                            if index_path.is_file()
                            else {}
                        )
                    pointer = search_projections.pop(url_path, None)
                if pointer is not None:
                    response = _CapturedResponse(
                        status=200,
                        headers=(("content-type", "application/json; charset=utf-8"),),
                        text=pointer,
                    )
                else:
                    response = await client.get(url_path)
                if response.status != 200:
                    raise ExportError(
                        f"Sidecar export failed for {url_path}: HTTP {response.status}",
                        path=output_dir / rel,
                        slug=url_path,
                        operation="export_sidecar",
                    )
                if url_path not in route_fps:
                    route_fps[url_path] = hashlib.sha256(response.text.encode()).hexdigest()
                content_type = _response_header(
                    response.headers,
                    "content-type",
                    _default_content_type(url_path),
                )
                written, reused = _write_response(
                    output_dir,
                    url_path,
                    body=response.text,
                    content_type=content_type,
                    base_path=base_path,
                    routes=overlap,
                    incremental=options.incremental,
                )
                written_paths.add(written)
                if reused:
                    skipped_count += 1
                else:
                    sidecar_count += 1

            reader_files: set[Path] = set()
            if compact_search:
                reader_files = _reuse_reader_index(output_dir, previous_reader_index)
                if reader_files:
                    skipped_count += len(reader_files)
                else:
                    reader_files = _write_reader_index(output_dir)
                    sidecar_count += len(reader_files)
                written_paths.update(reader_files)
            text_jobs: list[tuple[str, Path]] = []
            if options.include_index_txt:
                for url_path in text_routes:
                    doc_path = url_path.rsplit("/index.txt", 1)[0]
                    if not doc_path.endswith("/"):
                        doc_path = f"{doc_path}/"
                    node = _export_source_node(docs_app, doc_path)
                    fp = (
                        _node_source_fingerprint(
                            node, renderer_fp=renderer_fp, frozen_dir=frozen_dir, digests=digests
                        )
                        + "|index.txt"
                        if node is not None
                        else hashlib.sha256(f"index.txt|{url_path}".encode()).hexdigest()[:16]
                    )
                    route_fps[url_path] = fp
                    rel = url_path_to_output_file(url_path)
                    if can_reuse(url_path, rel, fp):
                        skipped_count += 1
                        written_paths.add(rel)
                        continue
                    text_jobs.append((url_path, rel))

            md_jobs: list[tuple[str, Path]] = []
            for url_path in markdown_routes:
                if url_path.endswith("/index.md"):
                    doc_path = f"{url_path[: -len('index.md')].rstrip('/')}/"
                else:
                    doc_path = f"{url_path[: -len('.md')].rstrip('/')}/"
                node = _export_source_node(docs_app, doc_path)
                fp = (
                    _node_source_fingerprint(
                        node,
                        renderer_fp=renderer_fp,
                        frozen_dir=frozen_dir,
                        digests=digests,
                    )
                    + "|markdown"
                    if node is not None
                    else hashlib.sha256(f"markdown|{url_path}".encode()).hexdigest()[:16]
                )
                route_fps[url_path] = fp
                rel = url_path_to_output_file(url_path)
                if can_reuse(url_path, rel, fp):
                    skipped_count += 1
                    written_paths.add(rel)
                    continue
                md_jobs.append((url_path, rel))

            async def _render_text_job_async(job: tuple[str, Path]) -> tuple[Path, bool] | None:
                url_path, _rel = job
                response = await client.get(url_path)
                if response.status != 200:
                    return None
                return _write_response(
                    output_dir,
                    url_path,
                    body=response.text,
                    content_type="text/plain",
                    base_path=base_path,
                    routes=overlap,
                    incremental=options.incremental,
                )

            async def _render_md_job_async(job: tuple[str, Path]) -> tuple[Path, bool]:
                url_path, rel = job
                response = await client.get(url_path)
                if response.status != 200:
                    raise ExportError(
                        f"Markdown export failed for {url_path}: HTTP {response.status}",
                        path=output_dir / rel,
                        slug=url_path,
                        operation="export_markdown",
                    )
                content_type = _response_header(
                    response.headers,
                    "content-type",
                    "text/markdown; charset=utf-8",
                )
                return _write_response(
                    output_dir,
                    url_path,
                    body=response.text,
                    content_type=content_type,
                    base_path=base_path,
                    routes=overlap,
                    incremental=options.incremental,
                )

            if workers > 1 and (len(text_jobs) > 1 or len(md_jobs) > 1):
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    for result in _render_batches(pool, _render_text_job_async, text_jobs, workers):
                        if result is not None:
                            rel_written, was_skipped = result
                            written_paths.add(rel_written)
                            if was_skipped:
                                skipped_count += 1
                            else:
                                sidecar_count += 1
                    for rel_written, was_skipped in _render_batches(
                        pool, _render_md_job_async, md_jobs, workers
                    ):
                        written_paths.add(rel_written)
                        if was_skipped:
                            skipped_count += 1
                        else:
                            sidecar_count += 1
            else:
                for job in text_jobs:
                    res_t = await _render_text_job_async(job)
                    if res_t is not None:
                        rel_written, was_skipped = res_t
                        written_paths.add(rel_written)
                        if was_skipped:
                            skipped_count += 1
                        else:
                            sidecar_count += 1
                for job in md_jobs:
                    rel_written, was_skipped = await _render_md_job_async(job)
                    written_paths.add(rel_written)
                    if was_skipped:
                        skipped_count += 1
                    else:
                        sidecar_count += 1

        from furatena.catalog.edition_projection import EDITION_PROJECTION_FILENAME

        projection_copied = False
        for frozen_sidecar in (
            "semantic.json",
            "structure.json",
            EDITION_PROJECTION_FILENAME,
        ):
            if frozen_dir and (frozen_dir / frozen_sidecar).is_file():
                key = "/" + frozen_sidecar
                fp = _file_fingerprint(frozen_dir / frozen_sidecar) + "|" + renderer_fp
                route_fps[key] = fp
                if can_reuse(key, Path(frozen_sidecar), fp):
                    written_paths.add(Path(frozen_sidecar))
                    skipped_count += 1
                    projection_copied |= frozen_sidecar == EDITION_PROJECTION_FILENAME
                    continue
            if _copy_frozen_sidecar(
                frozen_dir,
                frozen_sidecar,
                output_dir,
                base_path,
                overlap,
                compact=bool(options.local_receipt)
                and frozen_sidecar in {"semantic.json", "structure.json"},
            ):
                written_paths.add(Path(frozen_sidecar))
                sidecar_count += 1
                projection_copied = projection_copied or (
                    frozen_sidecar == EDITION_PROJECTION_FILENAME
                )
        if not projection_copied:
            projection = docs_app.catalog.edition_projection()
            if projection.pages:
                body = json.dumps(projection.to_dict(), indent=2, sort_keys=True) + "\n"
                body = prefix_root_paths(body, base_path, routes=overlap)
                (output_dir / EDITION_PROJECTION_FILENAME).write_text(body, encoding="utf-8")
                written_paths.add(Path(EDITION_PROJECTION_FILENAME))
                sidecar_count += 1

        if frozen_dir is not None:
            from furatena.catalog.inventories.export import inventory_bytes

            inventory_specs = tuple(
                getattr(getattr(docs_app.catalog, "inventory_store", None), "specs", ())
            )
            for index, spec in enumerate(inventory_specs):
                payload = inventory_bytes(docs_app.catalog, spec.id, frozen_dir=frozen_dir)
                if payload is None:
                    continue
                relative = Path("inventories") / spec.id / "objects.inv"
                target = output_dir / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(payload)
                written_paths.add(relative)
                sidecar_count += 1
                if index == 0:
                    (output_dir / "objects.inv").write_bytes(payload)
                    written_paths.add(Path("objects.inv"))
                    sidecar_count += 1

        page_manifest = build_page_asset_manifest(
            page_asset_records.values(), asset_release=docs_app.asset_release
        )
        asset_paths: set[Path] = set()
        asset_mounts = _copy_theme_assets(
            docs_app,
            output_dir,
            asset_paths,
            base_path,
            page_manifest=page_manifest,
            verified_files=verified_files,
        )
        page_manifest_rel = Path(PAGE_ASSET_MANIFEST_PATH)
        page_manifest_path = output_dir / page_manifest_rel
        page_manifest_path.parent.mkdir(parents=True, exist_ok=True)
        page_manifest_path.write_text(
            page_manifest.to_json(asset_release=docs_app.asset_release), encoding="utf-8"
        )
        asset_paths.add(page_manifest_rel)
        written_paths.update(asset_paths)
        _write_hosting_files(output_dir, docs_app, site_url=site_url)
        written_paths.update({Path(".nojekyll"), Path("robots.txt")})
        if options.release_feed:
            (output_dir / "rss.xml").write_bytes(_release_feed(docs_app, site_url, base_path))
            written_paths.add(Path("rss.xml"))
            sidecar_count += 1

        if options.incremental:
            prune_stale_files(
                output_dir,
                written_paths,
                preserve=frozenset(
                    {Path(".nojekyll"), Path("robots.txt"), Path("export.manifest.json")}
                ),
            )

        written_paths.add(Path("channels.json"))
        artifact_paths = sorted(str(path) for path in written_paths)
        # Record the final static channel payload, not the earlier live response.
        channel_payload = channel_manifest(
            docs_app.catalog,
            config=docs_app.config,
            base_url=options.site_url or "",
            base_path=base_path,
            mode="static",
            paths=artifact_paths,
            fingerprints=route_fps,
        )
        write_deployment_manifest(
            output_dir / "channels.json",
            DeploymentManifest.from_dict(channel_payload, target_hint="channels"),
        )
        # Hash final bytes after prefix rewriting and the static channels write.
        # Only include files produced by this export, never arbitrary directory entries.
        file_hashes = _file_hashes(output_dir, written_paths)
        fingerprints: dict[str, Any] = {"renderer": renderer_fp, "routes": route_fps}
        if reader_files:
            fingerprints["reader_index"] = _reader_index_fingerprint(file_hashes, reader_files)
        if options.expected_build is not None:
            from furatena.catalog.static_provenance import static_build_inputs

            current = static_build_inputs(
                docs_root,
                base_path=base_path,
                site_url=options.site_url or "",
                include_index_txt=options.include_index_txt,
                release_feed=options.release_feed,
            )
            if current is None or not options.expected_build.items() <= current.items():
                raise ExportError("Build inputs changed during export. Retry fura build --full.")
            if "inventories" in current:
                fingerprints["build"] = current
        write_deployment_manifest(
            output_dir / "export.manifest.json",
            DeploymentManifest(
                target="static",
                mode="static",
                page_count=len(routes),
                artifacts=collect_deployment_artifacts(
                    output_dir, artifact_paths, fingerprints=file_hashes
                ),
                fingerprints=fingerprints,
                sync={
                    "rendered_page_count": page_count,
                    "reused_page_count": len(routes) - page_count,
                    "incremental": options.incremental,
                    "skipped_count": skipped_count,
                },
                extensions={
                    "skipped_count": skipped_count,
                    "include_index_txt": options.include_index_txt,
                    "release_feed": options.release_feed,
                    "base_path": base_path or "/",
                    "site_url": options.site_url or "",
                    "incremental": options.incremental,
                    "sidecars": [
                        *list(sidecar_routes),
                        *("/" + path.as_posix() for path in sorted(reader_files)),
                        *(["/rss.xml"] if options.release_feed else []),
                        "semantic.json",
                        "structure.json",
                    ],
                    "paths": artifact_paths,
                    "presentation": docs_app.theme.presentation.to_dict(),
                },
            ),
        )
        from furatena.catalog.visibility_audit import (
            StaticExportVisibilityError,
            scan_visibility_leaks,
            visibility_canaries,
        )

        visibility_report = scan_visibility_leaks(
            output_dir,
            canaries if canaries is not None else visibility_canaries(docs_app.catalog),
        )
        if not visibility_report.ok:
            raise StaticExportVisibilityError(visibility_report)

        if getattr(getattr(docs_app.config, "extras", None), "og_images", True):
            from furatena.catalog.preview_audit import PreviewCache, verify_previews

            try:
                verify_previews(
                    output_dir,
                    site_url,
                    {
                        route: "website" if node.url == "/" or node.layout == "home" else "article"
                        for route, node in pages.items()
                    },
                    cache=PreviewCache(
                        docs_app.roots.state / "preview-validation.json",
                        file_hashes,
                        reuse=options.incremental,
                    ),
                    scope=docs_app.catalog.scoped_url("/").rstrip("/"),
                    indexes=tuple(
                        route for route in sidecar_routes if route.endswith("/sitemap.xml")
                    ),
                )
            except (OSError, ValueError) as exc:
                raise ExportError(
                    f"Link preview check failed: {exc} Check the public URL, head metadata and "
                    "card files, then retry fura build --full.",
                    path=output_dir,
                    operation="export_previews",
                ) from exc

    return StaticExportResult(
        output_dir=output_dir,
        page_count=page_count,
        sidecar_count=sidecar_count,
        asset_mounts=asset_mounts,
        skipped_count=skipped_count,
        visibility_canary_count=len(visibility_report.canaries),
        visibility_scanned_artifacts=visibility_report.scanned_artifacts,
    )


def _export_receipt(options: StaticExportOptions, manifest_path: Path) -> bytes:
    """Bind a successful local export to its exact frozen input, location and options."""
    identity = [
        "static-output-v2",
        options.local_receipt,
        str(options.output_dir.resolve()),
        _export_location(options.site_url, options.base_path),
        options.include_index_txt,
        options.include_portal,
        options.include_search,
        options.release_feed,
        options.extra_routes,
        options.allow_lifecycle_errors,
        _file_fingerprint(manifest_path),
    ]
    return hashlib.sha256(json.dumps(identity).encode()).digest()


def _matches_public_tree(
    root: Path, manifest: DeploymentManifest, *, writable: bool = False
) -> bool:
    """Walk real files only. Never use a manifest entry to construct a read path."""
    remaining = {item.path: item for item in manifest.artifacts}
    if not remaining:
        return False
    expected: dict[Path, str] = {}
    pending = [str(root)]
    prefix = len(str(root).rstrip(os.sep)) + 1
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                if entry.is_symlink():
                    return False
                if entry.is_dir(follow_symlinks=False):
                    pending.append(entry.path)
                    continue
                if not entry.is_file(follow_symlinks=False):
                    return False
                info = entry.stat(follow_symlinks=False)
                if writable and info.st_nlink != 1:
                    return False
                relative = entry.path[prefix:].replace(os.sep, "/")
                if relative == "export.manifest.json":
                    continue
                item = remaining.pop(relative, None)
                if not item or item.bytes != info.st_size or not item.fingerprint:
                    return False
                expected[Path(entry.path)] = item.fingerprint
    if remaining:
        return False
    hashes = file_digests(set(expected), workers=_export_worker_count())
    return all("sha256:" + hashes[path] == digest for path, digest in expected.items())


def _reuse_public_tree(
    docs_app: DocsApp, options: StaticExportOptions, target: Path, receipt: Path
) -> StaticExportResult | None:
    """Reuse validated previews only when every published byte still matches."""
    from furatena.catalog.visibility_audit import (
        StaticExportVisibilityError,
        scan_visibility_leaks,
        visibility_canaries,
    )

    path = target / "export.manifest.json"
    if not receipt.is_file() or path.is_symlink() or not path.is_file():
        return None
    if receipt.read_bytes() != _export_receipt(options, path):
        return None
    manifest = read_deployment_manifest(path, target_hint="static")
    if manifest is None or not _matches_public_tree(target, manifest):
        return None
    canaries = _validate_lifecycle(docs_app, options)
    if canaries is None:
        canaries = visibility_canaries(docs_app.catalog)
    skipped = len(manifest.artifacts)
    scanned = skipped + 1
    if canaries:
        report = scan_visibility_leaks(target, canaries)
        if not report.ok:
            raise StaticExportVisibilityError(report)
        scanned = report.scanned_artifacts

    _verify_local_inputs(docs_app, options)
    # Only a full build can attest build provenance. The first reuse updates
    # the manifest atomically. Consecutive unchanged builds write nothing.
    sync = {
        "rendered_page_count": 0,
        "reused_page_count": manifest.page_count,
        "incremental": True,
        "skipped_count": skipped,
    }
    if manifest.sync != sync:
        updated = replace(
            manifest,
            sync=sync,
            fingerprints={k: v for k, v in manifest.fingerprints.items() if k != "build"},
            extensions={**manifest.extensions, "skipped_count": skipped, "incremental": True},
        )
        write_deployment_manifest(path, updated)
        receipt.write_bytes(_export_receipt(options, path))
    return StaticExportResult(
        output_dir=target,
        page_count=0,
        sidecar_count=0,
        asset_mounts=len(docs_app.theme.static_mounts),
        skipped_count=skipped,
        visibility_canary_count=len(canaries),
        visibility_scanned_artifacts=scanned,
    )


@dataclass(frozen=True, slots=True)
class _ExportSeed:
    """One private, disposable generation, never a writable alias to live output."""

    tree: Path
    ticket: Path

    def discard(self) -> None:
        # Only retire a slot previously reserved by the exporter.
        if (
            self.ticket.is_file()
            and not self.ticket.is_symlink()
            and self.ticket.stat().st_size == hashlib.sha256().digest_size
        ):
            if self.tree.is_dir() and not self.tree.is_symlink():
                shutil.rmtree(self.tree, ignore_errors=True)
            self.ticket.unlink(missing_ok=True)

    def verify(self, previous: StaticExportOptions) -> DeploymentManifest | None:
        path = self.tree / "export.manifest.json"
        if (
            self.tree.is_symlink()
            or not self.tree.is_dir()
            or self.tree.stat().st_dev != self.ticket.parent.stat().st_dev
            or self.ticket.is_symlink()
            or not self.ticket.is_file()
            or path.is_symlink()
            or not path.is_file()
            or self.ticket.read_bytes() != _export_receipt(previous, path)
        ):
            return None
        manifest = read_deployment_manifest(path, target_hint="static")
        if manifest is None or not _matches_public_tree(self.tree, manifest, writable=True):
            return None
        return manifest


def _export_seed(
    docs_app: DocsApp, options: StaticExportOptions, target: Path, receipt: Path
) -> tuple[_ExportSeed | None, DeploymentManifest | None]:
    # Restrict rotation to the default, private local state directory. Custom
    # outputs, managed sites and arbitrary directory transactions keep cloning.
    root = docs_app.config.root.resolve()
    state = receipt.parent
    if (
        docs_app.roots.managed
        or target != root / "public"
        or state.resolve() != root / ".docs-cache"
        or state.is_symlink()
        or state.stat().st_dev != root.stat().st_dev
    ):
        return None, None
    seed = _ExportSeed(state / "export-stage", state / "export-stage.sha256")
    if (
        seed.tree.is_symlink()
        or seed.ticket.is_symlink()
        or (
            seed.ticket.exists() and (not seed.ticket.is_file() or seed.ticket.stat().st_nlink != 1)
        )
        or (
            seed.tree.exists()
            and (
                not seed.tree.is_dir()
                or not seed.ticket.is_file()
                or seed.ticket.stat().st_size != hashlib.sha256().digest_size
            )
        )
    ):
        return None, None
    current = target / "export.manifest.json"
    previous = replace(options, local_receipt=options.previous_local_receipt)
    if (
        not options.incremental
        or not options.local_receipt
        or not previous.local_receipt
        or not receipt.is_file()
        or current.is_symlink()
        or not current.is_file()
        or receipt.read_bytes() != _export_receipt(previous, current)
    ):
        seed.discard()
        return None, None
    # A ticket binds generation N-1 to its successor N. Both transitions
    # must be verified body edits with the same location and export options.
    manifest = seed.verify(previous)
    if manifest is None:
        seed.discard()
    return seed, manifest


def export_static_site(docs_app: DocsApp, options: StaticExportOptions) -> StaticExportResult:
    """Render the docs app to a static directory tree."""
    # CLI exports already hold the environment lock while freezing. Acquire it
    # before every output lease so direct and nested exports use the same order.
    with (
        _EXPORT_LOCK,
        OperationLease(
            docs_app.roots.state / "operation-leases",
            "deployment",
            resource=str(options.output_dir.resolve()),
            timeout_seconds=operation_timeout_seconds(),
            lease_seconds=operation_lease_seconds(),
        ),
    ):
        target = options.output_dir.resolve()
        require_public_tree(target, descendants=True)
        if options.frozen_dir is not None:
            require_public_tree(options.frozen_dir)
        # Check before both the local reuse shortcut and any expensive staging.
        docs_app.catalog.require_exportable_mounts()
        transaction = AtomicDirectoryTransaction(target, operation="export")
        receipt = docs_app.roots.state / "local-export.sha256"
        if options.local_receipt and options.incremental:
            transaction.reconcile(target, operation="export")
            if reused := _reuse_public_tree(docs_app, options, target, receipt):
                return reused
        seed, verified = _export_seed(docs_app, options, target, receipt)
        staging = transaction.prepare(
            seed_existing=options.incremental,
            verified_seed=seed.tree if seed and verified else None,
        )
        try:
            if seed and verified is None:
                # The first edit has no spare tree. Verify the actual clone
                # against the current publication before reusing any records.
                verified = _ExportSeed(staging, receipt).verify(
                    replace(options, local_receipt=options.previous_local_receipt)
                )
            staged_result = asyncio.run(
                _export_async(docs_app, replace(options, output_dir=staging), verified=verified)
            )
            # Deferred mounts can fail while the exporter walks their routes.
            docs_app.catalog.require_exportable_mounts()
            if options.local_receipt:
                _verify_local_inputs(docs_app, options)
                receipt.write_bytes(_export_receipt(options, staging / "export.manifest.json"))
            if seed:
                seed.ticket.write_bytes(_export_receipt(options, target / "export.manifest.json"))
            transaction.commit(recycle=seed.tree if seed else None)
            return replace(staged_result, output_dir=target)
        finally:
            transaction.cleanup()


def _published_asset(url: str, source: Path, prepared: str | None, base_path: str) -> str | None:
    """Scope the generated reader links, preserving API paths and annotation names."""
    if not base_path or not url.startswith("/reference-data/"):
        return prepared
    data = json.loads(source.read_bytes())

    def scope(record: dict, key: str = "url") -> None:
        link = record.get(key)
        if isinstance(link, str) and link.startswith("/") and not link.startswith("//"):
            record[key] = base_path.rstrip("/") + link

    if source.name == "openapi.json":
        for server in data.get("servers", []):
            scope(server)
    elif source.name == "cli-reference.json":
        scope(data)
        scope(data, "guide_url")
        for command in data["commands"]:
            scope(command)
    elif source.name == "python-reference.json":
        scope(data)
        for module in data["modules"]:
            scope(module)
            for symbol in module["symbols"]:
                scope(symbol)
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"
