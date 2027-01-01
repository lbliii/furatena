"""Freeze a Furatena catalog into portable on-disk IR."""

from __future__ import annotations

import json
import os
import shutil
import time
import unicodedata
from collections.abc import Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, replace
from itertools import batched
from pathlib import Path
from typing import BinaryIO

from furatena.catalog.access import AccessPermission, accessible_nodes, is_public_meta
from furatena.catalog.application_roots import ApplicationRoots
from furatena.catalog.assets import (
    bundle_css,
    copy_fonts,
    copy_tree_files,
    write_assets_manifest,
)
from furatena.catalog.ast_store import FreezeSidecars, freeze_sidecars, sidecar_path, write_sidecar
from furatena.catalog.atomic_directory import AtomicDirectoryTransaction
from furatena.catalog.autodoc_cache import (
    autodoc_fingerprint,
    read_autodoc_fingerprint,
    write_autodoc_fingerprint,
)
from furatena.catalog.brand import freeze_brand
from furatena.catalog.catalog_shards import catalog_shard_path
from furatena.catalog.channel_manifest import channel_manifest
from furatena.catalog.config import load_docs_config
from furatena.catalog.deployment_manifest import DeploymentManifest, write_deployment_manifest
from furatena.catalog.deployment_profiles import deployment_profiles_manifest
from furatena.catalog.edition_projection import (
    EDITION_PROJECTION_FILENAME,
    write_edition_projection,
)
from furatena.catalog.edition_shards import EditionShardStatus, freeze_edition_shards
from furatena.catalog.embedding_providers import EmbeddingSearchIndex, build_embedding_index
from furatena.catalog.embeddings import EmbeddingIndex
from furatena.catalog.exceptions import ExportError
from furatena.catalog.export import (
    _catalog_graph,
    _llms_full_parts,
    api_operations_json,
    catalog_graph,
    compact_json,
    llms_txt,
    meta_json,
    search_json,
    surface_json,
    tools_manifest,
)
from furatena.catalog.freeze_documents import write_document_scope
from furatena.catalog.freeze_incremental import (
    FreezeTrigger,
    mount_source_statuses,
    set_mount_freeze_status,
    write_freeze_manifest,
    write_mount_fingerprint,
)
from furatena.catalog.identity import scoped_frozen_dir
from furatena.catalog.loader import _FROZEN_PAGES, DocCatalog
from furatena.catalog.models import DocNode
from furatena.catalog.operation_lease import (
    OperationLease,
    operation_lease_seconds,
    operation_timeout_seconds,
)
from furatena.catalog.packaging import (
    prune_stale_files,
    require_public_tree,
    validate_packaging_lifecycle,
)
from furatena.catalog.presentation_pack import resolve_presentation
from furatena.catalog.record_types import CatalogGraphRecord, EdgeRecord, PageRecord
from furatena.catalog.registry import CatalogRegistry
from furatena.catalog.renderer_fingerprint import (
    read_renderer_fingerprint,
    renderer_fingerprint,
    write_renderer_fingerprint,
)
from furatena.catalog.seo import docs_base_url
from furatena.catalog.shard_discovery import (
    discovery_mount_token,
    discovery_mounts,
    llms_hub_txt,
    sitemap_index_xml,
)
from furatena.catalog.sitemap import sitemap_xml
from furatena.catalog.snapshot import CatalogSnapshot
from furatena.catalog.structure_index import build_structure_index
from furatena.catalog.version_artifacts import (
    public_versioned_mounts,
    versions_for_mount,
    versions_manifest,
    versions_mount_path,
)
from furatena.catalog.workers import resolve_workers


@dataclass(frozen=True, slots=True)
class FreezeCatalogOptions:
    """Inputs for a catalog freeze."""

    docs_config: Path
    app_root: Path
    repo_root: Path
    output_dir: Path
    platform_root: Path | None = None
    state_root: Path | None = None
    full_rebuild: bool = False
    workers: int | None = None
    autodoc: bool = True
    autodoc_config: Path | None = None
    allow_lifecycle_errors: bool = False
    cache_local_catalog: bool = False


@dataclass(frozen=True, slots=True)
class FreezeCatalogResult:
    """Summary of a completed catalog freeze."""

    output_dir: Path
    frozen_mounts: tuple[str, ...]
    page_count: int
    worker_count: int
    index_seconds: float
    export_seconds: float
    frozen_editions: tuple[str, ...] = ()
    reused_editions: tuple[str, ...] = ()
    edition_seconds: float = 0.0
    local_receipt: str = ""
    previous_local_receipt: str = ""


def _write_version_artifacts(
    out_dir: Path,
    registry: CatalogRegistry,
    *,
    base_url: str,
) -> tuple[list[str], bool]:
    """Refresh version artifacts and report whether their public bytes changed."""
    payloads = {"versions.json": compact_json(versions_manifest(registry, base_url=base_url))}
    mount_paths: list[str] = []
    for mount in public_versioned_mounts(registry):
        relative_path = versions_mount_path(str(mount.id))
        if relative_path is None:
            continue
        relative = relative_path.as_posix()
        payloads[relative] = compact_json(versions_for_mount(registry, mount.id, base_url=base_url))
        mount_paths.append(relative)

    versions_root = out_dir / "versions" / "mounts"
    existing = {
        path.relative_to(out_dir).as_posix()
        for path in versions_root.glob("*.json")
        if path.is_file()
    }
    stale = existing - payloads.keys()
    changed = bool(stale)
    for relative, body in payloads.items():
        target = out_dir / relative
        previous = target.read_text(encoding="utf-8") if target.is_file() else None
        changed = changed or previous != body
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
    for relative in stale:
        (out_dir / relative).unlink()
    return mount_paths, changed


def _write_frozen_page(
    *,
    pages_dir: Path,
    mount_dir: Path,
    slug_path: str,
    html: str,
    ast_json: str | None,
    prepared: tuple[str, bytes] | None = None,
) -> Path | None:
    target = pages_dir / f"{slug_path}.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes((html + "\n").encode("utf-8"))
    if prepared is not None:
        suffix, data = prepared
        path = mount_dir / "ast" / (slug_path + suffix)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path
    if ast_json:
        path = mount_dir / "ast" / sidecar_path(slug_path, ast_json)
        write_sidecar(path, ast_json)
        return path
    return None


