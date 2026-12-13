"""Format-neutral text derivation from normalized catalog content."""

from __future__ import annotations

from patitas.nodes import Document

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
        from furatena.catalog.patitas_bridge import search_text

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
        from furatena.catalog.patitas_bridge import intro_titles, search_text, section_texts

        chunks: list[SectionChunk] = []
        for anchor, heading, text in section_texts(document, source=source, content_ir=content_ir):
            if not text:
                continue
            chunks.append(
                SectionChunk(
                    id=anchor,
                    heading=heading,
                    depth=2,
                    text=text,
                )
            )
        if chunks:
            return tuple(chunks)

        if (not content_ir or not content_ir.headings) and intro_titles(document, source):
            body = search_text(document, source).strip()
            return (SectionChunk(id="body", heading="", depth=0, text=body),)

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
