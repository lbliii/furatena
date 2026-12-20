"""Patitas markdown content adapter."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from patitas.errors import DirectiveContractError
from patitas.nodes import Document

from furatena.catalog.ast_store import document_to_json
from furatena.catalog.content_ir import content_ir_to_toc
from furatena.catalog.context import RenderContext
from furatena.catalog.exceptions import CatalogError, ContentParseError
from furatena.catalog.incremental import htmx_swap_hints, invalidation_regions
from furatena.catalog.models import ContentIR
from furatena.catalog.render import DocsRenderer
from furatena.catalog.sources.types import AdaptedContent, PageSource
from furatena.catalog.text import derive_body_text, derive_sections


class PatitasMarkdownAdapter:
    """Adapt Patitas markdown sources into normalized catalog content."""

    content_format = "patitas-markdown"

    def __init__(self, renderer: DocsRenderer | None = None) -> None:
        self._renderer = renderer or DocsRenderer()

    @property
    def renderer(self) -> DocsRenderer:
        return self._renderer

    def parse(self, body: str) -> tuple[object | None, ContentIR | None]:
        document, content_ir = self._renderer.parse(body)
        return document, content_ir

    def parse_incremental(
        self,
        body: str,
        previous: object | None,
        *,
        previous_body: str = "",
    ) -> tuple[object | None, ContentIR | None]:
        if not isinstance(previous, Document):
            return self.parse(body)
        document, content_ir = self._renderer.parse_incremental(
            body,
            previous,
            previous_source=previous_body,
        )
        return document, content_ir

    def invalidation_regions(self, old: object | None, new: object | None) -> set[str]:
        before = old if isinstance(old, Document) else None
        after = new if isinstance(new, Document) else None
        return set(invalidation_regions(before, after))

    def invalidation_hints(self, old: object | None, new: object | None) -> tuple[str, ...]:
        return htmx_swap_hints(frozenset(self.invalidation_regions(old, new)))

    def adapt(
        self,
        source: PageSource,
        *,
        stubs,
        render_markdown: Callable[..., str],
        get_backlinks: Callable[[str], list[dict[str, str]]],
        content_root: Path,
        include_stack: set[str] | None = None,
        include_depth: int = 0,
        document: object | None = None,
        mount: str | None = None,
        previous: Document | None = None,
        previous_body: str = "",
    ) -> AdaptedContent:
        stack = include_stack if include_stack is not None else set()
        ctx = RenderContext(
            content_root=content_root,
            source_rel=source.source_path,
            current_slug=source.slug,
            stubs=stubs,
            render_markdown=render_markdown,
            get_backlinks=get_backlinks,
            include_stack=stack,
            include_depth=include_depth,
        )
        try:
            if document is None and previous is not None:
                document = self._renderer.parse_edit(
                    source.body, previous, previous_source=previous_body
                )
            markup, content_ir, document = self._renderer.render(
                source.body,
                ctx,
                document=document if isinstance(document, Document) else None,
                source_mount=mount,
            )
        except DirectiveContractError as exc:
            if exc.directive_name not in {"steps", "tabs", "tab-set", "cards"}:
                raise
            message = str(exc).rstrip(".")
            raise ContentParseError(
                f"{source.source_path}: {message}. Correct the Markdown and rerun the content check.",
                path=source.source_path,
                operation="parse_compact_group",
            ) from exc
        except CatalogError:
            raise
        except ValueError as exc:
            # A worker can fail long after discovery. Preserve the offending
            # relative path when the registry reports the failed mount.
            raise ContentParseError(
                f"{source.source_path}: {str(exc).rstrip('.')}. Check the Markdown and rebuild the catalog.",
                path=source.source_path,
                slug=source.slug,
                mount=mount,
                operation="render_markdown",
            ) from exc

        toc = content_ir_to_toc(content_ir) if content_ir else ()
        body_text = derive_body_text(content_ir, document, source=source.body)
        sections = derive_sections(content_ir, document, source=source.body)
        ast_json = document_to_json(document) if document is not None else None
        return AdaptedContent(
            body_html=str(markup),
            content_ir=content_ir,
            toc=toc,
            body_text=body_text,
            sections=sections,
            native_ast=ast_json,
            native_document=document,
        )
