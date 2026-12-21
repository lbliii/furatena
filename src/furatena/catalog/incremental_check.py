"""Incremental per-node catalog content validation with full-sweep fallback."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from furatena.catalog.check import (
    _page_links,
    _resolve_catalog_target,
    check_ast_roundtrip,
    check_broken_internal_links,
    check_content_lint,
    check_cross_edition_links,
    check_dcp_schema,
    check_front_matter,
    check_unresolved_references,
)
from furatena.catalog.content_profiles import starters
from furatena.catalog.lifecycle import check_lifecycle_sources
from furatena.catalog.link_lint import check_body_link_boost, should_validate_catalog_link
from furatena.catalog.models import DocNode
from furatena.catalog.rendering_heads import check_rendering_head_contracts
from furatena.catalog.rewrites import normalize_internal_url

NodeKey = tuple[str, str]  # (mount, slug)


class _NodeSubsetCatalog:
    """Catalog proxy whose .nodes yields only a subset while delegating lookups."""

    __slots__ = ("_catalog", "nodes")

    def __init__(self, catalog: Any, nodes: tuple[Any, ...]) -> None:
        self._catalog = catalog
        self.nodes = nodes

    def __getattr__(self, name: str) -> Any:
        return getattr(self._catalog, name)


@dataclass(frozen=True, slots=True)
class _NodeValidationEntry:
    fingerprint: tuple[Any, ...]
    meta_fingerprint: str
    structural_fingerprint: tuple[Any, ...]
    url: str
    edition: str
    has_profile: bool
    outgoing_targets: frozenset[str]
    has_broken_link: bool
    errors: tuple[str, ...]
    warnings: tuple[str, ...]


def _node_key(node: Any) -> NodeKey:
    return (str(getattr(node, "mount", "")), str(getattr(node, "slug", "")))


def _meta_fingerprint(meta: Any) -> str:
    try:
        return repr(sorted((str(k), repr(v)) for k, v in (meta or {}).items()))
    except Exception:
        return repr(meta)


def _node_fingerprint(node: Any) -> tuple[Any, ...]:
    meta_fp = _meta_fingerprint(getattr(node, "meta", None))
    return (
        getattr(node, "url", ""),
        getattr(node, "slug", ""),
        getattr(node, "title", ""),
        getattr(node, "edition", ""),
        getattr(node, "source_path", ""),
        getattr(node, "content_format", ""),
        meta_fp,
        hash(getattr(node, "body_md", "") or ""),
        len(getattr(node, "body_md", "") or ""),
        hash(getattr(node, "body_html", "") or ""),
        len(getattr(node, "body_html", "") or ""),
        node._ast_fingerprint
        if isinstance(node, DocNode)
        else hash(getattr(node, "ast_json", "") or ""),
    )


def _structural_fingerprint(node: Any) -> tuple[Any, ...]:
    return (
        getattr(node, "url", ""),
        getattr(node, "slug", ""),
        getattr(node, "title", ""),
        getattr(node, "edition", ""),
        getattr(node, "source_path", ""),
        getattr(node, "weight", 0),
    )


def _extract_outgoing_targets(catalog: Any, node: Any) -> frozenset[str]:
    rewrite_table = getattr(catalog, "rewrite_table", None)
    targets: set[str] = set()
    for link in _page_links(node, rewrite_table):
        raw_href = str(link["href"])
        href = normalize_internal_url(raw_href, rewrite_table)
        if href is None or not should_validate_catalog_link(href, catalog):
            continue
        targets.add(href)
        target = _resolve_catalog_target(catalog, href, source=node)
        if target is not None:
            targets.add(str(getattr(target, "url", "")))
    return frozenset(targets)


def _validate_single_node(
    catalog: Any,
    node: Any,
    *,
    views: Any = None,
    inventory_store: Any = None,
    edition_strict: bool = False,
) -> _NodeValidationEntry:
    subset = _NodeSubsetCatalog(catalog, (node,))
    broken = check_broken_internal_links(subset)
    unresolved = check_unresolved_references(subset, inventory_store=inventory_store)
    lint_errors, lint_warnings = check_content_lint(subset)
    fm_errors, fm_warnings = check_front_matter(subset, views=views)
    cross_errors, cross_warnings = check_cross_edition_links(subset, strict=edition_strict)
    boost_errors, boost_warnings = check_body_link_boost(subset, strict=edition_strict)
    ast_warnings = check_ast_roundtrip(subset)
    head_errors, head_warnings = check_rendering_head_contracts(subset)

    errors = tuple(
        sorted(
            (
                *broken,
                *unresolved,
                *lint_errors,
                *fm_errors,
                *cross_errors,
                *boost_errors,
                *head_errors,
            )
        )
    )
    warnings = tuple(
        sorted(
            (
                *lint_warnings,
                *fm_warnings,
                *cross_warnings,
                *boost_warnings,
                *ast_warnings,
                *head_warnings,
            )
        )
    )
    meta = getattr(node, "meta", None) or {}
    return _NodeValidationEntry(
        fingerprint=_node_fingerprint(node),
        meta_fingerprint=_meta_fingerprint(meta),
        structural_fingerprint=_structural_fingerprint(node),
        url=str(getattr(node, "url", "")),
        edition=str(getattr(node, "edition", "")),
        has_profile="profile" in meta,
        outgoing_targets=_extract_outgoing_targets(catalog, node),
        has_broken_link=bool(broken),
        errors=errors,
        warnings=warnings,
    )


class IncrementalContentValidator:
    """Cache per-node content checks and recheck only affected pages on edits."""

    def __init__(self) -> None:
        self._entries: dict[NodeKey, _NodeValidationEntry] = {}
        self._reverse_links: dict[str, set[NodeKey]] = {}
        self._broken_link_nodes: set[NodeKey] = set()
        self._lifecycle_errors: tuple[str, ...] = ()
        self._lifecycle_warnings: tuple[str, ...] = ()
        self._dcp_errors: tuple[str, ...] = ()
        self._graph_signature: tuple[Any, ...] | None = None
        self._global_context_key: tuple[Any, ...] | None = None
        self._initialized = False
        self.last_rechecked_count = 0
        self.last_mode = "uninitialized"

    def _context_key(self, catalog: Any, *, docs: Any, views: Any) -> tuple[Any, ...]:
        mounts = tuple(
            (str(getattr(m, "id", "")), str(getattr(m, "url_prefix", "")))
            for m in (getattr(catalog, "mounts", None) or ())
        )
        rewrite = getattr(catalog, "rewrite_table", None)
        profiles = docs.profiles if docs else getattr(catalog, "profiles", starters())
        return (
            mounts,
            repr(rewrite),
            tuple(sorted(profiles.keys())) if isinstance(profiles, dict) else repr(profiles),
            id(views),
        )

    def _graph_sig(self, catalog: Any, current_nodes: dict[NodeKey, Any]) -> tuple[Any, ...]:
        edges = getattr(catalog, "graph_edges", None)
        edge_sig: Any = None
        if callable(edges):
            try:
                edge_sig = hash(tuple(edges()))
            except Exception:
                edge_sig = None
        node_sig = tuple(
            sorted((key, _structural_fingerprint(node)) for key, node in current_nodes.items())
        )
        return (edge_sig, node_sig)

    def _remove_index_for(self, key: NodeKey, entry: _NodeValidationEntry) -> None:
        for target in entry.outgoing_targets:
            bucket = self._reverse_links.get(target)
            if bucket is not None:
                bucket.discard(key)
                if not bucket:
                    del self._reverse_links[target]
        self._broken_link_nodes.discard(key)

    def _add_index_for(self, key: NodeKey, entry: _NodeValidationEntry) -> None:
        for target in entry.outgoing_targets:
            self._reverse_links.setdefault(target, set()).add(key)
        if entry.has_broken_link:
            self._broken_link_nodes.add(key)

    def _reset(self) -> None:
        self._entries.clear()
        self._reverse_links.clear()
        self._broken_link_nodes.clear()
        self._lifecycle_errors = ()
        self._lifecycle_warnings = ()
        self._dcp_errors = ()
        self._graph_signature = None
        self._global_context_key = None
        self._initialized = False

    def validate(
        self,
        catalog: Any,
        *,
        docs: Any = None,
        views: Any = None,
        strict_views: bool = False,
        strict_edition_links: bool = False,
        inventory_store: Any = None,
        force: bool = False,
    ) -> tuple[list[str], list[str]]:
        from furatena.catalog.registry import CatalogRegistry

        edition_strict = strict_edition_links or strict_views
        profiles = docs.profiles if docs else getattr(catalog, "profiles", starters())
        context_key = self._context_key(catalog, docs=docs, views=views)
        current_nodes: dict[NodeKey, Any] = {_node_key(node): node for node in catalog.nodes}

        needs_full = force or not self._initialized or context_key != self._global_context_key

        added_keys: set[NodeKey] = set()
        removed_keys: set[NodeKey] = set()
        modified_keys: set[NodeKey] = set()

        if not needs_full:
            prev_keys = set(self._entries.keys())
            curr_keys = set(current_nodes.keys())
            added_keys = curr_keys - prev_keys
            removed_keys = prev_keys - curr_keys
            for key in curr_keys & prev_keys:
                if _node_fingerprint(current_nodes[key]) != self._entries[key].fingerprint:
                    modified_keys.add(key)
            changed_total = len(added_keys) + len(removed_keys) + len(modified_keys)
            if current_nodes and changed_total > max(1, len(current_nodes) // 4):
                needs_full = True

        if needs_full:
            self._reset()
            self._global_context_key = context_key
            for key, node in current_nodes.items():
                entry = _validate_single_node(
                    catalog,
                    node,
                    views=views,
                    inventory_store=inventory_store,
                    edition_strict=edition_strict,
                )
                self._entries[key] = entry
                self._add_index_for(key, entry)
            lc_err, lc_warn = check_lifecycle_sources(catalog, profiles=profiles, public_only=False)
            self._lifecycle_errors = tuple(lc_err)
            self._lifecycle_warnings = tuple(lc_warn)
            self._dcp_errors = tuple(check_dcp_schema(catalog))
            self._graph_signature = self._graph_sig(catalog, current_nodes)
            self._initialized = True
            self.last_rechecked_count = len(current_nodes)
            self.last_mode = "full"
        else:
            affected_keys: set[NodeKey] = set(added_keys) | set(modified_keys)
            url_or_edition_changed_urls: set[str] = set()
            url_added = bool(added_keys)

            for key in removed_keys:
                old_entry = self._entries.pop(key)
                self._remove_index_for(key, old_entry)
                if old_entry.url:
                    url_or_edition_changed_urls.add(old_entry.url)

            for key in modified_keys:
                old_entry = self._entries[key]
                node = current_nodes[key]
                new_url = str(getattr(node, "url", ""))
                new_edition = str(getattr(node, "edition", ""))
                if old_entry.url != new_url or old_entry.edition != new_edition:
                    if old_entry.url:
                        url_or_edition_changed_urls.add(old_entry.url)
                    if new_url:
                        url_or_edition_changed_urls.add(new_url)
                        url_added = True

            for url in url_or_edition_changed_urls:
                affected_keys.update(self._reverse_links.get(url, ()))
            if url_added:
                affected_keys.update(self._broken_link_nodes)

            affected_keys &= current_nodes.keys()

            lifecycle_dirty = bool(added_keys or removed_keys)
            if not lifecycle_dirty:
                for key in modified_keys:
                    old_entry = self._entries[key]
                    node = current_nodes[key]
                    meta = getattr(node, "meta", None) or {}
                    if (
                        old_entry.has_profile
                        or "profile" in meta
                        or old_entry.meta_fingerprint != _meta_fingerprint(meta)
                    ):
                        lifecycle_dirty = True
                        break

            for key in affected_keys:
                old_entry = self._entries.get(key)
                if old_entry is not None:
                    self._remove_index_for(key, old_entry)
                entry = _validate_single_node(
                    catalog,
                    current_nodes[key],
                    views=views,
                    inventory_store=inventory_store,
                    edition_strict=edition_strict,
                )
                self._entries[key] = entry
                self._add_index_for(key, entry)

            if lifecycle_dirty:
                lc_err, lc_warn = check_lifecycle_sources(
                    catalog, profiles=profiles, public_only=False
                )
                self._lifecycle_errors = tuple(lc_err)
                self._lifecycle_warnings = tuple(lc_warn)

            graph_sig = self._graph_sig(catalog, current_nodes)
            if graph_sig != self._graph_signature:
                self._dcp_errors = tuple(check_dcp_schema(catalog))
                self._graph_signature = graph_sig

            self.last_rechecked_count = len(affected_keys)
            self.last_mode = "incremental"

        errors: list[str] = list(self._lifecycle_errors)
        errors.extend(self._dcp_errors)
        if isinstance(catalog, CatalogRegistry):
            errors.extend(catalog.compact_group_errors())
        warnings: list[str] = list(self._lifecycle_warnings)
        for entry in self._entries.values():
            errors.extend(entry.errors)
            warnings.extend(entry.warnings)
        return sorted(errors), sorted(warnings)
