"""Release actions for a single operator-configured managed reader.

The browser can confirm a server-selected transition. It cannot supply an origin,
credential, Git ref, active generation or rollback target.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import sqlite3
import time
from html import unescape
from typing import Any
from urllib.parse import urlencode, urlsplit

from furatena.catalog import _studio_publication as live
from furatena.catalog.author_github import GitHubReviewTransport
from furatena.catalog.author_review import ReviewReceipt
from furatena.catalog.content_refresh import ContentRefreshRequest


class DeliveryError(Exception):
    """Only safe, actionable text crosses the Studio boundary."""


def _operate(
    transport: GitHubReviewTransport, operation: str, payload: dict[str, object]
) -> dict[str, Any]:
    """Send the operator credential only to the two fixed HTTPS control paths."""
    if operation not in ("refresh", "rollback") or not transport.delivery_token:
        raise PermissionError
    conn = http.client.HTTPSConnection(urlsplit(transport.live_origin).netloc, timeout=45)
    try:
        conn.request(
            "POST",
            "/_fura/content/" + operation,
            body=json.dumps(payload),
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer " + transport.delivery_token,
            },
        )
        response = conn.getresponse()
        if response.status == 409:
            raise DeliveryError(
                "The site rejected this change. Check release status before retrying."
            )
        if (
            response.status != (202 if operation == "refresh" else 200)
            or response.headers.get_content_type() != "application/json"
        ):
            raise ValueError
        raw = response.read(65537)
        if len(raw) > 65536:
            raise ValueError
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise ValueError
        return result
    finally:
        conn.close()


def scope(transport: GitHubReviewTransport, owner: str) -> str:
    return transport._sign("delivery", owner, transport.live_origin, transport.prefix)


def install(db: sqlite3.Connection) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS deliveries (
        scope TEXT, selection TEXT, target TEXT, previous_commit TEXT, previous_generation TEXT, source_base TEXT, proof TEXT, paths TEXT, pull INTEGER,
        created INTEGER, PRIMARY KEY(scope,selection,target))""")
    db.execute("""CREATE TABLE IF NOT EXISTS delivery_bases (
        scope TEXT PRIMARY KEY, revision TEXT)""")
    db.execute("DELETE FROM deliveries WHERE created <= ?", (time.time() - 7 * 86400,))


def source_base(db: sqlite3.Connection, transport: GitHubReviewTransport, owner: str) -> str:
    row = db.execute(
        "SELECT revision FROM delivery_bases WHERE scope=?", (scope(transport, owner),)
    ).fetchone()
    return row[0] if row else transport.base


def _state(origin: str) -> dict[str, Any]:
    deadline = time.monotonic() + 10
    state = json.loads(live._read(origin, "/_fura/content/status", "application/json", deadline))
    if not isinstance(state, dict) or not state.get("configured"):
        raise ValueError
    if state.get("conditional_rollback") is not True or state.get("refresh_on_start") is not False:
        raise DeliveryError(
            "Use a reader with conditional rollback and disable automatic startup refresh before publishing."
        )
    return state


def _confirmed(fields: dict[str, str], ticket: str) -> None:
    if fields.get("confirmed") != "1" or fields.get("receipt") != ticket:
        raise DeliveryError("Release status changed. Check again before confirming.")


def _evidence(
    origin: str, commit: str, generation: str, paths: list[str], *, restored: bool
) -> str:
    """Keep fingerprints of the public search entries, articles and Markdown, never plaintext."""
    deadline = time.monotonic() + 30
    before = live._identity(origin, deadline)
    if (
        before["content"]["generation"] != generation
        or before["content"]["resolved_ref"] != commit
        or live._ready(origin, commit, before, deadline, retry_failed=not restored)
        != ("rollback" if restored else "")
    ):
        raise ValueError
    entries = json.loads(live._read(origin, "/search.json", "application/json", deadline))[
        "entries"
    ]
    evidence = []
    for path in paths:
        rows = [e for e in entries if e["url"] in (path, origin + path)]
        evidence.append(json.dumps(rows, sort_keys=True))
        for media in ("text/html", "text/markdown"):
            try:
                text = live._read(origin, path, media, deadline)
                if media == "text/html":
                    marker = '<div class="docs-content chirp-theme-docs-layout__content">'
                    text = text.split(marker, 1)[1].split("</article>", 1)[0].strip()
                evidence.append(hashlib.sha256(text.encode()).hexdigest())
            except live.MissingPage:
                if rows:
                    raise ValueError from None
                evidence.append("absent")
    if live._identity(origin, deadline) != before:
        raise ValueError
    return hashlib.sha256(json.dumps(evidence).encode()).hexdigest()


