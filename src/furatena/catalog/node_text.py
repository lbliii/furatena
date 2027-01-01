"""Plain text, excerpts, and descriptions for catalog nodes.

Each function uses the node's stored AST when it has one and parses the body
otherwise, so callers never need to know which form a node carries.
"""

from __future__ import annotations

import threading
from collections import OrderedDict

from patitas import extract_excerpt, extract_meta_description, render_llm
from patitas.nodes import Document

from furatena.catalog.ast_store import document_from_json
from furatena.catalog.models import DocNode
from furatena.catalog.render import DocsRenderer
from furatena.catalog.text import search_text

# Pages without a resident or stored AST reparse their Markdown on every text
# extraction. Search, llms-full and chunk export each do this once per page in
# one build, so keep the parsed document for the most recent bodies.
_PARSED_BODIES: OrderedDict[str, Document] = OrderedDict()
_PARSED_BODIES_LIMIT = 4096
_PARSED_BODIES_LOCK = threading.Lock()


def _parse_body(body: str) -> Document:
    with _PARSED_BODIES_LOCK:
        cached = _PARSED_BODIES.get(body)
        if cached is not None:
            _PARSED_BODIES.move_to_end(body)
            return cached

    # Parse outside the lock so other threads can still read cached documents.
    doc, _ = DocsRenderer().parse(body)
    with _PARSED_BODIES_LOCK:
        cached = _PARSED_BODIES.get(body)
        if cached is not None:
            _PARSED_BODIES.move_to_end(body)
            return cached
        if len(_PARSED_BODIES) >= _PARSED_BODIES_LIMIT:
            _PARSED_BODIES.popitem(last=False)
        _PARSED_BODIES[body] = doc
    return doc


def document_for_node(
    node: DocNode,
    documents: dict[str, Document] | None = None,
) -> Document | None:
    """Resolve a Patitas document for a catalog node."""

    if documents is not None:
        cached = documents.get(node.node_id) or documents.get(node.slug)
        if isinstance(cached, Document):
            return cached
    if isinstance(node, DocNode) and isinstance(node._ast_payload, Document):
        return node._ast_payload
    if raw := node.ast_json:
        try:
            return document_from_json(raw)
        except KeyError, TypeError, ValueError:
            return None
    return None


def plain_text(node: DocNode, document: Document | None = None, *, source: str = "") -> str:
    """Extract searchable plain text from a node via Patitas ``extract_text``."""
    doc, body = _document_and_source(node, document, source)
    if doc is None:
        return (node.description or "").strip()
    return search_text(doc, body).strip()


def excerpt_text(
    node: DocNode,
    document: Document | None = None,
    *,
    source: str = "",
    max_chars: int = 750,
) -> str:
    """Return a structurally correct excerpt using Patitas ``extract_excerpt``."""

    doc, body = _document_and_source(node, document, source)
    if doc is None:
        return (node.description or body[:max_chars]).strip()
    return extract_excerpt(doc, source=body, max_chars=max_chars).strip()


def meta_description(
    node: DocNode,
    document: Document | None = None,
    *,
    source: str = "",
    max_chars: int = 160,
) -> str:
    """Return a short description using Patitas ``extract_meta_description``."""

    doc, body = _document_and_source(node, document, source)
    if doc is None:
        return (node.description or "").strip()
    return extract_meta_description(doc, source=body, max_chars=max_chars).strip()


def llm_text(
    node: DocNode,
    document: Document | None = None,
    *,
    source: str = "",
) -> str:
    """Render LLM-safe corpus text via Patitas ``render_llm``."""

    doc, body = _document_and_source(
        node, document if isinstance(document, Document) else None, source
    )
    if doc is None:
        return body.strip()
    return render_llm(doc, source=body).strip()


def node_document(node: DocNode, documents: dict[str, Document] | None = None) -> Document | None:
    """Return the node's cached or stored AST, parsing its body when it has neither."""
    return _document_and_source(node, None, "", documents)[0]


def _document_and_source(
    node: DocNode,
    document: Document | None,
    source: str,
    documents: dict[str, Document] | None = None,
) -> tuple[Document | None, str]:
    """Return the node's document and source, parsing the source when no AST is available."""
    doc = document or document_for_node(node, documents)
    body = source or node.body_md
    if doc is None and body:
        doc = _parse_body(body)
    return doc, body
