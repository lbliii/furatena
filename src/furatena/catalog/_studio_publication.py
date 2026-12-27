"""Read-only evidence from an operator-selected Furatena site. No Studio credentials."""

from __future__ import annotations

import http.client
import json
import re
import time
from dataclasses import replace
from typing import Any
from urllib.parse import urlsplit

from furatena.catalog.access import is_public_meta, is_public_node
from furatena.catalog.author_review import ReviewReceipt
from furatena.catalog.patitas_bridge import split_frontmatter

_LIMIT = 2_000_000


def _read(origin: str, path: str, media: str, deadline: float) -> str:
    """Use the configured HTTPS authority only. Never follow redirects or accept cookies."""
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError
    connection = http.client.HTTPSConnection(urlsplit(origin).netloc, timeout=min(remaining, 3))
    try:
        connection.request("GET", path, headers={"Accept": media, "Cache-Control": "no-cache"})
        response = connection.getresponse()
        if response.status != 200 or response.headers.get_content_type() != media:
            raise ValueError
        data = response.read(_LIMIT + 1)
        if len(data) > _LIMIT or time.monotonic() > deadline:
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


def _check(origin: str, commit: str, path: str, body: str, markdown: str) -> str:
    deadline = time.monotonic() + 10
    before = _identity(origin, deadline)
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
        if checks[0]["lifecycle_state"] != "active":
            return "unavailable"
    if content["resolved_ref"] != commit:
        return "different_revision"
    html = _read(origin, path, "text/html", deadline)
    agent = _read(origin, path, "text/markdown", deadline)
    if before != _identity(origin, deadline):
        return "unavailable"
    # Compare the complete rendered article, excluding navigation and backlinks.
    _, marker, article = html.partition(
        '<div class="docs-content chirp-theme-docs-layout__content">'
    )
    article = article.lstrip()
    if not (
        marker
        and article.startswith(body)
        and article[len(body) :].lstrip().startswith("</div>")
        and agent == markdown
    ):
        return "mismatch"
    return "verified"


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
