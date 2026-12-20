"""Operation-bound OAuth grants for the playground. Only opaque handles leave the gateway."""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from threading import Lock
from typing import Any
from urllib.parse import urlencode, urlsplit

from furatena.catalog.playground_live import exchange_token, validate_base_url
from furatena.catalog.playground_sandbox import SandboxError

_CALLBACK = "/docs-theme/local/examples/oauth.html"
_CODE = "authorization_code"
_MACHINE = "client_credentials"


@dataclass(frozen=True, slots=True)
class Provider:
    token_url: str
    authorize_url: str
    client_id: str
    secret: str = field(repr=False)
    grants: tuple[str, ...]
    scopes: tuple[str, ...]
    redirect: str
    auth: str

    @classmethod
    def load(cls, data: dict[str, Any], env: Mapping[str, str], gate: str) -> Provider:
        grants = data.get("grants", [_CODE])
        scopes = data.get("scopes", [])
        client = data.get("client_id")
        secret = env.get(data.get("client_secret_env", ""), "")
        auth = data.get("token_auth", "client_secret_basic" if secret else "none")
        redirect = data.get("redirect_path", _CALLBACK)
        if (
            data.keys()
            - {
                "client_id",
                "client_secret_env",
                "token_url",
                "authorization_url",
                "redirect_path",
                "scopes",
                "grants",
                "token_auth",
            }
            or not isinstance(grants, list)
            or not grants
            or len(grants) > 2
            or not all(g in (_CODE, _MACHINE) for g in grants)
            or len(set(grants)) != len(grants)
            or not isinstance(scopes, list)
            or len(scopes) > 64
            or not all(
                isinstance(s, str) and re.fullmatch(r"[\x21\x23-\x5b\x5d-\x7e]{1,128}", s)
                for s in scopes
            )
            or len(set(scopes)) != len(scopes)
            or not isinstance(client, str)
            or not re.fullmatch(r"[!-~]{1,512}", client)
            or client == gate
            or secret == gate
            or ("client_secret_env" in data and not secret)
            or (_MACHINE in grants and not secret)
            or auth not in (("client_secret_basic", "client_secret_post") if secret else ("none",))
            or not isinstance(redirect, str)
            or not redirect.endswith(_CALLBACK)
            or not re.fullmatch(r"/[\w./~-]+", redirect, re.ASCII)
            or "//" in redirect
            or {"..", "."}.intersection(redirect.split("/"))
        ):
            raise ValueError(
                "Check the OAuth grants, scopes, client credentials and callback path."
            )
        return cls(
            validate_base_url(data.get("token_url", "")),
            validate_base_url(data.get("authorization_url", "")) if _CODE in grants else "",
            client,
            secret,
            tuple(grants),
            tuple(scopes),
            redirect,
            auth,
        )

    def describe(self) -> dict[str, Any]:
        return {
            "provider": urlsplit(self.authorize_url or self.token_url).hostname,
            "grants": self.grants,
            "scopes": self.scopes,
            "redirect_path": self.redirect,
        }


@dataclass(slots=True, repr=False)
class _Grant:
    origin: str
    node: str
    scopes: list[str]
    deadline: float
    state: str = ""
    verifier: str = ""
    access: str = ""
    refresh: str = ""
    expires: float = 0


