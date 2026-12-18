"""Render-time context for Patitas directive handlers."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from furatena.catalog.models import DocNode


@dataclass
class NodeStub:
    """Lightweight page record available before full HTML render."""

    slug: str
    url: str
    title: str
    description: str
    weight: int
    page_type: str = "page"
    section: bool = False
    icon: str = ""
    public: bool = True

    @classmethod
    def from_node(cls, node: DocNode) -> NodeStub:
        from furatena.catalog.access import is_public_node

        return cls(
            node.slug,
            node.url,
            node.title,
            node.description,
            node.weight,
            page_type=str(node.meta.get("type") or node.layout),
            section=node.section_root
            or node.meta.get("element_type") == "index"
            or Path(node.source_path).name == "__init__.py",
            icon=str(node.meta.get("icon") or ""),
            public=is_public_node(node),
        )


@dataclass
class RenderContext:
    """Context passed to directive handlers during markdown render."""

    content_root: Path
    source_rel: str
    current_slug: str
    stubs: dict[str, NodeStub]
    render_markdown: Callable[[str, str, str, set[str], int], str]
    get_backlinks: Callable[[str], list[dict[str, str]]]
    include_stack: set[str] = field(default_factory=set)
    include_depth: int = 0


_render_ctx: ContextVar[RenderContext | None] = ContextVar("chirp_docs_render_ctx", default=None)


def set_render_context(ctx: RenderContext) -> ContextVar.Token:
    return _render_ctx.set(ctx)


def reset_render_context(token: ContextVar.Token) -> None:
    _render_ctx.reset(token)


def get_render_context() -> RenderContext | None:
    return _render_ctx.get()


def get_stub(slug: str) -> NodeStub | None:
    ctx = get_render_context()
    if ctx is None:
        return None
    return ctx.stubs.get(slug.strip("/"))


def select_children(parent_slug: str, stubs: Iterable[NodeStub], include: str) -> list[NodeStub]:
    """Select public direct children in the same order on every surface."""
    parent = parent_slug.strip("/")
    children = [
        stub
        for stub in stubs
        if stub.public
        and stub.slug
        and stub.slug.rpartition("/")[0] == parent
        and not (include == "pages" and stub.section)
        and not (include == "sections" and not stub.section)
    ]
    return sorted(children, key=lambda s: (s.weight, s.title, s.slug))


def catalog_children(node: DocNode, catalog, include: str) -> list[NodeStub]:
    stubs = (
        NodeStub.from_node(child)
        for child in catalog.nodes
        if child.mount == node.mount
        and child.edition == node.edition
        and child.lang == node.lang
        and child.slug.rpartition("/")[0] == node.slug
    )
    return select_children(node.slug, stubs, include)


def child_stubs(parent_slug: str, include: str = "all") -> list[NodeStub]:
    ctx = get_render_context()
    return select_children(parent_slug, ctx.stubs.values(), include) if ctx else []