def _record_sidecar_paths(
    graph: CatalogGraphRecord, out_dir: Path, *, written: set[Path] | None = None
) -> None:
    """Advertise actual files, including older plain JSON in reused mounts."""
    for page in graph["pages"]:
        if relative := page.get("ast_path"):
            if relative.endswith(".gz"):
                continue
            compressed = relative + ".gz"
            path = out_dir / "mounts" / page["mount"] / "ast" / compressed
            exists = path in written if written is not None else path.is_file()
            if exists:
                page["ast_path"] = compressed
                if native := page.get("native_ast"):
                    native["path"] = compressed


@contextmanager
def _bulk_object(
    path: Path, payload: Mapping[str, object], encoder: json.JSONEncoder
) -> Iterator[BinaryIO]:
    """Write fields in order, handing the pages array to the caller if present."""
    with path.open("wb", buffering=256 * 1024) as stream:
        stream.write(b"{")
        for index, (key, value) in enumerate(payload.items()):
            if index:
                stream.write(b",")
            stream.write(encoder.encode(key).encode("utf-8"))
            stream.write(b":")
            if key == "pages" and isinstance(value, list):
                yield stream
            elif key in ("edges", "graph_nodes") and isinstance(value, list):
                # Graph endpoints are small fixed-shape records. Batch their
                # encoder calls without buffering page bodies or whole graphs.
                stream.write(b"[")
                for offset in range(0, len(value), 128):
                    if offset:
                        stream.write(b",")
                    chunk = encoder.encode(value[offset : offset + 128])
                    stream.write(chunk[1:-1].encode("utf-8"))
                stream.write(b"]")
            elif isinstance(value, (list, tuple)):
                _write_array(stream, value, encoder)
            else:
                stream.write(encoder.encode(value).encode("utf-8"))
        stream.write(b"}\n")
        if not isinstance(payload.get("pages"), list):
            yield stream


def _write_array(
    stream: BinaryIO,
    rows: list | tuple,
    encoder: json.JSONEncoder,
    mirror: BinaryIO | None = None,
) -> None:
    stream.write(b"[")
    if mirror is not None:
        mirror.write(b"[")
    for offset, item in enumerate(rows):
        encoded = encoder.encode(item).encode("utf-8")
        if offset:
            stream.write(b",")
        stream.write(encoded)
        if mirror is not None:
            if offset:
                mirror.write(b",")
            mirror.write(encoded)
    stream.write(b"]")
    if mirror is not None:
        mirror.write(b"]")


def _write_semantic(root: Path, index: EmbeddingSearchIndex) -> None:
    _write_bulk_json(root / "semantic.json", index.to_json())
    scoring = root / "semantic.tfidf"
    if isinstance(index, EmbeddingIndex):
        index.write_scoring(scoring)
    else:
        scoring.unlink(missing_ok=True)


@contextmanager
def _writing_semantic(root: Path, registry: CatalogRegistry, workers: int) -> Iterator[None]:
    """Overlap local scoring with independent catalog and search serialization."""
    index = build_embedding_index(
        accessible_nodes(registry, registry.nodes, permission=AccessPermission.EXPORT),
        documents=registry.ast_documents(),
    )
    if workers <= 1 or not isinstance(index, EmbeddingIndex):
        _write_semantic(root, index)
        yield
        return

    # The worker owns the detached chunks. Only the caller reads the registry.
    # Join before packaging, promotion or cleanup, including on either failure.
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(_write_semantic, root, index)
        yield
        pending.result()


def _write_bulk_json(
    path: Path,
    payload: Mapping[str, object],
    *,
    shard: CatalogGraphRecord | None = None,
) -> None:
    """Stream compact UTF-8 JSON one page or a small block of edges at a time."""
    encoder = json.JSONEncoder(ensure_ascii=False, separators=(",", ":"))
    pages = payload.get("pages")
    with _bulk_object(path, payload, encoder) as stream:
        if shard is None:
            if isinstance(pages, list):
                _write_array(stream, pages, encoder)
            return
        shard_path = path.parent / "mounts" / shard["mount"] / "catalog.json"
        with _bulk_object(shard_path, shard, encoder) as other:
            if not isinstance(pages, list):
                raise ValueError("Missing registry pages")
            rows = shard["pages"]
            if len(pages) == len(rows) and all(a is b for a, b in zip(pages, rows, strict=True)):
                _write_array(stream, pages, encoder, other)
            else:
                _write_array(stream, pages, encoder)
                _write_array(other, rows, encoder)