class OAuth:
    """Short-lived in-process state. Consume pending and rotating handles atomically."""

    def __init__(self, provider: Provider):
        self.provider = provider
        self._lock = Lock()
        self._sessions: dict[str, _Grant] = {}

    def _store(self, grant: _Grant) -> str:
        handle = secrets.token_urlsafe(32)
        with self._lock:
            now = time.monotonic()
            self._sessions = {k: v for k, v in self._sessions.items() if now < v.deadline}
            if len(self._sessions) >= 100:
                raise SandboxError(429, "Too many active authorizations. Try again later.")
            self._sessions[handle] = grant
        return handle

    def _lookup(self, origin: str, node: str, handle: object, *, consume: bool = False) -> _Grant:
        with self._lock:
            grant = self._sessions.get(handle) if isinstance(handle, str) else None
            if (
                grant is None
                or grant.origin != origin
                or grant.node != node
                or time.monotonic() >= grant.deadline
            ):
                raise SandboxError(410, "Authorization expired. Connect again.")
            if consume:
                del self._sessions[str(handle)]
            return grant

    def credential(self, origin: str, node: str, handle: object) -> str:
        grant = self._lookup(origin, node, handle)
        if not grant.access or time.monotonic() >= grant.expires:
            raise SandboxError(401, "Refresh or reconnect before sending.")
        return grant.access

    async def run(
        self, origin: str, node: str, action: str, data: dict[str, Any]
    ) -> dict[str, Any]:
        provider = self.provider
        expected = {
            "oauth_start": {"grant", "scopes"},
            "oauth_finish": {"connection", "code", "state"},
            "oauth_refresh": {"connection"},
            "oauth_disconnect": {"connection"},
        }
        if expected.get(action) != data.keys():
            raise SandboxError(400, "Check the OAuth action and fields.")
        if action == "oauth_start":
            flow = data["grant"]
            scopes = data["scopes"]
            if (
                flow not in provider.grants
                or not isinstance(scopes, list)
                or len(scopes) > len(provider.scopes)
                or not all(s in provider.scopes for s in scopes)
                or len(set(scopes)) != len(scopes)
                or (provider.scopes and not scopes)
            ):
                raise SandboxError(400, "Select an approved grant and scope.")
            grant = _Grant(origin, node, scopes, time.monotonic() + 300)
            scope = {"scope": " ".join(scopes)} if scopes else {}
            if flow == _CODE:
                grant.state = secrets.token_urlsafe(32)
                grant.verifier = secrets.token_urlsafe(48)
                digest = hashlib.sha256(grant.verifier.encode()).digest()
                params = {
                    "client_id": provider.client_id,
                    "response_type": "code",
                    "state": grant.state,
                    "redirect_uri": origin + provider.redirect,
                    "code_challenge_method": "S256",
                    "code_challenge": base64.urlsafe_b64encode(digest).decode().rstrip("="),
                    **scope,
                }
                return {
                    "connection": self._store(grant),
                    "state": grant.state,
                    "url": provider.authorize_url + "?" + urlencode(params),
                }
            form = {"grant_type": _MACHINE, **scope}
        else:
            grant = self._lookup(origin, node, data["connection"], consume=True)
            if action == "oauth_disconnect":
                return {"disconnected": True}
            if action == "oauth_finish":
                code = data["code"]
                if (
                    not grant.state
                    or not isinstance(data["state"], str)
                    or not hmac.compare_digest(grant.state.encode(), data["state"].encode())
                    or not isinstance(code, str)
                    or not re.fullmatch(r"[!-~]{1,4096}", code)
                ):
                    raise SandboxError(400, "Invalid authorization response. Connect again.")
                form = {
                    "grant_type": _CODE,
                    "code": code,
                    "code_verifier": grant.verifier,
                    "redirect_uri": origin + provider.redirect,
                }
            elif grant.refresh:
                form = {"grant_type": "refresh_token", "refresh_token": grant.refresh}
            else:
                raise SandboxError(400, "Connect again to renew access.")
        result = await exchange_token(
            provider.token_url, form, provider.client_id, provider.secret, provider.auth
        )
        access = result.get("access_token")
        refresh = result.get("refresh_token", grant.refresh)
        ttl = result.get("expires_in", 900)
        granted = result.get("scope", " ".join(grant.scopes))
        if (
            str(result.get("token_type", "")).lower() != "bearer"
            or not isinstance(access, str)
            or len(access) > 16384
            or not re.fullmatch(r"[a-zA-Z0-9._~+/-]+=*", access)
            or not isinstance(refresh, str)
            or len(refresh) > 16384
            or not re.fullmatch(r"[1-9][0-9]{0,9}", str(ttl))
            or not isinstance(granted, str)
            or not set(granted.split()) <= set(grant.scopes)
            or (grant.scopes and not granted.split())
        ):
            raise SandboxError(502, "Invalid OAuth grant or unexpected scopes. Connect again.")
        now = time.monotonic()
        lifetime = min(int(ttl), 3600)
        if form["grant_type"] == _MACHINE:
            refresh = ""
        active = _Grant(
            origin,
            node,
            granted.split(),
            now + (3600 if refresh else lifetime),
            access=access,
            refresh=refresh,
            expires=now + lifetime,
        )
        return {
            "connection": self._store(active),
            "expires_in": lifetime,
            "refreshable": bool(refresh),
            "scopes": active.scopes,
        }
