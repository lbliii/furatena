"""Opt-in public reader tools. Never expose author tools or adopt caller permissions."""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Any

from chirp.http.response import Response
from milo.commands import CLI
from milo.mcp_http import MCPASGIApp

from furatena.catalog.access import AccessPermission, AccessSubject, is_public_node
from furatena.catalog.author_store import source_revision
from furatena.catalog.search_experience import search_answer_for

if TYPE_CHECKING:
    from chirp.http.request import Request

    from furatena.catalog.docs_app import DocsApp


def _readable(app: DocsApp, node: Any) -> bool:
    return is_public_node(node) and all(
        app.catalog.can_access_node(node, AccessSubject.anonymous(), permission=permission)
        for permission in (
            AccessPermission.SEARCH,
            AccessPermission.READ,
            AccessPermission.EXPORT,
            AccessPermission.RETRIEVE,
        )
    )


def _revision(app: DocsApp, node: Any) -> str:
    return source_revision(json.dumps([node.node_id, node.url, app._node_markdown(node)]))


def public_answer(app: DocsApp, question: str, edition: str) -> dict[str, str]:
    """Use the reader's ranked passages and abstain when the edition or evidence is absent."""
    missing = {"status": "unanswered"}
    if (
        not 3 <= len(question) <= 180
        or not question.isprintable()
        or not re.fullmatch(r"[\w.\-]{1,64}", edition)
    ):
        return missing
    app._ensure_catalog()
    if app._search_edition(edition) != edition:
        return missing
    user = AccessSubject.anonymous()
    with app.catalog.use_edition(edition):
        hits = app._search_hits(question, limit=6, channel=edition, subject=user)
        hits = [hit for hit in hits if hit.node.edition == edition and _readable(app, hit.node)]
        answer = search_answer_for(app.catalog, hits, question, channel=edition, subject=user)
        if not answer or not answer.answered:
            return missing
        candidates = [hit.node for hit in hits if hit.node.url == answer.page]
        if len(candidates) != 1:
            return missing
        node = candidates[0]
        return {
            "status": "answered",
            "passage": answer.text,
            "title": answer.title,
            "url": answer.url,
            "edition": node.edition,
            "node_id": node.node_id,
            "revision": _revision(app, node),
        }


def reader_transport(app: DocsApp) -> MCPASGIApp:
    if app._is_author_mode() or app.preview_environment is not None:
        raise ValueError("Enable reader tools only on a public documentation site.")
    cli = CLI(name="documentation", description="Read public documentation and check citations.")

    @cli.command(
        "ask_docs",
        description="Ask an English question about one edition. Returns a cited passage or abstains.",
        annotations={"readOnlyHint": True},
    )
    def ask_docs(question: str, edition: str = "") -> dict:
        return public_answer(app, question, edition or app.catalog.active_channel)

    @cli.command(
        "read_citation",
        description="Read the public Markdown for an unchanged ask_docs citation. Pass its node_id and revision.",
        annotations={"readOnlyHint": True},
    )
    def read_citation(node_id: str, revision: str) -> dict:
        missing = {"status": "unavailable"}
        if (
            len(node_id) > 1024
            or node_id.count(":") != 2
            or not re.fullmatch("sha256:[0-9a-f]{64}", revision)
        ):
            return missing
        app._ensure_catalog()
        mount, edition, _ = node_id.split(":")
        if not app.catalog.has_edition(mount, edition):
            return missing
        with app.catalog.use_edition(edition):
            node = app.catalog.get_by_node_id(node_id)
            if (
                not node
                or node.node_id != node_id
                or not _readable(app, node)
                or _revision(app, node) != revision
            ):
                return missing
            markdown = app._node_markdown(node)
            if len(markdown.encode()) > 512 * 1024:
                return missing
            return {
                "status": "current",
                "edition": node.edition,
                "url": node.url,
                "revision": revision,
                "markdown": markdown,
            }

    return MCPASGIApp(cli, path="/mcp/docs", max_request_bytes=16384)


async def respond(transport: MCPASGIApp, request: Request) -> Response:
    """Relay a bounded, stateless Milo response through the existing Chirp stack."""
    data = await request.body()
    if len(data) > 16384:
        return Response("Request too large", status=413, content_type="text/plain").with_header(
            "Cache-Control", "no-store"
        )
    status = 500
    headers: dict[str, str] = {}
    body = bytearray()

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": data, "more_body": False}

    async def send(event: dict[str, Any]) -> None:
        nonlocal status
        if event["type"] == "http.response.start":
            status = event["status"]
            headers.update(
                (key.decode().lower(), value.decode("latin-1")) for key, value in event["headers"]
            )
        else:
            body.extend(event.get("body", b""))

    await transport(
        {
            "type": "http",
            "method": "POST",
            "path": request.path,
            "headers": request.headers.raw,
            "server": request.server,
            "client": request.client,
        },
        receive,
        send,
    )
    return Response(
        bytes(body), status=status, content_type=headers.get("content-type", "application/json")
    ).with_header("Cache-Control", "private, no-store")