def recovery_status(
    db: sqlite3.Connection,
    transport: GitHubReviewTransport,
    owner: str,
    values: dict[str, str],
    fields: dict[str, str],
) -> dict[str, Any]:
    """Allow recovery even if the local draft has changed or GitHub is unavailable."""
    namespace = scope(transport, owner)
    row = db.execute(
        """SELECT d.selection,d.target,d.previous_commit,d.previous_generation,d.proof,d.paths,d.pull
        FROM deliveries d JOIN review_sets r ON d.selection=r.id
        WHERE d.scope=? AND r.owner=? AND r.selection=? AND r.submitted=1
        ORDER BY d.rowid DESC LIMIT 1""",
        (namespace, owner, json.dumps(values, sort_keys=True)),
    ).fetchone()
    if not row:
        raise DeliveryError("This review has no deployment to restore. Check release history.")
    key, target, old, backup, proof, paths, pull = row
    origin = transport.live_origin
    state = _state(origin)
    active = state["active_generation"]
    current = state["receipt"]["resolved_ref"]
    details: dict[str, Any] = {
        "origin": origin,
        "repository": transport.target.repository,
        "pull_number": pull,
        "merged": True,
        "state": "closed",
        "deployment_status": "recoverable",
        "recovery": True,
    }
    if (
        state["rollback_hold"]
        and active == backup
        and current == old
        and fields["release"] == "recovery"
    ):
        try:
            same = _evidence(origin, old, backup, json.loads(paths), restored=True) == proof
        except ValueError:
            same = False
        details["deployment_status"] = "restored" if same else "recheck_restore"
        return details
    if current != target or backup != state["last_known_good_generation"] or state["rollback_hold"]:
        raise DeliveryError("This release no longer has the same recovery point.")
    ticket = transport._sign("restore", namespace, key, target, active, backup)
    if fields["release"] == "restore":
        _confirmed(fields, ticket)
        result = _operate(
            transport,
            "rollback",
            {"reason": "Studio release recovery", "expected_generations": [active, backup]},
        )
        if result["active_generation"] != backup:
            raise ValueError
        details["deployment_status"] = "restoring"
    else:
        details["restore"] = ticket
    return details


def delivery(
    db: sqlite3.Connection,
    transport: GitHubReviewTransport,
    owner: str,
    key: str,
    receipt: ReviewReceipt,
    details: dict[str, Any],
    fields: dict[str, str],
    paths: list[str],
) -> None:
    """Re-evaluate GitHub evidence, selected generation and approval on every publication."""
    action = fields["release"]
    origin = transport.live_origin
    target = receipt.merge_commit
    namespace = scope(transport, owner)
    if not (
        receipt.ok
        and receipt.opened_remotely
        and receipt.merged
        and receipt.review_status == "approval_recorded"
    ):
        if action != "status":
            raise PermissionError
        return
    details["origin"] = origin
    state = _state(origin)
    previous = db.execute(
        "SELECT previous_commit,previous_generation,source_base,proof,paths FROM deliveries WHERE scope=? AND selection=? AND target=?",
        (namespace, key, target),
    ).fetchone()
    active = state["active_generation"]
    backup = state["last_known_good_generation"]
    current = state["receipt"]["resolved_ref"]
    if not active or state["receipt"]["generation"] != active:
        raise ValueError
    base = source_base(db, transport, owner)
    if current == target:
        if action == "deploy":
            raise DeliveryError("This release is already selected. Check its status.")
        if previous and previous[1] == backup and not state["rollback_hold"]:
            details["restore"] = transport._sign("restore", namespace, key, target, active, backup)
        if (
            previous
            and previous[1] == backup
            and base == previous[2]
            and not state["rollback_hold"]
        ):
            # The next fix must start from the selected tree even after a failed
            # verification. Recovery separately fences the affected pages.
            db.execute(
                """INSERT INTO delivery_bases VALUES (?,?)
                       ON CONFLICT(scope) DO UPDATE SET revision=excluded.revision WHERE revision=?""",
                (namespace, target, base),
            )
        if details["deployment_status"] == "verified":
            details["can_check_answer"] = True
        elif state["lifecycle_state"] == "stale":
            details["deployment_status"] = "deploying"
        return
    if previous and state["rollback_hold"] and active == previous[1] and current == previous[0]:
        if details["deployment_status"] == "rollback":
            details["deployment_status"] = (
                "restored"
                if _evidence(origin, current, active, json.loads(previous[4]), restored=True)
                == previous[3]
                else "recheck_restore"
            )
        else:
            details["deployment_status"] = "restoring"
        return
    if state["lifecycle_state"] in ("stale", "staging"):
        details["deployment_status"] = "deploying"
        return
    if state["rollback_hold"]:
        # Every file from the reverted release must be reviewed again.
        rolled = db.execute(
            "SELECT paths FROM deliveries WHERE scope=? AND target=? AND previous_commit=? AND previous_generation=?",
            (namespace, base, current, active),
        ).fetchone()
        if not rolled or not set(json.loads(rolled[0])).issubset(paths):
            details["deployment_status"] = "base_changed"
            return
    elif current != base or state["lifecycle_state"] not in ("active", "degraded"):
        details["deployment_status"] = "base_changed"
        return
    if details.get("deployment_status") == "restricted":
        raise DeliveryError("Use public pages with the standard documentation layout.")
    if not transport.can_deliver(receipt.head_commit, target, base):
        details["deployment_status"] = "policy"
        return
    latest = state.get("latest_refresh_operation") or {}
    retry = (
        latest.get("operation_id")
        if latest.get("state") == "failed" and not state["rollback_hold"]
        else ""
    )
    ticket = transport._sign("deploy", namespace, key, receipt.head_commit, target, active, retry)
    if action == "status":
        details.update(deployment_status="failed" if retry else "ready", deploy=ticket)
        return
    if action != "deploy":
        raise PermissionError
    _confirmed(fields, ticket)
    # Commit recovery information before the network write, including lost-response retries.
    db.execute(
        "INSERT OR IGNORE INTO deliveries VALUES (?,?,?,?,?,?,?,?,?,?)",
        (
            namespace,
            key,
            target,
            current,
            active,
            base,
            _evidence(origin, current, active, paths, restored=state["rollback_hold"]),
            json.dumps(paths),
            receipt.pull_number,
            int(time.time()),
        ),
    )
    db.commit()
    result = _operate(
        transport, "refresh", ContentRefreshRequest(current, target, ticket).to_dict()
    )
    details["deployment_status"] = "failed" if result["state"] == "failed" else "deploying"


