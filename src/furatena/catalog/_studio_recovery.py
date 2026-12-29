"""Private, expiring Studio copies. No catalog writes or publication side effects."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import TYPE_CHECKING, Any

from chirp.middleware.sessions import get_session

from furatena.catalog.access import evaluate_author_access
from furatena.catalog.authoring import author_read_source

if TYPE_CHECKING:
    from furatena.catalog.docs_app import DocsApp

_TTL = 7 * 86400
_LIMIT = 512 * 1024


def studio_owner(app: DocsApp) -> str:
    session = get_session()
    user = app._browser_author_subject()
    raw = session.get("fura_author_subject") or {}
    # The local author role is shared by every browser on a development server.
    # Only a verified gateway supplies a durable cross-session identity.
    if raw.get("source") == "trusted_gateway":
        identity = ["gateway", raw.get("tenant"), raw.get("workspace"), raw.get("site")]
    else:
        identity = ["session", session["fura_recovery_session"]]
    mount = app.catalog.default_mount
    scope = [str(app.roots.site), mount.id, str(mount.content_root), identity, user.actor]
    return hashlib.sha256(json.dumps(scope).encode()).hexdigest()


def current_source(app: DocsApp, slug: str, revision: str) -> tuple[str, str] | None:
    """Check both indexed permission and the current source's access policy."""
    mount = app.catalog.default_mount
    user = app._browser_author_subject()
    node = app.catalog.get_by_slug(slug)
    if node is None:
        if not revision and evaluate_author_access("new", mount.access, user).allowed:
            return "", ""
        return None
    if not app._studio_editable(node, user):
        return None
    result, source = author_read_source(
        slug,
        mounts=tuple(app.catalog.mounts),
        subject=user,
        mount_id=mount.id,
        store=app.author_store,
    )
    if not result.ok or not result.source_revision or source is None:
        return None
    return result.source_revision, source


def private_path(app: DocsApp, name: str) -> Path | None:
    """Keep private Studio data outside indexed and exported roots."""
    root = app.roots.state / "studio-recovery"
    path = root / name
    forbidden = [m.content_root for m in app.catalog.mounts]
    forbidden.extend(app.roots.output / name for name in ("public", "frozen", ".preview"))
    if (
        root.is_symlink()
        or path.is_symlink()
        or any(root.resolve().is_relative_to(base.resolve()) for base in forbidden)
    ):
        return None
    return path


def recovery(app: DocsApp, fields: dict[str, str]) -> tuple[dict[str, Any], int]:
    op = fields.get("recovery", "")
    key = fields.get("copy", "")
    slug = fields.get("slug", "")
    rev = fields.get("source_revision", "")
    title = fields.get("title", "")
    source = fields.get("source", "")
    if (
        op not in {"list", "put", "read", "discard"}
        or (op != "list" and not re.fullmatch("[a-f0-9]{32}", key))
        or (op != "list" and not slug)
        or len(slug) > 1024
        or len(title) > 512
        or (rev and not re.fullmatch("sha256:[a-f0-9]{64}", rev))
        or (op != "list" and not rev and slug and not re.fullmatch(r"[\w-]+(?:/[\w-]+)*", slug))
    ):
        return {"ok": False}, 400
    if len(source.encode()) > _LIMIT:
        return {"ok": False}, 413
    owner = studio_owner(app)
    path = private_path(app, "copies.sqlite3")
    if path is None:
        return {"ok": False}, 503
    if op == "list" and not path.exists():
        return {"copies": []}, 200
    now = time.time_ns() // 1000
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=2)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA secure_delete=ON")
        db.execute("""CREATE TABLE IF NOT EXISTS copies (
            owner TEXT, id TEXT, slug TEXT, revision TEXT, title TEXT,
            modified INTEGER, source TEXT, PRIMARY KEY(owner,id))""")
        db.execute("DELETE FROM copies WHERE modified <= ?", (now - _TTL * 1_000_000,))
        if op == "list":
            rows = db.execute(
                """SELECT id, slug, revision, title, modified FROM copies
                WHERE owner=? AND (slug=? OR ?='') AND source IS NOT NULL
                ORDER BY modified DESC""",
                (owner, slug, slug),
            ).fetchall()
            db.commit()
            return {
                "copies": [
                    dict(r)
                    for r in rows
                    if current_source(app, r["slug"], r["revision"]) is not None
                ]
            }, 200

        current = current_source(app, slug, rev)
        if current is None:
            return {"ok": False}, 403
        row = db.execute("SELECT * FROM copies WHERE owner=? AND id=?", (owner, key)).fetchone()
        if row and (row["slug"] != slug or row["revision"] != rev or row["source"] is None):
            return {"ok": False}, 409
        # A second tab can recover a copy while its original tab is still writing.
        # An older comparison or restored draft must never clear a newer edit.
        version = fields.get("version")
        creating = op == "put" and version == "0"
        if version and (not row or str(row["modified"]) != version):
            # A lost acknowledgement can be retried without advancing the
            # version. A delayed first write cannot replace a later edit.
            if op == "put" and row and row["source"] == source and row["title"] == title:
                return {"ok": True, "version": row["modified"]}, 200
            if row or not creating:
                return {"ok": False}, 412 if creating else 409
        if op == "read":
            if not row:
                return {"ok": False}, 404
            return {"source": row["source"], "revision": current[0], "current": current[1]}, 200
        if op == "put" and not row:
            count = db.execute(
                "SELECT count(*) FROM copies WHERE owner=? AND source IS NOT NULL", (owner,)
            ).fetchone()[0]
            if count >= 40:
                return {"ok": False}, 409
        if row:
            now = max(now, row["modified"] + 1)
        # Close the id on discard, even if the last autosave is still in flight.
        db.execute(
            "INSERT OR REPLACE INTO copies VALUES(?,?,?,?,?,?,?)",
            (
                owner,
                key,
                slug,
                rev,
                title if op == "put" else "",
                now,
                source if op == "put" else None,
            ),
        )
        return {"ok": True, "version": now}, 200
