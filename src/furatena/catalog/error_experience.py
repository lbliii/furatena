"""Error page context and path-aware recovery helpers."""

from __future__ import annotations

import json
import re
from contextvars import ContextVar
from typing import TYPE_CHECKING, Any

from furatena.catalog.access import AccessPermission, accessible_nodes
from furatena.catalog.brand import SYSTEM_PAGES, SystemPage
from furatena.catalog.edition_lifecycle import DEFAULT_RETRIEVAL_STATUSES
from furatena.catalog.search_experience import hybrid_search_hits
from furatena.catalog.semantic import HybridHit

if TYPE_CHECKING:
    from chirp import Request

    from furatena.catalog.docs_app import DocsApp

_PATH_TOKEN_RE = re.compile(r"[-_/]+")

_ERROR_COPY: dict[int, dict[str, str]] = {
    401: {
        "error_title": "401 — Sign in required",
        "error_headline": "Sign in required",
        "error_lead": "Sign in to continue to this page.",
    },
    410: {
        "error_title": "410 — Page retired",
        "error_headline": "Page retired",
        "error_lead": "This page is no longer available. Browse the current documentation.",
    },
    503: {
        "error_title": "503 — Temporarily unavailable",
        "error_headline": "Temporarily unavailable",
        "error_lead": "Please try again in a few minutes.",
    },
    403: {
        "error_title": "403 — Forbidden",
        "error_headline": "Access denied",
        "error_lead": "You don't have permission to view this resource.",
    },
    404: {
        "error_title": "404 — Page not found",
        "error_headline": "Page not found",
        "error_lead": "Check the address or use one of the links below.",
    },
    405: {
        "error_title": "405 — Method not allowed",
        "error_headline": "Method not allowed",
        "error_lead": "This URL doesn't accept that HTTP method.",
    },
    413: {
        "error_title": "413 — Payload too large",
        "error_headline": "Request too large",
        "error_lead": "The request body exceeds the configured size limit.",
    },
    500: {
        "error_title": "500 — Something went wrong",
        "error_headline": "Something went wrong",
        "error_lead": "The server hit an unexpected error.",
    },
}

_RECOVERY_LINKS: tuple[dict[str, str], ...] = (
    {"label": "Home", "href": "/"},
    {"label": "Documentation", "href": "/docs/"},
    {"label": "Search", "href": "/search"},
    {"label": "Portal", "href": "/portal/"},
)

# Only the exporter sets this while requesting the host's path-independent fallback.
static_error_page = ContextVar[tuple[str, frozenset[str]] | None]("static_error_page", default=None)

_SEARCH_STATUSES = frozenset({404})


def guess_search_query(path: str) -> str:
    """Turn a missing path into a catalog search query."""
    cleaned = path.strip("/")
    if not cleaned:
        return ""
    tokens = [part for part in _PATH_TOKEN_RE.split(cleaned) if part]
    if not tokens:
        return ""
    if len(tokens) >= 2:
        return " ".join(tokens[-2:])
    return tokens[-1]


def error_detail_message(exc: Exception | None, *, status: int) -> str:
    if exc is not None:
        detail = getattr(exc, "detail", "") or str(exc)
        detail = detail.strip()
        generic = {str(status), "Not Found", "Forbidden", "Method Not Allowed", "Payload Too Large"}
        if detail and detail not in generic and not detail.startswith(f"{status}:"):
            return detail
    return _ERROR_COPY.get(status, _ERROR_COPY[404])["error_lead"]


def error_allowed_methods(exc: Exception | None) -> tuple[str, ...]:
    """Parse ``Allow`` response header from a 405 exception."""
    if exc is None:
        return ()
    headers = getattr(exc, "headers", ())
    for name, value in headers:
        if str(name).lower() == "allow":
            return tuple(part.strip() for part in str(value).split(",") if part.strip())
    return ()


def split_recovery_hits(
    hits: tuple[HybridHit, ...] | list[HybridHit],
) -> tuple[tuple[HybridHit, ...], tuple[HybridHit, ...]]:
    """Split hybrid hits into keyword and semantic-only suggestion groups."""
    keyword: list[HybridHit] = []
    semantic: list[HybridHit] = []
    seen: set[str] = set()
    for hit in hits:
        if hit.node.node_id in seen:
            continue
        if hit.keyword_score > 0:
            keyword.append(hit)
            seen.add(hit.node.node_id)
        elif hit.semantic_score > 0:
            semantic.append(hit)
            seen.add(hit.node.node_id)
    return tuple(keyword), tuple(semantic)


def recovery_hits_for_query(
    app: DocsApp, query: str, *, limit: int = 6
) -> tuple[tuple[HybridHit, ...], tuple[HybridHit, ...]]:
    """Keyword + semantic recovery hits for a free-text or path-derived query."""
    if not query:
        return (), ()
    result = hybrid_search_hits(
        app.catalog,
        app.embedding_index,
        query,
        limit=limit,
        lang=app.config.i18n.default_language if app.config.i18n.enabled else None,
    )
    return split_recovery_hits(result.hits)


