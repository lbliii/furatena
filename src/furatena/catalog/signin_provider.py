"""Trusted provider configuration and the server side of authorization code sign-in."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import ssl
from dataclasses import dataclass, field
from http.client import HTTPException, HTTPSConnection
from typing import Any
from urllib.parse import urlencode, urlsplit

import jwt

from furatena.catalog.team_store import TeamError

ROOT = "/_fura/v1/signin"
GITHUB = "https://github.com"


def _check_url(value: str, *, origin: bool = False) -> str:
    parts = urlsplit(value)
    if (
        parts.scheme != "https"
        or not parts.hostname
        or parts.username is not None
        or parts.fragment
        or parts.query
        or "\\" in value
        or any(c.isspace() for c in value)
        or (origin and parts.path)
    ):
        raise ValueError("Use an HTTPS sign-in address without credentials, query or fragment.")
    return value


@dataclass(frozen=True, slots=True)
class Provider:
    name: str
    origin: str
    client_id: str
    secret: str = field(repr=False)
    issuer: str
    authorize: str
    token: str
    keys: str = ""
    group: str = ""

    @property
    def callback(self) -> str:
        return f"{self.origin}{ROOT}/{self.name}/callback"

    @property
    def realm(self) -> str:
        # Changing the required organization group invalidates older browser sessions.
        return hashlib.sha256(
            json.dumps([self.issuer, self.client_id, self.group]).encode()
        ).hexdigest()

    def location(self, state: str, verifier: str, nonce: str) -> str:
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        args = {
            "client_id": self.client_id,
            "state": state,
            "redirect_uri": self.callback,
            "response_type": "code",
            "code_challenge_method": "S256",
            "code_challenge": challenge.decode().rstrip("="),
        }
        if self.name == "work":
            args.update(scope="openid", nonce=nonce, prompt="login")
        else:
            args.update(scope="")
        return self.authorize + "?" + urlencode(args)

    def identify(self, code: str, verifier: str, nonce: str) -> tuple[str, str]:
        try:
            tokens = _json(
                self.token,
                fields={
                    "client_id": self.client_id,
                    "client_secret": self.secret,
                    "code": code,
                    "code_verifier": verifier,
                    "redirect_uri": self.callback,
                    "grant_type": "authorization_code",
                },
            )
            if self.name == "github":
                access = tokens["access_token"]
                if not isinstance(access, str) or not access or tokens.get("scope"):
                    raise ValueError("Use a dedicated GitHub application without any extra scopes.")
                user = _json("https://api.github.com/user", bearer=access)
                if type(user["id"]) is not int or user["id"] < 1 or user["type"] != "User":
                    raise ValueError("Select a personal GitHub account for contributor sign-in.")
                return str(user["id"]), str(user["login"])[:80]
            return self._subject(tokens["id_token"], nonce), "Work account"
        except (
            HTTPException,
            OSError,
            ValueError,
            KeyError,
            TypeError,
            jwt.PyJWTError,
            OverflowError,
        ):
            raise TeamError(
                401, "Sign-in could not be verified. Restart with the correct account."
            ) from None

    def _subject(self, encoded: str, nonce: str) -> str:
        header = jwt.get_unverified_header(encoded)
        kid = header.get("kid")
        if not isinstance(kid, str) or not kid or header.get("alg") != "RS256" or "crit" in header:
            raise ValueError("Expected a supported signing key.")
        keys = [
            k
            for k in _json(self.keys)["keys"]
            if isinstance(k, dict)
            and k.get("kid") == kid
            and k.get("use", "sig") == "sig"
            and k.get("alg", "RS256") == "RS256"
            and k.get("kty") == "RSA"
        ]
        if len(keys) != 1:
            raise ValueError("Select one signing key from the configured issuer.")
        key = jwt.PyJWK.from_dict(keys[0], algorithm="RS256").key
        claims = jwt.decode(
            encoded,
            key,
            algorithms=["RS256"],
            issuer=self.issuer,
            audience=self.client_id,
            options={"strict_aud": True, "require": ["exp", "iss", "iat", "sub", "aud", "nonce"]},
        )
        sub = claims["sub"]
        groups = claims.get("groups")
        if (
            not isinstance(sub, str)
            or not sub.strip()
            or len(sub) > 255
            or claims["nonce"] != nonce
            or claims.get("azp", self.client_id) != self.client_id
            or not isinstance(groups, list)
            or self.group not in groups
        ):
            raise ValueError("The work account does not meet the organization policy.")
        return sub


def providers() -> dict[str, Provider]:
    origin = _check_url(os.environ.get("FURA_SIGNIN_ORIGIN", ""), origin=True)
    settings = {
        "GITHUB_CLIENT_ID": os.environ.get("FURA_GITHUB_CLIENT_ID", ""),
        "GITHUB_CLIENT_SECRET": os.environ.get("FURA_GITHUB_CLIENT_SECRET", ""),
        "OIDC_ISSUER": os.environ.get("FURA_OIDC_ISSUER", ""),
        "OIDC_AUTHORIZE_URL": os.environ.get("FURA_OIDC_AUTHORIZE_URL", ""),
        "OIDC_TOKEN_URL": os.environ.get("FURA_OIDC_TOKEN_URL", ""),
        "OIDC_JWKS_URL": os.environ.get("FURA_OIDC_JWKS_URL", ""),
        "OIDC_CLIENT_ID": os.environ.get("FURA_OIDC_CLIENT_ID", ""),
        "OIDC_CLIENT_SECRET": os.environ.get("FURA_OIDC_CLIENT_SECRET", ""),
        "OIDC_GROUP": os.environ.get("FURA_OIDC_GROUP", ""),
    }

    def required(key: str) -> str:
        value = settings[key].strip()
        if not value:
            raise ValueError(f"Complete the sign-in configuration for FURA_{key}.")
        return value

    result = {}
    if any(v for k, v in settings.items() if k.startswith("GITHUB_")):
        result["github"] = Provider(
            "github",
            origin,
            required("GITHUB_CLIENT_ID"),
            required("GITHUB_CLIENT_SECRET"),
            GITHUB,
            GITHUB + "/login/oauth/authorize",
            GITHUB + "/login/oauth/access_token",
        )
    if any(v for k, v in settings.items() if k.startswith("OIDC_")):
        result["work"] = Provider(
            "work",
            origin,
            required("OIDC_CLIENT_ID"),
            required("OIDC_CLIENT_SECRET"),
            _check_url(required("OIDC_ISSUER")),
            _check_url(required("OIDC_AUTHORIZE_URL")),
            _check_url(required("OIDC_TOKEN_URL")),
            _check_url(required("OIDC_JWKS_URL")),
            required("OIDC_GROUP"),
        )
    if "work" in result and result["work"].issuer.rstrip("/") == GITHUB:
        raise ValueError("Configure an independent work identity issuer separate from GitHub.")
    return result


def _json(url: str, *, fields: dict[str, str] | None = None, bearer: str = "") -> dict[str, Any]:
    """Exactly one bounded HTTPS request to an operator-selected endpoint. Never follow redirects."""
    parts = urlsplit(url)
    headers = {"User-Agent": "Furatena", "Accept": "application/json"}
    body = None
    if fields:
        body = urlencode(fields).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    if bearer:
        headers["Authorization"] = "Bearer " + bearer
    conn = HTTPSConnection(parts.netloc, timeout=8, context=ssl.create_default_context())
    try:
        conn.request("POST" if body else "GET", parts.path or "/", body, headers)
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError("Sign-in provider declined the request.")
        raw = response.read(524289)
        if len(raw) > 524288:
            raise ValueError("Sign-in provider response exceeds the size limit.")
        data = json.loads(raw)
        if not isinstance(data, dict) or "error" in data:
            raise ValueError("Invalid sign-in provider result.")
        return data
    finally:
        conn.close()
