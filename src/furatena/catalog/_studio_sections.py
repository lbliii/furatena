"""Join rendered anchors to unambiguous top-level Markdown sections."""

from collections import Counter
from typing import Any

from patitas.nodes import Document, Heading

from furatena.catalog.ast_store import document_from_json
from furatena.catalog.sources.parse import parse_source_text


def studio_sections(node: Any, source: str | None = None) -> list[dict[str, Any]]:
    ir = getattr(node, "content_ir", None)
    document = getattr(node, "_ast_payload", None)
    if not ir or not document:
        return []
    if not isinstance(document, Document):
        document = document_from_json(node.ast_json)
    body = node.body_md.rstrip()
    headings = [item for item in document.children if isinstance(item, Heading)]
    offset = 0
    if source is not None:
        # Catalog wikilinks expand inline. Check source line alignment and
        # every heading boundary before using the rendered anchors.
        _, raw = parse_source_text(source, content_format=node.content_format)
        raw = raw.rstrip()
        if not raw or not source.rstrip().endswith(raw):
            return []
        lines = raw.split("\n")
        rendered_lines = body.split("\n")
        if len(lines) != len(rendered_lines):
            return []
        for item in headings:
            index = item.location.lineno - 1
            if not 0 <= index < len(lines) or lines[index] != rendered_lines[index]:
                return []
        offset = source.rstrip()[: -len(raw)].count("\n")
    titles = Counter(h.text.casefold() for h in ir.headings)
    anchors = Counter(h.anchor for h in ir.headings)
    rendered = {(h.line, h.level): h for h in ir.headings}
    end = len(body.split("\n"))
    boundaries: dict[int, int] = {}
    sections = []
    for item in reversed(headings):
        line = item.location.lineno
        start = line - 1
        stop = min(boundaries.get(i, end) for i in range(1, item.level + 1))
        boundaries[item.level] = start
        heading = rendered.get((line, item.level))
        if (
            not heading
            or not heading.anchor
            or not heading.text
            or titles[heading.text.casefold()] != 1
            or anchors[heading.anchor] != 1
            or not 0 <= start < stop <= end
        ):
            continue
        sections.append(
            {
                "anchor": heading.anchor,
                "heading": heading.text,
                "start": start + offset,
                "stop": stop + offset,
            }
        )
    return sections[::-1]