def _public_graph(app: DocsApp, routes: frozenset[str] | None = None):
    """Intersect both ends of real links with the public search and export audiences."""
    catalog = app.catalog
    searchable = accessible_nodes(
        catalog, catalog.all_doc_nodes(), permission=AccessPermission.SEARCH
    )
    nodes = {
        node.node_id: node
        for node in accessible_nodes(catalog, searchable, permission=AccessPermission.EXPORT)
        if catalog.edition_status_for(node.mount, node.edition) in DEFAULT_RETRIEVAL_STATUSES
        and (routes is None or catalog.scoped_url(node.url).rstrip("/") + "/" in routes)
    }
    edges = (
        (edge["source"], edge["target"], edge["kind"])
        for edge in catalog.graph_edges()
        if edge["kind"] in {"link", "parent"}
        and edge["source"] != edge["target"]
        and edge["source"] in nodes
        and edge["target"] in nodes
    )
    return nodes, edges


def _static_connections(app: DocsApp, routes: frozenset[str]) -> str:
    # IDs and compact index pairs only. Never download catalog bodies to recover a URL.
    nodes, edges = _public_graph(app, routes)
    ids = sorted(nodes)
    positions = {key: i for i, key in enumerate(ids)}
    pairs = sorted({(positions[a], positions[b], int(kind == "parent")) for a, b, kind in edges})
    return json.dumps([ids, pairs], separators=(",", ":"))


def recovery_connections(app: DocsApp, hits: tuple[HybridHit, ...]) -> list[dict[str, str]]:
    if not hits:
        return []
    root = hits[0].node
    nodes, edges = _public_graph(app)
    related: dict[str, str] = {}
    for source, target, kind in edges:
        if root.node_id == source:
            related.setdefault(target, "Parent page" if kind == "parent" else "Links to")
        elif root.node_id == target:
            related.setdefault(source, "Child page" if kind == "parent" else "Linked from")
    return [
        {
            "href": app.catalog.scoped_url(nodes[key].url),
            "title": nodes[key].title,
            "relation": relation,
        }
        for key, relation in related.items()
        if nodes[key].lang == root.lang and nodes[key].edition == root.edition
    ][:6]


def build_error_context(
    app: DocsApp,
    request: Request | None,
    *,
    status: int,
    exc: Exception | None = None,
) -> dict[str, Any]:
    """Template context for HTML error pages."""
    host = static_error_page.get() if status == 404 else None
    name, routes = host if host else (str(status), None)
    if name.isdecimal():
        status = int(name)
    copy = _ERROR_COPY.get(status, _ERROR_COPY[404])
    if name in {"offline", "archived"}:
        copy = {
            "error_title": SYSTEM_PAGES[name],
            "error_headline": SYSTEM_PAGES[name],
            "error_lead": (
                "Reconnect and try again."
                if name == "offline"
                else "Visit the current documentation for the latest guidance."
            ),
        }
    design = app.render_context.system_page(name) or SystemPage()
    path = request.path if request is not None else "/"
    links = _RECOVERY_LINKS
    if routes is not None:
        path = ""
        exc = None
        links = tuple(
            {"label": link["label"], "href": href}
            for link in _RECOVERY_LINKS
            if (href := link["href"].rstrip("/") + "/") in routes
        )
    if design.href:
        href = design.href.rstrip("/") + "/"
        if routes is None or href in routes:
            links = (
                {"label": design.action, "href": href},
                *(link for link in links if link["href"].rstrip("/") != href.rstrip("/")),
            )
    query = guess_search_query(path) if status in _SEARCH_STATUSES else ""
    keyword_hits, semantic_hits = recovery_hits_for_query(app, query) if query else ((), ())

    static_search = name == "404" and routes is not None and "/search/" in routes
    ctx: dict[str, Any] = {
        **app._shell_context(request=request),
        "error_status": status if name.isdecimal() else name.capitalize(),
        "error_title": copy["error_title"],
        "error_headline": design.headline or copy["error_headline"],
        "error_image": design.src,
        "error_alt": design.alt,
        "error_static_search": static_search,
        "error_graph": _static_connections(app, routes) if static_search and routes else "",
        "connections": recovery_connections(app, keyword_hits or semantic_hits),
        "error_lead": copy["error_lead"],
        "error_message": design.body
        or (copy["error_lead"] if host else error_detail_message(exc, status=status)),
        "error_path": path,
        "error_query": query,
        "error_keyword_hits": keyword_hits,
        "error_semantic_hits": semantic_hits,
        "error_suggestions": keyword_hits + semantic_hits,
        "hits": keyword_hits,
        "semantic_hits": semantic_hits,
        "error_allowed_methods": error_allowed_methods(exc),
        "error_recovery_links": links,
        "error_show_search": routes is None and status in _SEARCH_STATUSES,
        "app_surface": "page",
        "app_page_cls": f"chirp-theme-page fura-error-page fura-error-page--{name}",
        "node": None,
    }
    if routes is not None:
        ctx["canonical_url"] = ""
        ctx["breadcrumb_items"] = []
        ctx["search_enabled"] = "/search/" in routes
        if not ctx.get("navigation_explicit") and "/portal/" not in routes:
            ctx["minimal_home"] = True
    elif request is not None:
        ctx["canonical_url"] = app._site_base(request) + path
    return ctx
