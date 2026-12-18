"""Read-only WSGI host for immutable reader snapshots selected by account membership."""

from __future__ import annotations

import hashlib
import hmac
import json
import mimetypes
import re
import secrets
import time
from collections.abc import Callable, Mapping
from html import escape
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from pathlib import Path
from threading import Lock
from typing import Any
from urllib.parse import parse_qs, urlsplit

from furatena.catalog.access import AccessPolicy, AccessSubject, can_access
from furatena.catalog.page_assets import PAGE_ASSET_MANIFEST_URL
from furatena.catalog.rate_limit import InMemoryRateLimitStore, RateLimitRequest, RateLimitRule
from furatena.catalog.reader_teams import matches_reader_audience, reader_teams
from furatena.reader_accounts import AccountDirectory, AccountError, ReaderAccount
from furatena.reader_audit import (
    AuditUnavailable,
    ReaderAuditSink,
    document_reference,
    reader_actor,
    record_decision,
    resource_type,
    validate_sink,
)

_COOKIE = "__Host-guide"
_LOGIN_ASSETS = frozenset(
    {
        "/login.css",
        "/spark.png",
        "/wordmark.png",
        "/landscape.svg",
        "/pixel-display.ttf",
        "/pixel-display-OFL.txt",
    }
)
_THEME_FILES = {"/login.html", "/retry.html", "/guide.css", "/guide.js", "/fulltext.json"}
_HEADERS = (
    ("Cache-Control", "private, no-store"),
    ("Vary", "Authorization, Cookie"),
    ("Strict-Transport-Security", "max-age=31536000"),
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "same-origin"),
    ("X-Robots-Tag", "noindex, nofollow, noarchive"),
    (
        "Content-Security-Policy",
        "default-src 'none'; script-src 'self'; style-src 'self'; "
        "img-src 'self'; connect-src 'self'; font-src 'self'; base-uri 'none'; "
        "form-action 'self'; frame-ancestors 'none'",
    ),
)
_HTML = "text/html; charset=utf-8"
_LOGIN = (
    b'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
    b"<title>Reader sign-in</title><main><h1>Private guide</h1>"
    b'<form method="post" action="/session"><!-- reader-return --><label>Reader key '
    b'<input name="key" type="password" autocomplete="current-password" required></label>'
    b"<button>Sign in</button></form></main>"
)
_LOGOUT = b'<form method="post" action="/logout"><button>Sign out</button></form>'


class ReaderError(RuntimeError):
    """The reader cannot safely admit this configuration or snapshot."""


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _check_policy(raw: dict[str, Any], reader: AccessSubject) -> None:
    policy = AccessPolicy.from_mapping({"access": raw})
    if (
        raw != policy.to_meta()
        or raw["admin_only"] is not False
        or not all(
            can_access(policy, reader, permission=permission)
            for permission in ("read", "search", "retrieve", "export")
        )
    ):
        raise ReaderError("This publication requires a different audience than the reader role.")


