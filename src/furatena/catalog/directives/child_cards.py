"""child-cards directive — card grid from furatena.catalog child pages."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar

from patitas.directives.options import StyledOptions
from patitas.nodes import Directive

from furatena.catalog.context import child_stubs, get_render_context
from furatena.catalog.directives.cards import card_columns
from furatena.catalog.directives.html import GAP_CHIRPUI
from furatena.catalog.directives.icons import render_icon_html
from furatena.catalog.directives.kida_render import render_directive

if TYPE_CHECKING:
    from collections.abc import Sequence

    from patitas.location import SourceLocation
    from patitas.nodes import Block
    from patitas.stringbuilder import StringBuilder


@dataclass(frozen=True, slots=True)
class ChildCardsOptions(StyledOptions):
    columns: str = "auto"
    gap: str = "medium"
    include: str = "all"
    fields: str = "title, description"


@dataclass(frozen=True, slots=True)
class ChildCardsHandler:
    names: ClassVar[tuple[str, ...]] = ("child-cards",)
    token_type: ClassVar[str] = "child_cards"
    contract: ClassVar[None] = None
    options_class: ClassVar[type[ChildCardsOptions]] = ChildCardsOptions
    preserves_raw_content: ClassVar[bool] = False

    def parse(
        self,
        name: str,
        title: str | None,
        options: ChildCardsOptions,
        content: str,
        children: Sequence[Block],
        location: SourceLocation,
    ) -> Directive[Any]:
        return Directive(
            location=location,
            name=name,
            title=title,
            options=options,
            children=(),
        )

    def render(self, node: Directive[Any], rendered_children: str, sb: StringBuilder) -> None:
        del rendered_children
        ctx = get_render_context()
        opts = node.options
        if ctx is None:
            sb.append(_empty("No page context available"))
            return

        children = child_stubs(ctx.current_slug, opts.include)
        if not children:
            sb.append(_empty("No child pages found"))
            return

        fields = {name.strip() for name in opts.fields.split(",")}
        cards = [
            {
                "title": stub.title,
                "description": stub.description if "description" in fields else "",
                "icon": render_icon_html(stub.icon) if "icon" in fields else "",
                "href": stub.url,
                "type": stub.page_type,
            }
            for stub in children
        ]
        sb.append(
            render_directive(
                "child_cards",
                cols=card_columns(opts.columns),
                gap=GAP_CHIRPUI.get(opts.gap, "md"),
                extra_class=opts.class_ or "",
                cards=cards,
            )
        )


def _empty(message: str) -> str:
    return f'<p class="chirpui-text-muted"><em>{message}</em></p>'


def portable_child_cards(node, catalog) -> str:
    """Expand parsed child cards in downloads without editing the authored source."""
    import re
    from urllib.parse import quote

    from furatena.catalog.context import catalog_children

    if not node.content_ir or "{child-cards}" not in node.body_md:
        return node.body_md
    lines = node.body_md.splitlines(keepends=True)

    def plain(text: str) -> str:
        return re.sub(r"([\\\[\]*_`<>])", r"\\\1", " ".join(text.splitlines()))

    for directive in reversed(node.content_ir.directives):
        if directive.name != "child-cards" or not directive.line:
            continue
        start = directive.line - 1
        if start >= len(lines) or not re.match(r"^ {0,3}:{3,}\{child-cards\}", lines[start]):
            continue
        end = start + 1
        while end < len(lines) and (not lines[end].strip() or re.match(r"\s*:[\w-]+:", lines[end])):
            end += 1
        if end >= len(lines) or not re.fullmatch(r":{3,}(?:\{/child-cards\})?", lines[end].strip()):
            continue
        fields = {
            part.strip()
            for part in directive.options.get("fields", "title, description").split(",")
        }
        items = []
        for child in catalog_children(node, catalog, directive.options.get("include", "all")):
            href = quote(child.url, safe="/-._~%")
            entry = f"- [{plain(child.title)}]({href})"
            if "description" in fields and child.description:
                entry += " — " + plain(child.description)
            items.append(entry + "\n")
        lines[start : end + 1] = items
    return "".join(lines)
