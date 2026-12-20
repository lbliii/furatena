"""Tab-set directive — Furatena tabs, chirp-theme visual skin."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar

from patitas.directives.contracts import DirectiveContract
from patitas.directives.options import StyledOptions
from patitas.nodes import Directive

from furatena.catalog.directives import require_group_items
from furatena.catalog.directives.html import render_inline_text
from furatena.catalog.directives.kida_render import render_doc_tabs

if TYPE_CHECKING:
    from collections.abc import Sequence

    from patitas.location import SourceLocation
    from patitas.nodes import Block
    from patitas.stringbuilder import StringBuilder

TAB_SET_CONTRACT = DirectiveContract(
    requires_children=("tab-item", "tab"),
    allows_children=("tab-item", "tab"),
)
TAB_ITEM_CONTRACT = DirectiveContract(requires_parent=("tab-set", "tabs"))

_TAB_BOUNDARY = "<!-- fura-tab-item -->"


@dataclass(frozen=True, slots=True)
class TabSetOptions(StyledOptions):
    id: str | None = None
    sync: str | None = None


@dataclass(frozen=True, slots=True)
class TabItemOptions(StyledOptions):
    selected: bool = False
    icon: str | None = None
    badge: str | None = None
    disabled: bool = False


@dataclass
class _TabItemData:
    title: str
    selected: bool
    icon: str
    badge: str
    disabled: bool
    content: str


def _slug(text: str) -> str:
    slug = "".join(ch if ch.isalnum() else "-" for ch in text.lower()).strip("-")
    return slug or "tab"


def _tab_items_from_ast(
    node: Directive[Any],
    rendered_children: str,
) -> list[_TabItemData]:
    """Collect tab metadata from AST children and pair with rendered bodies."""
    child_nodes = [
        child
        for child in node.children
        if isinstance(child, Directive) and child.name in {"tab-item", "tab"}
    ]
    chunks = rendered_children.split(_TAB_BOUNDARY)
    # Only pair direct children. A stray marker or prose between panels
    # must not shift labels or silently discard the unmatched content.
    if (
        not child_nodes
        or len(chunks) != 2 * len(child_nodes) + 1
        or any(text.strip() for text in chunks[::2])
    ):
        return []
    contents = [text.strip() for text in chunks[1::2]]

    items: list[_TabItemData] = []
    for child, content in zip(child_nodes, contents, strict=True):
        opts = child.options
        if opts.disabled:
            continue
        items.append(
            _TabItemData(
                title=child.title or "Tab",
                selected=opts.selected,
                icon=opts.icon or "",
                badge=opts.badge or "",
                disabled=opts.disabled,
                content=content,
            )
        )
    return items


@dataclass(frozen=True, slots=True)
class TabItemHandler:
    names: ClassVar[tuple[str, ...]] = ("tab-item", "tab")
    token_type: ClassVar[str] = "tab_item"
    contract: ClassVar[DirectiveContract | None] = TAB_ITEM_CONTRACT
    options_class: ClassVar[type[TabItemOptions]] = TabItemOptions
    preserves_raw_content: ClassVar[bool] = False

    def parse(
        self,
        name: str,
        title: str | None,
        options: TabItemOptions,
        content: str,
        children: Sequence[Block],
        location: SourceLocation,
    ) -> Directive[Any]:
        return Directive(
            location=location,
            name=name,
            title=title or "Tab",
            options=options,
            children=tuple(children),
        )

    def render(self, node: Directive[Any], rendered_children: str, sb: StringBuilder) -> None:
        # A nested tab set consumes its own markers. Any remaining ones
        # belong to orphan items and cannot delimit panels of the parent.
        # Drop disabled bodies here so even fallback output excludes them.
        sb.append(_TAB_BOUNDARY)
        if not node.options.disabled:
            sb.append(rendered_children.replace(_TAB_BOUNDARY, ""))
        sb.append(_TAB_BOUNDARY)


@dataclass(frozen=True, slots=True)
class TabSetHandler:
    names: ClassVar[tuple[str, ...]] = ("tab-set", "tabs")
    token_type: ClassVar[str] = "tab_set"
    contract: ClassVar[DirectiveContract | None] = TAB_SET_CONTRACT
    options_class: ClassVar[type[TabSetOptions]] = TabSetOptions
    preserves_raw_content: ClassVar[bool] = False

    def parse(
        self,
        name: str,
        title: str | None,
        options: TabSetOptions,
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
        items = _tab_items_from_ast(node, rendered_children)
        if not items:
            sb.append(rendered_children.replace(_TAB_BOUNDARY, ""))
            return
        opts = node.options
        digest = hashlib.sha256(rendered_children.encode()).hexdigest()[:8]
        sync_slug = _slug(opts.sync) if opts.sync else ""
        tabs: list[tuple[str, str, str, bool]] = []
        panels: list[str] = []
        icons: list[str] = []
        for index, item in enumerate(items):
            if opts.sync:
                tab_id = f"tab-{index}-{sync_slug}"
            else:
                tab_id = f"tab-{index}-{_slug(item.title)}-{digest}"
            tabs.append(
                (
                    tab_id,
                    render_inline_text(item.title),
                    item.badge,
                    item.selected,
                )
            )
            panels.append(item.content)
            icons.append(item.icon)
        sb.append(
            render_doc_tabs(
                tabs,
                panels,
                sync_key=opts.sync or "",
                variant="tabs",
                icons=icons,
            )
        )