def _snapshot(
    root: Path, teams: tuple[str, ...]
) -> tuple[dict[str, bytes], set[str], dict[str, str]]:
    marker = root / "reader-manifest.json"
    if root.is_symlink() or marker.is_symlink() or not marker.is_file():
        raise ReaderError("Supply a protected export with a regular reader manifest.")
    manifest = json.loads(marker.read_bytes())
    if not matches_reader_audience(manifest, teams):
        raise ReaderError("The reader manifest must match the exact configured team set.")
    reader = AccessSubject.from_values(actor="snapshot-reader", roles=["reader"], teams=teams)
    mounts = manifest["mounts"]
    agent = {"/llms.txt", "/llms-full.txt", "/catalog.json", "/search.json"}
    for name, policy in mounts.items():
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name):
            raise ReaderError("Use a reader export with valid documentation mount names.")
        _check_policy(policy, reader)
        agent.add(f"/llms/{name}.txt")

    themed = (root / "www").is_dir()
    directory = root / "www" if themed else root
    if directory.is_symlink():
        raise ReaderError("Reader content must reside in a regular snapshot directory.")
    references = {}
    routes = set()
    html = set()
    for page in manifest["pages"]:
        url = page["url"]
        if (
            url in routes
            or not url.startswith("/")
            or not url.endswith("/")
            or "//" in url
            or any(part in {".", ".."} for part in url.split("/"))
            or any(c in url for c in "\\?#%")
            or not url.isprintable()
            or page["mount"] not in mounts
            or page["visibility"] != page["access"]["visibility"]
            or page["fragment"] != url + "index.fragment.html"
        ):
            raise ReaderError("Rebuild the reader export with unique, valid page routes.")
        _check_policy(page["access"], reader)
        routes.add(url)
        html.add(url + "index.html")
        if not themed:
            html.add(page["fragment"])
        downloads = {
            url + "index.md",
            url + "index.txt",
            url.rstrip("/") + ".md" if url != "/" else "/index.md",
        }
        agent.update(downloads)
        ref = document_reference(url, teams)
        for alias in downloads | {url, url + "index.html", page["fragment"]}:
            references[alias] = ref

    required = html | agent
    optional = (_LOGIN_ASSETS | _THEME_FILES | {"/index.html"} if themed else set()) | {
        PAGE_ASSET_MANIFEST_URL
    }
    files = {}
    for path in directory.rglob("*"):
        if path.is_symlink():
            raise ReaderError("Remove symbolic links before serving a protected reader snapshot.")
        if path.is_dir() or path == marker or path == directory / ".gitignore":
            continue
        key = "/" + path.relative_to(directory).as_posix()
        if not path.is_file() or (key not in required and key not in optional):
            raise ReaderError("The reader snapshot includes a file outside the approved routes.")
        files[key] = path.read_bytes()
    if not required.issubset(files):
        raise ReaderError("The reader snapshot is incomplete. Rebuild it before serving.")
    catalog = json.loads(files["/catalog.json"])["pages"]
    if len(catalog) != len(routes) or {p["url"] for p in catalog} != routes:
        raise ReaderError("The catalog pages disagree with the protected reader manifest.")
    indexes = [json.loads(files["/search.json"])["entries"]]
    if "/fulltext.json" in files:
        indexes.append(json.loads(files["/fulltext.json"]))
        agent.add("/fulltext.json")
    if any(urlsplit(entry["url"]).path not in routes for index in indexes for entry in index):
        raise ReaderError("The search index contains a route outside the reader manifest.")
    if (
        "/" not in routes
        and "/index.html" in files
        and not any(files["/index.html"] == files[url + "index.html"] for url in routes)
    ):
        raise ReaderError("Use an approved article as the reader home page.")
    if "/index.html" not in files:
        links = "".join(
            f'<li><a href="{escape(p["url"])}">{escape(p["title"])}</a></li>' for p in catalog
        )
        files["/index.html"] = (
            f'<!doctype html><meta charset="utf-8"><title>Guide</title><h1>Guide</h1><ul>{links}</ul>'.encode()
            + _LOGOUT
        )
    if not themed:
        for url in routes:
            files[url + "index.html"] += _LOGOUT
    for url in routes | {"/"}:
        files[url] = files[url + "index.html"]
    if "/" not in routes and themed:
        home = [url for url in routes if files[url] == files["/"]]
        if len(home) == 1:
            references["/"] = references["/index.html"] = references[home[0]]
    return files, agent, references


