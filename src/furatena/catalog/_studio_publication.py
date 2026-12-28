"""Read-only evidence from an operator-selected Furatena site. No Studio credentials."""

from __future__ import annotations

import http.client
import json
import re
import time
from dataclasses import replace
from html import escape, unescape
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlsplit

from furatena.catalog.access import is_public_meta, is_public_node
from furatena.catalog.author_review import ReviewReceipt
from furatena.catalog.patitas_bridge import split_frontmatter

_LIMIT = 2_000_000
_SEARCH_LIMIT = 8_000_000


class MissingPage(ValueError):
    """An explicit HTTP 404, distinct from an unavailable reader."""


def _read(origin: str, path: str, media: str, deadline: float) -> str:
    """Use the configured HTTPS authority only. Never follow redirects or accept cookies."""
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError
    connection = http.client.HTTPSConnection(urlsplit(origin).netloc, timeout=min(remaining, 3))
    try:
        connection.request(
            "GET",
            path,
            headers={
                "Accept": "text/html" if media == "redirect" else media,
                "Cache-Control": "no-cache",
            },
        )
        response = connection.getresponse()
        if media == "redirect":
            if response.status not in (301, 302, 307, 308):
                raise ValueError
            return response.headers["Location"]
        if response.status == 404:
            raise MissingPage
        if response.status != 200 or response.headers.get_content_type() != media:
            raise ValueError
        limit = _SEARCH_LIMIT if path == "/search.json" and media == "application/json" else _LIMIT
        data = response.read(limit + 1)
        if len(data) > limit or time.monotonic() > deadline:
            raise ValueError
        return data.decode("utf-8")
    finally:
        connection.close()


def _identity(origin: str, deadline: float) -> dict[str, Any]:
    build = json.loads(_read(origin, "/meta.json", "application/json", deadline))["build"]
    content = build["content"]
    commit = content["resolved_ref"]
    if not isinstance(commit, str) or not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError
    if content["status"] == "embedded":
        # The image version alone does not identify its documentation.
        if (
            build["railway"]["build_commit"] != commit
            or build["railway"]["deployment_commit"] != commit
        ):
            raise ValueError
    elif not (
        content["status"] == "active"
        and content["generation"]
        and content["generation"] == content["selected_generation"]
        and content["activation_pending_restart"] is False
    ):
        raise ValueError
    return build


def _ready(
    origin: str, commit: str, before: dict[str, Any], deadline: float, *, retry_failed: bool = False
) -> str:
    ready = json.loads(_read(origin, "/readyz", "application/json", deadline))
    if ready["ok"] is not True:
        return "unavailable"
    content = before["content"]
    if content["status"] == "active":
        # A generation selected on disk need not be the one serving requests.
        checks = [
            check for check in ready["checks"] if check["id"] == "content:generation_identity"
        ]
        if len(checks) != 1 or checks[0]["ok"] is not True:
            return "unavailable"
        if checks[0]["lifecycle_state"] == "rollback":
            return "rollback"
        if checks[0]["lifecycle_state"] != "active" and not (
            retry_failed and checks[0]["lifecycle_state"] == "degraded"
        ):
            return "unavailable"
    if content["resolved_ref"] != commit:
        return "different_revision"
    return ""


def _check(origin: str, commit: str, path: str, body: str, markdown: str) -> str:
    deadline = time.monotonic() + 10
    before = _identity(origin, deadline)
    if problem := _ready(origin, commit, before, deadline):
        return problem
    html = _read(origin, path, "text/html", deadline)
    agent = _read(origin, path, "text/markdown", deadline)
    if before != _identity(origin, deadline):
        return "unavailable"
    return "verified" if agent == markdown and _article_matches(html, body) else "mismatch"


def _article_matches(html: str, body: str) -> bool:
    # Compare the complete rendered article, excluding navigation and backlinks.
    _, marker, article = html.partition(
        '<div class="docs-content chirp-theme-docs-layout__content">'
    )
    article = article.lstrip()
    # The standard reader moves an identical first heading into its hero.
    # Require its exact anchor and visible title before comparing the rest.
    if marker and not article.startswith(body):
        first = re.match(r'<h1 id="([^"]+)">([^<]*|<code>[^<]*</code>)</h1>', body)
        if not first:
            return False
        text = unescape(first[2].removeprefix("<code>").removesuffix("</code>"))
        hero = f'<h1 data-fura-part="article-title" class="fura-hero__title" id="{first[1]}">{escape(text)}</h1>'
        if hero not in html:
            return False
        body = body[first.end() :].lstrip()
    return bool(
        marker
        and body
        and article.startswith(body)
        and article[len(body) :].lstrip().startswith("</div>")
    )


