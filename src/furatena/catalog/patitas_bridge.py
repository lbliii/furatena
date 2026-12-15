"""Shared Patitas helpers for Furatena (frontmatter, text, incremental edits)."""

from __future__ import annotations

from html import unescape
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from patitas.nodes import Document, Node

    from furatena.catalog.models import ContentIR, DocNode


def split_frontmatter(source: str) -> tuple[dict[str, Any], str]:
    """Split YAML frontmatter using Patitas' parser."""
    from patitas.frontmatter import parse_frontmatter

    meta, body = parse_frontmatter(source)
    return meta or {}, body


def single_edit_region(old: str, new: str) -> tuple[int, int, int] | None:
    """Return one contiguous edit region when ``old`` became ``new``, else ``None``."""
    if old == new:
        return None
    prefix = 0
    max_prefix = min(len(old), len(new))
    while prefix < max_prefix and old[prefix] == new[prefix]:
        prefix += 1
    suffix = 0
    while (
        suffix < len(old) - prefix
        and suffix < len(new) - prefix
        and old[len(old) - 1 - suffix] == new[len(new) - 1 - suffix]
    ):
        suffix += 1
    edit_start = prefix
    edit_end = len(old) - suffix
    new_length = len(new) - prefix - suffix
    return edit_start, edit_end, new_length


def document_for_node(
    node: DocNode,
    documents: dict[str, Document] | None = None,
) -> Document | None:
    """Resolve a Patitas document for a catalog node."""
    from patitas.nodes import Document

    from furatena.catalog.ast_store import document_from_json

    if documents is not None:
        cached = documents.get(node.node_id) or documents.get(node.slug)
        if isinstance(cached, Document):
            return cached
    if node.ast_json:
        try:
            return document_from_json(node.ast_json)
        except KeyError, TypeError, ValueError:
            return None
    return None


def _search_label(value: str) -> str:
    """Use the same inline formatting as the reader without indexing link targets."""
    if not any(char in value for char in ("*", "_", "[", "`", "&", "<")):
        return value.strip()
    from furatena.catalog.directives.html import render_inline_text

    return unescape(str(render_inline_text(value).striptags()))


def search_text(node: Node, source: str, titles: list[str] | None = None) -> str:
    """Include callout titles and card labels without changing heading IDs."""
    from patitas import extract_text
    from patitas.nodes import BlockQuote, Directive, Document, FootnoteDef, List, ListItem

    from furatena.catalog.directives.admonition import AdmonitionHandler

    if isinstance(node, List):
        return " ".join(search_text(item, source, titles) for item in node.items)
    if isinstance(node, (Document, BlockQuote, ListItem)):
        return " ".join(search_text(child, source, titles) for child in node.children)
    if isinstance(node, Directive) and node.name in ("cards", "card"):
        parts: list[str] = []
        if node.name == "card":
            from furatena.catalog.directives.cards import CardOptions

            parts.append(_search_label(node.title or "Card"))
            if isinstance(node.options, CardOptions) and node.options.description:
                parts.append(_search_label(node.options.description))
            if titles is not None:
                titles.extend(parts)
        parts.extend(search_text(child, source, titles) for child in node.children)
        return " ".join(part for part in parts if part)
    if isinstance(node, (Directive, FootnoteDef)):
        title = ""
        if isinstance(node, Directive) and node.name in AdmonitionHandler.names and node.title:
            title = _search_label(node.title)
            if title and titles is not None:
                titles.append(title)
        body = "".join(search_text(child, source, titles) for child in node.children)
        return f"{title} {body}".strip() if title else body
    return extract_text(node, source=source)


def intro_titles(document: Document | None, source: str) -> list[str]:
    """Labels before the first heading belong to the page, not its first section."""
    from patitas.nodes import BlockQuote, Directive, FootnoteDef, Heading, List

    titles: list[str] = []
    if document is not None:
        for block in document.children:
            if isinstance(block, Heading):
                break
            if isinstance(block, (BlockQuote, Directive, FootnoteDef, List)):
                search_text(block, source, titles)
    return titles


def search_excerpt(text: str, titles: list[str], limit: int) -> str:
    """Reserve space for titles that would otherwise fall outside a bounded excerpt."""
    if len(text) <= limit or not titles:
        return text[:limit]
    end = limit
    suffix = ""
    for title in reversed(titles):
        if title in text[:end] or title in suffix:
            continue
        suffix = " … " + title + suffix
        end = max(0, limit - len(suffix))
    if not suffix:
        return text[:limit]
    return (text[:end].rstrip() + suffix).removeprefix(" … ")[:limit]


