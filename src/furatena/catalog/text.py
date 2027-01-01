"""Format-neutral text derivation from normalized catalog content."""

from __future__ import annotations

from html import unescape

from patitas import extract_text
from patitas.nodes import (
    BlockQuote,
    Directive,
    Document,
    FootnoteDef,
    Heading,
    List,
    ListItem,
    Node,
)

from furatena.catalog.content_ir import extract_content_ir
from furatena.catalog.directives.admonition import AdmonitionHandler
from furatena.catalog.directives.cards import CardOptions
from furatena.catalog.directives.html import render_inline_text
from furatena.catalog.models import ContentIR, SectionChunk


def derive_body_text(
    content_ir: ContentIR | None,
    document: object | None = None,
    *,
    source: str = "",
    description: str = "",
) -> str:
    """Build searchable plain text from normalized content."""
    if isinstance(document, Document) and source:
        return search_text(document, source).strip()
    if content_ir and content_ir.headings:
        parts = [heading.text for heading in content_ir.headings if heading.text]
        if parts:
            return "\n".join(parts).strip()
    return description.strip()


def derive_sections(
    content_ir: ContentIR | None,
    document: object | None = None,
    *,
    source: str = "",
) -> tuple[SectionChunk, ...]:
    """Split a page into heading-bound sections for search and export."""
    if isinstance(document, Document) and source:
        return derive_search_content(content_ir, document, source=source)[1]
    return _source_sections(content_ir, source)


def derive_search_content(
    content_ir: ContentIR | None, document: Document, *, source: str
) -> tuple[str, tuple[SectionChunk, ...]]:
    """Extract each block once for both page search and section excerpts."""
    if not source:
        return derive_body_text(content_ir), _source_sections(content_ir, source)
    body_parts: list[str] = []
    intro: list[str] = []
    rows = _section_texts(document, source, content_ir, 4, 4000, body_parts=body_parts, intro=intro)
    body = " ".join(body_parts).strip()
    if rows:
        return body, tuple(
            SectionChunk(id=anchor, heading=heading, depth=2, text=text)
            for anchor, heading, text in rows
            if text
        )
    if (not content_ir or not content_ir.headings) and intro:
        return body, (SectionChunk(id="body", heading="", depth=0, text=body),)
    return body, _source_sections(content_ir, source)


def _source_sections(content_ir: ContentIR | None, source: str) -> tuple[SectionChunk, ...]:
    if content_ir is None or not content_ir.headings:
        if source.strip():
            return (SectionChunk(id="body", heading="", depth=0, text=source.strip()),)
        return ()

    lines = source.splitlines()
    chunks: list[SectionChunk] = []
    for index, heading in enumerate(content_ir.headings):
        start = (heading.line or 1) - 1
        end = (
            (content_ir.headings[index + 1].line or len(lines) + 1) - 1
            if index + 1 < len(content_ir.headings)
            else len(lines)
        )
        section_lines = lines[start:end]
        text = "\n".join(section_lines).strip()
        if text:
            chunks.append(
                SectionChunk(
                    id=heading.anchor,
                    heading=heading.text,
                    depth=heading.level,
                    text=text,
                )
            )
    return tuple(chunks)


def sections_record(sections: tuple[SectionChunk, ...]) -> list[dict[str, object]]:
    return [
        {
            "id": section.id,
            "heading": section.heading,
            "depth": section.depth,
            "text": section.text,
        }
        for section in sections
    ]


def _search_label(value: str) -> str:
    """Use the same inline formatting as the reader without indexing link targets."""
    if not any(char in value for char in ("*", "_", "[", "`", "&", "<")):
        return value.strip()

    return unescape(str(render_inline_text(value).striptags()))


def search_text(node: Node, source: str, titles: list[str] | None = None) -> str:
    """Include reader-visible directive labels without changing heading IDs."""

    if isinstance(node, List):
        return " ".join(search_text(item, source, titles) for item in node.items)
    if isinstance(node, (Document, BlockQuote, ListItem)):
        return " ".join(search_text(child, source, titles) for child in node.children)
    if isinstance(node, Directive) and node.name in (
        "cards",
        "card",
        "tabs",
        "tab-set",
        "tab",
        "tab-item",
    ):
        parts: list[str] = []
        # A visible panel title can be the only way to identify an example.
        if node.name in ("tab", "tab-item"):
            if getattr(node.options, "disabled", False):
                return ""
            parts.append(_search_label(node.title or "Tab"))
        elif node.name == "card":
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
        body = " ".join(
            part for child in node.children if (part := search_text(child, source, titles))
        )
        return f"{title} {body}".strip() if title else body
    return extract_text(node, source=source)


def intro_titles(document: Document | None, source: str) -> list[str]:
    """Labels before the first heading belong to the page, not its first section."""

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


def section_texts(
    document: Document,
    *,
    source: str = "",
    content_ir: ContentIR | None = None,
    max_level: int = 4,
    max_chars: int = 4000,
) -> list[tuple[str, str, str]]:
    """Split a document into heading sections as plain text ``(anchor, heading, text)``."""

    return _section_texts(document, source, content_ir, max_level, max_chars)


def _section_texts(
    document: Document,
    source: str,
    content_ir: ContentIR | None,
    max_level: int,
    max_chars: int,
    *,
    body_parts: list[str] | None = None,
    intro: list[str] | None = None,
) -> list[tuple[str, str, str]]:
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
    parts: list[str] = []
    titles: list[str] = []

    def flush() -> None:
        if parts:
            sections.append(
                (
                    current_anchor,
                    current_heading,
                    search_excerpt("\n\n".join(parts), titles, max_chars),
                )
            )
        parts.clear()
        titles.clear()

    for block in document.children:
        if isinstance(block, Heading):
            flush()
            intro = None
            text = extract_text(block, source=source)
            if body_parts is not None:
                body_parts.append(text)
            current_heading = text.strip()
            current_anchor = anchors.get(
                (block.location.lineno, block.level, current_heading),
                unique.get((block.level, current_heading), ""),
            )
            if not current_anchor or block.level > max_level:
                current_heading = ""
                current_anchor = ""
        elif current_heading or body_parts is not None:
            text = search_text(block, source, titles if current_heading else intro)
            if body_parts is not None:
                body_parts.append(text)
            if current_heading and (part := text.strip()):
                parts.append(part)

    flush()
    return sections
