"""Extract structured content IR from Patitas document AST."""

from __future__ import annotations

import html
import re
from collections import defaultdict, deque
from dataclasses import asdict, is_dataclass, replace
from typing import TYPE_CHECKING, Any

from patitas import extract_text
from patitas.nodes import Directive, Document, FencedCode, Heading, Link, Node, Text
from patitas.utils.text import slugify
from patitas.visitor import BaseVisitor

from furatena.catalog.models import (
    ContentDirective,
    ContentHeading,
    ContentIR,
    ContentLink,
    TocEntry,
)

if TYPE_CHECKING:
    from patitas.renderers.html import HeadingInfo

    from furatena.catalog.models import DocNode
    from furatena.catalog.rewrites import RewriteTable

_SLUGIFY_RE = re.compile(r"[^\w\s-]")
_WHITESPACE_RE = re.compile(r"[\s_]+")


def slugify_heading(text: str) -> str:
    slug = _SLUGIFY_RE.sub("", text.lower())
    return _WHITESPACE_RE.sub("-", slug).strip("-")


def reserve_anchor(base: str, used: set[str]) -> str:
    """Allocate a page-local fragment, respecting IDs already reserved on this page."""
    anchor = base
    suffix = 1
    while anchor in used:
        anchor = f"{base}-{suffix}"
        suffix += 1
    used.add(anchor)
    return anchor


def _node_line(node: Node) -> int | None:
    location = getattr(node, "location", None)
    if location is None:
        return None
    return getattr(location, "lineno", None)


def _inline_text(node: Node) -> str:
    parts: list[str] = []

    def walk(current: Node) -> None:
        if isinstance(current, Text):
            value = current.content
            if value:
                parts.append(value)
            return
        for child in getattr(current, "children", ()) or ():
            walk(child)

    walk(node)
    return "".join(parts).strip()


def _directive_options(node: Directive) -> dict[str, Any]:
    options = node.options
    if options is None:
        return {}
    if is_dataclass(options):
        raw = asdict(options)
        return {key: value for key, value in raw.items() if value not in (None, "", 0, False, ())}
    return {}


class MarkdownHeadings(BaseVisitor[None]):
    """Index headings in render order, including nested and repeated headings."""

    def __init__(self) -> None:
        self.by_node: dict[int, ContentHeading] = {}
        self._seen: set[str] = set()
        self._next: dict[str, int] = {}

    def visit_heading(self, node: Heading) -> None:
        # Match Patitas HtmlRenderer, including collisions with explicit IDs.
        text = extract_text(node)
        base = node.explicit_id or slugify(text)
        anchor = base
        count = self._next.get(base, 1)
        while anchor in self._seen:
            anchor = f"{base}-{count}"
            count += 1
        self._next[base] = count
        self._seen.add(anchor)
        self.by_node[id(node)] = ContentHeading(
            level=int(node.level), text=text, anchor=anchor, line=_node_line(node)
        )


class _ContentIRVisitor(MarkdownHeadings):
    """Collect headings, links, and directives via Patitas visitor dispatch."""

    def __init__(self) -> None:
        super().__init__()
        self.links: list[ContentLink] = []
        self.directives: list[ContentDirective] = []
        self.features: set[str] = set()

    def visit_link(self, node: Link) -> None:
        self.links.append(
            ContentLink(
                href=str(node.url or ""),
                text=_inline_text(node) or str(node.title or ""),
                line=_node_line(node),
            )
        )

    def visit_directive(self, node: Directive) -> None:
        self.directives.append(
            ContentDirective(
                name=str(node.name or ""),
                options=_directive_options(node),
                line=_node_line(node),
            )
        )

    def visit_fenced_code(self, node: FencedCode) -> None:
        info = html.unescape(node.info) if node.info else ""
        language = info.split()[0].lower() if info else ""
        if language == "mermaid":
            self.features.add("mermaid")


def extract_content_ir(document: Document) -> ContentIR:
    """Walk a Patitas document and collect headings, links, and directives."""
    visitor = _ContentIRVisitor()
    visitor.visit(document)
    return ContentIR(
        headings=tuple(visitor.by_node.values()),
        links=tuple(visitor.links),
        directives=tuple(visitor.directives),
        features=frozenset(visitor.features),
    )


def with_rendered_headings(content: ContentIR, rendered: list[HeadingInfo]) -> ContentIR:
    """Keep source locations while taking final IDs from Patitas' render pass."""
    # Containers can consume or reorder headings. Match by occurrence so a
    # missing heading cannot shift every subsequent source location.
    lines: dict[tuple[int, str], deque[int | None]] = defaultdict(deque)
    for item in content.headings:
        lines[item.level, item.text].append(item.line)
    headings = []
    for heading in rendered:
        matches = lines[heading.level, heading.text]
        headings.append(
            ContentHeading(
                level=heading.level,
                text=heading.text,
                anchor=heading.slug,
                line=matches.popleft() if matches else None,
            )
        )
    return replace(content, headings=tuple(headings))


def content_ir_to_toc(content_ir: ContentIR) -> tuple[TocEntry, ...]:
    """Map Content IR headings to catalog TOC entries."""
    return tuple(
        TocEntry(anchor=heading.anchor, text=heading.text, depth=heading.level)
        for heading in content_ir.headings
        if heading.anchor
    )


