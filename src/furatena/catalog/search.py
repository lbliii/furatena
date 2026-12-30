"""Catalog search with ranking and snippets."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from furatena.catalog.content_profiles import ContentProfile, normalize, search_rules, starters
from furatena.catalog.edition_lifecycle import lifecycle_rank_multiplier, lifecycle_statuses
from furatena.catalog.models import DocNode
from furatena.catalog.node_text import excerpt_text, plain_text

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


# Shared vocabulary with the static reader in fura-static-search.js.
def _page_terms(text: str) -> str:
    words = re.sub(r"[-_\s]+", " ", text).strip()
    words = re.sub(r"\binstallation\b", "install", words)
    words = re.sub(r"\b(?:configure|configuration)\b", "config", words)
    words = re.sub(r"\bgetting started\b", "get started", words)
    return re.sub(r"\bquick start\b", "quickstart", words)


def _page_query(needle: str) -> str:
    """Keep the topic and any package qualifiers in a short navigation request."""
    text = re.sub(r"^how\s+(?:(?:do|can|should|would)\s+(?:i|we|you)|to)\s+", "", needle)
    text = re.sub(r"^(?:python -m |uv )?pip install\b", "install", text.removesuffix("?"))
    return _page_terms(text)


@lru_cache(maxsize=4096)
def _page_leaf(url: str) -> str:
    return _page_terms(urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1].lower())


def _page_match(url: str, title: str, target: str) -> int:
    """Only the final route segment identifies the page, never the mount or host."""
    if (
        not target
        or not url
        or re.match(r"^(GET|POST|PUT|DELETE|PATCH|HEAD|OPTIONS|TRACE) /", title)
    ):
        return 0
    leaf = _page_leaf(url)
    if leaf == target:
        return 1 if re.fullmatch(r"\w+(?:\.\w+)+", title) else 2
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
) -> list[SearchHit]:
    """Rank doc nodes and attach a plain-text snippet."""
    needle = query.strip().lower()
    if not needle:
        return []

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
    symbols = set(re.findall(r"\w+(?:\.\w+)+", needle))
    # Single-word headings often name the task in noun form (install → installation).
    title_prefixes = tuple(term for term in terms if len(term) >= 5 and term.isalpha())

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
        document = None
        if documents is not None:
            document = documents.get(node.node_id) or documents.get(node.slug)
        title_l = node.title.lower()
        desc_l = node.description.lower()
        path_l = " ".join(
            value
            for value in (
                node.url,
                node.slug,
                node.source_path,
                node.section,
            )
            if value
        ).lower()
        tag_l = " ".join(sorted(node.tags)).lower()
        meta_l = _metadata_text(node).lower()
        body_l = (node.body_text or plain_text(node, document)).lower()
        toc_l = " ".join(entry.text for entry in node.toc).lower()

        # Admit route-only matches before the lexical shortlist is truncated.
        page = _page_match(node.url, node.title, target)
        score = 32 * page
        if not page and " " in target:
            leaf = _page_leaf(node.url)
            if leaf and f" {leaf} " in f" {target} ":
                qualifier = f" {target} ".replace(f" {leaf} ", " ", 1).strip()
                if any(_page_terms(item.text.lower()) == qualifier for item in node.toc):
                    score += 24
        if short_word and any(
            needle in field and short_word.search(field)
            for field in (title_l, desc_l, tag_l, toc_l, body_l)
        ):
            score += 48
            if target == "pip" and _page_leaf(node.url) == "install":
                score += 24
        if target in {"pip", "install"} and re.search(
            r"(?:^|\n)(?:python -m |uv )?pip install [a-z0-9]", body_l
        ):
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
    values: list[str] = []
    for key in ("keywords", "aliases", "summary", "source", "source_provider", "content_format"):
        values.extend(_flatten_meta(node.meta.get(key)))
    return " ".join(values)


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