@dataclass(frozen=True, slots=True)
class _BodyEdit:
    """One replacement in a previously validated, byte-verified local generation."""

    after: DocNode
    validation_graph: CatalogGraphRecord
    corpus: bytes | None

    def write_page(self, root: Path) -> None:
        mount = root / "mounts" / self.after.mount
        slug = self.after.slug or "index"
        graph_path = mount / "catalog.json"
        session = _FROZEN_PAGES.get()
        graph = session.graph if session and session.source == graph_path else None
        if graph is None:
            graph = json.loads(graph_path.read_bytes())
        slot = next(
            i for i, row in enumerate(graph["pages"]) if row["node_id"] == self.after.node_id
        )
        previous = graph["pages"][slot]
        self.validation_graph["pages"][0]["backlinks"] = previous["backlinks"]
        old_path = previous.get("ast_path")
        raw = self.after.ast_json
        new_path = sidecar_path(slug, raw or "")
        if old_path != new_path and old_path in {f"{slug}.json", f"{slug}.json.gz"}:
            (mount / "ast" / old_path).unlink(missing_ok=True)
        _write_frozen_page(
            pages_dir=mount / "pages",
            mount_dir=mount,
            slug_path=slug,
            html=self.after.body_html,
            ast_json=raw,
        )
        _record_sidecar_paths(self.validation_graph, root)
        # Only substitute a complete, uniquely identified record from the
        # verified shard. A federated graph can have different backlinks.
        old = compact_json(previous).rstrip().encode()
        current = self.validation_graph["pages"][0]
        new = compact_json(current).rstrip().encode()
        prefix = (
            compact_json(
                {"node_id": self.after.node_id, "url": self.after.url, "slug": self.after.slug}
            )
            .rstrip()[:-1]
            .encode()
            + b","
        )
        graph["pages"][slot] = current
        del graph
        for path in (graph_path, root / "catalog.json"):
            payload = path.read_bytes()
            if (
                old.startswith(prefix)
                and payload.count(prefix) == 1
                and (offset := payload.find(old)) >= 0
            ):
                view = memoryview(payload)
                with path.open("wb") as stream:
                    stream.write(view[:offset])
                    stream.write(new)
                    stream.write(view[offset + len(old) :])
                del view, payload
                continue
            full = json.loads(payload)
            for index, record in enumerate(full["pages"]):
                if record["node_id"] == self.after.node_id:
                    full["pages"][index] = {**current, "backlinks": record["backlinks"]}
                    break
            else:
                raise ExportError("The edited document is absent from the frozen catalog.")
            _write_bulk_json(path, full)
        if session and session.source == graph_path:
            session.edited_slug = self.after.slug

    def write_projections(self, root: Path, registry: CatalogRegistry, *, base_url: str) -> None:
        from furatena.catalog.chunks import chunk_node
        from furatena.catalog.export import _search_entry
        from furatena.catalog.node_text import node_document

        search_path = root / "search.json"
        index = json.loads(search_path.read_bytes())
        for i, entry in enumerate(index["entries"]):
            if entry["node_id"] == self.after.node_id:
                index["entries"][i] = _search_entry(
                    registry, self.after, node_document(self.after), base_url, registry.profiles
                )
                _write_bulk_json(search_path, index)
                break
        if self.corpus is not None:
            (root / "llms-full.txt").write_bytes(self.corpus)

        del index
        path = root / "semantic.json"
        payload = json.loads(path.read_bytes())
        chunks = payload["chunks"]
        positions = [i for i, row in enumerate(chunks) if row["node_id"] == self.after.node_id]
        if positions:
            from dataclasses import asdict

            chunks[positions[0] : positions[-1] + 1] = [
                asdict(chunk) for chunk in chunk_node(self.after)
            ]
            _write_semantic(root, EmbeddingIndex.from_json(payload))
        else:
            # An empty document had no position in the old chunk list.
            semantic = build_embedding_index(
                accessible_nodes(registry, registry.nodes, permission=AccessPermission.EXPORT),
                documents=registry.ast_documents(),
            )
            _write_semantic(root, semantic)


def _prepare_body_edit(
    registry: CatalogRegistry, root: Path, relative: str, old_digest: str
) -> _BodyEdit | None:
    """Prove this edit cannot change any other page before reusing its projection."""
    import hashlib

    from furatena.catalog.export import _llms_full_record, _page_record
    from furatena.catalog.sources import source_provider_for_config

    (mount,) = registry.mounts
    shard = registry._shards.get(mount.id)
    if (
        shard is None
        or mount.url_prefix
        or mount.source.content_format_for(mount.content_root / relative) != "patitas-markdown"
    ):
        return None
    old = next((n for n in shard.nodes if n.source_path == relative), None)
    if (
        old is None
        or not is_public_meta(old.meta)
        or not old.body_md
        or not old.has_ast
        or old.content_format != "patitas-markdown"
    ):
        return None
    if any(
        d.name in {"include", "literalinclude", "related", "child-cards"}
        for n in shard.nodes
        if n.content_ir
        for d in n.content_ir.directives
    ):
        return None
    path = mount.content_root / relative
    shard.identity_meta = registry.catalog_identity.copy()
    shard.source_config = mount.source
    shard._source_provider = source_provider_for_config(mount.source)
    shard._scanner = shard._source_provider.scanner
    page = shard._scan_single_path(path.resolve())
    if (
        page is None
        or not page.body
        or page.slug != old.slug
        or page.url != old.url
        or "[[" in page.body
    ):
        return None

    # Reconstruct the previous input using the *current* exact header and
    # surrounding whitespace. This rules out even unpublished metadata edits.
    raw = path.read_bytes()
    body = page.body.encode()
    if not raw.rstrip().endswith(body):
        return None
    start = len(raw.rstrip()) - len(body)
    prior = raw[:start] + old.body_md.encode() + raw[start + len(body) :]
    if hashlib.sha256(prior).hexdigest() != old_digest:
        return None
    if (
        old.content_ir is None
        or old.content_ir.directives
        or ":::" in page.body
        or "\x00" in page.body
    ):
        return None
    updated = shard._render_body_edit(page)
    if (
        updated.content_ir != old.content_ir
        or updated.toc != old.toc
        or not updated.has_ast
        or updated.title != old.title
        or updated.description != old.description
        or updated.section != old.section
        or updated.tags != old.tags
        or updated.translation_key != old.translation_key
        or updated.node_id != old.node_id
        or updated.lang != old.lang
        or updated.section_root != old.section_root
        or updated.layout != old.layout
        or not is_public_meta(updated.meta)
    ):
        return None
    corpus = None
    if old in registry.doc_nodes():
        # Imports can share a body across several articles. Identify the whole
        # entry, including its title and description, using the full writer.
        # An identical second entry still requires the conservative rebuild.
        original = (root / "llms-full.txt").read_bytes()
        needle = _llms_full_record(registry, old, None).encode()
        if original.count(needle) != 1:
            return None
        corpus = original.replace(needle, _llms_full_record(registry, updated, None).encode(), 1)

    shard._replace_body_edit(old, updated)
    registry._finalize_federated({mount.id: shard})
    record = _page_record(
        registry, updated, schema_version=3, public_urls={n.url for n in shard.nodes}
    )
    graph: CatalogGraphRecord = {
        "schema_version": 3,
        "version": 3,
        "channel": registry.active_channel,
        "edition": registry.active_channel,
        "page_count": 1,
        "pages": [record],
        "edges": [],
        "graph_nodes": [],
        "namespaces": [],
    }
    return _BodyEdit(updated, graph, corpus)


