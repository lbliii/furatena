"""Browser sign-in persistence. Provider traffic always runs outside the SQLite lock."""

from __future__ import annotations

import secrets
import time
from contextlib import closing
from typing import Any

from furatena.catalog.signin_provider import Provider
from furatena.catalog.team_store import TeamError, TeamStore, _digest, _id

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sign_in_flow(
 state BLOB PRIMARY KEY, binding BLOB NOT NULL, realm TEXT NOT NULL,
 verifier TEXT NOT NULL, nonce TEXT NOT NULL, link BLOB, expires INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS sign_in_expiry ON sign_in_flow(expires);
"""


class SignIn:
    def __init__(self, store: TeamStore, providers: dict[str, Provider]):
        self.store = store
        self.providers = providers
        with closing(store._connect()) as db:
            db.executescript(_SCHEMA)

    def start(self, provider: Provider, current: str, connect: bool) -> tuple[str, str]:
        state, binding, verifier, nonce = (secrets.token_urlsafe(32) for _ in range(4))
        now = int(time.time())
        with closing(self.store._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM sign_in_flow WHERE expires<=?", (now,))
            if db.execute("SELECT count(*) FROM sign_in_flow").fetchone()[0] >= 1000:
                raise TeamError(429, "Too many pending sign-ins. Try again later.")
            link = None
            if connect:
                link = _digest(current)
                self._personal(db, provider, link, now)
            db.execute(
                "INSERT INTO sign_in_flow VALUES(?,?,?,?,?,?,?)",
                (
                    _digest(state),
                    _digest(binding),
                    provider.realm,
                    verifier,
                    nonce,
                    link,
                    now + 300,
                ),
            )
            db.commit()
        return provider.location(state, verifier, nonce), binding

    def _personal(self, db, provider, link, now):
        github = self.providers.get("github")
        if provider.name == "work" and github:
            row = db.execute(
                """SELECT profile FROM sign_in_session s JOIN sessions t USING(token)
                JOIN sign_in_identity i ON i.actor=t.account
                WHERE s.token=? AND s.realm=? AND t.expires>? AND s.created>?""",
                (link, github.realm, now, now - 300),
            ).fetchone()
            if row:
                return row["profile"]
        raise TeamError(403, "Sign in with GitHub again before connecting a work account.")

    def finish(self, provider: Provider, binding: str, current: str, state: str, code: str) -> str:
        if not binding or not state or not code or max(map(len, (state, binding, code))) > 4096:
            raise TeamError(400, "Restart sign-in from this browser.")
        with closing(self.store._connect()) as db:
            flow = db.execute(
                """DELETE FROM sign_in_flow
                WHERE state=? AND binding=? AND realm=? AND expires>? RETURNING *""",
                (_digest(state), _digest(binding), provider.realm, int(time.time())),
            ).fetchone()
        if not flow or (flow["link"] and flow["link"] != _digest(current)):
            raise TeamError(400, "Sign-in expired or already used. Restart in this browser.")
        subject, label = provider.identify(code, flow["verifier"], flow["nonce"])
        now = int(time.time())
        with closing(self.store._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            profile = None
            if flow["link"]:
                profile = self._personal(db, provider, flow["link"], now)
            identity = db.execute(
                "SELECT actor,profile FROM sign_in_identity WHERE issuer=? AND subject=?",
                (provider.issuer, subject),
            ).fetchone()
            if profile and (
                (identity and identity["profile"] != profile)
                or (
                    not identity
                    and db.execute(
                        "SELECT 1 FROM sign_in_identity WHERE profile=? AND issuer=?",
                        (profile, provider.issuer),
                    ).fetchone()
                )
            ):
                raise TeamError(
                    409, "Cannot connect these profiles. Sign in separately or contact support."
                )
            if identity:
                actor = identity["actor"]
            else:
                actor, home = _id(), _id()
                # A provider cannot issue a reusable API key. Separate principals ensure
                # linking a profile never unions workspace membership or privileges.
                db.execute(
                    "INSERT INTO accounts VALUES(?,?,?)", (actor, label, secrets.token_bytes(32))
                )
                title = "My private drafts" if provider.name == "github" else "My work drafts"
                db.execute("INSERT INTO workspaces VALUES(?,?)", (home, title))
                db.execute("INSERT INTO members VALUES(?,?,'owner')", (home, actor))
                db.execute(
                    "INSERT INTO sign_in_identity VALUES(?,?,?,?,?)",
                    (provider.issuer, subject, actor, profile or _id(), home),
                )
                db.execute(
                    """INSERT INTO events(workspace,actor,action,subject,occurred)
                    VALUES(?,?,'enroll',?,?)""",
                    (home, actor, provider.name, now),
                )
            token = secrets.token_urlsafe(32)
            db.execute("DELETE FROM sessions WHERE token=? OR expires<=?", (_digest(current), now))
            db.execute(
                """DELETE FROM sessions WHERE account=? AND token IN
                (SELECT token FROM sessions WHERE account=? ORDER BY rowid DESC LIMIT -1 OFFSET 9)""",
                (actor, actor),
            )
            db.execute("INSERT INTO sessions VALUES(?,?,?)", (_digest(token), actor, now + 1800))
            db.execute(
                "INSERT INTO sign_in_session VALUES(?,?,?)", (_digest(token), provider.realm, now)
            )
            db.commit()
        return token

    def context(self, token: str) -> dict[str, Any] | None:
        if not token:
            return None
        with closing(self.store._connect()) as db:
            row = db.execute(
                """SELECT realm,actor,home,accounts.name,
                (SELECT count(*) FROM sign_in_identity p WHERE p.profile=i.profile) AS linked
                FROM sign_in_session s JOIN sessions t USING(token)
                JOIN sign_in_identity i ON i.actor=t.account JOIN accounts ON accounts.id=i.actor
                WHERE s.token=? AND t.expires>?""",
                (_digest(token), int(time.time())),
            ).fetchone()
        if row:
            for name, provider in self.providers.items():
                if row["realm"] == provider.realm:
                    return {
                        "provider": name,
                        "name": row["name"],
                        "home": row["home"],
                        "linked": row["linked"] > 1,
                    }
        return None

    def action(self, token: str, action: str, body: dict[str, Any]) -> dict[str, Any]:
        context = self.context(token)
        if not context or action in {"signup", "login", "rotate", "transfer"}:
            raise TeamError(403, "Sign in with the required provider.")
        if context["provider"] == "github" and action not in {
            "me",
            "logout",
            "create",
            "read",
            "history",
            "version",
            "save",
            "documents",
        }:
            raise TeamError(403, "Sign in with the required provider.")
        return self.store.execute(action, token, body, browser=True)
