"""Load documentation sources into a DocCatalog."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable, Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from copy import copy
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from threading import Event, Lock
from typing import TYPE_CHECKING, Any, cast
from uuid import uuid4

from chirp.i18n import t

if TYPE_CHECKING:
    from patitas.nodes import Document

from furatena.catalog.access import is_public_meta
from furatena.catalog.ast_store import document_from_json, freeze_sidecars, read_sidecar
from furatena.catalog.autodoc import generate_autodoc_nodes
from furatena.catalog.catalog_nav import (
    CatalogNavConfig,
    journey_pages,
    resolve_doc_sections,
    section_index_slug,
)
from furatena.catalog.code_blocks import inert_code_blocks
from furatena.catalog.content_ir import collect_content_ir_urls, content_ir_from_record
from furatena.catalog.context import NodeStub
from furatena.catalog.exceptions import CatalogError
from furatena.catalog.freeze_documents import read_document_scope
from furatena.catalog.graph import build_backlinks
from furatena.catalog.i18n import (
    DocsI18nConfig,
    locale_slug,
    locale_url,
    node_matches_language,
    resolve_page_lang,
    resolve_translation_key,
    strip_locale_prefix,
)
from furatena.catalog.incremental import (
    htmx_swap_hints,
    metadata_invalidation_regions,
    needs_graph_rebuild,
)
from furatena.catalog.models import ContentIR, DocNode, SectionChunk, TocEntry
from furatena.catalog.record_types import EdgeRecord, NamespaceRecord
from furatena.catalog.render import DocsRenderer
from furatena.catalog.rewrites import RewriteTable, redirect_paths
from furatena.catalog.safe_html import sanitize_rendered_html
from furatena.catalog.search import SearchHit, search_nodes
from furatena.catalog.sources import (
    MountSourceConfig,
    PageSource,
    get_content_adapter,
    source_provider_for_config,
)
from furatena.catalog.sources.adapters.markdown import PatitasMarkdownAdapter
from furatena.catalog.versions import (
    DocChannel,
    active_channel_id,
    infer_release_channels,
    node_matches_channel,
)
from furatena.catalog.workers import resolve_workers

__all__ = ["DocCatalog"]

_FULL_AUTHOR_RELOAD_HINTS = ("page-root", "toc-panel", "head-meta", "docs-sidebar")
_DEPENDENCY_DIRECTIVES = frozenset({"include", "literalinclude", "related", "child-cards"})
_REMOTE_PRESENTATION_CACHE_ENTRIES = 256
_REMOTE_PRESENTATION_CACHE_BYTES = 64 * 1024 * 1024


@dataclass(slots=True)
class _PresentationFlight:
    completed: Event
    coalesced: Event
    value: str | None = None
    error: _PresentationFailure | None = None


@dataclass(frozen=True, slots=True)
class _PresentationFailure:
    error_type: type[BaseException]
    args: tuple[str | int | float | bool | None, ...]
    summary: str
    catalog_context: tuple[tuple[str, str], ...] = ()

    @classmethod
    def capture(cls, error: BaseException) -> _PresentationFailure:
        context = error.context if isinstance(error, CatalogError) else {}
        return cls(
            error_type=type(error),
            args=tuple(
                value if isinstance(value, str | int | float | bool | None) else repr(value)
                for value in error.args
            ),
            summary=str(error),
            catalog_context=tuple(sorted(context.items())),
        )

    def recreate(self) -> tuple[BaseException, BaseException | None]:
        try:
            if issubclass(self.error_type, CatalogError):
                return (
                    self.error_type(self.summary, **dict(self.catalog_context)),
                    None,
                )
            return self.error_type(*self.args), None
        except Exception:
            from furatena.catalog.remote_shards import RemoteShardFetchError

            return (
                RemoteShardFetchError(
                    f"A coalesced remote presentation fetch failed: {self.summary}.",
                    operation="remote_shard_fetch",
                ),
                RuntimeError(self.summary),
            )


class _RemotePresentationCache:
    """Bounded generation LRU with independent, temporary per-node flights."""

    def __init__(
        self,
        loader: Callable[[str], bytes],
        *,
        max_entries: int = _REMOTE_PRESENTATION_CACHE_ENTRIES,
        max_bytes: int = _REMOTE_PRESENTATION_CACHE_BYTES,
    ) -> None:
        if max_entries <= 0 or max_bytes <= 0:
            raise ValueError("Remote presentation cache bounds must both be positive integers.")
        self._loader = loader
        self._max_entries = max_entries
        self._max_bytes = max_bytes
        self._cache: OrderedDict[str, tuple[str, int]] = OrderedDict()
        self._cache_bytes = 0
        self._flights: dict[str, _PresentationFlight] = {}
        self._lock = Lock()

    def __call__(self, node_id: str) -> str:
        with self._lock:
            cached = self._cache.get(node_id)
            if cached is not None:
                self._cache.move_to_end(node_id)
                return cached[0]
            flight = self._flights.get(node_id)
            owner = flight is None
            if flight is None:
                flight = _PresentationFlight(Event(), Event())
                self._flights[node_id] = flight
            else:
                flight.coalesced.set()
        if not owner:
            flight.completed.wait()
            if flight.error is not None:
                error, cause = flight.error.recreate()
                if cause is not None:
                    raise error from cause
                raise error
            assert flight.value is not None
            return flight.value
        try:
            html = sanitize_rendered_html(self._loader(node_id).decode("utf-8").strip())
        except BaseException as exc:
            with self._lock:
                flight.error = _PresentationFailure.capture(exc)
                self._flights.pop(node_id, None)
                flight.completed.set()
            raise
        size = len(html.encode("utf-8"))
        with self._lock:
            flight.value = html
            if size <= self._max_bytes:
                while self._cache and (
                    len(self._cache) >= self._max_entries
                    or self._cache_bytes + size > self._max_bytes
                ):
                    _evicted_key, (_evicted_html, evicted_size) = self._cache.popitem(last=False)
                    self._cache_bytes -= evicted_size
                self._cache[node_id] = (html, size)
                self._cache_bytes += size
            self._flights.pop(node_id, None)
            flight.completed.set()
        return html

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {
                "entries": len(self._cache),
                "bytes": self._cache_bytes,
                "flights": len(self._flights),
                "max_entries": self._max_entries,
                "max_bytes": self._max_bytes,
            }


_GRAPH_BATCH_BYTES = 1024 * 1024


def _decode_frozen_graph(data: bytes) -> dict[str, Any]:
    """Avoid widening a whole multilingual graph to four bytes per character."""
    import json

    if len(data) > 4 * _GRAPH_BATCH_BYTES:
        graph = _compact_graph(data)
        if graph is not None:
            return graph
    return json.loads(data.decode("utf-8"))


def _compact_graph(data: bytes) -> dict[str, Any] | None:
    """Decode the layout emitted by _write_bulk_json in complete JSON batches."""
    import json

    marker = b',"pages":['
    boundary = data.find(marker, 0, 4096)
    if boundary < 1:
        return None
    start = boundary + len(marker)
    end = data.find(b'],"edges":', start)
    if end <= start:
        return None
    try:
        # The two commas bounding the pages field must separate complete
        # top-level members. Validate both halves with the standard decoder.
        head = json.loads((data[:boundary] + b"}").decode("utf-8"))
        tail = json.loads((b"{" + data[end + 2 :]).decode("utf-8"))
        if not isinstance(head, dict) or not isinstance(tail, dict) or "pages" in tail:
            return None
        pages = []
        while start < end:
            split = data.find(b'},{"node_id":', start + _GRAPH_BATCH_BYTES, end)
            stop = end if split < 0 else split + 1
            batch = b"[" + data[start:stop] + b"]"
            pages.extend(json.loads(batch.decode("utf-8")))
            start = stop + 1
        return {**head, "pages": pages, **tail}
    except ValueError, RecursionError:
        # A nested field can resemble a boundary. Fall back to the original
        # bytes for other layouts and authoritative syntax diagnostics.
        return None


def _normalize_url(url: str) -> str:
    if url == "/":
        return url
    return url if url.endswith("/") else f"{url}/"


def _is_docs_tree_slug(slug: str, config: DocsI18nConfig) -> bool:
    canonical = strip_locale_prefix(slug.strip("/"), config)
    return canonical == "docs" or canonical.startswith("docs/")


def _infer_section(slug: str) -> str:
    parts = slug.split("/")
    if len(parts) >= 3 and parts[1] == "docs":
        return parts[2]
    if len(parts) >= 2 and parts[0] == "docs":
        return parts[1]
    return parts[0] if parts else "root"


def _docs_slug_prefix(lang: str | None, config: DocsI18nConfig) -> str:
    if not lang or not config.enabled or lang == config.default_language:
        return ""
    return f"{lang}/"


def _build_md_backlinks(
    pages: list[tuple[str, str, str, str]],
    valid_urls: set[str],
    *,
    renderer: DocsRenderer | None = None,
    formats: dict[str, str] | None = None,
    parse_page: Callable[[str, str], ContentIR | None] | None = None,
) -> dict[str, list[dict[str, str]]]:
    """Resolve authored backlinks for the catalog and Patitas snapshot exporter."""
    renderer = renderer or DocsRenderer()
    incoming: dict[str, list[dict[str, str]]] = {}
    for url, slug, title, body in pages:
        if not body:
            continue
        if parse_page is None:
            fmt = (formats or {}).get(slug, "patitas-markdown")
            _, ir = get_content_adapter(fmt, renderer=renderer).parse(body)
        else:
            ir = parse_page(slug, body)
        if ir is None:
            continue
        targets = collect_content_ir_urls(ir, renderer.rewrite_table, source_url=url)
        for target in targets & valid_urls:
            if target != _normalize_url(url):
                incoming.setdefault(target, []).append({"href": url, "title": title})
    for refs in incoming.values():
        refs.sort(key=lambda ref: ref["title"].lower())
    return incoming


@dataclass(slots=True)
class _RenderBatch:
    """Backlinks and immutable Markdown trees from the same source scan."""

    backlinks: dict[str, list[dict[str, str]]]
    documents: dict[str, Document]


@dataclass(slots=True)
class _FrozenPages:
    """One local edit, scoped to the caller that freezes and immediately exports it."""

    source: Path | None = None
    graph: dict[str, Any] | None = None
    shard: DocCatalog | None = None
    edited_slug: str | None = None
    signature: tuple[int, ...] | None = None

    @staticmethod
    def _signature(graph: Path) -> tuple[int, ...]:
        # The directory moves atomically from pending to frozen. Only the
        # same shard file in that directory can consume this handoff.
        stat = graph.stat()
        return (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)

    def clear(self) -> None:
        self.graph = None
        self.shard = None
        self.signature = None
        self.source = None
        self.edited_slug = None

    def published(self, path: Path) -> bool:
        return self.signature is not None and self._signature(path) == self.signature


_FROZEN_PAGES: ContextVar[_FrozenPages | None] = ContextVar("frozen_pages", default=None)


@contextmanager
def reuse_frozen_pages() -> Iterator[None]:
    """Share read-only pages between a local paragraph freeze and its static export."""
    session = _FrozenPages()
    with _FROZEN_PAGES.set(session):
        try:
            yield
        finally:
            session.clear()


def _copy_nav_item(item: dict[str, Any]) -> dict[str, Any]:
    if "children" in item:
        return {**item, "children": [_copy_nav_item(child) for child in item["children"]]}
    return dict(item)


@dataclass(frozen=True, slots=True)
class _NavStructure:
    """One language's nav tree built with no active page, shared by every page."""

    items: list[dict[str, Any]]
    section_urls: dict[int, frozenset[str]]
    member_urls: dict[int, tuple[str, frozenset[str]]]
    release_id: int | None
    release_url: str | None


