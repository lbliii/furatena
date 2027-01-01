"""Catalog search with ranking and snippets."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from furatena.catalog.content_profiles import ContentProfile, normalize, search_rules, starters
from furatena.catalog.edition_lifecycle import lifecycle_rank_multiplier, lifecycle_statuses
from furatena.catalog.models import DocNode
from furatena.catalog.node_text import excerpt_text, plain_text
from furatena.catalog.search_routes import (
    DOTTED_SYMBOL_RE as _DOTTED_SYMBOL_RE,
)
from furatena.catalog.search_routes import (
    HTTP_METHOD_RE as _HTTP_METHOD_RE,
)
from furatena.catalog.search_routes import page_leaf as _page_leaf
from furatena.catalog.search_routes import page_terms as _page_terms

if TYPE_CHECKING:
    from patitas.nodes import Document

_WORD_RE = re.compile(r"\w+")
_STOP_WORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "for",
    "from",
    "in",
    "into",
    "is",
    "it",
    "of",
    "on",
    "or",
    "the",
    "this",
    "to",
    "with",
    "you",
    "your",
}


_HOW_QUERY_RE = re.compile(r"^how\s+(?:(?:do|can|should|would)\s+(?:i|we|you)|to)\s+")
_PIP_QUERY_RE = re.compile(r"^(?:python -m |uv )?pip install\b")
_PIP_INSTALL_RE = re.compile(r"(?:^|\n)(?:python -m |uv )?pip install [a-z0-9]")
_META_KEYS = ("keywords", "aliases", "summary", "source", "source_provider", "content_format")


def _page_query(needle: str) -> str:
    """Keep the topic and any package qualifiers in a short navigation request."""
    text = _HOW_QUERY_RE.sub("", needle)
    text = _PIP_QUERY_RE.sub("install", text.removesuffix("?"))
    return _page_terms(text)


def _page_match_precomputed(
    leaf: str,
    is_http: bool,
    is_dotted: bool,
    title_l: str,
    target: str,
    target_words: tuple[str, ...],
) -> int:
    if not target or not leaf or is_http:
        return 0
    if leaf == target:
        return 1 if is_dotted else 2
    if leaf != "install" or leaf not in target_words:
        return 0
    words = _page_terms(title_l).split()
    return 2 if all(word == leaf or word in words for word in target_words) else 0


def _page_match(url: str, title: str, target: str) -> int:
    """Only the final route segment identifies the page, never the mount or host."""
    if not target or not url or _HTTP_METHOD_RE.match(title):
        return 0
    leaf = _page_leaf(url)
    if leaf == target:
        return 1 if _DOTTED_SYMBOL_RE.fullmatch(title) else 2
    if leaf != "install" or leaf not in target.split():
        return 0
    words = _page_terms(title.lower()).split()
    return 2 if all(word == leaf or word in words for word in target.split()) else 0


@dataclass(frozen=True, slots=True)
class SearchHit:
    """One search result with excerpt text."""

    node: DocNode
    score: float
    snippet: str
    anchor: str = ""
    heading: str = ""

    @property
    def url(self) -> str:
        return f"{self.node.url}#{self.anchor}" if self.anchor else self.node.url


def node_matches_search_filters(
    node: DocNode,
    *,
    mount: str | None = None,
    section: str | None = None,
    tag: str | None = None,
    edition: str | None = None,
    lang: str | None = None,
    url_prefix: str | None = None,
) -> bool:
    """Return whether a node belongs in a filtered search result set."""
    if mount is not None and node.mount != mount:
        return False
    if section is not None and node.section != section:
        return False
    if tag is not None and tag not in node.tags:
        return False
    if edition is not None and node.edition != edition:
        return False
    if url_prefix is not None and not node.url.startswith(url_prefix):
        return False
    return not (lang is not None and getattr(node, "lang", "en") != lang)


def search_nodes(
    nodes: list[DocNode],
    query: str,
    *,
    limit: int = 12,
    profiles: dict[str, ContentProfile] | None = None,
    documents: dict[str, Document] | None = None,
    status_for: Callable[[DocNode], str] | None = None,
    status: str | None = None,
    include_preview: bool = False,
    include_eol: bool = False,
    section: str | None = None,
    url_prefix: str | None = None,
) -> list[SearchHit]:
    """Rank doc nodes and attach a plain-text snippet."""
    needle = query.strip().lower()
    if not needle:
        return []
    if section is not None or url_prefix is not None:
        nodes = [
            node
            for node in nodes
            if node_matches_search_filters(node, section=section, url_prefix=url_prefix)
        ]

    terms = [t for t in _WORD_RE.findall(needle) if len(t) > 1 and t not in _STOP_WORDS]
    if not terms:
        terms = [needle]

    target = _page_query(needle)
    short_word = (
        re.compile(rf"(?:^|[\W_]){needle}(?:$|[\W_])")
        if re.fullmatch(r"[a-z0-9]{2,4}", needle)
        else None
    )
    # Keep fully qualified symbols intact. A module mentioned in a question
    # should outrank pages that merely share its package name.
    symbols = set(_DOTTED_SYMBOL_RE.findall(needle))
    # Single-word headings often name the task in noun form (install → installation).
    title_prefixes = tuple(term for term in terms if len(term) >= 5 and term.isalpha())
    target_words = tuple(target.split()) if target else ()
    target_padded = f" {target} " if " " in target else ""
    check_pip = target in {"pip", "install"}

    selected_statuses = lifecycle_statuses(
        status=status,
        include_preview=include_preview,
        include_eol=include_eol,
    )
    ranked: list[tuple[DocNode, float]] = []
    if profiles is None:
        profiles = starters()
    sections = {}
    normalized_query = f" {normalize(needle)} "
    for node in nodes:
        node_status = (
            status_for(node)
            if status_for is not None
            else ("current" if node.edition == "latest" else "legacy")
        )
        if node_status not in selected_statuses:
            continue
        title_l, desc_l, path_l, tag_l, body_l, toc_l = node._search_text_fields
        leaf, is_http, is_dotted = node._search_route_fields
        # Metadata is mutable and callers can supply a different AST per request.
        meta_l = _metadata_text(node).lower()
        if not body_l:
            document = None
            if documents is not None:
                document = documents.get(node.node_id) or documents.get(node.slug)
            body_l = plain_text(node, document).lower()

        # Admit route-only matches before the lexical shortlist is truncated.
        page = _page_match_precomputed(leaf, is_http, is_dotted, title_l, target, target_words)
        score = 32 * page
        if not page and target_padded and leaf and f" {leaf} " in target_padded:
            qualifier = target_padded.replace(f" {leaf} ", " ", 1).strip()
            if any(_page_terms(item.text.lower()) == qualifier for item in node.toc):
                score += 24
        if short_word and (
            (needle in title_l and short_word.search(title_l))
            or (needle in desc_l and short_word.search(desc_l))
            or (needle in tag_l and short_word.search(tag_l))
            or (needle in toc_l and short_word.search(toc_l))
            or (needle in body_l and short_word.search(body_l))
        ):
            score += 48
            if target == "pip" and leaf == "install":
                score += 24
        if check_pip and "pip install " in body_l and _PIP_INSTALL_RE.search(body_l):
            score += 16
        if title_l in symbols:
            score += 40
        elif needle in title_l or (
            title_l.isalpha()
            and title_l != node.mount.lower()
            and title_l.startswith(title_prefixes)
        ):
            score += 20
        # A leading title word ("Get Started") is stronger evidence than
        # a substring repeated in the path, title and metadata ("targets").
        if title_l == needle:
            score += 128
        elif not page and title_l.startswith(needle + " "):
            score += 32
        if needle in path_l:
            score += 16
        if needle in meta_l:
            score += 10
        for term in terms:
            if term in title_l:
                score += 8
            if term in desc_l:
                score += 5
            if term in tag_l:
                score += 10
            if term in meta_l:
                score += 6
            if term in path_l:
                score += 4
            if term in body_l:
                score += 2
            if term in toc_l:
                score += 6

        # Prefer the specific section the reader named, while page terms
        # still distinguish two guides with the same editorial vocabulary.
        if "profile" in node.meta:
            rules = search_rules(node, profiles)
            best = 0
            for section in node.sections:
                rule = rules.get(section.id)
                if not rule or not any(
                    f" {normalize(term)} " in normalized_query for term in rule.terms
                ):
                    continue
                # Page-title words do not distinguish repeated sections.
                # Prefer an explicit heading, then context, then source order.
                weight = 14 + (12 if f" {normalize(section.heading)} " in normalized_query else 0)
                weight += sum(
                    3 for term in terms if term not in title_l and term in section.text.lower()
                )
                if weight > best:
                    sections[node.node_id] = section
                    best = weight
            score += best
        if score:
            ranked.append((node, round(score * lifecycle_rank_multiplier(node_status), 4)))

    ranked.sort(key=lambda item: (-item[1], item[0].weight, item[0].title.lower()))
    return [
        SearchHit(
            node=node,
            score=score,
            anchor=sections[node.node_id].id if node.node_id in sections else "",
            heading=sections[node.node_id].heading if node.node_id in sections else "",
            snippet=sections[node.node_id].text[:240]
            if node.node_id in sections
            else _snippet(
                node,
                needle,
                terms,
                document=(documents.get(node.node_id) or documents.get(node.slug))
                if documents is not None
                else None,
            ),
        )
        for node, score in ranked[:limit]
    ]


def _metadata_text(node: DocNode) -> str:
    meta = node.meta
    if not meta:
        return ""
    values: list[str] = []
    for key in _META_KEYS:
        val = meta.get(key)
        if val is not None:
            values.extend(_flatten_meta(val))
    return " ".join(values) if values else ""


def _flatten_meta(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, (int, float, bool)):
        return [str(value)]
    if isinstance(value, dict):
        items: list[str] = []
        for child in value.values():
            items.extend(_flatten_meta(child))
        return items
    if isinstance(value, (list, tuple, set, frozenset)):
        items = []
        for child in value:
            items.extend(_flatten_meta(child))
        return items
    return []


def _snippet(
    node: DocNode,
    needle: str,
    terms: list[str],
    *,
    document: Document | None = None,
) -> str:
    if node.description:
        desc = node.description.strip()
        if needle in desc.lower() or any(t in desc.lower() for t in terms):
            return desc

    # Match against the same text we scored. Frozen pages already carry this
    # projection, so a hit need not decode a sidecar or reparse Markdown.
    body = node.body_text
    excerpt = (
        body[:240].replace("\n", " ").strip()
        if body
        else excerpt_text(node, document, source=node.body_md, max_chars=240)
    )
    lower = excerpt.lower()
    if needle in lower or any(term in lower for term in terms):
        return excerpt

    body = body or plain_text(node, document, source=node.body_md)
    lower = body.lower()
    idx = lower.find(needle)
    if idx < 0:
        for term in terms:
            idx = lower.find(term)
            if idx >= 0:
                break
    if idx < 0:
        return node.description or excerpt

    start = max(0, idx - 60)
    end = min(len(body), idx + 100)
    snippet = body[start:end].replace("\n", " ").strip()
    if start > 0:
        snippet = "…" + snippet
    if end < len(body):
        snippet = snippet + "…"
    return snippet
