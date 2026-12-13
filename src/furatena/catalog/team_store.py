"""Private workspace data for the opt-in team backend.

A request owns one connection and transaction. SQLite serializes membership,
revision and approval writes on one persistent volume, independently of the GIL.
Workspace credentials never resolve to a site author or publication identity.
"""

from __future__ import annotations

import hashlib
import os
import secrets
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Any

_SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts(
    id TEXT PRIMARY KEY, name TEXT NOT NULL, key_hash BLOB UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(
    token BLOB PRIMARY KEY, account TEXT NOT NULL REFERENCES accounts, expires INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS sessions_expiry ON sessions(expires);
CREATE TABLE IF NOT EXISTS workspaces(id TEXT PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sign_in_identity(
 issuer TEXT NOT NULL, subject TEXT NOT NULL, actor TEXT UNIQUE REFERENCES accounts,
 profile TEXT NOT NULL, home TEXT UNIQUE REFERENCES workspaces,
 PRIMARY KEY(issuer,subject), UNIQUE(profile,issuer));
CREATE TABLE IF NOT EXISTS browser_sessions(
 token BLOB PRIMARY KEY, realm TEXT NOT NULL, created INTEGER NOT NULL,
 account TEXT NOT NULL REFERENCES accounts, expires INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS browser_sessions_expiry ON browser_sessions(expires);
CREATE INDEX IF NOT EXISTS browser_sessions_account ON browser_sessions(account);
CREATE TABLE IF NOT EXISTS members(
    workspace TEXT REFERENCES workspaces, account TEXT REFERENCES accounts,
    role TEXT NOT NULL CHECK(role IN ('owner','editor','reviewer','reader')),
    PRIMARY KEY(workspace,account));
CREATE UNIQUE INDEX IF NOT EXISTS one_owner ON members(workspace) WHERE role='owner';
CREATE INDEX IF NOT EXISTS memberships ON members(account);
CREATE TABLE IF NOT EXISTS invitations(
    token BLOB PRIMARY KEY, id TEXT UNIQUE NOT NULL, workspace TEXT REFERENCES workspaces,
    role TEXT NOT NULL CHECK(role IN ('editor','reviewer','reader')), expires INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS invite_expiry ON invitations(expires);
CREATE TABLE IF NOT EXISTS versions(
    workspace TEXT REFERENCES workspaces, document TEXT NOT NULL, revision INTEGER NOT NULL,
    title TEXT NOT NULL, body TEXT NOT NULL, author TEXT REFERENCES accounts,
    created INTEGER NOT NULL, PRIMARY KEY(workspace,document,revision));
CREATE TABLE IF NOT EXISTS documents(
    workspace TEXT, document TEXT, revision INTEGER NOT NULL,
    submitted INTEGER NOT NULL DEFAULT 0, reviewer TEXT REFERENCES accounts,
    PRIMARY KEY(workspace,document),
    FOREIGN KEY(workspace,document,revision) REFERENCES versions);
CREATE TABLE IF NOT EXISTS events(
    id INTEGER PRIMARY KEY, workspace TEXT REFERENCES workspaces, actor TEXT REFERENCES accounts,
    action TEXT NOT NULL, subject TEXT NOT NULL, occurred INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS workspace_events ON events(workspace,id);
CREATE TABLE IF NOT EXISTS limits(
    bucket INTEGER, category TEXT, used INTEGER, PRIMARY KEY(bucket,category));
"""
_ROLES = {"editor", "reviewer", "reader"}
_FIELDS = {
    "signup": {"name", "workspace_name"},
    "login": set(),
    "logout": set(),
    "rotate": set(),
    "me": set(),
    "accept": {"invitation"},
    "members": set(),
    "invite": {"role"},
    "cancel": {"invitation_id"},
    "role": {"account_id", "role"},
    "remove": {"account_id"},
    "transfer": {"account_id"},
    "events": set(),
    "documents": set(),
    "create": {"title", "body"},
    "save": {"document_id", "revision", "title", "body"},
    "read": {"document_id"},
    "history": {"document_id"},
    "version": {"document_id", "revision"},
    "submit": {"document_id", "revision"},
    "approve": {"document_id", "revision"},
}
_ACCOUNT_ACTIONS = {"signup", "login", "logout", "rotate", "me", "accept"}


class TeamError(Exception):
    """A safe error with no private data from the request."""

    def __init__(self, status: int, message: str) -> None:
        self.status = status
        super().__init__(message)


def _id() -> str:
    return secrets.token_hex(16)


def _digest(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def _text(data: dict[str, Any], key: str, limit: int = 100) -> str:
    value = data.get(key)
    if not isinstance(value, str) or len(value) > limit or not value.strip() or "\0" in value:
        raise TeamError(400, f"Provide a valid {key} of up to {limit} characters.")
    return value if key == "body" else value.strip()


def _permission(allowed: bool) -> None:
    if not allowed:
        raise TeamError(403, "Ask the workspace owner for the required role.")


class TeamStore:
    """One private SQLite database outside all content, cache and export roots."""

    def __init__(self, path: Path) -> None:
        if not path.is_absolute() or path.is_symlink():
            raise ValueError(
                "Use an absolute path to a private workspace database without symlinks."
            )
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            if os.fstat(fd).st_mode & 0o077:
                raise ValueError("Restrict the workspace database to its service account.")
        finally:
            os.close(fd)
        self.path = path
        with closing(self._connect()) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(
            self.path.as_uri() + "?mode=rw", uri=True, timeout=3, isolation_level=None
        )
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        # Keep the public beta bounded on the single-host volume.
        db.execute("PRAGMA max_page_count=131072")
        return db

    def execute(self, action: str, token: str, data: dict[str, Any]) -> dict[str, Any]:
        return self._execute(action, token, data, browser=False)

    def _execute(
        self, action: str, token: str, data: dict[str, Any], *, browser: bool
    ) -> dict[str, Any]:
        fields = _FIELDS.get(action)
        if fields is None:
            raise TeamError(404, "Choose a supported workspace action.")
        if action not in _ACCOUNT_ACTIONS:
            fields = fields | {"workspace_id"}
        if set(data) != fields:
            raise TeamError(400, "Provide exactly the fields documented for this action.")
        if "revision" in data and (
            type(data["revision"]) is not int or not 0 < data["revision"] <= 2147483647
        ):
            raise TeamError(400, "Use the revision number returned by read.")
        now = int(time.time())
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            if action in {"signup", "login", "rotate"}:
                # Commit admission before authentication so failed attempts count too.
                window, limit = (3600, 100) if action == "signup" else (60, 300)
                bucket = now // window
                db.execute("DELETE FROM limits WHERE category=? AND bucket<?", (action, bucket))
                db.execute(
                    """INSERT INTO limits VALUES(?,?,1) ON CONFLICT(bucket,category)
                           DO UPDATE SET used=used+1""",
                    (bucket, action),
                )
                count = db.execute(
                    "SELECT used FROM limits WHERE bucket=? AND category=?", (bucket, action)
                ).fetchone()[0]
                db.commit()
                if count > limit:
                    raise TeamError(429, "Workspace requests are limited. Retry later.")
                db.execute("BEGIN IMMEDIATE")
            result = _Request(db, now, action, data).run(token, browser=browser)
            db.commit()
            return result


class _Request:
    def __init__(self, db: sqlite3.Connection, now: int, action: str, data: dict[str, Any]) -> None:
        self.db = db
        self.now = now
        self.action = action
        self.data = data
        self.actor = ""
        self.space = ""
        self.role = ""

    def _event(self, subject: str) -> None:
        self.db.execute(
            "INSERT INTO events(workspace,actor,action,subject,occurred) VALUES(?,?,?,?,?)",
            (self.space, self.actor, self.action, subject, self.now),
        )

    def _session(self) -> dict[str, Any]:
        token = secrets.token_urlsafe(32)
        expires = self.now + 86400
        self.db.execute("DELETE FROM sessions WHERE expires<=?", (self.now,))
        self.db.execute(
            """DELETE FROM sessions WHERE account=? AND token IN
            (SELECT token FROM sessions WHERE account=? ORDER BY expires DESC,rowid DESC LIMIT -1 OFFSET 9)""",
            (self.actor, self.actor),
        )
        self.db.execute("INSERT INTO sessions VALUES(?,?,?)", (_digest(token), self.actor, expires))
        return {"account_id": self.actor, "session": token, "expires": expires}

    def run(self, token: str, *, browser: bool) -> dict[str, Any]:
        db = self.db
        if self.action == "signup":
            self.actor, self.space = _id(), _id()
            key = secrets.token_urlsafe(32)
            db.execute(
                "INSERT INTO accounts VALUES(?,?,?)",
                (self.actor, _text(self.data, "name"), _digest(key)),
            )
            db.execute(
                "INSERT INTO workspaces VALUES(?,?)",
                (self.space, _text(self.data, "workspace_name")),
            )
            db.execute("INSERT INTO members VALUES(?,?,'owner')", (self.space, self.actor))
            self._event(self.space)
            return {**self._session(), "account_key": key, "workspace_id": self.space}
        if self.action in {"login", "rotate"}:
            account = db.execute(
                "SELECT id FROM accounts WHERE key_hash=?", (_digest(token),)
            ).fetchone()
        else:
            account = db.execute(
                "SELECT account FROM browser_sessions WHERE token=? AND expires>?"
                if browser
                else "SELECT account FROM sessions WHERE token=? AND expires>?",
                (_digest(token), self.now),
            ).fetchone()
        if not account:
            raise TeamError(401, "Sign in with a valid account key and use your current session.")
        self.actor = account[0]
        if self.action == "logout":
            db.execute(
                "DELETE FROM browser_sessions WHERE token=?"
                if browser
                else "DELETE FROM sessions WHERE token=?",
                (_digest(token),),
            )
            return {}
        bucket = self.now // 60
        category = "account/" + self.actor
        db.execute("DELETE FROM limits WHERE bucket<? AND category LIKE 'account/%'", (bucket,))
        db.execute(
            """INSERT INTO limits VALUES(?,?,1) ON CONFLICT(bucket,category)
                   DO UPDATE SET used=used+1""",
            (bucket, category),
        )
        if (
            db.execute(
                "SELECT used FROM limits WHERE bucket=? AND category=?", (bucket, category)
            ).fetchone()[0]
            > 120
        ):
            raise TeamError(429, "Wait a minute before sending more workspace requests.")
        if self.action == "login":
            return self._session()
        if self.action == "rotate":
            key = secrets.token_urlsafe(32)
            db.execute("UPDATE accounts SET key_hash=? WHERE id=?", (_digest(key), self.actor))
            db.execute("DELETE FROM sessions WHERE account=?", (self.actor,))
            return {**self._session(), "account_key": key}
        if self.action == "me":
            rows = db.execute(
                """SELECT workspace AS workspace_id,name,role FROM members
                JOIN workspaces ON workspace=id WHERE account=? ORDER BY workspace""",
                (self.actor,),
            )
            return {"account_id": self.actor, "workspaces": [dict(r) for r in rows]}
        if self.action == "accept":
            return self._accept()
        self.space = _text(self.data, "workspace_id")
        membership = db.execute(
            "SELECT role FROM members WHERE workspace=? AND account=?", (self.space, self.actor)
        ).fetchone()
        if not membership:
            raise TeamError(404, "Select a workspace listed by me.")
        self.role = membership[0]
        if self.action in {"invite", "members", "remove", "cancel", "transfer", "role", "events"}:
            return self._membership()
        return self._document()

    def _accept(self) -> dict[str, Any]:
        digest = _digest(_text(self.data, "invitation"))
        invite = self.db.execute(
            "SELECT * FROM invitations WHERE token=? AND expires>?", (digest, self.now)
        ).fetchone()
        if not invite:
            raise TeamError(404, "Ask for a new invitation.")
        self.space = invite["workspace"]
        required = self.db.execute(
            "SELECT issuer FROM sign_in_identity WHERE home=?", (self.space,)
        ).fetchone()
        bound = self.db.execute(
            """SELECT issuer FROM sign_in_identity WHERE actor=?""",
            (self.actor,),
        ).fetchone()
        if (required or bound) and (
            not required or not bound or required["issuer"] != bound["issuer"]
        ):
            raise TeamError(403, "Use an account from the invited workspace's sign-in provider.")
        if self.db.execute(
            "SELECT 1 FROM members WHERE workspace=? AND account=?", (self.space, self.actor)
        ).fetchone():
            raise TeamError(409, "This account already belongs to the workspace.")
        if (
            self.db.execute(
                "SELECT count(*) FROM members WHERE workspace=?", (self.space,)
            ).fetchone()[0]
            >= 100
        ):
            raise TeamError(409, "The workspace has reached its member limit.")
        self.db.execute(
            "INSERT INTO members VALUES(?,?,?)", (self.space, self.actor, invite["role"])
        )
        self.db.execute("DELETE FROM invitations WHERE token=?", (digest,))
        self._event(self.actor)
        return {"workspace_id": self.space, "role": invite["role"]}

    def _membership(self) -> dict[str, Any]:
        db = self.db
        space = self.space
        if self.action == "members":
            rows = db.execute(
                """SELECT account AS account_id, name, role FROM members
                JOIN accounts ON account=id WHERE workspace=? ORDER BY account""",
                (space,),
            )
            result = {"members": [dict(row) for row in rows]}
            if self.role == "owner":
                pending = db.execute(
                    "SELECT id AS invitation_id,role,expires FROM invitations WHERE workspace=? AND expires>?",
                    (space, self.now),
                )
                result["invitations"] = [dict(row) for row in pending]
            return result
        _permission(self.role == "owner")
        if self.action == "events":
            rows = db.execute(
                "SELECT id,actor,action,subject,occurred FROM events WHERE workspace=? ORDER BY id DESC LIMIT 100",
                (space,),
            )
            return {"events": [dict(r) for r in rows]}
        if self.action == "cancel":
            target = _text(self.data, "invitation_id")
            if not db.execute(
                "DELETE FROM invitations WHERE id=? AND workspace=?", (target, space)
            ).rowcount:
                raise TeamError(404, "Choose a pending invitation.")
            self._event(target)
            return {}
        role = self.data.get("role")
        if self.action in {"role", "invite"} and (not isinstance(role, str) or role not in _ROLES):
            raise TeamError(400, "Choose reader, editor or reviewer.")
        if self.action == "invite":
            if (
                db.execute(
                    "SELECT count(*) FROM invitations WHERE workspace=? AND expires>?",
                    (space, self.now),
                ).fetchone()[0]
                >= 50
            ):
                raise TeamError(409, "Cancel a pending invitation to make room.")
            secret, invite_id = secrets.token_urlsafe(32), _id()
            expires = self.now + 172800
            db.execute("DELETE FROM invitations WHERE expires<=?", (self.now,))
            db.execute(
                "INSERT INTO invitations VALUES(?,?,?,?,?)",
                (_digest(secret), invite_id, space, role, expires),
            )
            self._event(invite_id)
            return {"invitation_id": invite_id, "invitation": secret, "expires": expires}
        target = _text(self.data, "account_id")
        _permission(target != self.actor)
        if not db.execute(
            "SELECT 1 FROM members WHERE workspace=? AND account=?", (space, target)
        ).fetchone():
            raise TeamError(404, "Choose a current workspace member.")
        if self.action == "transfer":
            db.execute(
                "UPDATE members SET role='editor' WHERE workspace=? AND account=?",
                (space, self.actor),
            )
            db.execute("DELETE FROM invitations WHERE workspace=?", (space,))
            db.execute(
                "UPDATE documents SET reviewer=NULL WHERE workspace=? AND reviewer=?",
                (space, self.actor),
            )
            role = "owner"
        if self.action == "remove":
            db.execute("DELETE FROM members WHERE workspace=? AND account=?", (space, target))
        else:
            db.execute(
                "UPDATE members SET role=? WHERE workspace=? AND account=?", (role, space, target)
            )
        db.execute(
            "UPDATE documents SET reviewer=NULL WHERE workspace=? AND reviewer=?", (space, target)
        )
        self._event(target)
        return {}

    def _document(self) -> dict[str, Any]:
        db = self.db
        space = self.space
        if self.action == "documents":
            rows = db.execute(
                """SELECT document AS document_id,revision,title,author,created,submitted,reviewer
                FROM documents JOIN versions USING(workspace,document,revision)
                WHERE workspace=? ORDER BY document""",
                (space,),
            )
            return {"documents": [dict(r) for r in rows]}
        if self.action == "create":
            _permission(self.role in {"owner", "editor"})
            if (
                db.execute("SELECT count(*) FROM documents WHERE workspace=?", (space,)).fetchone()[
                    0
                ]
                >= 100
            ):
                raise TeamError(409, "The workspace has reached its document limit.")
            return self._save(_id(), 1)
        document = _text(self.data, "document_id")
        params = (space, document)
        head = db.execute(
            """SELECT revision,title,body,author,created,submitted,reviewer
            FROM documents JOIN versions USING(workspace,document,revision)
            WHERE workspace=? AND document=?""",
            params,
        ).fetchone()
        if not head:
            raise TeamError(404, "Choose a document in this workspace.")
        if self.action == "read":
            return dict(head)
        if self.action == "history":
            rows = db.execute(
                """SELECT revision,title,author,created FROM versions
                WHERE workspace=? AND document=? ORDER BY revision DESC""",
                params,
            )
            return {"versions": [dict(r) for r in rows]}
        revision = self.data["revision"]
        if self.action == "version":
            row = db.execute(
                """SELECT revision,title,body,author,created FROM versions
                WHERE workspace=? AND document=? AND revision=?""",
                (*params, revision),
            ).fetchone()
            if not row:
                raise TeamError(404, "Choose a revision listed in history.")
            return dict(row)
        if head["revision"] != revision:
            raise TeamError(
                409, "The document changed. Read the current revision and reconcile your edit."
            )
        if self.action == "save":
            _permission(self.role in {"owner", "editor"})
            if head["body"] == self.data["body"] and head["title"] == self.data["title"]:
                return {"document_id": document, "revision": revision}
            return self._save(document, revision + 1)
        if self.action == "submit":
            _permission(self.role in {"owner", "editor"} and self.actor == head["author"])
            if not head["submitted"]:
                db.execute(
                    "UPDATE documents SET submitted=1 WHERE workspace=? AND document=?", params
                )
                self._event(f"{document}/{revision}")
        elif self.action == "approve":
            _permission(self.role in {"owner", "reviewer"} and self.actor != head["author"])
            if not head["submitted"]:
                raise TeamError(409, "Submit the saved revision for review first.")
            if not head["reviewer"]:
                db.execute(
                    "UPDATE documents SET reviewer=? WHERE workspace=? AND document=?",
                    (self.actor, *params),
                )
                self._event(f"{document}/{revision}")
        else:
            raise TeamError(404, "Choose a supported document action.")
        return {
            "revision": revision,
            "approved": bool(head["reviewer"] or self.action == "approve"),
        }

    def _save(self, document: str, revision: int) -> dict[str, Any]:
        # Bound each tenant independently of the volume-wide SQLite ceiling.
        title = _text(self.data, "title", 200)
        body = _text(self.data, "body", 65536)
        used = self.db.execute(
            "SELECT COALESCE(sum(length(CAST(body AS BLOB))),0) FROM versions WHERE workspace=?",
            (self.space,),
        ).fetchone()[0]
        if used + len(body.encode()) > 4 * 1024 * 1024:
            raise TeamError(409, "The workspace has reached its private content limit.")
        if (
            revision > 500
            or self.db.execute(
                "SELECT count(*) FROM versions WHERE workspace=?", (self.space,)
            ).fetchone()[0]
            >= 1000
        ):
            raise TeamError(409, "The workspace has reached its revision limit.")
        self.db.execute(
            "INSERT INTO versions VALUES(?,?,?,?,?,?,?)",
            (self.space, document, revision, title, body, self.actor, self.now),
        )
        self.db.execute(
            """INSERT INTO documents(workspace,document,revision) VALUES(?,?,?)
            ON CONFLICT(workspace,document) DO UPDATE SET revision=excluded.revision,
            submitted=0,reviewer=NULL""",
            (self.space, document, revision),
        )
        self._event(f"{document}/{revision}")
        return {"document_id": document, "revision": revision}
