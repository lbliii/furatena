"""Lossless block boundaries for Studio. Patitas owns Markdown interpretation."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, NotRequired, TypedDict

from patitas import nodes

from furatena.catalog.directives.manifest import DIRECTIVE_MANIFEST
from furatena.catalog.format_compat import markdown_wikilinks
from furatena.catalog.render import DocsRenderer


class _SourceOnly(Exception):
    """Keep a complex construct together rather than partially translating it."""


class _TextRun(TypedDict):
    type: str
    text: str
    marks: NotRequired[Sequence[dict[str, Any]]]


def _inline(children: tuple[Any, ...], marks: tuple = ()) -> list[_TextRun]:
    result: list[_TextRun] = []
    for child in children:
        match child:
            case nodes.Text(content=text):
                pass
            case nodes.SoftBreak():
                # The visual editor reuses the raw Markdown of untouched blocks.
                # Let prose reflow to the available width just as the reader does.
                text = " "
            case nodes.CodeSpan(code=code) if "`" not in code and code.strip() == code:
                if code:
                    result.append(
                        {"type": "text", "text": code, "marks": [*marks, {"type": "code"}]}
                    )
                continue
            case nodes.Link(title=None, url=url) if not any(c in url for c in "() \n"):
                link = {"type": "link", "attrs": {"href": url}}
                result.extend(_inline(child.children, (*marks, link)))
                continue
            case nodes.Strong() | nodes.Emphasis() | nodes.Strikethrough():
                name = {
                    nodes.Strong: "strong",
                    nodes.Emphasis: "em",
                    nodes.Strikethrough: "strike",
                }[type(child)]
                result.extend(_inline(child.children, (*marks, {"type": name})))
                continue
            case _:
                raise _SourceOnly
        if text:
            if result and result[-1].get("marks") == marks:
                result[-1]["text"] += text
            else:
                result.append({"type": "text", "text": text, "marks": marks})
    if marks:
        return result
    output: list[_TextRun] = []
    for run in result:
        value = run["text"]
        if run.get("marks") or "[[" not in value:
            output.append(run)
            continue
        cursor = 0
        for match in markdown_wikilinks(value):
            if cursor < match.start():
                output.append({"type": "text", "text": value[cursor : match.start()]})
            target = match[0][2:-2].partition("|")[0]
            output.append(
                {
                    "type": "text",
                    "text": match["label"] or target,
                    "marks": [{"type": "wiki", "attrs": {"target": target}}],
                }
            )
            cursor = match.end()
        if cursor < len(value):
            output.append({"type": "text", "text": value[cursor:]})
    return output


def _block(node: Any) -> dict[str, Any]:
    if isinstance(node, nodes.Paragraph):
        if len(node.children) == 1 and isinstance(node.children[0], nodes.Image):
            return {"type": "component", "kind": "image"}
        return {"type": "paragraph", "content": _inline(node.children)}
    if isinstance(node, nodes.Heading):
        return {
            "type": "heading",
            "attrs": {"level": node.level},
            "content": _inline(node.children),
        }
    if isinstance(node, nodes.List) and node.tight:
        items = []
        for item in node.items:
            if item.checked is not None or len(item.children) != 1:
                raise _SourceOnly
            paragraph = _block(item.children[0])
            if paragraph["type"] != "paragraph":
                raise _SourceOnly
            items.append({"type": "item", "content": [paragraph]})
        return {
            "type": "ordered" if node.ordered else "bullets",
            "attrs": {"start": node.start or 1},
            "content": items,
        }
    if isinstance(node, nodes.Directive):
        return {"type": "component", "kind": node.name}
    if isinstance(node, nodes.FencedCode):
        return {"type": "component", "kind": "code"}
    if isinstance(node, nodes.Table):
        return {"type": "component", "kind": "table"}
    raise _SourceOnly


def visual_model(source: str) -> dict[str, Any]:
    """Send line spans, never reflected HTML. The browser verifies the round trip."""
    document, _ = DocsRenderer().parse(source)
    blocks = []
    previous = 0
    for node in document.children:
        line = node.location.lineno
        if line <= previous:
            return {"ok": False}
        previous = line
        try:
            model = _block(node)
        except _SourceOnly:
            model = {"type": "component", "kind": "source"}
        blocks.append({"line": line, "model": model})
    callouts = next(entry.names for entry in DIRECTIVE_MANIFEST if entry.template == "callout")
    return {"ok": True, "blocks": blocks, "callouts": callouts}