def plain_text(node: DocNode, document: Document | None = None, *, source: str = "") -> str:
    """Extract searchable plain text from a node via Patitas ``extract_text``."""
    doc = document or document_for_node(node)
    body = source or node.body_md
    if doc is None and body:
        from furatena.catalog.render import DocsRenderer

        doc, _ = DocsRenderer().parse(body)
    if doc is None:
        return (node.description or "").strip()
    return search_text(doc, body).strip()


def excerpt_text(
    node: DocNode,
    document: Document | None = None,
    *,
    source: str = "",
    max_chars: int = 750,
) -> str:
    """Return a structurally correct excerpt using Patitas ``extract_excerpt``."""
    from patitas import extract_excerpt

    doc = document or document_for_node(node)
    body = source or node.body_md
    if doc is None and body:
        from furatena.catalog.render import DocsRenderer

        doc, _ = DocsRenderer().parse(body)
    if doc is None:
        return (node.description or body[:max_chars]).strip()
    return extract_excerpt(doc, source=body, max_chars=max_chars).strip()


def meta_description(
    node: DocNode,
    document: Document | None = None,
    *,
    source: str = "",
    max_chars: int = 160,
) -> str:
    """Return a short description using Patitas ``extract_meta_description``."""
    from patitas import extract_meta_description

    doc = document or document_for_node(node)
    body = source or node.body_md
    if doc is None and body:
        from furatena.catalog.render import DocsRenderer

        doc, _ = DocsRenderer().parse(body)
    if doc is None:
        return (node.description or "").strip()
    return extract_meta_description(doc, source=body, max_chars=max_chars).strip()


def llm_text(
    node: DocNode,
    document: Document | None = None,
    *,
    source: str = "",
) -> str:
    """Render LLM-safe corpus text via Patitas ``render_llm``."""
    from patitas import render_llm
    from patitas.nodes import Document

    doc = document if isinstance(document, Document) else None
    doc = doc or document_for_node(node)
    if not isinstance(doc, Document):
        doc = None
    body = source or node.body_md
    if doc is None and body:
        from furatena.catalog.render import DocsRenderer

        parsed, _ = DocsRenderer().parse(body)
        doc = parsed if isinstance(parsed, Document) else None
    if doc is None:
        return body.strip()
    return render_llm(doc, source=body).strip()


def section_texts(
    document: Document,
    *,
    source: str = "",
    content_ir: ContentIR | None = None,
    max_level: int = 4,
    max_chars: int = 4000,
) -> list[tuple[str, str, str]]:
    """Split a document into heading sections as plain text ``(anchor, heading, text)``."""
    from patitas import extract_text
    from patitas.nodes import Block, Heading

    from furatena.catalog.content_ir import extract_content_ir

    # Section links must use the same IDs as the TOC, including disambiguated
    # duplicates. Nested headings can also consume IDs in the document.
    ir = content_ir if content_ir is not None else extract_content_ir(document)
    anchors = {(h.line, h.level, h.text.strip()): h.anchor for h in ir.headings}
    # A persisted heading can outlive its source coordinates. Only use a
    # title-based fallback when it names a single target at that level.
    unique: dict[tuple[int, str], str] = {}
    for heading in ir.headings:
        key = (heading.level, heading.text.strip())
        unique[key] = "" if key in unique else heading.anchor

    sections: list[tuple[str, str, str]] = []
    current_anchor = ""
    current_heading = ""
    current_blocks: list[Block] = []

    def flush() -> None:
        if not current_heading or not current_blocks:
            return
        titles: list[str] = []
        parts = (search_text(block, source, titles).strip() for block in current_blocks)
        text = "\n\n".join(part for part in parts if part)
        if text:
            sections.append(
                (current_anchor, current_heading, search_excerpt(text, titles, max_chars))
            )

    for block in document.children:
        if isinstance(block, Heading):
            flush()
            current_heading = extract_text(block, source=source).strip()
            current_anchor = anchors.get(
                (block.location.lineno, block.level, current_heading),
                unique.get((block.level, current_heading), ""),
            )
            current_blocks = []
            if not current_anchor or block.level > max_level:
                current_heading = ""
                current_anchor = ""
            continue
        if current_heading:
            current_blocks.append(block)

    flush()
    return sections
