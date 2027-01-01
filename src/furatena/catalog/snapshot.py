"""Immutable catalog snapshot for lock-free reads across serve, build, search, MCP, and sidecars."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Protocol, runtime_checkable

from furatena.catalog.access import (
    ACCESS_EVALUATOR,
    AccessPermission,
    AccessPolicy,
    AccessSubject,
)
from furatena.catalog.catalog_nav import CatalogNavConfig
from furatena.catalog.i18n import DocsI18nConfig, build_translation_index
from furatena.catalog.models import DocNode
from furatena.catalog.record_types import EdgeRecord, NamespaceRecord
from furatena.catalog.rewrites import normalize_internal_url
from furatena.catalog.search import LifecycleFilter, SearchHit, search_nodes

__all__ = [
    "CatalogReadable",
    "CatalogSnapshot",
    "FederatedCatalogSearchHit",
    "build_catalog_snapshot",
    "freeze_backlinks",
    "freeze_translation_index",
    "search_pinned_shards",
]


@runtime_checkable
class CatalogReadable(Protocol):
    """Structural read-only catalog contract shared by CatalogSnapshot, CatalogRegistry, and DocCatalog."""

    @property
    def active_channel(self) -> str: ...

    @property
    def nodes(self) -> Sequence[DocNode]: ...

    def get(self, url: str) -> DocNode | None: ...

    def get_by_slug(self, slug: str, *, mount: str | None = None) -> DocNode | None: ...

    def doc_nodes(self, *, lang: str | None = None) -> list[DocNode]: ...

    def backlinks_for(self, node: DocNode) -> list[dict[str, str]]: ...

    def graph_edges(self) -> list[EdgeRecord]: ...

    def namespaces(self) -> list[NamespaceRecord]: ...

    def ast_documents(self) -> dict[str, Any]: ...


@dataclass(frozen=True, slots=True)
class FederatedCatalogSearchHit:
    """A remote shard result resolved to one immutable catalog snapshot."""

    node: DocNode
    score: float
    snippet: str
    keyword_score: float
    tfidf_score: float


def freeze_backlinks(
    backlinks: Mapping[str, Sequence[Mapping[str, str]]],
) -> Mapping[str, tuple[Mapping[str, str], ...]]:
    return MappingProxyType(
        {
            key: tuple(MappingProxyType(dict(item)) for item in refs)
            for key, refs in backlinks.items()
        }
    )


def freeze_translation_index(
    index: Mapping[str, Mapping[str, str]],
) -> Mapping[str, Mapping[str, str]]:
    return MappingProxyType({key: MappingProxyType(dict(value)) for key, value in index.items()})


def _freeze_nav_item(item: Mapping[str, Any]) -> Mapping[str, Any]:
    frozen: dict[str, Any] = {}
    for key, value in item.items():
        if isinstance(value, list):
            frozen[key] = tuple(
                _freeze_nav_item(child) if isinstance(child, Mapping) else child for child in value
            )
        elif isinstance(value, Mapping):
            frozen[key] = _freeze_nav_item(value)
        else:
            frozen[key] = value
    return MappingProxyType(frozen)


def _compute_build_identity(
    *,
    generation: int,
    edition: str,
    mounts: tuple[Any, ...],
    pages: tuple[DocNode, ...],
    assets: Mapping[str, str],
) -> str:
    payload = {
        "generation": generation,
        "edition": edition,
        "mounts": [getattr(m, "id", "") for m in mounts],
        "pages": [
            (n.node_id, n.url, getattr(n, "content_hash", "") or getattr(n, "source_hash", ""))
            for n in pages
        ],
        "assets": sorted(assets.items()),
    }
    return hashlib.sha256(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    ).hexdigest()[:24]


@dataclass(frozen=True, slots=True)
class CatalogSnapshot:
    """One immutable, lock-free snapshot of a resolved catalog generation."""

    generation: int
    edition: str
    build_identity: str
    mounts: tuple[Any, ...]
    shards: Mapping[str, Any]
    pages: tuple[DocNode, ...]
    pages_by_url: Mapping[str, DocNode]
    pages_by_slug: Mapping[tuple[str, str], DocNode]
    nav_trees: Mapping[str, tuple[Mapping[str, Any], ...]]
    backlinks: Mapping[str, tuple[Mapping[str, str], ...]]
    translation_index: Mapping[str, Mapping[str, str]]
    inventory_store: Any | None
    edges: tuple[EdgeRecord, ...] | None
    namespaces_records: tuple[NamespaceRecord, ...] | None
    assets: Mapping[str, str]
    rewrite_table: Any
    i18n_config: DocsI18nConfig
    catalog_nav: CatalogNavConfig | None
    catalog_identity: Mapping[str, str]
    default_mount_id: str
    site_mark: str = ""
    profiles: Mapping[str, Any] = MappingProxyType({})
    remote_shards: Any | None = None
    _registry: Any | None = None

    def snapshot(self, edition: str | None = None) -> CatalogSnapshot:
        if edition is None or edition == self.edition:
            return self
        if self._registry is not None:
            return self._registry.snapshot(edition=edition)
        return self

    def refresh_if_stale(self) -> bool:
        """Snapshots are immutable; refreshing is a no-op."""
        return False

    @property
    def active_channel(self) -> str:
        return self.edition

    @property
    def nodes(self) -> list[DocNode]:
        return list(self.pages)

    @property
    def default_mount(self) -> Any:
        for mount in self.mounts:
            if mount.id == self.default_mount_id:
                return mount
        return self.mounts[0]

    def mount_for(self, mount_id: str) -> Any | None:
        for mount in self.mounts:
            if mount.id == mount_id:
                return mount
        return None

    def _shard_for_node(self, node: DocNode) -> Any:
        shard = self.shards.get(node.mount)
        if shard is None:
            raise KeyError(f"Unknown mount {node.mount!r} in catalog snapshot.")
        return shard

    def get(self, url: str) -> DocNode | None:
        if url in self.pages_by_url:
            return self.pages_by_url[url]
        normalized = normalize_internal_url(url, self.rewrite_table) or url
        if normalized in self.pages_by_url:
            return self.pages_by_url[normalized]
        for shard in self.shards.values():
            node = shard.get(url)
            if node is not None:
                return node
        return None

    def get_path(self, url: str) -> DocNode | None:
        return self.get(url)

    def get_by_slug(self, slug: str, *, mount: str | None = None) -> DocNode | None:
        cleaned = slug.strip("/")
        if mount is not None:
            found = self.pages_by_slug.get((mount, cleaned))
            if found is not None:
                return found
            shard = self.shards.get(mount)
            return shard.get_by_slug(cleaned) if shard is not None else None
        default_found = self.pages_by_slug.get((self.default_mount_id, cleaned))
        if default_found is not None:
            return default_found
        for m in self.mounts:
            found = self.pages_by_slug.get((m.id, cleaned))
            if found is not None:
                return found
        return None

    def get_by_node_id(self, node_id: str) -> DocNode | None:
        for node in self.pages:
            if node.node_id == node_id:
                return node
        return None

    def doc_nodes(self, *, lang: str | None = None) -> list[DocNode]:
        items: list[DocNode] = []
        for shard in self.shards.values():
            items.extend(shard.doc_nodes(lang=lang))
        return sorted(items, key=lambda n: (n.mount, n.section, n.weight, n.title))

    def all_doc_nodes(self) -> list[DocNode]:
        if not self.i18n_config.enabled:
            return self.doc_nodes()
        items: list[DocNode] = []
        for lang in self.i18n_config.language_codes():
            items.extend(self.doc_nodes(lang=lang))
        return sorted(items, key=lambda n: (n.lang, n.mount, n.section, n.weight, n.title))

    def ast_documents(self) -> dict[str, Any]:
        docs: dict[str, Any] = {}
        for shard in self.shards.values():
            if hasattr(shard, "ast_documents"):
                docs.update(shard.ast_documents())
        return docs

    def doc_nodes_for(self, node: DocNode) -> list[DocNode]:
        return self.doc_nodes(lang=node.lang if self.i18n_config.enabled else None)

    def body_html(self, node: DocNode) -> str:
        if node.body_html:
            return node.body_html
        shard = self._shard_for_node(node)
        return shard.resolve_body_html(node)

    def backlinks_for(self, node: DocNode) -> list[dict[str, str]]:
        key = normalize_internal_url(node.url, self.rewrite_table) or node.url
        indexed = [dict(ref) for ref in self.backlinks.get(key, ())]
        shard = self.shards.get(node.mount)
        native = shard.backlinks_for(node) if shard is not None else []
        merged = {item["href"]: dict(item) for item in native}
        merged.update((item["href"], item) for item in indexed)
        items = [
            item
            for item in merged.values()
            if (ref_node := self.get(item["href"])) is None or ref_node.lang == node.lang
        ]
        return sorted(items, key=lambda item: (item["title"].lower(), item["href"]))

    def trail(self, node: DocNode) -> list[dict[str, str]]:
        crumbs = self._shard_for_node(node).trail(node)
        if node.mount == self.default_mount_id or len(self.mounts) == 1:
            return crumbs
        mount = self.mount_for(node.mount)
        if mount is None:
            return crumbs
        portal = [{"label": "Portal", "href": "/portal/"}]
        if crumbs and crumbs[0]["href"] == "/":
            return [
                *portal,
                {"label": mount.label, "href": mount.url_prefix or crumbs[0]["href"]},
                *crumbs[1:],
            ]
        return [*portal, *crumbs]

    def prev_next(self, node: DocNode) -> tuple[DocNode | None, DocNode | None]:
        return self._shard_for_node(node).prev_next(node)

    def direct_child_count(
        self,
        slug: str,
        *,
        lang: str | None = None,
        mount: str | None = None,
    ) -> int:
        shard = (
            self.shards.get(mount) if mount is not None else self.shards.get(self.default_mount_id)
        )
        return shard.direct_child_count(slug, lang=lang) if shard is not None else 0

    def portal_mounts(self) -> list[dict[str, Any]]:
        cards: list[dict[str, Any]] = []
        for mount in self.mounts:
            shard = self.shards.get(mount.id)
            if shard is None:
                continue
            home = shard.get(mount.url_prefix or "/")
            cards.append(
                {
                    "id": mount.id,
                    "label": mount.label,
                    "href": home.url if home is not None else mount.url_prefix or "/",
                    "page_count": len(shard.nodes),
                    "default": mount.default,
                }
            )
        return cards

    def nav_tree(
        self, active_url: str | None = None, *, lang: str | None = None
    ) -> list[dict[str, Any]]:
        if self._registry is not None:
            return self._registry._nav_tree_for_shards(
                self.shards, active_url=active_url, lang=lang
            )
        shard = self.shards.get(self.default_mount_id)
        return shard.nav_tree(active_url=active_url, lang=lang) if shard is not None else []

    def docs_section_nav(
        self, active_url: str | None = None, *, lang: str | None = None
    ) -> list[dict[str, Any]]:
        if self._registry is not None:
            return self._registry._docs_section_nav_for_shards(
                self.shards, active_url=active_url, lang=lang
            )
        return self.nav_tree(active_url=active_url, lang=lang)

    def catalog_rail_items(
        self, active_url: str | None = None, *, lang: str | None = None
    ) -> list[dict[str, Any]]:
        if self._registry is not None:
            return self._registry._catalog_rail_for_shards(
                self.shards, active_url=active_url, lang=lang
            )
        shard = self.shards.get(self.default_mount_id)
        return (
            shard.catalog_rail_items(active_url, lang=lang, home_mark=self.site_mark)
            if shard
            else []
        )

    def mount_access_policy(self, mount: Any) -> AccessPolicy:
        if not isinstance(mount, str):
            return getattr(mount, "access", AccessPolicy())
        found = self.mount_for(mount)
        return found.access if found is not None else AccessPolicy()

    def node_access_policy(self, node: DocNode) -> AccessPolicy:
        return AccessPolicy.from_page_meta(getattr(node, "meta", {}) or {})

    def can_access_node(
        self,
        node: DocNode,
        subject: AccessSubject | None = None,
        *,
        permission: AccessPermission | str = AccessPermission.READ,
    ) -> bool:
        return ACCESS_EVALUATOR.node_decision(self, node, subject, permission=permission).allowed

    def can_access_mount(
        self,
        mount_id: Any,
        subject: AccessSubject | None = None,
        *,
        permission: AccessPermission | str = AccessPermission.READ,
    ) -> bool:
        return ACCESS_EVALUATOR.mount_decision(
            self, mount_id, subject, permission=permission
        ).allowed

    def graph_edges(self) -> list[EdgeRecord]:
        if self.edges is not None:
            return list(self.edges)
        if self._registry is not None:
            return self._registry._compute_graph_edges(self.shards, self.pages, self.edition)
        return []

    def namespaces(self) -> list[NamespaceRecord]:
        if self.namespaces_records is not None:
            return list(self.namespaces_records)
        if self._registry is not None:
            return self._registry._compute_namespaces(self.shards)
        return []

    def inventories_metadata(self) -> list[dict[str, Any]]:
        if self.inventory_store is None:
            return []
        return self.inventory_store.metadata()

    def channels_for(self, mount_id: str) -> list[Any]:
        if self._registry is not None:
            return self._registry.channels_for(mount_id)
        return []

    def edition_status_for(self, mount_id: str, edition: str) -> str:
        if self._registry is not None:
            return self._registry.edition_status_for(mount_id, edition)
        return "current"

    def edition_projection(self) -> Any:
        if self._registry is not None:
            return self._registry.edition_projection()
        return None

    def search(
        self,
        query: str,
        *,
        limit: int = 12,
        subject: AccessSubject | None = None,
        include_private: bool = False,
        status: str | None = None,
        include_preview: bool = False,
        include_eol: bool = False,
    ) -> list[SearchHit]:
        nodes = [
            node
            for node in self.pages
            if include_private
            or self.can_access_node(node, subject, permission=AccessPermission.SEARCH)
        ]
        hits = search_nodes(
            nodes,
            query,
            limit=limit * 2,
            profiles=self.profiles,
            status_for=lambda node: self.edition_status_for(node.mount, node.edition),
            lifecycle=LifecycleFilter(
                status=status,
                include_preview=include_preview,
                include_eol=include_eol,
            ),
        )
        hits.sort(
            key=lambda hit: (
                -hit.score,
                hit.node.weight,
                hit.node.title.casefold(),
                hit.node.node_id,
            )
        )
        return hits[:limit]


def build_catalog_snapshot(
    *,
    generation: int,
    edition: str,
    mounts: Sequence[Any],
    shards: Mapping[str, Any],
    backlinks: Mapping[str, Sequence[Mapping[str, str]]],
    translation_index: Mapping[str, Mapping[str, str]] | None = None,
    inventory_store: Any | None = None,
    edges: Sequence[EdgeRecord] | None = None,
    namespaces: Sequence[NamespaceRecord] | None = None,
    assets: Mapping[str, str] | None = None,
    rewrite_table: Any | None = None,
    i18n_config: DocsI18nConfig | None = None,
    catalog_nav: CatalogNavConfig | None = None,
    catalog_identity: Mapping[str, str] | None = None,
    default_mount_id: str | None = None,
    site_mark: str = "",
    profiles: Mapping[str, Any] | None = None,
    remote_shards: Any | None = None,
    registry: Any | None = None,
) -> CatalogSnapshot:
    """Build one immutable CatalogSnapshot for a single content generation."""
    frozen_mounts = tuple(mounts)
    frozen_shards = MappingProxyType(dict(shards))
    pages = tuple(node for shard in frozen_shards.values() for node in shard.nodes)
    pages_by_url = MappingProxyType({node.url: node for node in pages})
    pages_by_slug = MappingProxyType({(node.mount, node.slug.strip("/")): node for node in pages})
    resolved_translations = (
        translation_index if translation_index is not None else build_translation_index(pages)
    )
    frozen_assets = MappingProxyType(dict(assets or {}))
    resolved_default = default_mount_id or (
        next((m.id for m in frozen_mounts if getattr(m, "default", False)), frozen_mounts[0].id)
        if frozen_mounts
        else ""
    )
    nav_trees: dict[str, tuple[Mapping[str, Any], ...]] = {}
    default_shard = frozen_shards.get(resolved_default)
    if default_shard is not None and hasattr(default_shard, "nav_tree"):
        nav_trees["default"] = tuple(_freeze_nav_item(item) for item in default_shard.nav_tree())
    build_identity = _compute_build_identity(
        generation=generation,
        edition=edition,
        mounts=frozen_mounts,
        pages=pages,
        assets=frozen_assets,
    )
    return CatalogSnapshot(
        generation=generation,
        edition=edition,
        build_identity=build_identity,
        mounts=frozen_mounts,
        shards=frozen_shards,
        pages=pages,
        pages_by_url=pages_by_url,
        pages_by_slug=pages_by_slug,
        nav_trees=MappingProxyType(nav_trees),
        backlinks=freeze_backlinks(backlinks),
        translation_index=freeze_translation_index(resolved_translations),
        inventory_store=inventory_store,
        edges=tuple(edges) if edges is not None else None,
        namespaces_records=tuple(namespaces) if namespaces is not None else None,
        assets=frozen_assets,
        rewrite_table=rewrite_table,
        i18n_config=i18n_config or DocsI18nConfig(),
        catalog_nav=catalog_nav,
        catalog_identity=MappingProxyType(dict(catalog_identity or {}))
        if isinstance(catalog_identity, Mapping)
        else MappingProxyType({}),
        default_mount_id=resolved_default,
        site_mark=site_mark,
        profiles=MappingProxyType(dict(profiles or {})),
        remote_shards=remote_shards,
        _registry=registry,
    )


def search_pinned_shards(
    catalog: Any,
    query: str,
    scoped_shards: dict[str, Any],
    target_edition: str,
    *,
    limit: int,
    subject: AccessSubject | None,
    include_private: bool,
    section: str | None,
    tag: str | None,
    lang: str | None,
    url_prefix: str | None,
    status: str | None,
    include_preview: bool,
    include_eol: bool,
) -> tuple[FederatedCatalogSearchHit, ...]:
    """Use the same verified descriptors for search, materialization and authorization."""
    if catalog.remote_shards is None:
        return ()
    exact_search = getattr(catalog.remote_shards, "_search_generations", None)
    if callable(exact_search):
        result = exact_search(
            query,
            shards=tuple(scoped_shards.values()),
            limit=max(limit * 2, 16),
            status=status,
            include_preview=include_preview,
            include_eol=include_eol,
        )
    else:
        result = catalog.remote_shards.search(
            query,
            mounts=set(scoped_shards),
            edition=target_edition,
            limit=max(limit * 2, 16),
            status=status,
            include_preview=include_preview,
            include_eol=include_eol,
        )
    hits: list[FederatedCatalogSearchHit] = []
    for hit in result.hits:
        shard = scoped_shards.get(hit.mount)
        if shard is None or getattr(shard, "fingerprint", None) != hit.shard_fingerprint:
            continue
        if hit.node_id not in shard.public_node_ids:
            continue
        mount_configs = getattr(catalog, "_mount_by_id", None)
        if isinstance(mount_configs, Mapping):
            mount_config = mount_configs.get(hit.mount)
            if mount_config is None:
                continue
            remote_catalog = catalog._build_remote_generation_shard(
                mount_config,
                shard,
                route_edition=hit.edition,
                admission_edition=target_edition,
            )
            _mount_id, _edition_id, slug = hit.node_id.split(":", 2)
            node = remote_catalog.get_by_slug("" if slug == "index" else slug)
        else:
            node = catalog.get_by_node_id(hit.node_id)
        if node is None or node.mount != hit.mount or node.edition != hit.edition:
            continue
        if not include_private and not catalog.can_access_node(
            node,
            subject,
            permission=AccessPermission.SEARCH,
        ):
            continue
        if section is not None and node.section != section:
            continue
        if tag is not None and tag not in node.tags:
            continue
        if lang is not None and node.lang != lang:
            continue
        if url_prefix is not None and not node.url.startswith(url_prefix):
            continue
        hits.append(
            FederatedCatalogSearchHit(
                node=node,
                score=hit.score,
                snippet=hit.snippet,
                keyword_score=hit.keyword_score,
                tfidf_score=hit.tfidf_score,
            )
        )
        if len(hits) >= limit:
            break
    return tuple(hits)