class _Sessions:
    """Bind each opaque session to its issuing account and credential revision."""

    def __init__(
        self, seconds: int, directory: AccountDirectory, available: frozenset[tuple[str, ...]]
    ) -> None:
        self.available = available
        self.seconds = seconds
        self.directory = directory
        self.sessions: dict[str, tuple[float, ReaderAccount]] = {}
        self.lock = Lock()

    def _discard(
        self, digest: str, reason: str, effects: list[dict[str, str]]
    ) -> ReaderAccount | None:
        session = self.sessions.pop(digest, None)
        if session is None:
            return None
        account = session[1]
        effects.append({"actor": reader_actor(account.id), "reason": reason})
        return account

    def _refresh(self, effects: list[dict[str, str]]) -> dict[str, ReaderAccount]:
        # Under the session lock, discard revoked or changed credentials across
        # all sessions, even if this request belongs to an unaffected reader.
        try:
            active = self.directory.active()
        except AccountError:
            for digest in tuple(self.sessions):
                self._discard(digest, "directory_unavailable", effects)
            raise
        now = time.monotonic()
        for digest, (until, account) in tuple(self.sessions.items()):
            current = active.get(account.id)
            if until <= now:
                reason = "session_expired"
            elif current == account:
                continue
            elif current is None:
                reason = "revoked" if account.active(time.time()) else "account_expired"
            elif current.teams != account.teams:
                reason = "membership_changed"
            elif current.key_hash != account.key_hash:
                reason = "key_rotated"
            else:
                reason = "account_changed"
            self._discard(digest, reason, effects)
        return active

    def current(self, digest: str, effects: list[dict[str, str]]) -> ReaderAccount | None:
        with self.lock:
            self._refresh(effects)
            session = self.sessions.get(digest)
            return session[1] if session is not None else None

    def login(
        self, previous: str, supplied: str, effects: list[dict[str, str]]
    ) -> tuple[str, ReaderAccount] | None:
        with self.lock:
            account = next(
                (
                    a
                    for a in self._refresh(effects).values()
                    if hmac.compare_digest(supplied, a.key_hash)
                ),
                None,
            )
            if account is None or account.teams not in self.available:
                return None
            self._discard(previous, "reauthenticated", effects)
            if len(self.sessions) >= 64:
                self._discard(next(iter(self.sessions)), "capacity", effects)
            token = secrets.token_urlsafe(32)
            self.sessions[_digest(token)] = (time.monotonic() + self.seconds, account)
            return token, account

    def logout(self, previous: str, effects: list[dict[str, str]]) -> ReaderAccount | None:
        with self.lock:
            try:
                self._refresh(effects)
            except AccountError:
                # Refresh has already revoked every session.
                return None
            return self._discard(previous, "logout", effects)


def _cookie_digest(env: dict[str, Any]) -> str:
    try:
        return _digest(SimpleCookie(env.get("HTTP_COOKIE", ""))[_COOKIE].value)
    except KeyError, CookieError, ValueError:
        return ""


def _login_page(template: bytes, path: str) -> bytes:
    # Never disclose route membership to unauthenticated visitors.
    field = b""
    if path != "/" and re.fullmatch(r"/(?:[A-Za-z0-9_.~-]+/)+(?:index[.]html)?", path):
        field = f'<input type="hidden" name="return_to" value="{escape(path)}">'.encode()
    return template.replace(b"<!-- reader-return -->", field)


def _form(env: dict[str, Any]) -> tuple[str, str] | None:
    length = env.get("CONTENT_LENGTH", "")
    if (
        not re.fullmatch(r"[0-9]{1,3}", length)
        or not 1 <= int(length) <= 256
        or env.get("CONTENT_TYPE") != "application/x-www-form-urlencoded"
    ):
        return None
    data = env["wsgi.input"].read(int(length))
    if len(data) != int(length):
        return None
    try:
        fields = parse_qs(
            data.decode("ascii"),
            strict_parsing=True,
            max_num_fields=2,
            errors="strict",
            keep_blank_values=True,
        )
        if fields.keys() - {"key", "return_to"} or any(len(v) != 1 for v in fields.values()):
            return None
        return _digest(fields["key"][0]), fields.get("return_to", ["/"])[0]
    except ValueError, KeyError:
        return None