def verify_publication(
    origin: str, receipt: ReviewReceipt, docs: Any, node: Any, source: str
) -> ReviewReceipt:
    """Augment a verified GitHub merge receipt without changing its merge or preview authority."""
    if not origin or not receipt.ok or not receipt.opened_remotely or not receipt.merged:
        return receipt
    if receipt.review_status != "approval_recorded":
        return replace(receipt, deployment_status="review_unverified")
    meta, text = split_frontmatter(source)
    if not (
        is_public_node(node)
        and meta.get("visibility") == "public"
        and meta.get("draft") is False
        and not meta.get("archived_at")
        and is_public_meta(meta)
    ):
        return replace(receipt, deployment_status="restricted")
    path = node.url
    if (
        not re.fullmatch(r"/(?:[A-Za-z0-9_-][A-Za-z0-9._-]*/)*", path)
        or node.body_md.strip() != text.strip()
        or node.layout != "doc"
    ):
        return replace(receipt, deployment_status="unavailable")
    body = str(docs._boost_doc_links(docs.body_html(node))).strip()
    if not body:
        return replace(receipt, deployment_status="unavailable")
    try:
        status = _check(origin, receipt.merge_commit, path, body, docs._node_markdown(node))
    except OSError, http.client.HTTPException, ValueError, KeyError, TypeError, RecursionError:
        status = "unavailable"
    return replace(
        receipt, deployment_status=status, live_url=origin + path if status == "verified" else ""
    )


class _Sidebar(HTMLParser):
    """Only count real sidebar links. A link in prose cannot satisfy navigation."""

    def __init__(self) -> None:
        super().__init__()
        self.inside = False
        self.links: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "aside" and values.get("id") == "docs-sidebar":
            self.inside = True
        if self.inside and tag == "a" and (href := values.get("href")):
            self.links.add(href)

    def handle_endtag(self, tag: str) -> None:
        if tag == "aside":
            self.inside = False


def verify_release(
    origin: str, receipt: ReviewReceipt, docs: Any, pages: list[Any]
) -> tuple[str, list[dict[str, str]]]:
    """One anonymous observation window for the entire approved group."""
    if not origin:
        return "unconfigured", []
    if not (
        receipt.ok
        and receipt.opened_remotely
        and receipt.merged
        and receipt.review_status == "approval_recorded"
    ):
        return "review_unverified", []
    return _compare_deployment(origin, receipt.merge_commit, docs, pages)


def _compare_deployment(
    origin: str, commit: str, docs: Any, pages: list[Any]
) -> tuple[str, list[dict[str, str]]]:
    """Compare public outputs with one commit. This check cannot grant review approval."""
    from furatena.catalog._studio_release_preview import rendered_page
    from furatena.catalog.export import _search_entry, markdown_page_alias
    from furatena.catalog.node_text import node_document
    from furatena.catalog.rewrites import is_doc_path, redirect_paths

    if not 1 <= len(pages) <= 20 or any(
        not is_public_node(p) or p.layout != "doc" or not is_doc_path(p.url) for p in pages
    ):
        return "restricted", []
    checks: list[dict[str, str]] = []
    deadline = time.monotonic() + 30
    try:
        before = _identity(origin, deadline)
        if problem := _ready(origin, commit, before, deadline):
            return problem, []
        index = json.loads(_read(origin, "/search.json", "application/json", deadline))["entries"]
        for page in pages:
            path = page.url
            stage = "article"
            try:
                node = rendered_page(page)
                body = str(docs._boost_doc_links(node.body_html)).strip()
                html = _read(origin, path, "text/html", deadline)
                if not _article_matches(html, body):
                    raise ValueError
                stage = "navigation"
                sidebar = _Sidebar()
                sidebar.feed(html)
                if path not in sidebar.links:
                    raise ValueError
                stage = "markdown"
                expected = docs._node_markdown(node)
                if _read(origin, path, "text/markdown", deadline) != expected:
                    raise ValueError
                stage = "agent"
                if _read(origin, markdown_page_alias(path), "text/markdown", deadline) != expected:
                    raise ValueError
                stage = "search"
                entry = _search_entry(
                    docs.catalog, node, node_document(node), "", docs.config.profiles
                )
                matches = [row for row in index if row["url"] in (path, origin + path)]
                if len(matches) != 1 or any(
                    matches[0].get(k) != entry.get(k)
                    for k in (
                        "title",
                        "description",
                        "snippet",
                        "sections",
                        "edition",
                        "lang",
                        "tags",
                    )
                ):
                    raise ValueError
                stage = "redirect"
                for alias in redirect_paths(node):
                    if _read(origin, alias, "redirect", deadline) not in (path, origin + path):
                        raise ValueError
                stage = "verified"
            except ValueError, OSError, http.client.HTTPException, KeyError, TypeError:
                pass
            checks.append({"url": path, "title": page.title, "status": stage})
        if before != _identity(origin, deadline) or _ready(origin, commit, before, deadline):
            return "unavailable", []
    except OSError, http.client.HTTPException, ValueError, KeyError, TypeError, RecursionError:
        return "unavailable", []
    if any(check["status"] != "verified" for check in checks):
        return "mismatch", checks
    for check in checks:
        check["live_url"] = origin + check["url"]
    return "verified", checks
