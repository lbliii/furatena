"""Cards grid directives → linked and static cards via Kida."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar

from patitas.directives.contracts import DirectiveContract
from patitas.directives.options import StyledOptions
from patitas.nodes import Directive

from furatena.catalog.directives import require_group_items
from furatena.catalog.directives.html import GRID_GAPS, render_inline_text, rewrite_href
from furatena.catalog.directives.icons import render_icon_html
from furatena.catalog.directives.kida_render import render_directive, trusted_renderer_html

if TYPE_CHECKING:
    from collections.abc import Sequence

    from patitas.location import SourceLocation
    from patitas.nodes import Block
    from patitas.stringbuilder import StringBuilder

RESPONSIVE_COLUMNS = ("1-2", "1-2-3")


def card_columns(value: str) -> str:
    """Retain declared breakpoints. Use the historical default for auto or invalid input."""
    if value in RESPONSIVE_COLUMNS or (
        value.isascii() and value.isdigit() and not value.startswith("0")
    ):
        return value
    return "2"


CARDS_CONTRACT = DirectiveContract(requires_children=("card",), allows_children=("card",))
CARD_CONTRACT = DirectiveContract(requires_parent=("cards",))


@dataclass(frozen=True, slots=True)
class CardsOptions(StyledOptions):
    columns: str = "auto"
    gap: str = "medium"


@dataclass(frozen=True, slots=True)
class CardOptions(StyledOptions):
    icon: str = ""
    link: str = ""
    description: str = ""
    badge: str = ""


@dataclass(frozen=True, slots=True)
class CardsHandler:
    names: ClassVar[tuple[str, ...]] = ("cards",)
    token_type: ClassVar[str] = "cards_grid"
    contract: ClassVar[DirectiveContract | None] = CARDS_CONTRACT
    options_class: ClassVar[type[CardsOptions]] = CardsOptions
    preserves_raw_content: ClassVar[bool] = False

    def parse(
        self,
        name: str,
        title: str | None,
        options: CardsOptions,
        content: str,
        children: Sequence[Block],
        location: SourceLocation,
    ) -> Directive[Any]:
        require_group_items(name, children)
        return Directive(
            location=location,
            name=name,
            title=title,
            options=options,
            children=tuple(children),
        )

    def render(self, node: Directive[Any], rendered_children: str, sb: StringBuilder) -> None:
        opts = node.options
        sb.append(
            render_directive(
                "card_grid",
                cols=card_columns(opts.columns),
                gap=GRID_GAPS.get(opts.gap, "md"),
                body=trusted_renderer_html(rendered_children),
                extra_class=opts.class_ or "",
            )
        )


@dataclass(frozen=True, slots=True)
class CardHandler:
    names: ClassVar[tuple[str, ...]] = ("card",)
    token_type: ClassVar[str] = "card"
    contract: ClassVar[DirectiveContract | None] = CARD_CONTRACT
    options_class: ClassVar[type[CardOptions]] = CardOptions
    preserves_raw_content: ClassVar[bool] = False

    def parse(
        self,
        name: str,
        title: str | None,
        options: CardOptions,
        content: str,
        children: Sequence[Block],
        location: SourceLocation,
    ) -> Directive[Any]:
        return Directive(
            location=location,
            name=name,
            title=title or "",
            options=options,
            children=tuple(children),
        )

    def render(self, node: Directive[Any], rendered_children: str, sb: StringBuilder) -> None:
        opts = node.options
        title = render_inline_text(node.title or "Card")
        subtitle = render_inline_text(opts.description) if opts.description else ""
        if opts.link:
            from urllib.parse import urlsplit

            from furatena.catalog.context import get_render_context
            from furatena.catalog.rewrites import resolve_page_href

            href = opts.link
            ctx = get_render_context()
            if (
                ctx
                and href.startswith(("./", "../"))
                and (source := ctx.stubs.get(ctx.current_slug))
            ):
                target = urlsplit(resolve_page_href(href, source.url))
                if not target.scheme and not target.netloc and target.path.startswith("/"):
                    path = target.path.rstrip("/") + "/"
                    if any(stub.url == path for stub in ctx.stubs.values()):
                        href = target._replace(path=path).geturl()
            sb.append(
                render_directive(
                    "card_link",
                    href=rewrite_href(href),
                    title=title,
                    subtitle=subtitle,
                    badge_text=opts.badge,
                    icon_html=render_icon_html(opts.icon),
                    body=trusted_renderer_html(rendered_children),
                    extra_class=opts.class_ or "",
                )
            )
        else:
            sb.append(
                render_directive(
                    "card_static",
                    badge_text=opts.badge,
                    title=title,
                    subtitle=subtitle,
                    icon_html=render_icon_html(opts.icon),
                    body=trusted_renderer_html(rendered_children),
                    extra_class=opts.class_ or "",
                )
            )