def _tool(origin: str, name: str, arguments: dict[str, str]) -> dict[str, Any]:
    """Run a public reader question without sending the deployment credential."""
    from milo.jsonrpc import MCP_PROTOCOL_VERSION_META_KEY, MCP_VERSION

    conn = http.client.HTTPSConnection(urlsplit(origin).netloc, timeout=5)
    try:
        params = {
            "_meta": {
                MCP_PROTOCOL_VERSION_META_KEY: MCP_VERSION,
                "io.modelcontextprotocol/clientCapabilities": {},
                "io.modelcontextprotocol/clientInfo": {"name": "studio", "version": "1"},
            },
            "name": name,
            "arguments": arguments,
        }
        conn.request(
            "POST",
            "/mcp/docs",
            body=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params}),
            headers={
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
                "mcp-protocol-version": MCP_VERSION,
                "mcp-method": "tools/call",
                "mcp-name": name,
            },
        )
        response = conn.getresponse()
        if response.status != 200 or response.headers.get_content_type() != "application/json":
            raise DeliveryError("Check that public reader tools are enabled on this site.")
        raw = response.read(2_000_001)
        if len(raw) > 2_000_000:
            raise ValueError
        return json.loads(raw)["result"]["structuredContent"]
    finally:
        conn.close()


def check_answer(
    origin: str, target: str, app: Any, pages: list[Any], fields: dict[str, str]
) -> dict[str, str]:
    from furatena.catalog._studio_release_preview import rendered_page

    question = fields.get("question", "").strip()
    edition = fields.get("edition", "").strip() or app.catalog.active_channel
    if (
        not 3 <= len(question) <= 180
        or not question.isprintable()
        or edition not in {p.edition for p in pages}
    ):
        raise DeliveryError("Use a question of 3 to 180 characters and the reviewed edition.")
    deadline = time.monotonic() + 20
    before = live._identity(origin, deadline)
    if live._ready(origin, target, before, deadline):
        raise ValueError
    answer = _tool(origin, "ask_docs", {"question": question, "edition": edition})
    node = next((page for page in pages if page.node_id == answer.get("node_id")), None)
    if not node or answer.get("status") != "answered" or answer["edition"] != edition:
        raise DeliveryError(
            "The agent did not cite a reviewed page in this edition. Keep the question open."
        )
    query = urlencode({"q": question, "edition": edition})
    suggestion = unescape(live._read(origin, "/search/suggest?" + query, "text/html", deadline))
    if (
        f'href="{answer["url"]}"' not in suggestion
        or f'<span class="search-answer__passage">{answer["passage"]}</span>' not in suggestion
        or f"<small>{edition}</small>" not in suggestion
    ):
        raise DeliveryError(
            "Reader search and the agent returned different evidence. Keep the question open."
        )
    citation = _tool(
        origin, "read_citation", {"node_id": node.node_id, "revision": answer["revision"]}
    )
    if (
        citation.get("status") != "current"
        or citation["revision"] != answer["revision"]
        or citation["edition"] != edition
        or citation["url"] != node.url
        or answer["url"].split("#", 1)[0] != node.url
        or not answer["passage"].strip()
        or citation["markdown"] != app._node_markdown(rendered_page(node))
        or before != live._identity(origin, deadline)
        or live._ready(origin, target, before, deadline)
    ):
        raise DeliveryError(
            "The citation changed or does not match the approved page. Check status again."
        )
    return {"passage": answer["passage"], "url": origin + answer["url"], "edition": edition}