def create_app(
    snapshot_root: str | Path,
    *,
    origin: str,
    agent_hash: str,
    reader_hash: str | None = None,
    accounts_json: str | None = None,
    accounts_file: str | Path | None = None,
    team_snapshots: Mapping[tuple[str, ...], str | Path] | None = None,
    trust_proxy: bool = False,
    session_seconds: int = 28800,
    audit_store: ReaderAuditSink | None = None,
) -> Callable[[dict[str, Any], Any], list[bytes]]:
    """Load a baseline and optional team editions into a single-process WSGI application."""
    if not re.fullmatch(r"https://[a-z0-9][a-z0-9.-]*(?::[0-9]{1,5})?", origin):
        raise ReaderError("Set the exact HTTPS reader origin without a path.")
    try:
        directory = AccountDirectory(
            reader_hash=reader_hash,
            agent_hash=agent_hash,
            accounts_json=accounts_json,
            accounts_file=accounts_file,
        )
    except AccountError as exc:
        raise ReaderError(str(exc)) from exc
    if (
        type(trust_proxy) is not bool
        or type(session_seconds) is not int
        or not 1 <= session_seconds <= 86400
    ):
        raise ReaderError("Use a boolean proxy setting and a session lifetime up to one day.")
    try:
        validate_sink(audit_store, snapshot_root, accounts_file, *(team_snapshots or {}).values())
        baseline, agent_routes, baseline_refs = _snapshot(Path(snapshot_root), ())
        references: dict[tuple[str, ...], dict[str, str]] = {(): baseline_refs}
        editions: dict[tuple[str, ...], dict[str, bytes]] = {(): baseline}
        if team_snapshots is not None:
            for names, source in team_snapshots.items():
                teams = reader_teams(names)
                if teams in editions:
                    raise ReaderError("Configure each nonempty set of reader teams exactly once.")
                editions[teams], _, references[teams] = _snapshot(Path(source), teams)
    except (KeyError, ValueError, TypeError, AttributeError, OSError) as exc:
        raise ReaderError("Rebuild the malformed or unreadable protected reader snapshot.") from exc
    sessions = _Sessions(session_seconds, directory, frozenset(editions))
    limits = InMemoryRateLimitStore(clock=time.monotonic)
    # The sign-in form and agent always use the no-team edition.
    signin_limit = RateLimitRule("reader-signin", "tenant", 20, 60)
    agent_limit = RateLimitRule("reader-bearer", "tenant", 300, 60)
    login = baseline.get("/login.html", _LOGIN)
    retry = baseline.get("/retry.html", _LOGIN + b'<p role="alert">Invalid reader key.</p>')

    def app(env: dict[str, Any], start_response: Any) -> list[bytes]:
        path = env.get("PATH_INFO", "")
        method = env.get("REQUEST_METHOD")
        headers = list(_HEADERS)
        files = baseline
        actor = "anonymous"
        effects: list[dict[str, str]] = []
        issued = ""
        edition: tuple[str, ...] = ()
        action = "reader.read"
        if method == "POST":
            action = {"/session": "reader.login", "/logout": "reader.logout"}.get(
                path, "reader.request"
            )
        elif method not in {"GET", "HEAD"}:
            action = "reader.request"

        def reply(
            status: int,
            body: bytes = b"",
            mime: str = "text/plain; charset=utf-8",
            *,
            reason: str = "allowed",
        ) -> list[bytes]:
            public = status == 200 and (path == "/healthz" or path in _LOGIN_ASSETS)
            if audit_store is not None and not public:
                try:
                    event_id = record_decision(
                        audit_store,
                        actor=actor,
                        action=action,
                        target=resource_type(path),
                        method=method,
                        status=status,
                        reason=reason,
                        document_ref=references[edition].get(path),
                        session_effects=effects,
                    )
                except AuditUnavailable:
                    if issued:
                        sessions.logout(issued, [])
                    headers[:] = _HEADERS
                    status, body, mime = 503, b"", "text/plain; charset=utf-8"
                else:
                    headers.append(("X-Furatena-Audit-Id", event_id))
            headers.extend([("Content-Type", mime), ("Content-Length", str(len(body)))])
            start_response(f"{status} {HTTPStatus(status).phrase}", headers)
            return [] if method == "HEAD" else [body]

        if path == "/healthz" and method in {"GET", "HEAD"}:
            return reply(200, b"ok")
        scheme = env.get("HTTP_X_FORWARDED_PROTO") if trust_proxy else env.get("wsgi.url_scheme")
        if env.get("HTTP_HOST") != origin[8:] or scheme != "https":
            return reply(403, reason="transport")
        authorization = env.get("HTTP_AUTHORIZATION", "")
        if (method == "POST" and path == "/session") or (
            method in {"GET", "HEAD"} and authorization
        ):
            rule = signin_limit if method == "POST" else agent_limit
            decision = limits.consume(RateLimitRequest("reader", "shared", rule.name), [rule])
            if not decision.allowed:
                headers.append(("Retry-After", "60"))
                return reply(429, reason="rate_limited")
        if method == "POST" and path in {"/session", "/logout"}:
            if authorization or env.get("HTTP_ORIGIN") != origin:
                return reply(403, reason="origin_or_channel")
            signing_in = path == "/session"
            destination = "/"
            if signing_in:
                submitted = _form(env)
                if submitted is None:
                    return reply(400, reason="bad_form")
                supplied, requested = submitted
                try:
                    signed_in = sessions.login(_cookie_digest(env), supplied, effects)
                except AccountError:
                    return reply(503, reason="directory_unavailable")
                if signed_in is None:
                    return reply(401, _login_page(retry, requested), _HTML, reason="invalid_login")
                token, reader = signed_in
                issued = _digest(token)
                actor = reader_actor(reader.id)
                if (
                    requested in editions[reader.teams]
                    and requested.endswith(("/", "/index.html"))
                    and requested.isascii()
                ):
                    destination = requested
            else:
                previous = sessions.logout(_cookie_digest(env), effects)
                if previous is not None:
                    actor = reader_actor(previous.id)
                token = ""
            age = session_seconds if signing_in else 0
            headers.extend(
                [
                    (
                        "Set-Cookie",
                        f"{_COOKIE}={token}; Path=/; Secure; HttpOnly; SameSite=Lax; Max-Age={age}",
                    ),
                    ("Location", destination),
                ]
            )
            return reply(303)
        if method not in {"GET", "HEAD"}:
            return reply(405, reason="method")
        if path not in _LOGIN_ASSETS:
            try:
                account = sessions.current(_cookie_digest(env), effects)
            except AccountError:
                return reply(503, reason="directory_unavailable")
            if authorization:
                if not authorization.startswith("Bearer ") or not hmac.compare_digest(
                    _digest(authorization[7:]), agent_hash
                ):
                    return reply(401, reason="invalid_agent")
                actor = "agent"
                if path == "/me.json":
                    return reply(403, reason="agent_scope")
                if path not in agent_routes:
                    return reply(
                        403
                        if path in files or not path.endswith((".md", ".txt", ".json"))
                        else 404,
                        reason="agent_scope",
                    )
            elif account is None:
                return (
                    reply(401, _login_page(login, path), _HTML, reason="sign_in_required")
                    if path.endswith(("/", "/index.html"))
                    else reply(401, reason="sign_in_required")
                )
            else:
                actor = reader_actor(account.id)
                edition = account.teams
                files = editions[edition]
                if path == "/me.json" and account.id:
                    identity: dict[str, Any] = {"id": account.id}
                    if account.teams:
                        identity["teams"] = account.teams
                    return reply(200, json.dumps(identity).encode(), "application/json")
        if path not in files:
            return reply(404, reason="not_found")
        mime = (
            _HTML
            if path.endswith(("/", ".html"))
            else mimetypes.guess_type(path)[0] or "application/octet-stream"
        )
        return reply(200, files[path], mime)

    return app