class _FreezeGraphs:
    """Share page projections only within a single mount's two public exports."""

    def __init__(self) -> None:
        self._pages: dict[int, tuple[DocNode, PageRecord]] = {}
        self.shard: CatalogGraphRecord | None = None
        self._local: tuple[DocCatalog, list[EdgeRecord]] | None = None

    def project_shard(self, shard: DocCatalog) -> CatalogGraphRecord:
        # Preserve the unfiltered input. Each export enforces its own access
        # rules, and only the registry adds translation and edition edges.
        edges = shard.graph_edges()
        self._local = (shard, edges)
        self.shard = _catalog_graph(shard, freeze_pages=self._pages, raw_edges=edges)
        return self.shard

    def project_registry(self, registry: CatalogRegistry) -> CatalogGraphRecord:
        edges = registry._graph_edges(local=self._local)
        return _catalog_graph(registry, freeze_pages=self._pages, raw_edges=edges)


def _freeze_shard(
    snapshot: CatalogSnapshot,
    mount_id: str,
    out_dir: Path,
    *,
    workers: int,
    sidecars: FreezeSidecars | None = None,
    graphs: _FreezeGraphs | None = None,
) -> int:
    shard = snapshot.shards[mount_id]
    mount_dir = out_dir / "mounts" / mount_id
    pages_dir = mount_dir / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)

    graph = graphs.project_shard(shard) if graphs else catalog_graph(shard)
    graph["mount"] = mount_id
    write_document_scope(mount_dir, shard, {page["node_id"] for page in graph["pages"]})

    jobs: list[tuple[str, DocNode]] = []
    keep_pages: set[Path] = set()
    keep_ast: set[Path] = set()
    owners: dict[str, str] = {}
    for node in accessible_nodes(
        snapshot,
        shard.nodes,
        permission=AccessPermission.EXPORT,
    ):
        slug_path = node.slug or "index"
        # Root and /index/ share a filename. Case-only or normalization
        # differences alias on common deployment filesystems as well.
        key = unicodedata.normalize("NFC", slug_path).casefold()
        if key in owners:
            from furatena.catalog.exceptions import ExportError

            raise ExportError(
                f"Pages {owners[key]!r} and {node.url!r} conflict at {slug_path}.html. "
                "Rename one source before freezing.",
                mount=mount_id,
                operation="freeze_shard",
            )
        owners[key] = node.url
        keep_pages.add(pages_dir / f"{slug_path}.html")
        jobs.append((slug_path, node))

    def write_page(job: tuple[str, DocNode]) -> Path | None:
        slug_path, node = job
        prepared = sidecars.take(node._ast_payload) if sidecars is not None else None
        return _write_frozen_page(
            pages_dir=pages_dir,
            mount_dir=mount_dir,
            slug_path=slug_path,
            html=snapshot.body_html(node),
            ast_json=None if prepared is not None else node.ast_json,
            prepared=prepared,
        )

    if workers > 1 and len(jobs) > 1:
        # Amortize future/queue overhead for the two small files per page.
        # Keep enough independent batches for uneven multilingual documents.
        size = min(8, max(1, len(jobs) // (workers * 8)))

        def write_batch(batch: tuple[tuple[str, DocNode], ...]) -> list[Path]:
            return [path for job in batch if (path := write_page(job)) is not None]

        with ThreadPoolExecutor(max_workers=workers) as pool:
            batches = batched(jobs, size, strict=False)
            for paths in pool.map(write_batch, batches, buffersize=workers * 4):
                keep_ast.update(paths)
    else:
        keep_ast.update(path for path in map(write_page, jobs) if path is not None)

    prune_stale_files(pages_dir, keep_pages, suffixes=(".html",))
    prune_stale_files(mount_dir / "ast", keep_ast, suffixes=(".json", ".json.gz"))
    _record_sidecar_paths(graph, out_dir, written=keep_ast)
    if graphs is None:
        _write_bulk_json(mount_dir / "catalog.json", graph)

    return len(jobs)


def _freeze_inventories(
    registry: CatalogRegistry, out_dir: Path, *, base_url: str
) -> tuple[list[str], bool]:
    from furatena.catalog.inventories.export import inventories_json, inventory_bytes

    store = registry.inventory_store
    specs = store.specs if store is not None else ()
    inv_dir = out_dir / "inventories"
    payloads: dict[Path, bytes] = {}
    for spec in specs:
        payload = inventory_bytes(registry, spec.id, frozen_dir=out_dir)
        if payload is not None:
            payloads[inv_dir / f"{spec.id}.inv"] = payload
            if spec == specs[0]:
                payloads[out_dir / "objects.inv"] = payload
    changed = bool(prune_stale_files(inv_dir, set(payloads), suffixes=(".inv",)))
    if specs:
        metadata = inventories_json(registry, base_url=base_url)
        if any(path.parent == inv_dir for path in payloads):
            metadata["frozen_paths"] = sorted(
                path.relative_to(out_dir).as_posix() for path in payloads if path.parent == inv_dir
            )
        payloads[out_dir / "inventories.json"] = (json.dumps(metadata, indent=2) + "\n").encode()
    root_files = [out_dir / "inventories.json", out_dir / "objects.inv"]
    for path in root_files:
        if path not in payloads and path.is_file():
            path.unlink()
            changed = True
    for path, payload in payloads.items():
        if path.is_file() and path.read_bytes() == payload:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
        changed = True
    return [path.name for path in root_files if path in payloads], changed


def _freeze_assets(
    out_dir: Path, *, app_root: Path, theme_id: str, skin_pack: str | None, branded: bool = False
) -> None:
    packaged = None
    try:
        from furatena.catalog.theme import _packaged_theme_assets

        packaged = _packaged_theme_assets(theme_id, app_root)
    except Exception:
        packaged = None
    if packaged is None:
        return
    css_dir, fonts_dir, branding_dir = packaged
    assets_dir = out_dir / "assets"
    bundle_path, digest = bundle_css(css_dir / "style.css", cache_dir=assets_dir)
    final = assets_dir / f"theme.{digest}.css"
    if bundle_path != final:
        final.write_text(bundle_path.read_text(encoding="utf-8"), encoding="utf-8")
        bundle_path.unlink(missing_ok=True)
    fonts_prefix = None
    if fonts_dir is not None:
        copy_fonts(fonts_dir, assets_dir / "fonts")
        fonts_prefix = "fonts"
    branding_prefix = None
    if branding_dir is not None and not branded:
        copy_tree_files(
            branding_dir,
            assets_dir / "branding",
            names=(
                "logo.png",
                "mark.png",
                "favicon.svg",
                "favicon.ico",
                "favicon-16x16.png",
                "favicon-32x32.png",
                "apple-touch-icon.png",
                "site.webmanifest",
            ),
        )
        branding_prefix = "branding"
    _ = skin_pack
    write_assets_manifest(
        out_dir,
        theme_href=f"theme.{digest}.css",
        fonts_prefix=fonts_prefix,
        branding_prefix=branding_prefix,
    )


def _registry_manifest(
    registry: CatalogRegistry,
    mount_status: dict[str, dict] | None = None,
    edition_status: tuple[EditionShardStatus, ...] = (),
) -> dict:
    editions_by_mount: dict[str, list[dict]] = {}
    for status in edition_status:
        editions_by_mount.setdefault(status.mount, []).append(status.public_record())
    payload: dict = {
        "schema_version": 2,
        "mounts": [
            {
                "id": mount.id,
                "label": mount.label,
                "url_prefix": mount.url_prefix,
                "default": mount.default,
                **(
                    {"source_status": _public_mount_status(mount_status[mount.id])}
                    if mount_status is not None and mount.id in mount_status
                    else {}
                ),
                **(
                    {"editions": editions_by_mount[mount.id]}
                    if mount.id in editions_by_mount
                    else {}
                ),
            }
            for mount in registry.mounts
        ],
    }
    inventories = registry.inventories_metadata()
    if inventories:
        payload["inventories"] = inventories
    return payload


def _public_mount_status(status: dict) -> dict:
    return {key: value for key, value in status.items() if key not in {"dirty", "source_root"}}


def _write_registry_manifest(
    out_dir: Path,
    registry: CatalogRegistry,
    *,
    mount_status: dict[str, dict] | None = None,
    edition_status: tuple[EditionShardStatus, ...] = (),
) -> None:
    (out_dir / "registry.json").write_text(
        json.dumps(
            _registry_manifest(registry, mount_status, edition_status),
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def _write_catalog_shard_route_alias(out_dir: Path, mount_id: str) -> None:
    """Expose the frozen mount shard at its public catalog route path."""
    route_path = catalog_shard_path(mount_id)
    if route_path is None:
        return
    source = out_dir / "mounts" / mount_id / "catalog.json"
    if not source.is_file():
        return
    target = out_dir / route_path
    target.parent.mkdir(parents=True, exist_ok=True)
    # Both paths are immutable aliases within the same staging tree. A new
    # transaction copies existing files independently before rebuilding them.
    target.unlink(missing_ok=True)
    try:
        os.link(source, target)
    except OSError:
        # Some deployment filesystems do not support hard links.
        shutil.copyfile(source, target)


def freeze_catalog(options: FreezeCatalogOptions) -> FreezeCatalogResult:
    """Write frozen catalog files for a docs app.

    Run from the repository root to write the frozen catalog to `build/frozen`.

    Example:
        from pathlib import Path
        from furatena.catalog.freeze import (
            FreezeCatalogOptions,
            freeze_catalog,
        )

        root = Path.cwd()
        app = root / "app"
        options = FreezeCatalogOptions(
            docs_config=app / "docs.yaml",
            app_root=app,
            repo_root=root,
            output_dir=root / "build/frozen",
        )
        result = freeze_catalog(options)
        print(result.page_count)
    """
    state_root = options.state_root or options.app_root / ".docs-cache"
    with OperationLease(
        state_root / "operation-leases",
        "deployment",
        resource=str(options.output_dir.resolve()),
        timeout_seconds=operation_timeout_seconds(),
        lease_seconds=operation_lease_seconds(),
    ):
        target = options.output_dir.resolve()
        require_public_tree(target, descendants=True)
        transaction = AtomicDirectoryTransaction(target, operation="freeze")
        identity = None
        files = None
        edit = None
        stored = b""
        inventory = state_root / "local-sources.json"
        receipt = state_root / "local-catalog.sha256"
        if (
            options.cache_local_catalog
            and options.allow_lifecycle_errors
            and options.platform_root is None
            and options.autodoc_config is None
            and options.docs_config.resolve() == options.app_root.resolve() / "docs.yaml"
            and target == options.app_root.resolve() / "frozen"
        ):
            from furatena.catalog.static_provenance import (
                _changed_source,
                _local_snapshot,
                _receipt_for_tree,
                _snapshot_identity,
                _tree,
                local_catalog_identity,
                local_catalog_receipt,
            )

            started = time.perf_counter()
            transaction.reconcile(target, operation="freeze")
            files = _local_snapshot(options.app_root.resolve())
            identity = _snapshot_identity(files) if files else None
            if identity and not options.full_rebuild:
                stored = receipt.read_bytes() if receipt.is_file() else b""
                frozen_digest = _tree(target) if stored else ""
                if (
                    stored
                    and (target / "catalog.json").is_file()
                    and stored == _receipt_for_tree(identity, frozen_digest).encode()
                ):
                    return FreezeCatalogResult(
                        output_dir=target,
                        local_receipt=stored.decode("ascii"),
                        frozen_mounts=(),
                        page_count=0,
                        worker_count=resolve_workers(options.workers),
                        index_seconds=time.perf_counter() - started,
                        export_seconds=0.0,
                    )
                if stored and files:
                    edit = _changed_source(inventory, files, stored, frozen_digest)
                # The cache also covers inputs beyond the mount (including
                # routing and locales) and damage to individual frozen files.
                options = replace(options, full_rebuild=True)
        staging = transaction.prepare()
        try:
            try:
                staged = replace(options, output_dir=staging)
                staged_result = (
                    _freeze_catalog_locked(
                        staged, edit=edit, previous_receipt=stored.decode("ascii")
                    )
                    if edit
                    else _freeze_catalog_locked(staged)
                )
            except ExportError:
                if not target.exists():
                    transaction.commit()
                raise
            relative_output = staged_result.output_dir.relative_to(staging)
            if identity:
                if local_catalog_identity(options.app_root.resolve()) != identity:
                    raise ExportError("Catalog inputs changed during freeze. Retry the site build.")
                receipt.parent.mkdir(parents=True, exist_ok=True)
                digest = local_catalog_receipt(identity, staging)
                inventory.write_text(compact_json(files), encoding="utf-8")
                receipt.write_text(digest, encoding="ascii")
                staged_result = replace(staged_result, local_receipt=digest)
            session = _FROZEN_PAGES.get()
            if (
                session
                and session.source
                and staged_result.previous_local_receipt
                and session.edited_slug is not None
            ):
                # Capture after the immutable mount alias has been installed.
                session.signature = session._signature(session.source)
            transaction.commit()
            return replace(staged_result, output_dir=target / relative_output)
        finally:
            transaction.cleanup()


def _freeze_catalog_locked(
    options: FreezeCatalogOptions,
    *,
    edit: tuple[str, str] | None = None,
    previous_receipt: str = "",
) -> FreezeCatalogResult:
    base_out_dir = options.output_dir.resolve()
    base_out_dir.mkdir(parents=True, exist_ok=True)
    worker_count = resolve_workers(options.workers)

    docs_config = load_docs_config(options.docs_config)
    managed_roots = None
    if options.platform_root is not None and options.state_root is not None:
        managed_roots = ApplicationRoots(
            site=options.app_root.resolve(),
            platform=options.platform_root.resolve(),
            state=options.state_root.resolve(),
            output=options.output_dir.resolve(),
            managed=True,
        )
        managed_roots.validate()
        for label, path in (
            ("docs configuration", options.docs_config),
            ("rewrite configuration", docs_config.rewrites_path),
            ("inventory configuration", docs_config.inventories_path),
            ("locale directory", docs_config.locales_dir),
        ):
            if path is not None:
                managed_roots.require_site_path(path, label=label)
    out_dir = scoped_frozen_dir(base_out_dir, docs_config.identity.to_meta())
    out_dir.mkdir(parents=True, exist_ok=True)
    autodoc_fp = (
        autodoc_fingerprint(options.autodoc_config, repo_root=options.repo_root)
        if options.autodoc and options.autodoc_config is not None
        else None
    )
    index_start = time.perf_counter()
    from furatena.catalog.runtime import ServeMode

    session = _FROZEN_PAGES.get()
    if session and edit:
        session.source = out_dir / "mounts" / docs_config.mounts[0].id / "catalog.json"
    sidecars = (
        FreezeSidecars()
        if not edit and (options.full_rebuild or not (out_dir / "catalog.json").exists())
        else None
    )
    with freeze_sidecars.set(sidecars):
        registry = CatalogRegistry(
            docs_config.mounts,
            serve_mode=ServeMode.PREVIEW if edit else ServeMode.AUTHOR,
            frozen_dir=out_dir if edit else None,
            lazy_html=edit is not None,
            repo_root=options.repo_root,
            app_root=options.app_root,
            rewrites_path=docs_config.rewrites_path,
            inventories_path=docs_config.inventories_path,
            catalog_identity=docs_config.identity.to_meta(),
            profiles=docs_config.profiles,
            i18n_config=docs_config.i18n,
            autodoc_config=options.autodoc_config,
            autodoc=options.autodoc,
            workers=worker_count,
            state_root=(options.state_root / "source-sync-state" if options.state_root else None),
        )
    change = None
    if edit:
        change = _prepare_body_edit(registry, out_dir, *edit)
        if change is None:
            if session:
                session.clear()
            return _freeze_catalog_locked(options)
    if errors := registry.compact_group_errors():
        from furatena.catalog.exceptions import ContentParseError

        raise ContentParseError("\n".join(errors), operation="parse_compact_group")
    # A failed source has no dirty shard. Never let the incremental path
    # stamp the previous generation as a successful build of the new inputs.
    registry.require_exportable_mounts()
    if managed_roots is not None:
        for mount in registry.mounts:
            managed_roots.require_site_path(
                mount.content_root,
                label=f"content root for mount {mount.id!r}",
            )
    presentation_roots = managed_roots or ApplicationRoots(
        site=options.app_root.resolve(),
        platform=(options.platform_root or options.app_root).resolve(),
        state=(options.state_root or options.app_root / ".docs-cache").resolve(),
        output=base_out_dir.resolve(),
        managed=False,
    )
    presentation = resolve_presentation(docs_config, roots=presentation_roots)
    presentation.record.validate_artwork(docs_config.brand)
    validate_packaging_lifecycle(
        registry,
        target="catalog freeze",
        allow_errors=options.allow_lifecycle_errors,
    )
    index_seconds = time.perf_counter() - index_start
    base = docs_base_url()

    skin_pack_root = presentation.skin.root if presentation.skin is not None else None
    renderer_fp = renderer_fingerprint(
        options.app_root,
        theme_id=docs_config.theme.id,
        skin_pack_root=skin_pack_root,
        platform_root=options.platform_root,
        presentation_digest=presentation.record.content_digest,
    )
    brand_changed = freeze_brand(out_dir, docs_config.brand)
    stored_renderer = read_renderer_fingerprint(out_dir)
    renderer_changed = options.full_rebuild or brand_changed or stored_renderer != renderer_fp
    mount_status = mount_source_statuses(
        registry,
        out_dir,
        renderer_fingerprint=renderer_fp,
        trigger=FreezeTrigger(
            renderer_changed=renderer_changed,
            full_rebuild=options.full_rebuild,
            autodoc_changed=read_autodoc_fingerprint(out_dir) != autodoc_fp,
        ),
    )
    mounts_to_freeze = [mount.id for mount in registry.mounts if mount_status[mount.id]["dirty"]]

    total = 0
    failed_mounts: dict[str, str] = {}
    export_start = time.perf_counter()
    graphs = (
        _FreezeGraphs()
        if mounts_to_freeze and len(registry.mounts) == 1 and change is None
        else None
    )
    if mounts_to_freeze:
        for mount in registry.mounts:
            status = mount_status[mount.id]
            if mount.id not in mounts_to_freeze:
                set_mount_freeze_status(status, "skipped")
                total += len(registry._shards[mount.id].nodes)
                continue
            try:
                snap = registry.snapshot()
                if change is None:
                    total += _freeze_shard(
                        snap,
                        mount.id,
                        out_dir,
                        workers=worker_count,
                        sidecars=sidecars,
                        graphs=graphs,
                    )
                else:
                    total += len(snap.shards[mount.id].nodes)
                    change.write_page(out_dir)
                mount_dir = out_dir / "mounts" / mount.id
                fingerprint = status["content_fingerprint"]
                if not isinstance(fingerprint, str) or not fingerprint:
                    raise ExportError(
                        f"Mount {mount.id!r} is missing a content fingerprint.",
                        path=mount_dir,
                        mount=mount.id,
                        operation="freeze_mounts",
                    )
                write_mount_fingerprint(mount_dir, fingerprint)
                set_mount_freeze_status(status, "frozen")
            except Exception as exc:
                message = str(exc) or exc.__class__.__name__
                failed_mounts[mount.id] = message
                set_mount_freeze_status(status, "failed", error=message)
    else:
        for status in mount_status.values():
            set_mount_freeze_status(status, "skipped")
        total = len(registry.nodes)

    edition_start = time.perf_counter()
    edition_status = () if failed_mounts else freeze_edition_shards(registry, out_dir)
    edition_seconds = time.perf_counter() - edition_start
    frozen_editions = tuple(
        f"{status.mount}:{status.edition}" for status in edition_status if status.status == "frozen"
    )
    reused_editions = tuple(
        f"{status.mount}:{status.edition}" for status in edition_status if status.status == "reused"
    )
    has_edition_projection = (
        bool(registry.edition_projection().pages) if not failed_mounts else False
    )
    edition_projection_changed = (
        write_edition_projection(registry, out_dir) if not failed_mounts else False
    )

    if graphs is None:
        for mount in registry.mounts:
            _write_catalog_shard_route_alias(out_dir, mount.id)

    _write_registry_manifest(
        out_dir,
        registry,
        mount_status=mount_status,
        edition_status=edition_status,
    )

    version_artifact_paths, versions_changed = _write_version_artifacts(
        out_dir,
        registry,
        base_url=base,
    )

    required_agent_sidecars = (
        "catalog.json",
        "search.json",
        "tools.json",
        "catalog/api-operations.json",
        "sitemap.xml",
        "llms.txt",
        "llms-full.txt",
        "meta.json",
        "semantic.json",
        "structure.json",
        "surface.json",
        "deployment-profiles.json",
        "versions.json",
        *((EDITION_PROJECTION_FILENAME,) if has_edition_projection else ()),
        "channels.json",
    )
    visible_discovery_mounts = discovery_mounts(registry)
    visible_discovery_tokens = {
        discovery_mount_token(mount.id) for mount in visible_discovery_mounts
    }
    sitemap_hub = sitemap_index_xml(registry, base_url=base)
    llms_hub = llms_hub_txt(
        registry,
        site_name=docs_config.site.name,
        site_description=docs_config.site.description,
    )
    expected_sitemaps = {f"{token}.xml" for token in visible_discovery_tokens}
    expected_llms = {f"{token}.txt" for token in visible_discovery_tokens}
    current_sitemaps = {
        path.name for path in (out_dir / "sitemaps").glob("*.xml") if path.is_file()
    }
    current_llms = {path.name for path in (out_dir / "llms").glob("*.txt") if path.is_file()}
    discovery_changed = (
        not (out_dir / "sitemap.xml").is_file()
        or (out_dir / "sitemap.xml").read_text(encoding="utf-8") != sitemap_hub
        or not (out_dir / "llms.txt").is_file()
        or (out_dir / "llms.txt").read_text(encoding="utf-8") != llms_hub
        or current_sitemaps != expected_sitemaps
        or current_llms != expected_llms
    )
    inventory_paths, inventories_changed = _freeze_inventories(registry, out_dir, base_url=base)
    if not failed_mounts and (
        mounts_to_freeze
        or frozen_editions
        or versions_changed
        or inventories_changed
        or discovery_changed
        or edition_projection_changed
        or any(not (out_dir / path).is_file() for path in required_agent_sidecars)
        or any(
            not (out_dir / "sitemaps" / f"{discovery_mount_token(mount.id)}.xml").is_file()
            or not (out_dir / "llms" / f"{discovery_mount_token(mount.id)}.txt").is_file()
            for mount in visible_discovery_mounts
        )
    ):
        if change:
            merged_graph = change.validation_graph
        elif graphs:
            merged_graph = graphs.project_registry(registry)
        else:
            merged_graph = catalog_graph(registry)
        _record_sidecar_paths(merged_graph, out_dir)
        from furatena.catalog.dcp_validate import validate_catalog_payload

        dcp_errors = validate_catalog_payload(dict(merged_graph))
        if dcp_errors:
            preview = "\n".join(f"  - {line}" for line in dcp_errors[:8])
            extra = f"\n  ... and {len(dcp_errors) - 8} more" if len(dcp_errors) > 8 else ""
            raise ExportError(
                f"catalog.json failed DCP v3 validation:\n{preview}{extra}",
                path=out_dir / "catalog.json",
                operation="freeze_catalog",
            )
        if change:
            change.write_projections(out_dir, registry, base_url=base)
        else:
            with _writing_semantic(out_dir, registry, worker_count):
                _write_bulk_json(
                    out_dir / "catalog.json", merged_graph, shard=graphs.shard if graphs else None
                )
                if graphs:
                    _write_catalog_shard_route_alias(out_dir, registry.mounts[0].id)
                    graphs = None
                del merged_graph
                _write_bulk_json(out_dir / "search.json", search_json(registry, base_url=base))
        (out_dir / "tools.json").write_text(
            compact_json(
                tools_manifest(
                    registry,
                    base_url=base,
                    site_name=docs_config.site.name,
                )
            ),
            encoding="utf-8",
        )
        api_operations_path = out_dir / "catalog" / "api-operations.json"
        api_operations_path.parent.mkdir(parents=True, exist_ok=True)
        api_operations_path.write_text(
            compact_json(api_operations_json(registry, base_url=base)),
            encoding="utf-8",
        )
        if not change:
            _write_bulk_json(out_dir / "structure.json", build_structure_index(registry))
        (out_dir / "sitemap.xml").write_text(
            sitemap_hub,
            encoding="utf-8",
        )
        (out_dir / "llms.txt").write_text(
            llms_hub,
            encoding="utf-8",
        )
        mount_discovery_paths: list[str] = []
        for mount in visible_discovery_mounts:
            token = discovery_mount_token(mount.id)
            sitemap_path = Path("sitemaps") / f"{token}.xml"
            llms_path = Path("llms") / f"{token}.txt"
            (out_dir / sitemap_path).parent.mkdir(parents=True, exist_ok=True)
            (out_dir / llms_path).parent.mkdir(parents=True, exist_ok=True)
            (out_dir / sitemap_path).write_text(
                sitemap_xml(registry, base_url=base, mount=mount.id),
                encoding="utf-8",
            )
            (out_dir / llms_path).write_text(
                llms_txt(
                    registry,
                    site_name=docs_config.site.name,
                    site_description=docs_config.site.description,
                    mount=mount.id,
                ),
                encoding="utf-8",
            )
            mount_discovery_paths.extend((sitemap_path.as_posix(), llms_path.as_posix()))
        prune_stale_files(
            out_dir / "sitemaps",
            {Path(name) for name in expected_sitemaps},
            suffixes=(".xml",),
        )
        prune_stale_files(
            out_dir / "llms",
            {Path(name) for name in expected_llms},
            suffixes=(".txt",),
        )
        if not change:
            with (out_dir / "llms-full.txt").open("w", encoding="utf-8") as stream:
                stream.writelines(_llms_full_parts(registry, site_name=docs_config.site.name))
        (out_dir / "meta.json").write_text(
            json.dumps(meta_json(registry), indent=2) + "\n",
            encoding="utf-8",
        )
        (out_dir / "surface.json").write_text(
            json.dumps(surface_json(docs_config, registry), indent=2) + "\n",
            encoding="utf-8",
        )
        (out_dir / "deployment-profiles.json").write_text(
            json.dumps(
                deployment_profiles_manifest(
                    base_url=base, include_develop=bool(docs_config and docs_config.extras.develop)
                ),
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        artifact_paths = [*required_agent_sidecars[:-1], *mount_discovery_paths]
        artifact_paths.extend(version_artifact_paths)
        artifact_paths.extend(
            route_path.as_posix()
            for mount in registry.mounts
            if (route_path := catalog_shard_path(mount.id)) is not None
        )
        artifact_paths.extend(inventory_paths)
        channel_payload = channel_manifest(
            registry,
            config=docs_config,
            base_url=base,
            mode="freeze",
            paths=artifact_paths,
            mount_status=mount_status,
            renderer_fingerprint=renderer_fp,
        )
        write_deployment_manifest(
            out_dir / "channels.json",
            DeploymentManifest.from_dict(channel_payload, target_hint="channels"),
        )

    if failed_mounts:
        write_freeze_manifest(
            out_dir,
            dirty_mounts=mounts_to_freeze,
            total_pages=total,
            mount_statuses=mount_status,
            renderer_fingerprint=renderer_fp,
            renderer_changed=renderer_changed,
            edition_statuses=[status.public_record() for status in edition_status],
            presentation=presentation.record.to_dict(),
        )
        formatted = ", ".join(f"{mount}: {error}" for mount, error in sorted(failed_mounts.items()))
        raise ExportError(
            f"freeze failed for mount(s): {formatted}",
            path=out_dir,
            mount=",".join(sorted(failed_mounts)),
            operation="freeze_mounts",
        )

    if autodoc_fp is not None:
        write_autodoc_fingerprint(out_dir, autodoc_fp)
    else:
        (out_dir / "autodoc.fingerprint").unlink(missing_ok=True)
    if mounts_to_freeze or not (out_dir / "assets").is_dir():
        _freeze_assets(
            out_dir,
            app_root=options.app_root,
            theme_id=docs_config.theme.id,
            skin_pack=docs_config.theme.use,
            branded=docs_config.brand is not None and not docs_config.brand.inherit_theme,
        )
    # Creating the bundle replaces assets/manifest.json. Stamp it afterwards
    # so the first unchanged freeze cannot change every page's asset identity.
    write_renderer_fingerprint(out_dir, renderer_fp)
    write_freeze_manifest(
        out_dir,
        dirty_mounts=mounts_to_freeze,
        total_pages=total,
        mount_statuses=mount_status,
        renderer_fingerprint=renderer_fp,
        renderer_changed=renderer_changed,
        edition_statuses=[status.public_record() for status in edition_status],
        presentation=presentation.record.to_dict(),
    )
    export_seconds = time.perf_counter() - export_start

    return FreezeCatalogResult(
        output_dir=out_dir,
        frozen_mounts=tuple(mounts_to_freeze),
        page_count=total,
        worker_count=worker_count,
        index_seconds=index_seconds,
        export_seconds=export_seconds,
        frozen_editions=frozen_editions,
        reused_editions=reused_editions,
        edition_seconds=edition_seconds,
        previous_local_receipt=previous_receipt if change else "",
    )
