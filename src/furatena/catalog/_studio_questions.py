"""Explicit reader questions, separate from telemetry and from the published catalog."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import time
import uuid
from contextlib import closing
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlencode

from furatena.catalog.access import evaluate_author_access

if TYPE_CHECKING:
    from furatena.catalog.docs_app import DocsApp

_LIFETIME = 30 * 86400
_CAPACITY = 100


def enabled(app: DocsApp) -> bool:
    """Public readers may only send to an explicitly connected private state root."""
    if os.environ.get("FURA_STATIC") == "1":
        return False
    return app._is_author_mode() or (
        app.preview_environment is None
        and Path(os.environ.get("FURA_QUESTION_INBOX", "")).is_absolute()
    )


def can_manage(app: DocsApp) -> bool:
    return (
        app._is_author_mode()
        and evaluate_author_access(
            "new", app.catalog.default_mount.access, app._browser_author_subject()
        ).allowed
    )


def inbox(
    app: DocsApp, *, question: str = "", edition: str = "", resolve: str = ""
) -> list[dict[str, str]]:
    """Read newest first, submit or resolve. Only the route grants access."""
    shared = os.environ.get("FURA_QUESTION_INBOX", "")
    root = Path(shared) if shared else app.roots.state / "reader-questions"
    if not root.is_absolute() or (shared and root.resolve().is_relative_to(app.roots.site)):
        raise OSError("Configure an absolute inbox directory outside the documentation site.")
    path = root / "inbox.sqlite3"
    if not question and not path.exists():
        return []
    forbidden = [m.content_root for m in app.catalog.mounts]
    forbidden.extend(app.roots.output / name for name in ("public", "frozen", ".preview"))
    if (
        root.is_symlink()
        or path.is_symlink()
        or any(root.resolve().is_relative_to(base.resolve()) for base in forbidden)
    ):
        raise OSError(
            "Keep reader questions in private storage outside all content and export directories."
        )
    identity = app.config.identity
    scope = json.dumps(
        [identity.tenant, identity.workspace, identity.site, app.catalog.default_mount.id]
    )
    now = int(time.time())
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=2)) as db, db:
        db.execute("PRAGMA secure_delete=ON")
        db.execute("""CREATE TABLE IF NOT EXISTS questions (
            id TEXT PRIMARY KEY, site TEXT, edition TEXT, question TEXT, created INTEGER,
            UNIQUE(site, edition, question))""")
        db.execute("DELETE FROM questions WHERE created <= ?", (now - _LIFETIME,))
        if resolve:
            db.execute("DELETE FROM questions WHERE site=? AND id=?", (scope, resolve))
        elif question:
            if not re.fullmatch(r"[\w.\-]{1,64}", edition):
                raise ValueError(
                    "Choose a valid documentation edition before sending this question."
                )
            if (
                db.execute("SELECT count(*) FROM questions WHERE site=?", (scope,)).fetchone()[0]
                >= _CAPACITY
            ):
                raise OverflowError(
                    "Resolve older reader questions before adding another to this inbox."
                )
            db.execute(
                "INSERT OR IGNORE INTO questions VALUES(?, ?, ?, ?, ?)",
                (uuid.uuid4().hex, scope, edition, question, now),
            )
        else:
            return [
                {
                    "id": key,
                    "title": title,
                    "edition": channel,
                    "href": "/search?" + urlencode({"q": title, "channel": channel}),
                }
                for key, title, channel in db.execute(
                    "SELECT id, question, edition FROM questions WHERE site=? ORDER BY created DESC, rowid DESC",
                    (scope,),
                )
            ]
    return []
