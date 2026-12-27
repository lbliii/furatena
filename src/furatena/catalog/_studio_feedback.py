"""Private, revision-bound Studio snapshots. Decisions here never publish a file."""

from __future__ import annotations

import json
import re
import secrets
import sqlite3
import time
from contextlib import closing
from typing import TYPE_CHECKING, Any

from furatena.catalog._studio_recovery import current_source, private_path, studio_owner
from furatena.catalog.access import AccessPermission

if TYPE_CHECKING:
    from furatena.catalog.docs_app import DocsApp

_TTL = 7 * 86400
_LIMIT = 512 * 1024


def _accepted(source: str, notes: list[dict[str, str]]) -> str | None:
    """Apply non-overlapping proposals to the original text, never to a moving target."""
    stop = len(source)
    result = source
    changes = [(source.find(n["quote"]), n) for n in notes if n["state"] == "accepted"]
    for start, note in sorted(changes, key=lambda item: item[0], reverse=True):
        end = start + len(note["quote"])
        if start < 0 or end > stop:
            return None
        result = result[:start] + note["replacement"] + result[end:]
        stop = start
    return result


def feedback(app: DocsApp, fields: dict[str, str]) -> tuple[dict[str, Any], int]:
    action = fields.get("action")
    slug = fields.get("slug", "")
    revision = fields.get("source_revision", "")
    key = fields.get("thread", "")
    if (
        not slug
        or len(slug) > 1024
        or not re.fullmatch("sha256:[a-f0-9]{64}", revision)
        or action
        not in {
            "mine",
            "read",
            "share",
            "post",
            "accept",
            "retarget",
            "dismiss",
            "approve",
            "revoke",
        }
        or (key and not re.fullmatch("[a-f0-9]{32}", key))
        or (not key and action not in {"mine", "share"})
    ):
        return {"ok": False}, 400
    path = private_path(app, "feedback.sqlite3")
    if path is None:
        return {"ok": False}, 503
    actor = app._browser_author_subject()
    owner = studio_owner(app)
    # The signed identity and page policy must still allow editing, even with the link.
    node = app.catalog.get_by_slug(slug)
    if node is None or not app._studio_editable(node, actor):
        return {"ok": False}, 403
    scope = json.dumps(
        [
            app.config.identity.to_meta(),
            str(app.roots.site),
            node.mount,
            str(app.catalog.default_mount.content_root),
        ],
        sort_keys=True,
    )
    now = int(time.time())
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=2)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA secure_delete=ON")
        db.execute("""CREATE TABLE IF NOT EXISTS threads (
            scope TEXT, slug TEXT, owner TEXT, writer TEXT, key TEXT UNIQUE, revision TEXT,
            created INTEGER, source TEXT, notes TEXT, approved TEXT, version INTEGER,
            PRIMARY KEY(scope, slug, owner))""")
        db.execute("DELETE FROM threads WHERE created <= ?", (now - _TTL,))
        current = current_source(app, slug, revision)
        if current is None:
            return {"ok": False}, 403
        if current[0] != revision:
            return {"ok": False}, 409
        if action in {"share", "mine"}:
            row = db.execute(
                "SELECT * FROM threads WHERE scope=? AND slug=? AND owner=?", (scope, slug, owner)
            ).fetchone()
            if row and row["revision"] != revision:
                db.execute("DELETE FROM threads WHERE key=?", (row["key"],))
                row = None
            if action == "mine" and not row:
                return {"thread": ""}, 200
        else:
            row = db.execute(
                "SELECT * FROM threads WHERE scope=? AND slug=? AND key=?", (scope, slug, key)
            ).fetchone()
            if not row or row["revision"] != revision:
                return {"ok": False}, 404
        if action not in {"read", "mine"} and (
            key != (row["key"] if row else "")
            or fields.get("version", "") != (str(row["version"]) if row else "")
        ):
            return {"ok": False}, 409
        if action == "share":
            source = fields.get("source", "")
            if not source.strip() or len(source.encode()) > _LIMIT:
                return {"ok": False}, 413
            if (
                not row
                and db.execute("SELECT count(*) FROM threads WHERE owner=?", (owner,)).fetchone()[0]
                >= 40
            ):
                return {"ok": False}, 429
            key = secrets.token_hex(16)
            db.execute(
                "INSERT OR REPLACE INTO threads VALUES (?,?,?,?,?,?,?,?,'[]','',1)",
                (scope, slug, owner, actor.actor, key, revision, now, source),
            )
            row = db.execute("SELECT * FROM threads WHERE key=?", (key,)).fetchone()
        assert row is not None
        mine = row["owner"] == owner
        can_approve = (
            not mine
            and row["writer"] != actor.actor
            and actor.actor != "anonymous"
            and app.catalog.can_access_node(node, actor, permission=AccessPermission.PUBLISH)
        )
        notes = json.loads(row["notes"])
        approved = row["approved"]
        version = row["version"]
        source = row["source"]
        proposed = _accepted(source, notes)
        if action in {"accept", "retarget", "dismiss", "revoke"} and not mine:
            return {"ok": False}, 403
        if action == "revoke":
            db.execute("DELETE FROM threads WHERE key=?", (key,))
            return {"thread": ""}, 200
        if action == "post":
            text = fields.get("text", "").strip()
            quote = fields.get("quote", "")
            replacement = fields.get("replacement", "")
            if (
                not (text or replacement)
                or len(notes) >= 80
                or len(text) > 2000
                or len(quote) > 1000
                or len(replacement) > 2000
                or (quote and quote not in source)
                or (
                    replacement
                    and (not quote.strip() or source.count(quote) != 1 or replacement == quote)
                )
            ):
                return {"ok": False}, 422
            notes.append(
                {
                    "author": actor.actor,
                    "creator": owner,
                    "quote": quote,
                    "text": text,
                    "replacement": replacement,
                    "state": "open",
                    "id": secrets.token_hex(8),
                }
            )
            approved = ""
        if action in {"accept", "retarget", "dismiss"}:
            note = next((n for n in notes if n["id"] == fields.get("note")), None)
            if not note or note["state"] != "open":
                return {"ok": False}, 409
            if action == "accept":
                if not note["replacement"] or fields.get("source") != proposed:
                    return {"ok": False}, 409
                note["state"] = "accepted"
                proposed = _accepted(source, notes)
                if proposed is None or len(proposed.encode()) > _LIMIT:
                    return {"ok": False}, 409
            elif action == "retarget":
                if not note["replacement"]:
                    return {"ok": False}, 409
                # The owner mapped the suggestion to their private draft in
                # Studio. Do not persist the new, unshared draft here.
                note["state"] = "retargeted"
            else:
                note["state"] = "dismissed"
        if action == "approve":
            if not can_approve:
                return {"ok": False}, 403
            if any(n["state"] != "dismissed" for n in notes):
                return {"ok": False}, 409
            approved = actor.actor
        if action in {"post", "accept", "retarget", "dismiss", "approve"}:
            version += 1
            db.execute(
                "UPDATE threads SET notes=?, approved=?, version=? WHERE key=?",
                (json.dumps(notes), approved, version, key),
            )
        # A local server gives every browser the same actor name. Identify each
        # session's own notes without exposing its private ownership key.
        for note in notes:
            creator = note.pop("creator", None)
            if creator == owner:
                note["author"] = "You"
            elif note["author"] == "local-author":
                note["author"] = "Draft owner" if creator == row["owner"] else "Local editor"
        return {
            "thread": row["key"],
            "version": version,
            "source": source,
            "proposed": proposed if mine and proposed != source else "",
            "notes": notes,
            "mine": mine,
            "canApprove": can_approve,
            "approved": approved,
        }, 200
