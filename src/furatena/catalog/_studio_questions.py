"""Explicit reader questions, separate from telemetry and from the published catalog."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import time
import uuid
from contextlib import closing
from datetime import UTC, datetime, timedelta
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


def search_summary(app: DocsApp) -> list[str]:
    """Aggregate only opted-in public search counts. Never expose query data."""
    from furatena.catalog.retrieval_feedback import RetrievalFeedbackKind

    collector = app.retrieval_feedback
    read = getattr(collector.sink, "events", None)
    if not collector.policy.enabled or not callable(read):
        return []
    identity = app.config.identity
    now = datetime.now(UTC)
    cutoff = now - timedelta(days=min(7, collector.policy.retention_days))
    counts: dict[str, list[int]] = {}
    for event in read(identity.tenant):
        if (
            event.kind != RetrievalFeedbackKind.QUERY
            or event.tenant != identity.tenant
            or event.surface != "browser"
        ):
            continue
        metadata = event.data.get("metadata")
        if (
            not isinstance(metadata, dict)
            or metadata.get("public") is not True
            or metadata.get("workspace") != identity.workspace
            or metadata.get("site") != identity.site
        ):
            continue
        try:
            if not cutoff <= datetime.fromisoformat(event.timestamp) <= now:
                continue
        except TypeError, ValueError:
            continue
        edition = metadata.get("edition") or "latest"
        if not isinstance(edition, str) or not re.fullmatch(r"[\w.\-]{1,64}", edition):
            continue
        bucket = counts.setdefault(edition, [0, 0])
        bucket[0] += 1
        bucket[1] += int(event.data.get("result_count") == 0)
    return [
        f"{edition} · {missing} of {total} searches returned no results"
        for edition, (total, missing) in sorted(
            counts.items(), key=lambda row: (-row[1][1], row[0])
        )[:10]
    ]


def inbox(
    app: DocsApp,
    *,
    question: str = "",
    edition: str = "",
    resolve: str = "",
    claim: str = "",
    release: str = "",
    actor: str = "",
) -> list[dict[str, str]]:
    """Rank explicit submissions by count, then recency. Only the route grants access."""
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
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS questions (
            id TEXT PRIMARY KEY, site TEXT, edition TEXT, question TEXT, created INTEGER,
            UNIQUE(site, edition, question))""")
        # Preserve existing inbox rows on upgrade. Keep the original expiry even on repeats.
        columns = {row[1] for row in db.execute("PRAGMA table_info(questions)")}
        if "reports" not in columns:
            db.execute("ALTER TABLE questions ADD COLUMN reports INTEGER NOT NULL DEFAULT 1")
        if "owner" not in columns:
            db.execute("ALTER TABLE questions ADD COLUMN owner TEXT NOT NULL DEFAULT ''")
        db.execute("DELETE FROM questions WHERE created <= ?", (now - _LIFETIME,))
        if resolve:
            db.execute("DELETE FROM questions WHERE site=? AND id=?", (scope, resolve))
        elif claim or release:
            if (
                not actor
                or not db.execute(
                    "UPDATE questions SET owner=? WHERE site=? AND id=? AND owner=?",
                    (actor if claim else "", scope, claim or release, "" if claim else actor),
                ).rowcount
            ):
                raise ValueError
        elif question:
            if not re.fullmatch(r"[\w.\-]{1,64}", edition):
                raise ValueError(
                    "Choose a valid documentation edition before sending this question."
                )
            if db.execute(
                "UPDATE questions SET reports=reports+1 WHERE site=? AND edition=? AND question=?",
                (scope, edition, question),
            ).rowcount:
                return []
            if (
                db.execute("SELECT count(*) FROM questions WHERE site=?", (scope,)).fetchone()[0]
                >= _CAPACITY
            ):
                raise OverflowError(
                    "Resolve older reader questions before adding another to this inbox."
                )
            db.execute(
                "INSERT INTO questions(id,site,edition,question,created) VALUES(?, ?, ?, ?, ?)",
                (uuid.uuid4().hex, scope, edition, question, now),
            )
        else:
            return [
                {
                    "id": key,
                    "title": title,
                    "edition": channel,
                    "reports": str(reports),
                    "owner": owner,
                    "mine": "yes" if owner and owner == actor else "",
                    "href": "/search?" + urlencode({"q": title, "channel": channel}),
                }
                for key, title, channel, reports, owner in db.execute(
                    "SELECT id, question, edition, reports, owner FROM questions WHERE site=? ORDER BY reports DESC, created DESC, rowid DESC",
                    (scope,),
                )
            ]
    return []
