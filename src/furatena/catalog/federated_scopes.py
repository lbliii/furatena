"""Compile public product memberships once and bind each query to concrete editions."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

from furatena.catalog.access import AccessPermission
from furatena.catalog.edition_lifecycle import lifecycle_statuses
from furatena.catalog.remote_shards import (
    MAX_SEARCH_FANOUT,
    RemoteShardError,
    RemoteShardUnavailableError,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

    from furatena.catalog.access import AccessSubject
    from furatena.catalog.embedding_providers import EmbeddingSearchIndex
    from furatena.catalog.models import DocNode
    from furatena.catalog.remote_shards import RemoteShardGeneration
    from furatena.catalog.semantic import HybridSearchResult
    from furatena.catalog.snapshot import CatalogReadable


class ScopeError(ValueError):
    """A request cannot be answered within its selected public scope."""


@dataclass(frozen=True, slots=True)
class Binding:
    mount: str
    edition: str
    products: tuple[str, ...]
    shard: RemoteShardGeneration | None = None


def _unique(items: list[tuple[str, Any]]) -> dict[str, Any]:
    data = dict(items)
    if len(data) != len(items):
        raise ValueError(
            "Duplicate key in search-scopes.json. Give each scope and source a unique name."
        )
    return data


def _identifier(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._+-]{0,127}", value):
        raise ValueError("Use nonempty product and edition identifiers in search-scopes.json.")
    return value


def load_search_scopes(path: Path) -> Mapping[str, tuple[Binding, ...]]:
    """Products own exact dependency maps. Each higher level refers only to earlier levels."""
    if not path.is_file():
        return MappingProxyType({})
    raw = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique)
    levels = ("products", "families", "groups", "collections")
    if not isinstance(raw, dict) or not raw.get("products") or raw.keys() - set(levels):
        raise ValueError(
            "Define products and optional families, groups and collections in search-scopes.json."
        )
    scopes: dict[str, tuple[Binding, ...]] = {}
    for level in levels:
        entries = raw.get(level, {})
        if not isinstance(entries, dict):
            raise ValueError(f"Use a JSON object to define {level} in search-scopes.json.")
        previous = set(scopes)
        for name, members in entries.items():
            if _identifier(name) in scopes or not members:
                raise ValueError(f"Give {name} a unique name and members in search-scopes.json.")
            if level == "products":
                if not isinstance(members, dict) or name not in members:
                    raise ValueError(
                        f"Provide a primary edition for product {name} in search-scopes.json."
                    )
                bindings = [
                    Binding(_identifier(m), _identifier(e), (name,)) for m, e in members.items()
                ]
            else:
                names = {_identifier(m) for m in members} if isinstance(members, list) else set()
                if not names or not names.issubset(previous):
                    raise ValueError(
                        f"Use only existing lower-level members for {name} in search-scopes.json."
                    )
                bindings = [item for m in sorted(names) for item in scopes[m]]
            merged: dict[tuple[str, str], set[str]] = {}
            for item in bindings:
                merged.setdefault((item.mount, item.edition), set()).update(item.products)
            if len(merged) > MAX_SEARCH_FANOUT:
                raise ValueError(
                    f"Split {name} into smaller scopes in search-scopes.json to fit the source limit."
                )
            scopes[name] = tuple(
                Binding(m, e, tuple(sorted(p))) for (m, e), p in sorted(merged.items())
            )
    return MappingProxyType(scopes)


def visible_scopes(
    catalog: CatalogReadable, subject: AccessSubject | None
) -> dict[str, tuple[Binding, ...]]:
    """Keep denied products out of navigation, dependent pins and coverage."""
    scopes = getattr(catalog, "_search_scopes", {})
    if not scopes:
        return {}
    denied = {
        m.id
        for m in catalog.mounts
        if not catalog.can_access_mount(m.id, subject, permission=AccessPermission.SEARCH)
    }
    if not denied:
        return dict(scopes)
    visible = {}
    for name, bindings in scopes.items():
        if name in denied:
            continue
        allowed = tuple(
            Binding(b.mount, b.edition, products)
            for b in bindings
            if b.mount not in denied
            and (products := tuple(p for p in b.products if p not in denied))
        )
        if allowed:
            visible[name] = allowed
    return visible


def resolve_scope(
    catalog: CatalogReadable,
    scope: str,
    *,
    subject: AccessSubject | None,
    mount: str | None,
    edition: str | None,
    status: str | None,
    include_preview: bool,
    include_eol: bool,
) -> tuple[tuple[Binding, ...], bool]:
    """Authorize before descriptor lookup. Never substitute another edition for a missing pin."""
    bindings = visible_scopes(catalog, subject).get(scope)
    if not bindings:
        raise ScopeError("Unknown search scope. Choose a configured scope or clear the filter.")
    try:
        allowed = lifecycle_statuses(
            status=status, include_preview=include_preview, include_eol=include_eol
        )
    except ValueError as exc:
        raise ScopeError(
            "Invalid lifecycle status. Choose a supported status or clear the filter."
        ) from exc
    mounts = {m.id: m for m in catalog.mounts}
    remote = catalog.remote_shards
    complete = True
    selected: dict[tuple[str, str], Binding] = {}
    for binding in bindings:
        name, target = binding.mount, binding.edition
        if mount and name != mount:
            continue
        if name not in mounts:
            complete = False
            continue
        shard = None
        if mounts[name].source.provider == "remote-shard":
            if remote is None or not catalog._can_materialize_remote():
                complete = False
                continue
            try:
                shard = remote.shard(name, target)
            except RemoteShardUnavailableError:
                complete = False
                continue
            target = shard.edition
            lifecycle = shard.manifest["lifecycle"]["status"]
            if not shard.public_node_ids:
                continue
        else:
            if not catalog.has_edition(name, target):
                complete = False
                continue
            lifecycle = catalog.edition_status_for(name, target)
        if lifecycle not in allowed or (edition and edition not in (binding.edition, target)):
            continue
        key = name, target
        consumers = set(binding.products)
        if key in selected:
            consumers.update(selected[key].products)
        selected[key] = Binding(name, target, tuple(sorted(consumers)), shard)
    if (
        remote is not None
        and sum(b.shard is not None for b in selected.values()) > remote.max_search_fanout
    ):
        raise ScopeError("Search scope exceeds the source limit. Choose a smaller scope or mount.")
    return tuple(selected.values()), complete


@dataclass(frozen=True, slots=True)
class ScopedResult:
    scope: str
    result: HybridSearchResult
    sources: tuple[Binding, ...]
    complete: bool

    def coverage(self) -> dict[str, Any]:
        return {
            "complete": self.complete,
            "sources": [
                {
                    "mount": item.mount,
                    "edition": item.edition,
                    "products": list(item.products),
                    **({"fingerprint": item.shard.fingerprint} if item.shard else {}),
                }
                for item in self.sources
            ],
        }

    def _shard_for(self, node: DocNode) -> RemoteShardGeneration | None:
        for item in self.sources:
            if (item.mount, item.edition) == (node.mount, node.edition):
                return item.shard
        return None

    def citation_for(self, node: DocNode) -> dict[str, str]:
        """Identify the publication used for this hit without re-resolving a channel."""
        shard = self._shard_for(node)
        return {"shard_fingerprint": shard.fingerprint} if shard else {}

    def status_for(self, catalog: CatalogReadable, node: DocNode) -> str:
        if shard := self._shard_for(node):
            return str(shard.manifest["lifecycle"]["status"])
        return catalog.edition_status_for(node.mount, node.edition)


def scoped_search(
    catalog: CatalogReadable,
    index_for: Callable[[str], EmbeddingSearchIndex],
    query: str,
    *,
    scope: str,
    limit: int = 12,
    mount: str | None = None,
    edition: str | None = None,
    tag: str | None = None,
    section: str | None = None,
    lang: str | None = None,
    url_prefix: str | None = None,
    subject: AccessSubject | None = None,
    status: str | None = None,
    include_preview: bool = False,
    include_eol: bool = False,
) -> ScopedResult:
    """Rank within each selected index, then apply the global limit after merging."""
    from furatena.catalog.semantic import (
        HybridHit,
        HybridSearchResult,
        _rank_guarded,
        hybrid_search,
    )
    from furatena.catalog.snapshot import search_pinned_shards

    sources, complete = resolve_scope(
        catalog,
        scope,
        subject=subject,
        mount=mount,
        edition=edition,
        status=status,
        include_preview=include_preview,
        include_eol=include_eol,
    )
    hits: list[HybridHit] = []
    chunks = []
    available = []
    for item in sources:
        if query and item.shard:
            try:
                remote_hits = search_pinned_shards(
                    catalog,
                    query,
                    {item.mount: item.shard},
                    item.edition,
                    limit=limit * 2,
                    subject=subject,
                    include_private=False,
                    section=section,
                    tag=tag,
                    lang=lang,
                    url_prefix=url_prefix,
                    status=status,
                    include_preview=include_preview,
                    include_eol=include_eol,
                )
            except RemoteShardError, OSError:
                # The verified index can outlive access to its lazy catalog.
                complete = False
                continue
            hits.extend(
                HybridHit(
                    hit.node,
                    round(hit.score * 100, 4),
                    hit.snippet,
                    round(hit.keyword_score * 100, 4),
                    round(hit.tfidf_score * 100, 4),
                )
                for hit in remote_hits
            )
        elif query:
            with catalog.use_edition(item.edition):
                result = hybrid_search(
                    catalog,
                    index_for(item.edition),
                    query,
                    limit=limit,
                    mount=item.mount,
                    edition=item.edition,
                    section=section,
                    tag=tag,
                    lang=lang,
                    url_prefix=url_prefix,
                    subject=subject,
                    include_private=False,
                    status=status,
                    include_preview=include_preview,
                    include_eol=include_eol,
                    include_federated=False,
                )
            hits.extend(result.hits)
            chunks.extend(result.semantic_hits)
        available.append(item)
    ranked = _rank_guarded(hits, query)[:limit]
    selected_ids = {hit.node.node_id for hit in ranked}
    return ScopedResult(
        scope,
        HybridSearchResult(
            tuple(ranked),
            tuple(hit for hit in chunks if hit.chunk.node_id in selected_ids),
            "keyword_guarded",
        ),
        tuple(available),
        complete,
    )