def content_ir_record(
    content_ir: ContentIR | None, *, schema_version: int = 2
) -> dict[str, Any] | None:
    """JSON-serializable summary for catalog export."""
    if content_ir is None:
        return None
    extensions = [
        {
            "name": directive.name,
            "options": directive.options,
            "line": directive.line,
        }
        for directive in content_ir.directives
    ]
    record: dict[str, Any] = {
        "headings": [
            {
                "level": heading.level,
                "text": heading.text,
                "anchor": heading.anchor,
                "line": heading.line,
            }
            for heading in content_ir.headings
        ],
        "links": [
            {
                "href": link.href,
                "text": link.text,
                "line": link.line,
                **({"mount": link.mount} if schema_version >= 3 and link.mount else {}),
                **({"domain": link.domain} if schema_version >= 3 and link.domain else {}),
                **(
                    {"inventory_id": link.inventory_id}
                    if schema_version >= 3 and link.inventory_id
                    else {}
                ),
                **(
                    {"resolved": link.resolved} if schema_version >= 3 and not link.resolved else {}
                ),
            }
            for link in content_ir.links
        ],
    }
    if schema_version >= 3:
        record["extensions"] = extensions
    record["directives"] = extensions
    return record


def collect_content_ir_urls(
    content_ir: ContentIR, rewrite_table: RewriteTable | None = None
) -> set[str]:
    """Collect internal page URLs from markdown links and directive options."""
    from furatena.catalog.graph import normalize_internal_url

    urls: set[str] = set()
    for link in content_ir.links:
        normalized = normalize_internal_url(link.href, rewrite_table)
        if normalized is not None:
            urls.add(normalized)
    for directive in content_ir.directives:
        urls.update(_directive_option_urls(directive, rewrite_table))
    return urls


_LINK_OPTION_KEYS = frozenset({"link", "href", "url", "target", "to"})


def _directive_option_urls(
    directive: ContentDirective, rewrite_table: RewriteTable | None
) -> set[str]:
    from furatena.catalog.graph import normalize_internal_url

    urls: set[str] = set()
    options = directive.options or {}
    if directive.name == "card":
        link = options.get("link")
        if link:
            normalized = normalize_internal_url(str(link), rewrite_table)
            if normalized is not None:
                urls.add(normalized)
    for key, value in options.items():
        if key not in _LINK_OPTION_KEYS:
            continue
        if not value:
            continue
        normalized = normalize_internal_url(str(value), rewrite_table)
        if normalized is not None:
            urls.add(normalized)
    return urls


def collect_node_link_urls(
    node,
    catalog=None,
) -> set[str]:
    """Collect internal URLs for a page from Content IR and catalog-aware directives."""

    urls: set[str] = set()
    content_ir = node.content_ir
    if content_ir is None and node.body_md:
        from furatena.catalog.render import DocsRenderer

        _document, content_ir = DocsRenderer().parse(node.body_md)
    if content_ir is not None:
        urls.update(collect_content_ir_urls(content_ir, getattr(catalog, "rewrite_table", None)))
        if catalog is not None:
            for directive in content_ir.directives:
                if directive.name == "child-cards":
                    urls.update(_child_card_urls(node, catalog))
                elif directive.name == "related":
                    urls.update(_related_directive_urls(node, catalog))
    return urls


def _child_card_urls(node: DocNode, catalog) -> set[str]:
    urls: set[str] = set()
    prefix = node.slug.rstrip("/") + "/"
    parent_depth = node.slug.count("/")
    nodes = catalog.nodes if hasattr(catalog, "nodes") else ()
    for child in nodes:
        if child.mount != node.mount or child.edition != node.edition:
            continue
        if not child.slug.startswith(prefix):
            continue
        if child.slug.count("/") != parent_depth + 1:
            continue
        urls.add(child.url)
    return urls


def _related_directive_urls(node: DocNode, catalog) -> set[str]:
    from furatena.catalog.graph import normalize_internal_url

    urls: set[str] = set()
    if not hasattr(catalog, "backlinks_for"):
        return urls
    for ref in catalog.backlinks_for(node):
        href = ref.get("href")
        if not href:
            continue
        normalized = normalize_internal_url(str(href), getattr(catalog, "rewrite_table", None))
        if normalized is not None:
            urls.add(normalized)
    return urls


def content_ir_from_record(raw: dict[str, Any] | None) -> ContentIR | None:
    """Restore Content IR from a frozen catalog page record."""
    if not raw or not isinstance(raw, dict):
        return None

    headings = tuple(
        ContentHeading(
            level=int(item["level"]),
            text=str(item["text"]),
            anchor=str(item["anchor"]),
            line=item.get("line"),
        )
        for item in raw.get("headings") or []
        if isinstance(item, dict) and "anchor" in item
    )
    links = tuple(
        ContentLink(
            href=str(item["href"]),
            text=str(item.get("text") or ""),
            line=item.get("line"),
        )
        for item in raw.get("links") or []
        if isinstance(item, dict) and item.get("href")
    )
    directives = tuple(
        ContentDirective(
            name=str(item["name"]),
            options=dict(item.get("options") or {}),
            line=item.get("line"),
        )
        for item in (raw.get("directives") or raw.get("extensions") or [])
        if isinstance(item, dict) and item.get("name")
    )
    return ContentIR(headings=headings, links=links, directives=directives)