# Nav and rail structures are cached per language (and rail home mark). A site
# with more languages than this evicts the least recently used structure.
_NAV_CACHE_LIMIT = 64


class DocCatalog:
    """In-memory documentation graph."""

    def __init__(
        self,
        content_root: Path,
        *,
        auto_reload: bool = False,
        autodoc_config: Path | None = None,
        repo_root: Path | None = None,
        channel: str | None = None,
        autodoc: bool = True,
        mount: str = "chirp",
        edition: str | None = None,
        url_prefix: str = "",
        lazy_html: bool = False,
        cached_autodoc_nodes: list[DocNode] | None = None,
        source_config: MountSourceConfig | None = None,
        federated_slug_urls: dict[str, str] | None = None,
        reference_catalog=None,
        inventory_store=None,
        workers: int | None = None,
        i18n_config: DocsI18nConfig | None = None,
        catalog_nav: CatalogNavConfig | None = None,
        rewrite_table: RewriteTable | None = None,
        include_private: bool = False,
        identity_meta: dict[str, str] | None = None,
    ) -> None:
        self.content_root = content_root
        self.auto_reload = auto_reload
        self.autodoc_config = autodoc_config
        self.repo_root = repo_root or content_root.parent.parent
        self.autodoc_enabled = autodoc
        self.mount = mount
        self.url_prefix = url_prefix
        self.lazy_html = lazy_html
        self.source_config = source_config or MountSourceConfig()
        self.active_channel = edition or channel or active_channel_id()
        self.channels: tuple[DocChannel, ...] = infer_release_channels(content_root)
        self._frozen_pages_dir: Path | None = None
        self._frozen_shard_dir: Path | None = None
        self._frozen_docs_tree: bool | None = None
        self._frozen_edges: list[EdgeRecord] | None = None
        self._remote_presentation_cache: _RemotePresentationCache | None = None
        self._remote_generation_id: str | None = None
        self._html_cache: dict[str, str] = {}
        self._nodes: list[DocNode] = []
        self._nodes_by_url: dict[str, DocNode] = {}
        self._redirects: dict[str, frozenset[str]] = {}
        self._nodes_by_slug: dict[str, DocNode] = {}
        self._doc_nodes_by_lang: dict[str | None, list[DocNode]] = {}
        self._nav_cache: OrderedDict[tuple[Any, ...], Any] = OrderedDict()
        self._nav_cache_lock = Lock()
        self._backlinks: dict[str, list[dict[str, str]]] = {}
        self._source_mtimes: dict[Path, float] = {}
        self._raw_pages: list[dict[str, Any]] = []
        self._stubs: dict[str, NodeStub] = {}
        self._slug_to_url: dict[str, str] = {}
        self._renderer = DocsRenderer(rewrite_table)
        self._renderer.attach_reference_context(
            catalog=reference_catalog,
            inventory_store=inventory_store,
        )
        self._source_provider = source_provider_for_config(self.source_config)
        self._scanner = self._source_provider.scanner
        self._federated_slug_urls = federated_slug_urls or {}
        self._watcher = None
        self._cached_autodoc_nodes = cached_autodoc_nodes
        self._ast_documents: dict[str, Document] = {}
        self._body_by_slug: dict[str, str] = {}
        # Independent of the legacy one-shot hints. A tab can reconnect after
        # another reader has acknowledged the same publication.
        self._author_updates: dict[str, tuple[str, tuple[str, ...]]] = {}
        self._last_invalidations: dict[str, tuple[str, ...]] = {}
        self._last_invalidation_regions: dict[str, frozenset[str]] = {}
        self._workers = resolve_workers(workers)
        self.i18n_config = i18n_config or DocsI18nConfig()
        self.catalog_nav = catalog_nav
        self.include_private = include_private
        self.identity_meta = {
            key: str(value)
            for key, value in (identity_meta or {}).items()
            if key in {"tenant", "workspace", "site"} and value not in (None, "")
        }
        self._load()

    def attach_watcher(self, watcher) -> None:
        """Use a background watcher instead of stat-scanning on every request."""
        self._watcher = watcher

    def refresh_if_stale(self) -> bool:
        """Reindex dirty source nodes when files change (dev helper)."""
        if not self.auto_reload:
            return False
        dirty_paths = self.pending_source_paths()
        if not dirty_paths:
            return False

        return self._refresh_sources(changed_paths=dirty_paths)

    @property
    def rewrite_table(self) -> RewriteTable:
        return self._renderer.rewrite_table

    def with_refreshed_sources(
        self,
        changed_paths: set[Path] | None = None,
    ) -> DocCatalog | None:
        """Prepare a new shard while readers continue using the published generation."""
        updated = copy(self)
        updated._nodes = self._nodes.copy()
        updated._nodes_by_url = self._nodes_by_url.copy()
        updated._redirects = self._redirects.copy()
        updated._nodes_by_slug = self._nodes_by_slug.copy()
        updated._ast_documents = self._ast_documents.copy()
        updated._body_by_slug = self._body_by_slug.copy()
        updated._last_invalidations = self._last_invalidations.copy()
        updated._last_invalidation_regions = self._last_invalidation_regions.copy()
        updated._source_mtimes = self._source_mtimes.copy()
        updated._stubs = self._stubs.copy()
        updated._slug_to_url = self._slug_to_url.copy()
        updated._html_cache = {}
        updated._nav_cache = OrderedDict()
        updated._frozen_edges = None
        updated._renderer = copy(self._renderer)
        return updated if updated._refresh_sources(changed_paths=changed_paths) else None

    def _refresh_sources(self, changed_paths: set[Path] | None = None) -> bool:
        from furatena.catalog.directives.kida_render import clear_directive_cache

        previous_pages = self._raw_pages
        if changed_paths and self._scan_changed_sources(changed_paths) is not None:
            pass
        else:
            self._scan_sources()
        previous = {page["path"]: page for page in previous_pages}
        current = {page["path"]: page for page in self._raw_pages}
        # Author writes also reach the watcher. Keep the first publication's
        # reload hints when that notification describes the same source.
        dirty_paths = {
            path
            for path in previous.keys() | current.keys()
            if previous.get(path) != current.get(path)
        }
        if not dirty_paths:
            return False

        clear_directive_cache()
        previous_nodes = self._nodes_by_slug.copy()
        updates = self._author_updates.copy()
        previous_backlinks = self._backlinks
        full_reload_threshold = max(1, len(current) // 2)
        if len(dirty_paths) > full_reload_threshold:
            dirty_slugs = self._slugs_for_paths(dirty_paths)
            self._load()
            for slug in dirty_slugs:
                if self.get_by_slug(slug) is not None:
                    self._last_invalidations[slug] = _FULL_AUTHOR_RELOAD_HINTS
                    self._last_invalidation_regions[slug] = frozenset(
                        {"body", "toc", "content_ir", "meta", "graph", "nav"}
                    )
        else:
            self._reindex_paths(dirty_paths, previous_pages=previous_pages)

        # A link removal changes the old target's footer as well as the new
        # target's. Re-rendered include parents may have unchanged source.
        revision = uuid4().hex
        for slug in previous_nodes.keys() - self._nodes_by_slug.keys():
            updates.pop(slug, None)
        for slug, node in self._nodes_by_slug.items():
            old = previous_nodes.get(slug)
            if old is None:
                updates[slug] = (revision, _FULL_AUTHOR_RELOAD_HINTS)
                continue
            changed_view = old.body_html != node.body_html or previous_backlinks.get(
                _normalize_url(old.url)
            ) != self._backlinks.get(_normalize_url(node.url))
            if changed_view:
                regions = self.invalidation_regions_for(slug) | {"body"}
                self._last_invalidation_regions[slug] = regions
                self._last_invalidations[slug] = htmx_swap_hints(regions)
            if changed_view or old.body_md != node.body_md or old.meta != node.meta:
                updates[slug] = (revision, self.invalidation_hints(slug) or ("page-root",))
        self._author_updates = updates
        return True

    def _slugs_for_paths(self, paths: set[Path]) -> tuple[str, ...]:
        path_set = {path.resolve() for path in paths}
        slugs: list[str] = []
        for page in self._raw_pages:
            path = page.get("path")
            if isinstance(path, Path) and path.resolve() in path_set:
                slug = str(page.get("slug") or "").strip("/")
                if slug:
                    slugs.append(slug)
        return tuple(dict.fromkeys(slugs))

    def _iter_source_files(self) -> list[Path]:
        # Scanner keys are absolute, including when the project root is a symlink.
        root = self.content_root.resolve()
        files: list[Path] = []
        for ext in self.source_config.tracked_extensions():
            files.extend(root.rglob(f"*{ext}"))
        return sorted(files)

    def pending_source_paths(self) -> set[Path]:
        """Collect notifications or poll local sources when a watcher is unavailable."""
        extensions = self.source_config.tracked_extensions()
        if self._watcher is not None:
            dirty = self._watcher.drain_dirty()
            return {path for path in dirty if path.suffix.lower() in extensions}
        current_files = self._iter_source_files()
        current_set = set(current_files)
        tracked_set = set(self._source_mtimes)
        dirty_paths: set[Path] = set()
        if current_set != tracked_set:
            dirty_paths = current_set ^ tracked_set
            dirty_paths |= {
                path
                for path in current_files
                if self._source_mtimes.get(path) != path.stat().st_mtime
            }
        else:
            for path in current_files:
                mtime = path.stat().st_mtime
                if self._source_mtimes.get(path) != mtime:
                    dirty_paths.add(path)
        return dirty_paths

    def _reset_indexes(self) -> None:
        self._nodes = []
        self._nodes_by_url = {}
        self._redirects = {}
        self._nodes_by_slug = {}
        self._doc_nodes_by_lang = {}
        self._nav_cache = OrderedDict()
        self._backlinks = {}
        self._source_mtimes = {}
        self._raw_pages = []
        self._stubs = {}
        self._slug_to_url = {}
        self._ast_documents = {}
        self._body_by_slug = {}
        self._last_invalidations = {}
        self._last_invalidation_regions = {}
        self._frozen_edges = None

    def _scan_locale_pages(self, scanned: list[PageSource]) -> list[PageSource]:
        """Project translated pages from the same source snapshot as the default locale."""
        from furatena.catalog.sources.scanner import file_to_url

        if not self.i18n_config.enabled:
            return []
        locale_dir = self.i18n_config.locale_content_dir
        locale_root = self.content_root.resolve() / locale_dir
        by_lang: dict[str, list[PageSource]] = {}
        for page in scanned:
            parts = Path(page.source_path).parts
            if len(parts) >= 3 and parts[0] == locale_dir:
                by_lang.setdefault(parts[1], []).append(page)

        overlay_pages: list[PageSource] = []
        # language_codes() is a frozenset, whose iteration order changes with
        # each process's hash seed. Scan locales in configured order so node,
        # page, and edge order (and catalog fingerprints) stay build-stable.
        locale_order = [lang.code for lang in self.i18n_config.languages]
        locale_order.extend(sorted(self.i18n_config.language_codes() - set(locale_order)))
        for lang in locale_order:
            if lang == self.i18n_config.default_language:
                continue
            for page in by_lang.get(lang, ()):
                url, slug = file_to_url(
                    locale_root / lang,
                    page.path,
                    url_prefix=self.url_prefix,
                    index_files=self.source_config.index_files,
                )
                self._source_mtimes[page.path] = page.path.stat().st_mtime
                meta = dict(page.meta)
                meta.setdefault("lang", lang)
                overlay_pages.append(
                    replace(
                        page,
                        meta=meta,
                        url=locale_url(url, lang, self.i18n_config),
                        slug=locale_slug(slug, lang, self.i18n_config),
                    )
                )
        return overlay_pages

    @staticmethod
    def _coerce_weight(value: Any, default: int = 100) -> int:
        if value is None or isinstance(value, bool):
            return default
        try:
            coerced = int(float(value))
        except TypeError, ValueError:
            return default
        return coerced or default

    def _scan_sources(self) -> list[dict[str, Any]]:
        self._source_mtimes = {}
        scanned = self._source_provider.enumerate(
            self.content_root,
            url_prefix=self.url_prefix,
            include_private=self.include_private,
        )
        overlay = self._scan_locale_pages(scanned)
        if self.i18n_config.enabled:
            locale_dir = self.i18n_config.locale_content_dir
            scanned = [
                page for page in scanned if Path(page.source_path).parts[:1] != (locale_dir,)
            ]
        for page in scanned:
            self._source_mtimes[page.path] = page.path.stat().st_mtime

        if overlay:
            scanned = list(scanned) + overlay

        # Track even shadowed sources above so a deletion can restore the leaf.
        scanned = self._scanner.select_route_sources(scanned)
        slug_to_url = self._scanner.build_slug_to_url(scanned)
        scanned = self._scanner.resolve_wikilinks(
            scanned,
            slug_to_url,
            federated_slug_urls=self._federated_slug_urls,
        )
        raw_pages = self._scanner.page_dicts(scanned)
        scanned_by_slug = {source.slug: source for source in scanned}

        stubs: dict[str, NodeStub] = {}
        for page in raw_pages:
            meta = page["meta"]
            self._apply_identity_defaults(meta)
            slug = page["slug"]
            source = scanned_by_slug.get(slug)
            if source is not None:
                provenance_meta = self._source_provider.provenance(
                    source, mount=self.mount
                ).to_meta()
                for key, value in provenance_meta.items():
                    if key == "provenance":
                        existing = (
                            meta.get("provenance")
                            if isinstance(meta.get("provenance"), dict)
                            else {}
                        )
                        meta["provenance"] = {**value, **existing}
                    elif value not in (None, ""):
                        meta.setdefault(key, value)
                meta.setdefault(
                    "source_fingerprint", self._source_provider.fingerprint(source).value
                )
            stubs[slug] = NodeStub(
                slug=slug,
                url=page["url"],
                title=str(meta.get("title") or slug.rsplit("/", 1)[-1].replace("-", " ").title()),
                description=str(meta.get("description") or ""),
                weight=self._coerce_weight(
                    meta["order"] if meta.get("order") is not None else meta.get("weight")
                ),
                page_type=str(meta.get("type") or meta.get("layout") or "page"),
                section=bool(meta.get("section_root"))
                or page["path"].name in self.source_config.index_files,
                icon=str(meta.get("icon") or ""),
                public=is_public_meta(meta),
            )

        self._raw_pages = raw_pages
        self._stubs = stubs
        self._slug_to_url = slug_to_url
        return raw_pages

    def _build_stub_for_page(
        self,
        page: dict[str, Any],
        source: PageSource | None,
    ) -> NodeStub:
        meta = page["meta"]
        self._apply_identity_defaults(meta)
        slug = page["slug"]
        if source is not None:
            provenance_meta = self._source_provider.provenance(source, mount=self.mount).to_meta()
            for key, value in provenance_meta.items():
                if key == "provenance":
                    existing = (
                        meta.get("provenance") if isinstance(meta.get("provenance"), dict) else {}
                    )
                    meta["provenance"] = {**value, **existing}
                elif value not in (None, ""):
                    meta.setdefault(key, value)
            meta.setdefault("source_fingerprint", self._source_provider.fingerprint(source).value)
        return NodeStub(
            slug=slug,
            url=page["url"],
            title=str(meta.get("title") or slug.rsplit("/", 1)[-1].replace("-", " ").title()),
            description=str(meta.get("description") or ""),
            weight=self._coerce_weight(
                meta["order"] if meta.get("order") is not None else meta.get("weight")
            ),
            page_type=str(meta.get("type") or meta.get("layout") or "page"),
            section=bool(meta.get("section_root"))
            or page["path"].name in self.source_config.index_files,
            icon=str(meta.get("icon") or ""),
            public=is_public_meta(meta),
        )

    def _scan_single_path(self, resolved: Path) -> PageSource | None:
        content_root = self.content_root.resolve()
        if not resolved.is_file() or not resolved.is_relative_to(content_root):
            return None
        rel = resolved.relative_to(content_root)
        if self.i18n_config.enabled:
            locale_dir = self.i18n_config.locale_content_dir
            if rel.parts[:1] == (locale_dir,):
                if len(rel.parts) < 3:
                    return None
                lang = rel.parts[1]
                if (
                    lang == self.i18n_config.default_language
                    or lang not in self.i18n_config.language_codes()
                ):
                    return None
                lang_dir = content_root / locale_dir / lang
                page = self._scanner.scan_file(
                    lang_dir,
                    resolved,
                    url_prefix=self.url_prefix,
                    include_private=self.include_private,
                )
                if page is None:
                    return None
                meta = dict(page.meta)
                meta.setdefault("lang", lang)
                return PageSource(
                    path=page.path,
                    content_format=page.content_format,
                    meta=meta,
                    body=page.body,
                    source_path=str(Path(locale_dir) / lang / page.source_path),
                    url=locale_url(page.url, lang, self.i18n_config),
                    slug=locale_slug(page.slug, lang, self.i18n_config),
                )
        return self._scanner.scan_file(
            content_root,
            resolved,
            url_prefix=self.url_prefix,
            include_private=self.include_private,
        )

    def _render_body_edit(self, source: PageSource) -> DocNode:
        """Render one independent local source against a verified frozen shard."""
        self._stubs = {n.slug: NodeStub.from_node(n) for n in self._nodes}
        (page,) = self._scanner.page_dicts([source])
        self._stubs[source.slug] = self._build_stub_for_page(page, source)
        return self._sanitize_node(self._page_to_node(page, batch=_RenderBatch({}, {})))

    def _replace_body_edit(self, old: DocNode, updated: DocNode) -> None:
        """Replace a verified body in place in a private, unpublished generation."""
        self._nodes[self._nodes.index(old)] = updated
        self._nodes_by_slug[updated.slug] = updated
        self._nodes_by_url[updated.url] = updated
        if updated.url != "/":
            self._nodes_by_url[updated.url.rstrip("/")] = updated
        self._doc_nodes_by_lang.clear()
        self._nav_cache = OrderedDict()

    def _scan_changed_sources(self, changed_paths: set[Path]) -> list[dict[str, Any]] | None:
        """Incrementally rescan only changed_paths instead of walking the full content tree."""
        from furatena.catalog.sources.providers import FilesystemSourceProvider

        if not changed_paths or not self._raw_pages:
            return None
        if not isinstance(self._source_provider, FilesystemSourceProvider):
            return None
        has_shadowed_sources = len(self._source_mtimes) > len(self._raw_pages)
        if len(changed_paths) > max(1, len(self._raw_pages) // 2):
            return None

        # FilesystemScanner already canonicalized every page. Resolve only
        # incoming notifications, never the entire tree for a one-file edit.
        raw_by_path: dict[Path, dict[str, Any]] = {page["path"]: page for page in self._raw_pages}
        stubs = dict(self._stubs)
        slug_to_url = dict(self._slug_to_url)
        source_mtimes = dict(self._source_mtimes)

        for path in changed_paths:
            resolved = path.resolve()
            old_page = raw_by_path.pop(resolved, None)
            source_mtimes.pop(resolved, None)
            if old_page is not None:
                old_slug = old_page["slug"]
                stubs.pop(old_slug, None)
                slug_to_url.pop(old_slug, None)

            scanned = self._scan_single_path(resolved)
            if has_shadowed_sources and (
                old_page is None
                or scanned is None
                or scanned.slug != old_page["slug"]
                or scanned.url != old_page["url"]
                or (scanned.meta.get("section_root") is True)
                != (old_page["meta"].get("section_root") is True)
            ):
                # Only a change in route ownership can expose a hidden leaf.
                # Unrelated edits keep the other sources and their mtimes.
                return None
            if scanned is None:
                continue
            if scanned.slug in slug_to_url:
                # Newly introduced conflict. Apply the same rules as a cold scan.
                return None
            source_mtimes[scanned.path] = scanned.path.stat().st_mtime
            slug_to_url[scanned.slug] = scanned.url
            resolved_sources = self._scanner.resolve_wikilinks(
                [scanned],
                slug_to_url,
                federated_slug_urls=self._federated_slug_urls,
            )
            page_dict = self._scanner.page_dicts(resolved_sources)[0]
            stub = self._build_stub_for_page(page_dict, resolved_sources[0])
            raw_by_path[resolved] = page_dict
            stubs[page_dict["slug"]] = stub

        raw_pages = sorted(raw_by_path.values(), key=lambda item: str(item["path"]))
        self._raw_pages = raw_pages
        self._stubs = stubs
        self._slug_to_url = slug_to_url
        self._source_mtimes = source_mtimes
        return raw_pages

    def _scan_markdown_sources(self) -> list[dict[str, Any]]:
        """Backward-compatible alias for markdown-era callers."""
        return self._scan_sources()

    def _prepare_render_batch(self) -> _RenderBatch:
        # Only a related block needs references before the normal render pass.
        if not any("{related}" in page["body"] for page in self._raw_pages):
            return _RenderBatch({}, {})
        pages = []
        formats = {}
        for page in self._raw_pages:
            stub = self._stubs[page["slug"]]
            if stub.public:
                pages.append((stub.url, page["slug"], stub.title, page["body"]))
                formats[page["slug"]] = page["content_format"]

        documents: dict[str, Document] = {}

        def parse_page(slug: str, body: str) -> ContentIR | None:
            adapter = get_content_adapter(formats[slug], renderer=self._renderer)
            if type(adapter) is not PatitasMarkdownAdapter:
                return adapter.parse(body)[1]
            # Only links and directive options are read from a previous IR.
            # Recompute targets against the current public stubs and rewrites.
            node = self._nodes_by_slug.get(slug)
            previous = self._ast_documents.get(slug)
            if (
                node is not None
                and node.content_format == formats[slug]
                and node.content_ir is not None
                and previous is not None
                and self._body_by_slug.get(slug) == body
            ):
                documents[slug] = previous
                return node.content_ir
            if previous is not None and node is not None and node.content_format == formats[slug]:
                document, ir = self._renderer.parse_incremental(
                    body, previous, previous_source=self._body_by_slug.get(slug, "")
                )
            else:
                document, ir = self._renderer.parse(body)
            documents[slug] = document
            return ir

        backlinks = _build_md_backlinks(
            pages,
            {_normalize_url(url) for url, _, _, _ in pages},
            renderer=self._renderer,
            parse_page=parse_page,
        )
        return _RenderBatch(backlinks, documents)

    def _page_to_node(
        self,
        page: dict[str, Any],
        *,
        batch: _RenderBatch,
    ) -> DocNode:
        meta = dict(page["meta"])
        slug = page["slug"]
        body = page["body"]
        content_format = str(page.get("content_format") or "patitas-markdown")
        adapter = get_content_adapter(content_format, renderer=self._renderer)
        page_source = PageSource(
            path=page["path"],
            content_format=content_format,
            meta=meta,
            body=body,
            source_path=page["source_path"],
            url=page["url"],
            slug=slug,
        )

        md_backlinks = batch.backlinks

        def render_markdown(
            nested_body: str,
            nested_source_rel: str,
            nested_slug: str,
            nested_stack: set[str],
            nested_depth: int,
        ) -> str:
            nested_renderer = DocsRenderer(self.rewrite_table)
            nested_adapter = get_content_adapter("patitas-markdown", renderer=nested_renderer)
            nested_source = PageSource(
                path=self.content_root / nested_source_rel,
                content_format="patitas-markdown",
                meta={},
                body=nested_body,
                source_path=nested_source_rel,
                url=self._slug_to_url.get(nested_slug, f"/{nested_slug}/"),
                slug=nested_slug,
            )
            adapted = nested_adapter.adapt(
                nested_source,
                stubs=self._stubs,
                render_markdown=render_markdown,
                get_backlinks=lambda url: md_backlinks.get(_normalize_url(url), []),
                content_root=self.content_root,
                include_stack=nested_stack,
                include_depth=nested_depth,
                mount=self.mount,
            )
            return adapted.body_html

        document = batch.documents.get(slug)
        adapt = adapter.adapt
        if type(adapter) is PatitasMarkdownAdapter and document is None:
            old_node = self._nodes_by_slug.get(slug)
            previous = self._ast_documents.get(slug)
            if previous is not None and old_node and old_node.content_format == content_format:
                previous_body = self._body_by_slug.get(slug)
                if previous_body == body:
                    # Includes and metadata can change without a syntax edit.
                    document = previous
                elif previous_body is not None:
                    adapt = partial(adapt, previous=previous, previous_body=previous_body)
        deferred = type(adapter) is PatitasMarkdownAdapter
        if deferred:
            adapt = partial(adapt, defer_ast=True)
        adapted = adapt(
            page_source,
            stubs=self._stubs,
            render_markdown=render_markdown,
            get_backlinks=lambda url: md_backlinks.get(_normalize_url(url), []),
            content_root=self.content_root,
            mount=self.mount,
            document=document,
        )
        if adapted.native_document is not None:
            self._ast_documents[slug] = cast("Document", adapted.native_document)
        if (
            deferred
            and (sidecars := freeze_sidecars.get()) is not None
            and self._stubs[slug].public
        ):
            sidecars.prepare(cast("Document", adapted.native_document))
        self._body_by_slug[slug] = body
        doc_version = meta.get("doc_version") or meta.get("version")
        if doc_version is not None:
            meta["doc_version"] = str(doc_version)
        view_kind = str(meta.get("layout") or meta.get("kind") or meta.get("type") or "doc")
        page_lang = resolve_page_lang(meta, config=self.i18n_config, slug=slug)
        meta["lang"] = page_lang
        translation_key = resolve_translation_key(
            meta,
            slug=slug,
            lang=page_lang,
            config=self.i18n_config,
        )
        meta["translation_key"] = translation_key
        return DocNode(
            url=page["url"],
            slug=slug,
            title=self._stubs[slug].title,
            description=self._stubs[slug].description,
            layout=view_kind,
            weight=self._stubs[slug].weight,
            section=str(
                meta.get("section") or _infer_section(strip_locale_prefix(slug, self.i18n_config))
            ),
            tags=frozenset(meta.get("tags") or ()),
            body_md=body,
            body_html=adapted.body_html,
            toc=adapted.toc,
            source_path=page["source_path"],
            meta=meta,
            mount=self.mount,
            edition=self.active_channel,
            lang=page_lang,
            translation_key=translation_key,
            section_root=self._stubs[slug].section,
            content_ir=adapted.content_ir,
            ast_json=cast("Document", adapted.native_document) if deferred else adapted.native_ast,
            content_format=content_format,
            body_text=adapted.body_text,
            sections=adapted.sections,
        )

    @staticmethod
    def _sanitize_node(node: DocNode) -> DocNode:
        if node.body_html:
            return replace(
                node, ast_json=node._ast_payload, body_html=sanitize_rendered_html(node.body_html)
            )
        return node

    def _register_node(self, node: DocNode) -> None:
        self._index_sanitized_node(self._sanitize_node(node))

    def _index_sanitized_node(self, node: DocNode) -> None:
        # The generated API index already wins route lookup. Its shadowed
        # source must not supply a second TOC or search document for that URL.
        if node.meta.get("source") == "autodoc" and node.slug in self._nodes_by_slug:
            previous = self._nodes_by_slug[node.slug]
            if previous.node_id == node.node_id and previous.url == node.url:
                self._unregister_slug(node.slug)
                self._ast_documents.pop(node.slug, None)
                self._body_by_slug.pop(node.slug, None)
        self._nodes.append(node)
        self._nodes_by_url[node.url] = node
        if node.url != "/":
            self._nodes_by_url[node.url.rstrip("/")] = node
        self._nodes_by_slug[node.slug] = node
        for path in redirect_paths(node):
            self._redirects[path] = self._redirects.get(path, frozenset()) | {node.slug}

    def _unregister_slug(self, slug: str) -> None:
        node = self._nodes_by_slug.pop(slug, None)
        if node is None:
            return
        self._nodes = [item for item in self._nodes if item.slug != slug]
        self._nodes_by_url.pop(node.url, None)
        for path in redirect_paths(node):
            self._redirects[path] = self._redirects[path] - {slug}
        if node.url != "/":
            self._nodes_by_url.pop(node.url.rstrip("/"), None)

    def _prepare_autodoc(self) -> list[DocNode]:
        """Expose generated children before rendering any authored pages."""
        if not self.autodoc_enabled or self.autodoc_config is None:
            return []
        cached = self._cached_autodoc_nodes
        if cached is None:
            from furatena.catalog.autodoc_cache import load_cached_autodoc_nodes

            cached = load_cached_autodoc_nodes(
                config_path=self.autodoc_config,
                repo_root=self.repo_root,
                frozen_dir=getattr(self, "_frozen_shard_dir", None),
                mount=self.mount,
            )
        if cached is None:
            cached = generate_autodoc_nodes(
                self.autodoc_config,
                repo_root=self.repo_root,
                workers=self._workers,
            )
        elif self._frozen_pages_dir is None and self._frozen_shard_dir is not None:
            pages_dir = self._frozen_shard_dir / "pages"
            if pages_dir.is_dir():
                self._frozen_pages_dir = pages_dir
        generated = []
        for node in cached:
            if node.meta.get("element_type") == "index" and node.slug in self._stubs:
                continue
            meta = dict(node.meta)
            self._apply_identity_defaults(meta)
            node = replace(
                node,
                mount=self.mount,
                edition=self.active_channel,
                meta=meta,
                ast_json=node._ast_payload,
            )
            self._stubs[node.slug] = NodeStub.from_node(node)
            generated.append(node)
        return generated

    def _apply_identity_defaults(self, meta: dict[str, Any]) -> None:
        for key, value in self.identity_meta.items():
            meta.setdefault(key, value)

    def _finalize_graph(self) -> None:
        self._doc_nodes_by_lang = {}
        self._nav_cache = OrderedDict()
        self._backlinks = build_backlinks(self._nodes, catalog=self)

    def _reindex_paths(
        self, dirty_paths: set[Path], *, previous_pages: list[dict[str, Any]] | None = None
    ) -> None:
        if previous_pages is None:
            previous_pages = self._raw_pages
            self._scan_sources()
        graph_dirty = False
        for node in self._nodes[:]:
            if node.meta.get("source") == "autodoc":
                self._unregister_slug(node.slug)
                graph_dirty = True
        generated = self._prepare_autodoc()
        graph_dirty = graph_dirty or bool(generated)
        current = {page["path"]: page for page in self._raw_pages}
        for page in previous_pages:
            if page["path"] in dirty_paths and (
                page["path"] not in current or current[page["path"]]["slug"] != page["slug"]
            ):
                slug = page["slug"]
                self._unregister_slug(slug)
                self._ast_documents.pop(slug, None)
                self._body_by_slug.pop(slug, None)
                self.clear_invalidation_hints(slug)
                graph_dirty = True

        # Include chains can cross nested directives and depend on files that
        # were just deleted. Re-evaluate dependency readers against the fresh
        # source set, sharing one computed backlink table for the whole batch.
        batch = self._prepare_render_batch()
        for page in self._raw_pages:
            slug = page["slug"]
            old_node = self._nodes_by_slug.get(slug)
            dirty = page["path"] in dirty_paths
            if not dirty:
                ir = old_node.content_ir if old_node else None
                if ir is None or not any(d.name in _DEPENDENCY_DIRECTIVES for d in ir.directives):
                    continue
            old_document = self._ast_documents.get(slug)
            node = self._page_to_node(page, batch=batch)
            if not dirty and old_node and node.body_html == old_node.body_html:
                continue
            self._unregister_slug(slug)
            self._register_node(node)
            self._html_cache.pop(node.node_id, None)
            if not dirty:
                continue
            new_document = self._ast_documents.get(slug)
            adapter = get_content_adapter(node.content_format, renderer=self._renderer)
            regions = frozenset(adapter.invalidation_regions(old_document, new_document))
            regions |= metadata_invalidation_regions(old_node, node)
            if old_node is None or old_node.body_md != node.body_md:
                # Fences store source offsets. Same-width edits can leave every
                # AST field unchanged while replacing the rendered code.
                regions |= {"body", "content_ir"}
            if (
                old_node
                and old_node.content_ir
                and node.content_ir
                and old_node.content_ir.links != node.content_ir.links
            ):
                regions |= {"graph"}
            self._last_invalidation_regions[slug] = regions
            self._last_invalidations[slug] = htmx_swap_hints(regions)
            if (
                needs_graph_rebuild(regions)
                or not old_node
                or old_node.content_ir != node.content_ir
            ):
                graph_dirty = True
        for node in generated:
            self._register_node(node)
        if graph_dirty:
            self._finalize_graph()
        else:
            self._doc_nodes_by_lang = {}

    def invalidation_hints(self, slug: str) -> tuple[str, ...]:
        """htmx swap targets to refresh after the last incremental reindex."""
        return self._last_invalidations.get(slug.strip("/"), ())

    def invalidation_regions_for(self, slug: str) -> frozenset[str]:
        """Return the computed work regions for the last incremental reindex."""
        return self._last_invalidation_regions.get(slug.strip("/"), frozenset())

    def clear_invalidation_hints(self, slug: str) -> None:
        """Drop pending author reload hints after a selective refresh."""
        self._last_invalidations.pop(slug.strip("/"), None)
        self._last_invalidation_regions.pop(slug.strip("/"), None)

    def stale_invalidation_entries(self) -> list[tuple[str, tuple[str, ...]]]:
        """Return ``(slug, hints)`` pairs awaiting author reload."""
        return sorted(self._last_invalidations.items())

    def _load_pages_parallel(self, raw_pages: list[dict[str, Any]]) -> None:
        batch = self._prepare_render_batch()

        # Thread context inheritance depends on the interpreter configuration.
        inert = inert_code_blocks.get()
        sidecars = freeze_sidecars.get()

        def adapt_page(page: dict[str, Any]) -> DocNode:
            with inert_code_blocks.set(inert), freeze_sidecars.set(sidecars):
                node = self._page_to_node(page, batch=batch)
                return self._sanitize_node(node)

        # Patitas keeps parse state per call. Share its immutable configuration
        # so edits retain registry provenance, and register in source order.
        with ThreadPoolExecutor(max_workers=self._workers) as pool:
            # Ordered map stops submitting work behind a long reference page.
            # Keep a bounded backlog so shorter translations can run meanwhile.
            for node in pool.map(adapt_page, raw_pages, buffersize=self._workers * 16):
                self._index_sanitized_node(node)

    def _load(self) -> None:
        self._reset_indexes()
        raw_pages = self._scan_sources()
        generated = self._prepare_autodoc()
        if self._workers > 1 and len(raw_pages) > 1:
            self._load_pages_parallel(raw_pages)
        else:
            batch = self._prepare_render_batch()
            for page in raw_pages:
                self._register_node(self._page_to_node(page, batch=batch))
        for node in generated:
            self._register_node(node)
        self._finalize_graph()

    def resolve_body_html(self, node: DocNode) -> str:
        if node.body_html:
            return node.body_html
        if self._remote_presentation_cache is not None:
            return self._remote_presentation_cache(node.node_id)
        cached = self._html_cache.get(node.node_id)
        if cached is not None:
            return cached
        if node.html_path and self._frozen_pages_dir is not None:
            path = self._frozen_pages_dir / node.html_path
            if path.is_file():
                html = sanitize_rendered_html(path.read_text(encoding="utf-8").strip())
                self._html_cache[node.node_id] = html
                return html
        return ""

    def body_html(self, node: DocNode) -> str:
        """Return rendered HTML for a node (eager or lazy-loaded)."""
        return self.resolve_body_html(node)

    def backlinks_for(self, node: DocNode) -> list[dict[str, str]]:
        """Pages that link to this doc (from rendered HTML + markdown graph)."""
        return self._backlinks.get(_normalize_url(node.url), [])

    @property
    def nodes(self) -> tuple[DocNode, ...]:
        return tuple(self._nodes)

    def get(self, url: str) -> DocNode | None:
        normalized = url if url.endswith("/") or url == "/" else f"{url}/"
        node = self._nodes_by_url.get(normalized) or self._nodes_by_url.get(url)
        if node is not None:
            return node
        # Real pages win. Ambiguous old URLs never select an arbitrary owner.
        owners = self._redirects.get(normalized)
        return self._nodes_by_slug.get(next(iter(owners))) if owners and len(owners) == 1 else None

    def get_by_slug(self, slug: str, *, mount: str | None = None) -> DocNode | None:
        _ = mount
        return self._nodes_by_slug.get(slug.strip("/"))

    def doc_nodes(self, *, lang: str | None = None) -> list[DocNode]:
        effective_lang = lang
        if effective_lang is None and self.i18n_config.enabled:
            effective_lang = self.i18n_config.default_language
        cached = self._doc_nodes_by_lang.get(effective_lang)
        if cached is not None:
            return cached

        def matches_active_edition(node: DocNode) -> bool:
            if self.active_channel != "latest":
                return node.edition == self.active_channel
            return node_matches_channel(node.meta.get("doc_version"), self.active_channel)

        has_docs_tree = self._frozen_docs_tree
        if has_docs_tree is None or self.auto_reload:
            has_docs_tree = (self.content_root / "docs").is_dir()
        if has_docs_tree:
            candidates = [
                n
                for n in self.nodes
                if (
                    _is_docs_tree_slug(n.slug, self.i18n_config)
                    # Authors can place docs such as release notes alongside the docs tree.
                    # The default layout alone does not opt a site page into the catalog.
                    or n.meta.get("type") == "doc"
                    or n.meta.get("source") == "autodoc"
                )
                and matches_active_edition(n)
                and node_matches_language(n, effective_lang or n.lang, self.i18n_config)
            ]
        else:
            candidates = [
                n
                for n in self.nodes
                if matches_active_edition(n)
                and node_matches_language(n, effective_lang or n.lang, self.i18n_config)
            ]
        result = sorted(
            candidates,
            key=lambda n: (n.section, n.weight, n.title),
        )
        self._doc_nodes_by_lang[effective_lang] = result
        return result

    def all_doc_nodes(self) -> list[DocNode]:
        """Documentation nodes across every configured locale."""
        if not self.i18n_config.enabled:
            return self.doc_nodes()
        items: list[DocNode] = []
        for lang in self.i18n_config.language_codes():
            items.extend(self.doc_nodes(lang=lang))
        return sorted(items, key=lambda n: (n.lang, n.section, n.weight, n.title))

    def trail(self, node: DocNode) -> list[dict[str, str]]:
        i18n = self.i18n_config
        home_href = "/"
        if i18n.enabled and node.lang and node.lang != i18n.default_language:
            home_href = f"/{node.lang}/"
        crumbs: list[dict[str, str]] = [{"label": t("Home"), "href": home_href}]
        parts = node.slug.split("/")
        built: list[str] = []
        for part in parts:
            built.append(part)
            slug = "/".join(built)
            candidate = self.get_by_slug(slug)
            if candidate and candidate.url != node.url:
                crumbs.append({"label": candidate.title, "href": candidate.url})
        crumbs.append({"label": node.title, "href": node.url})
        return crumbs

    def prev_next(self, node: DocNode) -> tuple[DocNode | None, DocNode | None]:
        docs = self.doc_nodes(lang=node.lang if self.i18n_config.enabled else None)
        try:
            index = next(i for i, item in enumerate(docs) if item.url == node.url)
        except StopIteration:
            return None, None
        prev_node = docs[index - 1] if index > 0 else None
        next_node = docs[index + 1] if index + 1 < len(docs) else None
        return prev_node, next_node

    @staticmethod
    def _nav_index_slug(prefix: str, member_id: str, pages: list[DocNode]) -> str:
        """Generated references can live next to docs instead of under docs/."""
        standard = section_index_slug(prefix, member_id)
        root = f"{prefix}{member_id}"
        if any(page.slug == standard or page.slug.startswith(f"{standard}/") for page in pages):
            return standard
        if any(page.slug == root for page in pages) and any(
            page.meta.get("source") == "autodoc" and page.slug.startswith(f"{root}/")
            for page in pages
        ):
            return root
        return standard

    def _nav_section_index(
        self, index_slug: str, slug_prefix: str
    ) -> tuple[DocNode | None, str | None]:
        """Section index node for nav, falling back to the default-language index.

        A locale that does not translate a section _index (e.g. fa has no
        docs/concepts/_index.md) still serves that section root as a fallback
        page. Without this, the section href became its first translated
        descendant, which reordered sections and pointed /<lang>/docs/ at a
        deep subsection sidebar.
        """
        node = self.get_by_slug(index_slug)
        if node is not None:
            return node, node.url
        prefix = slug_prefix.strip("/")
        if prefix and self.i18n_config.enabled and index_slug.startswith(f"{prefix}/"):
            default_node = self.get_by_slug(index_slug[len(prefix) + 1 :])
            if default_node is not None:
                return default_node, f"/{prefix}{default_node.url}"
        return None, None

    def _section_nav_children(
        self,
        section_slug: str,
        pages: list[DocNode],
        *,
        active_url: str | None,
    ) -> list[dict[str, Any]]:
        """Nested nav items under a section index slug (e.g. docs/build-apps)."""
        section_pages = [
            page
            for page in pages
            if page.slug == section_slug or page.slug.startswith(f"{section_slug}/")
        ]

        def branch_open(href: str, children: list[dict[str, Any]]) -> bool:
            if active_url == href:
                return True
            if href and active_url and active_url.startswith(href.rstrip("/") + "/"):
                return True
            return any(child.get("active") or child.get("open") for child in children)

        def nav_label(page: DocNode, parent_slug: str) -> str:
            """Drop the parent module prefix from Python module labels.

            The parent entry already names the prefix, so `furatena.catalog.access`
            under `furatena.catalog` reads `access` with or without JavaScript.
            """
            label = page.nav_title
            if page.meta.get("source") != "autodoc" or page.meta.get("nav_title"):
                return label
            parent = self.get_by_slug(parent_slug)
            if parent is None or parent.meta.get("source") != "autodoc":
                return label
            prefix = f"{parent.title}."
            if label.startswith(prefix) and len(label) > len(prefix):
                return label[len(prefix) :]
            return label

        def items_for_parent(parent_slug: str) -> list[dict[str, Any]]:
            direct: list[DocNode] = []
            deeper_by_segment: dict[str, list[DocNode]] = {}

            for page in section_pages:
                if page.slug == parent_slug:
                    continue
                if not page.slug.startswith(f"{parent_slug}/"):
                    continue
                rel = page.slug[len(parent_slug) + 1 :]
                parts = rel.split("/")
                if len(parts) == 1:
                    direct.append(page)
                else:
                    deeper_by_segment.setdefault(parts[0], []).append(page)

            result: list[dict[str, Any]] = []
            handled_segments: set[str] = set()

            for page in sorted(direct, key=lambda n: (n.weight, n.title)):
                segment = page.slug.rsplit("/", 1)[-1]
                handled_segments.add(segment)
                nested_source = deeper_by_segment.get(segment, [])
                if nested_source:
                    child_items = items_for_parent(page.slug)
                    entry: dict[str, Any] = {
                        "title": nav_label(page, parent_slug),
                        "full_title": page.nav_title,
                        "href": page.url,
                        "active": page.url == active_url,
                        "children": child_items,
                    }
                    entry["open"] = branch_open(page.url, child_items)
                    result.append(entry)
                else:
                    result.append(
                        {
                            "title": nav_label(page, parent_slug),
                            "full_title": page.nav_title,
                            "href": page.url,
                            "active": page.url == active_url,
                        }
                    )

            for segment, _nested_pages in sorted(deeper_by_segment.items()):
                if segment in handled_segments:
                    continue
                branch_slug = f"{parent_slug}/{segment}"
                index_node = self.get_by_slug(branch_slug)
                child_items = items_for_parent(branch_slug)
                if not child_items:
                    continue
                href = index_node.url if index_node else child_items[0]["href"]
                title = index_node.nav_title if index_node else segment.replace("-", " ").title()
                entry = {
                    "title": title,
                    "href": href,
                    "active": href == active_url,
                    "children": child_items,
                }
                entry["open"] = branch_open(href, child_items)
                result.append(entry)

            return result

        return items_for_parent(section_slug)

    def _nav_language(self, lang: str | None) -> str | None:
        if lang is None and self.i18n_config.enabled:
            return self.i18n_config.default_language
        return lang

    def _cached_nav_structure(self, key: tuple[Any, ...], build: Callable[[], Any]) -> Any:
        """Return the shared nav structure for key, building it once per catalog generation.

        Structures depend only on the catalog and language, never on the active
        page, so every page in a language reuses one structure. The cache holds
        the dict it was created with; every catalog reset replaces
        ``_nav_cache`` with a new dict, so a structure built from outdated
        content can never be stored in a newer generation's cache.
        """
        with self._nav_cache_lock:
            cache = self._nav_cache
            cached = cache.get(key)
            if cached is not None:
                cache.move_to_end(key)
                return cached
        built = build()
        with self._nav_cache_lock:
            if self._nav_cache is not cache:
                return built
            existing = cache.get(key)
            if existing is not None:
                cache.move_to_end(key)
                return existing
            cache[key] = built
            while len(cache) > _NAV_CACHE_LIMIT:
                cache.popitem(last=False)
        return built

    def _nav_structure(self, lang: str | None) -> _NavStructure:
        effective_lang = self._nav_language(lang)
        return self._cached_nav_structure(
            ("nav", effective_lang), lambda: self._build_nav_structure(effective_lang)
        )

    def _build_nav_structure(self, effective_lang: str | None) -> _NavStructure:
        """Build the language's nav tree with no active page, plus the URL sets
        that decide which entries are open for a given page."""
        slug_prefix = _docs_slug_prefix(effective_lang, self.i18n_config)
        docs_root_slug = f"{slug_prefix}docs"
        sections: dict[str, list[DocNode]] = {}
        for node in self.doc_nodes(lang=effective_lang):
            if node.slug == docs_root_slug:
                continue
            section = node.section
            sections.setdefault(section, []).append(node)

        resolved_sections = resolve_doc_sections(
            sections_map=sections,
            slug_prefix=slug_prefix,
            nav_config=self.catalog_nav,
            get_index_node=lambda slug: self._nav_section_index(slug, slug_prefix)[0],
        )

        items: list[dict[str, Any]] = []
        section_urls_by_item: dict[int, frozenset[str]] = {}
        member_urls_by_item: dict[int, tuple[str, frozenset[str]]] = {}
        for section in resolved_sections:
            member_ids = section.section_ids or (section.id,)
            member_groups: list[dict[str, Any]] = []
            section_urls: set[str] = set()
            for member_id in member_ids:
                pages = sections.get(member_id, [])
                if not pages:
                    continue
                index_slug = self._nav_index_slug(slug_prefix, member_id, pages)
                index_node, index_href = self._nav_section_index(index_slug, slug_prefix)
                member_href = index_href or pages[0].url
                member_urls = frozenset({member_href, *(page.url for page in pages)})
                section_urls.update(member_urls)
                member_group: dict[str, Any] = {
                    "title": index_node.nav_title
                    if index_node
                    else member_id.replace("-", " ").title(),
                    "href": member_href,
                    "open": False,
                    "active": False,
                    "children": self._section_nav_children(
                        index_slug,
                        pages,
                        active_url=None,
                    ),
                }
                member_urls_by_item[id(member_group)] = (member_href, member_urls)
                member_groups.append(member_group)

            page_items: list[dict[str, Any]] = []
            for page_node in journey_pages(self, section.page_slugs, slug_prefix):
                section_urls.add(page_node.url)
                page_items.append(
                    {
                        "title": page_node.nav_title,
                        "href": page_node.url,
                        "active": False,
                    }
                )

            if not member_groups and not page_items:
                if section.href and section.href.startswith(("http://", "https://")):
                    items.append(
                        {
                            "title": section.label,
                            "href": section.href,
                            "active": False,
                            "external": True,
                        }
                    )
                continue
            section_href = section.href or (
                member_groups[0]["href"] if member_groups else page_items[0]["href"]
            )
            # Match catalog_rail_items: only explicit page/section membership marks a
            # journey open. Prefix matching on section_href breaks when multiple
            # journeys share a URL hierarchy (e.g. Publish vs Operate under
            # /docs/operations/).
            children = (
                member_groups[0]["children"]
                if len(member_groups) == 1 and not page_items and section.id == member_ids[0]
                else [*member_groups, *page_items]
            )
            section_item: dict[str, Any] = {
                "title": section.label,
                "href": section_href,
                "open": False,
                "active": False,
                "children": children,
            }
            section_urls_by_item[id(section_item)] = frozenset(section_urls)
            items.append(section_item)

        release_node = self.get_by_slug(f"{slug_prefix}releases".strip("/"))
        release_item: dict[str, Any] | None = None
        if release_node:
            release_item = {
                "title": "Releases",
                "href": release_node.url,
                "active": False,
            }
            items.append(release_item)

        return _NavStructure(
            items=items,
            section_urls=section_urls_by_item,
            member_urls=member_urls_by_item,
            release_id=id(release_item) if release_item is not None else None,
            release_url=release_node.url if release_node else None,
        )

    def nav_tree(
        self, active_url: str | None = None, *, lang: str | None = None
    ) -> list[dict[str, Any]]:
        """Build Furatena nav_tree items from the docs hierarchy."""
        structure = self._nav_structure(lang)
        if active_url is None:
            items = structure.items
        else:
            items = [
                self._activate_nav_item(structure, item, active_url) for item in structure.items
            ]
        # Callers own the returned tree, as when each page built its own, so a
        # caller that edits it cannot change what later pages see.
        return [_copy_nav_item(item) for item in items]

    def _activate_nav_item(
        self, structure: _NavStructure, item: dict[str, Any], active_url: str
    ) -> dict[str, Any]:
        """Copy one shared nav entry with the active/open flags for active_url.

        Shared entries are never mutated; entries whose flags stay false are
        reused as they are.
        """
        item_id = id(item)
        href = item["href"]
        if item_id == structure.release_id:
            active = active_url == structure.release_url or active_url.startswith("/releases/")
            return {**item, "active": True} if active else item
        section_urls = structure.section_urls.get(item_id)
        if section_urls is not None:
            children = self._activate_nav_children(structure, item["children"], active_url)
            is_open = active_url in section_urls
            active = href == active_url
            if not is_open and not active and children is item["children"]:
                return item
            return {**item, "open": is_open, "active": active, "children": children}
        member = structure.member_urls.get(item_id)
        if member is not None:
            member_href, member_urls = member
            children = self._activate_nav_children(structure, item["children"], active_url)
            is_open = active_url in member_urls or active_url.startswith(
                member_href.rstrip("/") + "/"
            )
            active = member_href == active_url
            if not is_open and not active and children is item["children"]:
                return item
            return {**item, "open": is_open, "active": active, "children": children}
        if "children" in item:
            # Nested branch entry.
            children = self._activate_nav_children(structure, item["children"], active_url)
            is_open = (
                active_url == href
                or bool(href and active_url.startswith(href.rstrip("/") + "/"))
                or any(child.get("active") or child.get("open") for child in children)
            )
            active = href == active_url
            if not is_open and not active and children is item["children"]:
                return item
            return {**item, "active": active, "open": is_open, "children": children}
        # Leaf page, journey page, or external link (never active).
        if href == active_url and not item.get("external"):
            return {**item, "active": True}
        return item

    def _activate_nav_children(
        self, structure: _NavStructure, children: list[dict[str, Any]], active_url: str
    ) -> list[dict[str, Any]]:
        activated = [self._activate_nav_item(structure, child, active_url) for child in children]
        if all(new is old for new, old in zip(activated, children, strict=True)):
            return children
        return activated

    def docs_section_nav(
        self,
        active_url: str | None = None,
        *,
        lang: str | None = None,
    ) -> list[dict[str, Any]]:
        """Secondary catalog panel: only the active top-level docs section."""
        tree = self.nav_tree(active_url=active_url, lang=lang)
        if not active_url:
            return tree
        for item in tree:
            if item.get("open") or item.get("active"):
                return [item]
        for item in tree:
            href = item.get("href") or ""
            if href and (active_url == href or active_url.startswith(href.rstrip("/") + "/")):
                scoped = dict(item)
                scoped["open"] = True
                return [scoped]
        return tree[:1] if tree else tree

    def direct_child_count(
        self,
        parent_slug: str,
        *,
        lang: str | None = None,
        mount: str | None = None,
    ) -> int:
        """Count immediate child pages under a catalog slug."""
        _ = mount
        parent = parent_slug.strip("/")
        if not parent:
            return 0
        depth = len(parent.split("/"))
        count = 0
        for node in self.doc_nodes(lang=lang):
            parts = node.slug.split("/")
            if len(parts) != depth + 1:
                continue
            if "/".join(parts[:-1]) != parent:
                continue
            if node.slug == parent:
                continue
            count += 1
        return count

    def catalog_rail_items(
        self,
        active_url: str | None = None,
        *,
        lang: str | None = None,
        home_mark: str = "𐂛",
    ) -> list[dict[str, Any]]:
        """Top-level section shortcuts for the docs catalog icon rail."""
        effective_lang = self._nav_language(lang)
        skeleton, section_urls = self._cached_nav_structure(
            ("rail", effective_lang, home_mark),
            lambda: self._build_rail_structure(effective_lang, home_mark),
        )
        items: list[dict[str, Any]] = []
        for item, urls in zip(skeleton, section_urls, strict=True):
            active = active_url == item["href"] if urls is None else active_url in urls
            items.append({**item, "active": True} if active else dict(item))
        return items

    def _build_rail_structure(
        self, effective_lang: str | None, home_mark: str
    ) -> tuple[list[dict[str, Any]], list[frozenset[str] | None]]:
        """Rail entries with no active page, plus each section's member URLs."""
        slug_prefix = _docs_slug_prefix(effective_lang, self.i18n_config)
        docs_root_slug = f"{slug_prefix}docs"
        sections: dict[str, list[DocNode]] = {}
        for node in self.doc_nodes(lang=effective_lang):
            if node.slug == docs_root_slug:
                continue
            sections.setdefault(node.section, []).append(node)

        resolved_sections = resolve_doc_sections(
            sections_map=sections,
            slug_prefix=slug_prefix,
            nav_config=self.catalog_nav,
            get_index_node=lambda slug: self._nav_section_index(slug, slug_prefix)[0],
        )

        items: list[dict[str, Any]] = [
            {
                "title": "Home",
                "href": "/",
                "mark": home_mark,
                "active": False,
            }
        ]
        section_urls: list[frozenset[str] | None] = [None]
        for section in resolved_sections:
            member_ids = section.section_ids or (section.id,)
            member_hrefs: list[str] = []
            active_urls: set[str] = set()
            for member_id in member_ids:
                pages = sections.get(member_id, [])
                if not pages:
                    continue
                index_slug = self._nav_index_slug(slug_prefix, member_id, pages)
                _index_node, index_href = self._nav_section_index(index_slug, slug_prefix)
                member_href = index_href or pages[0].url
                member_hrefs.append(member_href)
                active_urls.update({member_href, *(page.url for page in pages)})
            page_hrefs: list[str] = []
            for page_node in journey_pages(self, section.page_slugs, slug_prefix):
                page_hrefs.append(page_node.url)
                active_urls.add(page_node.url)
            if not member_hrefs and not page_hrefs:
                continue
            href = section.href or (member_hrefs[0] if member_hrefs else page_hrefs[0])
            items.append(
                {
                    "title": section.label,
                    "href": href,
                    "mark": section.mark,
                    "icon": section.icon,
                    "active": False,
                }
            )
            section_urls.append(frozenset(active_urls))
        items.append(
            {
                "title": "Search",
                "href": "/search",
                "mark": "⌕",
                "active": False,
            }
        )
        section_urls.append(None)
        return items, section_urls

    def ast_documents(self) -> dict[str, Document]:
        """Return the complete document collection on explicit request."""
        documents = self.cached_ast_documents()
        if not self.auto_reload:
            for node in self._nodes_by_slug.values():
                if node.node_id not in documents and (raw := node.ast_json):
                    with suppress(KeyError, TypeError, ValueError):
                        documents[node.node_id] = document_from_json(raw)
        return documents

    def cached_ast_documents(self) -> dict[str, Document]:
        """Return resident documents without expanding immutable sidecars."""
        documents: dict[str, Document] = {}
        for slug, document in self._ast_documents.items():
            node = self._nodes_by_slug.get(slug)
            if node is not None:
                documents[node.node_id] = document
        return documents

    def search(self, query: str, *, limit: int = 12) -> list[DocNode]:
        return [hit.node for hit in self.search_hits(query, limit=limit)]

    def search_hits(self, query: str, *, limit: int = 12) -> list[SearchHit]:
        return search_nodes(
            self.doc_nodes(), query, limit=limit, documents=self.cached_ast_documents()
        )

    def graph_edges(self) -> list[EdgeRecord]:
        if not self.auto_reload and self._frozen_edges is not None:
            return self._frozen_edges
        from furatena.catalog.graph_schema import build_graph_edges, edge_record

        return [edge_record(edge) for edge in build_graph_edges(self)]

    def namespaces(self) -> list[NamespaceRecord]:
        from furatena.catalog.graph_schema import namespace_record

        return [
            namespace_record(
                self.mount,
                self.mount.replace("-", " ").title(),
                edition=self.active_channel,
                page_count=len(self.nodes),
                tenant=self.identity_meta.get("tenant"),
                workspace=self.identity_meta.get("workspace"),
                site=self.identity_meta.get("site"),
            )
        ]

    @classmethod
    def from_frozen(
        cls,
        frozen_dir: Path,
        *,
        content_root: Path | None = None,
        mount: str = "chirp",
        edition: str | None = None,
        lazy_html: bool = True,
        catalog_nav: CatalogNavConfig | None = None,
        rewrite_table: RewriteTable | None = None,
        i18n_config: DocsI18nConfig | None = None,
    ) -> DocCatalog:
        """Load pre-rendered pages from a freeze export (fast production startup)."""
        graph_path = frozen_dir / "catalog.json"
        pages_dir = frozen_dir / "pages"
        if not graph_path.is_file():
            from furatena.catalog.exceptions import CatalogLoadError

            raise CatalogLoadError(
                f"Missing frozen catalog: {graph_path}",
                path=graph_path,
                mount=mount,
                operation="load_frozen",
            )

        session = _FROZEN_PAGES.get() if lazy_html and edition is None else None
        reuse = session if session and session.published(graph_path) else None
        if reuse and reuse.graph is not None:
            raw = reuse.graph
            # Single use. Never expose this snapshot to another preview.
            reuse.signature = None
        else:
            raw = _decode_frozen_graph(graph_path.read_bytes())
        if "page_count" in raw and raw["page_count"] != len(raw.get("pages", [])):
            from furatena.catalog.exceptions import CatalogLoadError

            raise CatalogLoadError(
                f"Frozen page count differs from the stored pages for mount {mount!r}.",
                path=graph_path,
                mount=mount,
                operation="load_frozen",
            )
        catalog = cls.__new__(cls)
        catalog.content_root = content_root or frozen_dir
        catalog.auto_reload = False
        catalog.autodoc_config = None
        catalog.repo_root = content_root or frozen_dir
        catalog.autodoc_enabled = False
        catalog.mount = mount
        catalog.url_prefix = "" if edition in (None, "latest") else f"/{edition}"
        catalog.lazy_html = lazy_html
        catalog.active_channel = str(
            raw.get("channel") or raw.get("edition") or active_channel_id()
        )
        catalog.channels = infer_release_channels(catalog.content_root)
        catalog._frozen_pages_dir = pages_dir
        catalog._frozen_shard_dir = frozen_dir
        catalog._frozen_docs_tree, explicit_docs, dates, layouts = read_document_scope(frozen_dir)
        catalog._frozen_edges = cast(
            list[EdgeRecord], [edge for edge in raw.get("edges", []) if isinstance(edge, dict)]
        )
        catalog._remote_presentation_cache = None
        catalog._remote_generation_id = None
        catalog._html_cache = {}
        catalog._nodes = []
        catalog._nodes_by_url = {}
        catalog._redirects = {}
        catalog._nodes_by_slug = {}
        catalog._doc_nodes_by_lang = {}
        catalog._nav_cache = OrderedDict()
        catalog._nav_cache_lock = Lock()
        catalog._backlinks = {}
        catalog._source_mtimes = {}
        catalog._raw_pages = []
        catalog._stubs = {}
        catalog._slug_to_url = {}
        catalog._renderer = DocsRenderer(rewrite_table)
        catalog._ast_documents = {}
        catalog._body_by_slug = {}
        catalog._author_updates = {}
        catalog._last_invalidations = {}
        catalog._last_invalidation_regions = {}
        catalog.i18n_config = i18n_config or DocsI18nConfig()
        catalog.catalog_nav = catalog_nav
        catalog.include_private = False
        catalog.identity_meta = {}
        catalog._workers = 1
        catalog.source_config = MountSourceConfig()
        catalog._source_provider = source_provider_for_config(catalog.source_config)
        catalog._scanner = catalog._source_provider.scanner
        catalog._federated_slug_urls = {}
        catalog._watcher = None

        ast_dir = frozen_dir / "ast"
        frozen_pages: set[str] = set()
        for page in raw.get("pages", []):
            slug = page.get("slug", "")
            slug_file = slug or "index"
            if slug_file in frozen_pages:
                from furatena.catalog.exceptions import CatalogLoadError

                raise CatalogLoadError(
                    f"Multiple frozen pages claim {slug_file}.html. Rebuild the catalog.",
                    path=graph_path,
                    mount=mount,
                    operation="load_frozen",
                )
            frozen_pages.add(slug_file)
            if reuse and reuse.shard is not None and slug != reuse.edited_slug:
                # These are already sanitized frozen records. Always rehydrate
                # the edited row from its public projection, never its author metadata.
                catalog._index_sanitized_node(reuse.shard._nodes_by_slug[slug])
                if slug in reuse.shard._ast_documents:
                    catalog._ast_documents[slug] = reuse.shard._ast_documents[slug]
                continue
            html_rel = f"{slug_file}.html"
            html_path = pages_dir / html_rel
            body_html = ""
            html_path_ref: str | None = None
            if lazy_html:
                html_path_ref = html_rel if html_path.is_file() else None
            elif html_path.is_file():
                body_html = html_path.read_text(encoding="utf-8").strip()
            toc_raw = page.get("toc") or []
            toc = tuple(
                TocEntry(anchor=e["anchor"], text=e["text"], depth=int(e["depth"]))
                for e in toc_raw
                if isinstance(e, dict)
            )
            content_ir = content_ir_from_record(page.get("content"))
            sections_raw = page.get("sections") or []
            sections = tuple(
                SectionChunk(
                    id=str(item.get("id") or ""),
                    heading=str(item.get("heading") or ""),
                    depth=int(item.get("depth") or 0),
                    text=str(item.get("text") or ""),
                )
                for item in sections_raw
                if isinstance(item, dict) and item.get("text")
            )
            ast_json = None
            ast_rel = page.get("ast_path")
            if not ast_rel and isinstance(page.get("native_ast"), dict):
                ast_rel = page["native_ast"].get("path")
            if ast_rel and ast_dir.is_dir():
                ast_json = read_sidecar(ast_dir, str(ast_rel), keep_compressed=lazy_html)
            meta = {
                "source": page.get("source") or "markdown",
                "doc_version": page.get("doc_version"),
                "lang": page.get("lang"),
                "translation_key": page.get("translation_key"),
            }
            for key in (
                "available_in",
                "breaks",
                "explains",
                "generated_from",
                "implements",
                "last_indexed_at",
                "owner",
                "profile",
                "provider",
                "repo",
                "requires",
                "site",
                "source_provider",
                "source_url",
                "source_ref",
                "source_repo",
                "supersedes",
                "team",
                "tenant",
                "validates",
                "workspace",
            ):
                value = page.get(key)
                if value not in (None, ""):
                    meta[key] = value
            if type(page.get("journey_order")) is int:
                meta["journey_order"] = page["journey_order"]
            if page.get("redirect_from"):
                meta["redirect_from"] = page["redirect_from"]
            provenance = page.get("provenance")
            if isinstance(provenance, dict):
                for source_key, target_key in (
                    ("provider", "source_provider"),
                    ("repo", "source_repo"),
                    ("ref", "source_ref"),
                    ("source_url", "source_url"),
                    ("generated_from", "generated_from"),
                    ("owner", "owner"),
                    ("team", "team"),
                    ("tenant", "tenant"),
                    ("workspace", "workspace"),
                    ("site", "site"),
                    ("last_indexed_at", "last_indexed_at"),
                ):
                    value = provenance.get(source_key)
                    if value not in (None, ""):
                        meta[target_key] = value
            for key in ("api_operation", "api_try_it"):
                value = page.get(key)
                if isinstance(value, dict):
                    meta[key] = value
            layout = layouts.get(str(page.get("node_id")), {})
            if layout.get("menu") == "hidden":
                meta["main_menu"] = False
            for key in ("home_layout", "nav_title"):
                if key in layout:
                    meta[key] = layout[key]
            if "page" in layout:
                meta["reference_layout"] = layout["page"]
            if "section" in layout:
                meta["cascade"] = {"reference_layout": layout["section"]}
            if day := dates.get(str(page.get("node_id"))):
                meta["date"] = day
            if page.get("node_id") in explicit_docs:
                meta["type"] = "doc"
            page_url = str(page["url"])
            if edition and edition != "latest":
                from furatena.catalog.edition_routing import edition_path

                page_url = edition_path(page_url, edition)
            node = DocNode(
                url=page_url,
                slug=slug,
                title=page.get("title", ""),
                description=page.get("description", ""),
                layout=layout.get("kind", "doc"),
                weight=int(page.get("weight") or 100),
                section=str(page.get("section") or ""),
                tags=frozenset(page.get("tags") or ()),
                body_md=page.get("body_source") or page.get("body_md") or "",
                body_html=body_html,
                toc=toc,
                source_path=str(page.get("source_path") or ""),
                meta=meta,
                mount=mount,
                edition=str(page.get("edition") or catalog.active_channel),
                lang=str(page.get("lang") or "en"),
                translation_key=page.get("translation_key"),
                section_root=bool(page.get("section_root")),
                html_path=html_path_ref,
                content_ir=content_ir,
                ast_json=ast_json,
                content_format=str(page.get("content_format") or "patitas-markdown"),
                body_text=str(page.get("body_text") or ""),
                sections=sections,
            )
            # Large immutable pages carry searchable text. Keep their serialized
            # AST available to individual consumers without building a second tree.
            if (
                isinstance(ast_json, str)
                and ast_json
                and not (lazy_html and str(ast_rel).endswith(".gz"))
            ):
                with suppress(KeyError, TypeError, ValueError):
                    catalog._ast_documents[slug] = document_from_json(ast_json)
            catalog._register_node(node)

        catalog._backlinks = {
            page["url"]: page.get("backlinks") or []
            for page in raw.get("pages", [])
            if isinstance(page, dict) and page.get("url")
        }
        if session and session.source == graph_path:
            session.graph = raw
            session.shard = catalog
        return catalog

    @classmethod
    def from_remote(
        cls,
        raw: Mapping[str, Any],
        *,
        mount: str,
        edition: str,
        presentation_loader: Callable[[str], bytes],
        content_root: Path,
        catalog_nav: CatalogNavConfig | None = None,
        rewrite_table: RewriteTable | None = None,
        presentation_cache_entries: int = _REMOTE_PRESENTATION_CACHE_ENTRIES,
        presentation_cache_bytes: int = _REMOTE_PRESENTATION_CACHE_BYTES,
    ) -> DocCatalog:
        """Compose a verified published catalog without indexing local source."""
        catalog = cls.__new__(cls)
        catalog.content_root = content_root
        catalog.auto_reload = False
        catalog.autodoc_config = None
        catalog.repo_root = content_root
        catalog.autodoc_enabled = False
        catalog.mount = mount
        catalog.url_prefix = "" if edition == "latest" else f"/{edition}"
        catalog.lazy_html = True
        catalog.active_channel = edition
        catalog.channels = (DocChannel(id=edition, label=edition, default=True),)
        catalog._frozen_pages_dir = None
        catalog._frozen_shard_dir = None
        catalog._frozen_docs_tree = None
        catalog._frozen_edges = cast(
            list[EdgeRecord], [edge for edge in raw.get("edges", []) if isinstance(edge, dict)]
        )
        catalog._remote_presentation_cache = _RemotePresentationCache(
            presentation_loader,
            max_entries=presentation_cache_entries,
            max_bytes=presentation_cache_bytes,
        )
        catalog._remote_generation_id = None
        catalog._html_cache = {}
        catalog._nodes = []
        catalog._nodes_by_url = {}
        catalog._redirects = {}
        catalog._nodes_by_slug = {}
        catalog._doc_nodes_by_lang = {}
        catalog._nav_cache = OrderedDict()
        catalog._nav_cache_lock = Lock()
        catalog._backlinks = {}
        catalog._source_mtimes = {}
        catalog._raw_pages = []
        catalog._stubs = {}
        catalog._slug_to_url = {}
        catalog._renderer = DocsRenderer(rewrite_table)
        catalog._ast_documents = {}
        catalog._body_by_slug = {}
        catalog._author_updates = {}
        catalog._last_invalidations = {}
        catalog._last_invalidation_regions = {}
        catalog.i18n_config = DocsI18nConfig()
        catalog.catalog_nav = catalog_nav
        catalog.include_private = False
        catalog.identity_meta = {}
        catalog._workers = 1
        catalog.source_config = MountSourceConfig(provider="remote-shard")
        catalog._source_provider = source_provider_for_config(catalog.source_config)
        catalog._scanner = None
        catalog._federated_slug_urls = {}
        catalog._watcher = None
        catalog._cached_autodoc_nodes = None

        for page in raw.get("pages", []):
            if not isinstance(page, Mapping):
                continue
            slug = str(page.get("slug") or "")
            toc = tuple(
                TocEntry(
                    anchor=str(item["anchor"]), text=str(item["text"]), depth=int(item["depth"])
                )
                for item in (page.get("toc") or [])
                if isinstance(item, Mapping)
                and all(key in item for key in ("anchor", "text", "depth"))
            )
            sections = tuple(
                SectionChunk(
                    id=str(item.get("id") or ""),
                    heading=str(item.get("heading") or ""),
                    depth=int(item.get("depth") or 0),
                    text=str(item.get("text") or ""),
                )
                for item in (page.get("sections") or [])
                if isinstance(item, Mapping) and item.get("text")
            )
            meta: dict[str, Any] = {
                "source": page.get("source") or "remote-shard",
                "doc_version": page.get("doc_version"),
                "lang": page.get("lang"),
                "translation_key": page.get("translation_key"),
            }
            for key in (
                "available_in",
                "breaks",
                "explains",
                "generated_from",
                "implements",
                "last_indexed_at",
                "owner",
                "profile",
                "provider",
                "repo",
                "requires",
                "site",
                "source_provider",
                "source_url",
                "source_ref",
                "source_repo",
                "supersedes",
                "team",
                "tenant",
                "validates",
                "workspace",
            ):
                value = page.get(key)
                if value not in (None, ""):
                    meta[key] = value
            if type(page.get("journey_order")) is int:
                meta["journey_order"] = page["journey_order"]
            if page.get("redirect_from"):
                meta["redirect_from"] = page["redirect_from"]
            provenance = page.get("provenance")
            if isinstance(provenance, Mapping):
                for source_key, target_key in (
                    ("provider", "source_provider"),
                    ("repo", "source_repo"),
                    ("ref", "source_ref"),
                    ("source_url", "source_url"),
                    ("generated_from", "generated_from"),
                    ("owner", "owner"),
                    ("team", "team"),
                    ("tenant", "tenant"),
                    ("workspace", "workspace"),
                    ("site", "site"),
                    ("last_indexed_at", "last_indexed_at"),
                ):
                    value = provenance.get(source_key)
                    if value not in (None, ""):
                        meta[target_key] = value
            for key in ("api_operation", "api_try_it"):
                value = page.get(key)
                if isinstance(value, Mapping):
                    meta[key] = dict(value)
            page_url = str(page["url"])
            if edition != "latest":
                from furatena.catalog.edition_routing import edition_path

                page_url = edition_path(page_url, edition)
            node = DocNode(
                url=page_url,
                slug=slug,
                title=str(page.get("title") or ""),
                description=str(page.get("description") or ""),
                layout="doc",
                weight=int(page.get("weight") or 100),
                section=str(page.get("section") or ""),
                tags=frozenset(page.get("tags") or ()),
                body_md="",
                body_html="",
                toc=toc,
                source_path=str(page.get("source_path") or ""),
                meta=meta,
                mount=mount,
                edition=str(page.get("edition") or edition),
                lang=str(page.get("lang") or "en"),
                translation_key=page.get("translation_key"),
                section_root=bool(page.get("section_root")),
                html_path=None,
                content_ir=content_ir_from_record(page.get("content")),
                ast_json=None,
                content_format=str(page.get("content_format") or "patitas-markdown"),
                body_text=str(page.get("body_text") or ""),
                sections=sections,
            )
            catalog._register_node(node)

        catalog._backlinks = {
            str(page["url"]): list(page.get("backlinks") or [])
            for page in raw.get("pages", [])
            if isinstance(page, Mapping) and page.get("url")
        }
        return catalog
