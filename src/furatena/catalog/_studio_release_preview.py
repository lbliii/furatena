"""Render one route of an authorized release through an isolated public site."""

from __future__ import annotations

import asyncio
import tempfile
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

from furatena.catalog.node_text import node_document
from furatena.catalog.public_projection import _clone_docs_runtime, _clone_public_catalog
from furatena.catalog.render import DocsRenderer
from furatena.catalog.safe_html import sanitize_rendered_html
from furatena.catalog.static_export import _ExportClient

if TYPE_CHECKING:
    from furatena.catalog.docs_app import DocsApp
    from furatena.catalog.models import DocNode

_UNAVAILABLE = "This page is unavailable in the proposed release."


def preview(app: DocsApp, pages: list[DocNode], path: str) -> dict[str, str | list[str]]:
    """Use only server-reviewed plans. Never dispatch an arbitrary path or publish a file."""
    if not pages or not path.startswith("/") or path.startswith("//") or "?" in path:
        raise ValueError(_UNAVAILABLE)
    renderer = DocsRenderer()
    replacements = {}
    for page in pages:
        doc = node_document(page)
        if doc is None:
            raise ValueError(_UNAVAILABLE)
        markup = renderer.render_document(doc, source=page.body_md)
        replacements[page.node_id] = replace(
            page, ast_json=doc, body_html=sanitize_rendered_html(str(markup))
        )
    with tempfile.TemporaryDirectory(prefix="fura-release-") as temp:
        root = Path(temp)
        site = _clone_public_catalog(app.catalog, root / "source", replacements=replacements)
        routes = {n.url: n for n in site.nodes}
        target = routes.get(path)
        if target is None or replacements.keys() - {n.node_id for n in site.nodes}:
            raise ValueError(_UNAVAILABLE)
        runtime = _clone_docs_runtime(app, site, root)
        response = asyncio.run(_ExportClient(runtime.app).get(target.url))
        if response.status != 200:
            raise ValueError(_UNAVAILABLE)
        return {
            "html": response.text,
            "title": target.title,
            "url": target.url,
            "paths": list(routes),
        }
