"""Markdown rendering with Furatena native Patitas directives."""

from __future__ import annotations

from typing import TYPE_CHECKING

from kida.template import Markup

from furatena.catalog.code_blocks import wrap_doc_html
from furatena.catalog.content_ir import extract_content_ir, with_rendered_headings
from furatena.catalog.context import RenderContext, reset_render_context, set_render_context
from furatena.catalog.directives.html import rewrite_doc_links
from furatena.catalog.directives.registry import create_directive_registry
from furatena.catalog.directives.steps import step_anchors
from furatena.catalog.models import ContentIR
from furatena.catalog.references.context import (
    ReferenceContext,
    reset_reference_context,
    set_reference_context,
)
from furatena.catalog.rewrites import RewriteTable, get_rewrite_table, set_rewrite_table
from furatena.catalog.roles.registry import create_role_registry

if TYPE_CHECKING:
    from patitas.directives.registry import DirectiveRegistry
    from patitas.nodes import Document


class DocsRenderer:
    """Render doc markdown to Furatena HTML at catalog index time."""

    def __init__(self, rewrite_table: RewriteTable | None = None) -> None:
        from patitas import Markdown

        self.rewrite_table = rewrite_table or get_rewrite_table()
        self._directive_registry = create_directive_registry()
        self._role_registry = create_role_registry()
        self._md = Markdown(
            plugins=["all"],
            highlight=True,
            directive_registry=self._directive_registry,
            role_registry=self._role_registry,
        )
        self._reference_catalog = None
        self._inventory_store = None

    def attach_reference_context(self, *, catalog=None, inventory_store=None) -> None:
        self._reference_catalog = catalog
        self._inventory_store = inventory_store

    @property
    def directive_registry(self) -> DirectiveRegistry:
        return self._directive_registry

    def _parse_document(self, source: str) -> Document:
        # Patitas' heading-only fast path treats a trailing {#id} as title text.
        # Use block parsing for these headings, preserving all source offsets.
        if source.startswith("#") and "{#" in source and "\n\n" not in source:
            source += "\n\n"
        return self._md.parse(source)

    def parse(self, source: str) -> tuple[Document, ContentIR]:
        """Parse markdown into a Patitas document and structured content IR."""
        document = self._parse_document(source)
        return document, extract_content_ir(document)

    def parse_incremental(
        self,
        source: str,
        previous: Document | None,
        *,
        previous_source: str = "",
    ) -> tuple[Document, ContentIR]:
        """Reparse a Markdown edit and extract current links, headings and directives."""
        document = self.parse_edit(source, previous, previous_source=previous_source)
        return document, extract_content_ir(document)

    def parse_edit(
        self, source: str, previous: Document | None, *, previous_source: str
    ) -> Document:
        """Describe a single replacement in Python character offsets to Patitas."""
        if (
            previous is None
            or not previous_source
            or previous.location.end_offset != len(previous_source)
            or (source.startswith("#") and "{#" in source and "\n\n" not in source)
        ):
            return self._parse_document(source)

        # Coalesce disjoint changes. Patitas checks boundaries and parser
        # provenance, including trees restored from a frozen sidecar.
        limit = min(len(previous_source), len(source))
        start = 0
        while start < limit and previous_source[start] == source[start]:
            start += 1
        suffix = 0
        while suffix < limit - start and previous_source[-1 - suffix] == source[-1 - suffix]:
            suffix += 1
        return self._md.parse_incremental(
            source, previous, start, len(previous_source) - suffix, len(source) - start - suffix
        )

    def render_document(self, document: Document, *, source: str = "") -> Markup:
        """Render a parsed Patitas document to HTML."""
        markup, _ = self._render_with_ir(document, source=source)
        return markup

    def _render_with_ir(self, document: Document, *, source: str) -> tuple[Markup, ContentIR]:
        from patitas.renderers.html import HtmlRenderer

        renderer = HtmlRenderer(
            source=source,
            highlight=True,
            directive_registry=self._directive_registry,
            role_registry=self._role_registry,
        )
        content_ir = extract_content_ir(document)
        # Steps can precede a heading with the same name. Preserve the heading
        # URL and only disambiguate generated step markers.
        used = {heading.anchor for heading in content_ir.headings}
        with set_rewrite_table(self.rewrite_table), step_anchors.set(used):
            html = rewrite_doc_links(renderer.render(document))
        return Markup(wrap_doc_html(html)), with_rendered_headings(
            content_ir, renderer.get_headings()
        )

    def render(
        self,
        source: str,
        ctx: RenderContext,
        *,
        document: Document | None = None,
        source_mount: str | None = None,
    ) -> tuple[Markup, ContentIR, Document]:
        token = set_render_context(ctx)
        ref_token = set_reference_context(
            ReferenceContext(
                catalog=getattr(self, "_reference_catalog", None),
                inventory_store=getattr(self, "_inventory_store", None),
                source_mount=source_mount,
            )
        )
        try:
            if document is None:
                document = self._parse_document(source)
            markup, content_ir = self._render_with_ir(document, source=source)
            return markup, content_ir, document
        finally:
            reset_reference_context(ref_token)
            reset_render_context(token)
