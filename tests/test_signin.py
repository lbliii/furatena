"""Sign-in contract using a local signed issuer and deterministic GitHub responses."""

from __future__ import annotations

import asyncio
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import jwt
import pytest
from chirp.testing import TestClient
from cryptography.hazmat.primitives.asymmetric import rsa

from furatena.catalog import signin_provider as oauth
from furatena.catalog.docs_app import DocsApp
from furatena.catalog.runtime import ServeConfig, ServeMode
from furatena.catalog.signin_store import SignIn
from furatena.catalog.team_store import TeamError, TeamStore

BASE = "https://docs.example.org"
ROOT = Path(__file__).resolve().parents[1]
PATH = oauth.ROOT


@pytest.fixture
def auth(tmp_path, monkeypatch):
    for k, v in {
        "SIGNIN_ORIGIN": BASE,
        "GITHUB_CLIENT_ID": "example",
        "GITHUB_CLIENT_SECRET": "fake",
        "OIDC_CLIENT_ID": "work",
        "OIDC_CLIENT_SECRET": "other",
        "OIDC_GROUP": "docs",
        "OIDC_ISSUER": "https://issuer.example.org",
        "OIDC_AUTHORIZE_URL": "https://issuer.example.org/auth",
        "OIDC_TOKEN_URL": "https://issuer.example.org/token",
        "OIDC_JWKS_URL": "https://issuer.example.org/keys",
        "TEAM_DB": str(tmp_path / "team.db"),
    }.items():
        monkeypatch.setenv("FURA_" + k, v)
    return SignIn(TeamStore(tmp_path / "team.db"), oauth.providers())


def start(auth, name="github", current="", link=False):
    location, cookie = auth.start(auth.providers[name], current, link)
    query = parse_qs(urlsplit(location).query)
    assert query["code_challenge_method"] == ["S256"] and "client_secret" not in query
    assert query["redirect_uri"] == [BASE + PATH + "/" + name + "/callback"]
    return cookie, query["state"][0]


def logged(auth, name, code, current="", link=False):
    binding, state = start(auth, name, current, link)
    return auth.finish(auth.providers[name], binding, current, state, code)


def test_personal_and_managed_membership_are_non_interchangeable(auth, monkeypatch):
    monkeypatch.setattr(oauth.Provider, "identify", lambda self, code, *_: (code, "Same name"))
    personal = logged(auth, "github", "one")
    home = auth.context(personal)["home"]
    auth.action(
        personal, "create", {"workspace_id": home, "title": "Guide", "body": "private proposal"}
    )
    with pytest.raises(TeamError):
        auth.store.execute("me", personal, {})
    with pytest.raises(TeamError):
        auth.action(personal, "invite", {"workspace_id": home, "role": "editor"})
    work = logged(auth, "work", "one", personal, True)
    assert auth.context(work)["linked"]
    assert auth.context(personal) is None
    space = auth.context(work)["home"]
    assert space != home
    with pytest.raises(TeamError):
        auth.action(work, "documents", {"workspace_id": home})
    inv = auth.action(work, "invite", {"workspace_id": space, "role": "editor"})
    owner = auth.store.execute("signup", "", {"name": "Same name", "workspace_name": "Other"})
    with pytest.raises(TeamError):
        auth.store.execute("accept", owner["session"], {"invitation": inv["invitation"]})
    other = logged(auth, "work", "two")
    auth.action(other, "accept", {"invitation": inv["invitation"]})
    who = auth.action(other, "me", {})["account_id"]
    auth.action(other, "create", {"workspace_id": space, "title": "Internal", "body": "internal"})
    auth.action(work, "remove", {"workspace_id": space, "account_id": who})
    with pytest.raises(TeamError):
        auth.action(other, "documents", {"workspace_id": space})
    personal = logged(auth, "github", "one")
    assert auth.context(personal)["linked"]
    assert len(auth.action(personal, "documents", {"workspace_id": home})["documents"]) == 1
    with pytest.raises(TeamError):
        auth.action(personal, "documents", {"workspace_id": space})
    with pytest.raises(TeamError, match="profiles"):
        logged(auth, "work", "two", personal, True)
    assert auth.context(personal)
    auth.action(personal, "logout", {})
    assert not auth.context(personal)


def test_browser_binding_single_use_and_expiry(auth, monkeypatch):
    monkeypatch.setattr(oauth.Provider, "identify", lambda *_: ("100", "Member"))
    cookie, state = start(auth)

    def finish(value):
        return auth.finish(auth.providers["github"], value, "", state, "code")

    with pytest.raises(TeamError):
        finish("other")
    with pytest.raises(TeamError):
        auth.finish(auth.providers["work"], cookie, "", state, "code")

    def attempt():
        try:
            return bool(finish(cookie))
        except TeamError:
            return False

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(lambda _: attempt(), range(2))) == [False, True]
    cookie, state = start(auth)
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + 301)
    with pytest.raises(TeamError):
        finish(cookie)


def test_work_proof_uses_signed_identity_and_required_group(auth, monkeypatch):
    provider = auth.providers["work"]
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    jwk["kid"] = "local"
    now = int(time.time())
    claims = {
        "sub": "stable",
        "iss": provider.issuer,
        "aud": "work",
        "exp": now + 120,
        "iat": now,
        "nonce": "expected",
        "groups": ["docs"],
        "email": "user@example.org",
    }

    def transport(url, **kwargs):
        if url == provider.keys:
            return {"keys": [jwk]}
        assert url == provider.token
        return {"id_token": encoded}

    monkeypatch.setattr(oauth, "_json", transport)

    def sign(data):
        return jwt.encode(data, key, algorithm="RS256", headers={"kid": "local"})

    encoded = sign(claims)
    assert provider.identify("code", "verifier", "expected")[0] == "stable"
    for bad in (
        {"iss": BASE},
        {"aud": "other"},
        {"groups": "docs"},
        {"groups": []},
        {"nonce": "other"},
        {"exp": now - 10},
        {"sub": ""},
        {"azp": "other"},
    ):
        encoded = sign(claims | bad)
        with pytest.raises(TeamError):
            provider.identify("code", "verifier", "expected")
    encoded = sign(claims)
    jwk["n"] = "Aw"
    with pytest.raises(TeamError):
        provider.identify("code", "verifier", "expected")


def test_web_roundtrip_and_draft_boundaries(auth, monkeypatch):
    def transport(url, *, fields=None, bearer=""):
        if url == auth.providers["github"].token:
            assert fields["code_verifier"] and fields["code"] == "sample"
            return {"access_token": "example-only", "scope": ""}
        assert url == "https://api.github.com/user" and bearer == "example-only"
        return {"id": 42, "login": "example-user", "type": "User"}

    monkeypatch.setattr(oauth, "_json", transport)

    def cookies(response):
        jar = SimpleCookie()
        for k, v in response.headers:
            if k.lower() == "set-cookie":
                jar.load(v)
        return jar

    async def run():
        docs = DocsApp.from_paths(
            ROOT / "app/docs.yaml",
            repo_root=ROOT,
            autodoc=False,
            serve=ServeConfig(ServeMode.PREVIEW, ROOT / "app/frozen", True, False),
        )
        h = {"host": "docs.example.org", "origin": BASE}
        async with TestClient(docs.create_app()) as c:
            assert 'href="/_fura/v1/signin"' in (await c.get("/", headers=h)).text
            r = await c.get(PATH, headers=h)
            assert r.status == 200 and "Continue with GitHub" in r.text
            assert "no-store" in dict(r.headers)["cache-control"]
            assert (
                await c.post(
                    PATH + "/github/start", headers=h | {"origin": "https://other.example.org"}
                )
            ).status == 403
            r = await c.post(PATH + "/github/start", headers=h)
            assert r.status == 303, r.text[:150]
            state = parse_qs(urlsplit(dict(r.headers)["location"]).query)["state"][0]
            binding = cookies(r)["__Host-fura-flow"]
            assert binding["httponly"] and binding["secure"]
            call = PATH + "/github/callback?state=" + state + "&code=sample"
            r = await c.get(call, headers=h | {"cookie": "__Host-fura-flow=" + binding.value})
            assert r.status == 303, r.text[:150]
            session = cookies(r)["__Host-fura-person"]
            assert (
                session["secure"] and session["httponly"] and session["samesite"].lower() == "lax"
            )
            h["cookie"] = "__Host-fura-person=" + session.value
            assert (await c.get(call, headers=h)).status == 400
            page = await c.get(PATH, headers=h)
            assert "same-origin" in [v for k, v in page.headers if k.lower() == "referrer-policy"]
            scope = re.search('name="workspace_id" value="([0-9a-f]+)"', page.text)
            assert scope
            fields = {"title": "<danger>", "body": "draft-canary", "workspace_id": scope[1]}
            assert (await c.post(PATH + "/draft", headers=h, data=fields)).status == 303
            # A second tab changes the browser's session before an open form is submitted.
            monkeypatch.setattr(oauth.Provider, "identify", lambda *_: ("another", "Other"))
            work = logged(auth, "work", "another")
            switched = h | {"cookie": "__Host-fura-person=" + work}
            assert "future members" in (await c.get(PATH, headers=switched)).text
            for payload in (fields, fields | {"document_id": "old", "revision": "1"}):
                assert (await c.post(PATH + "/draft", headers=switched, data=payload)).status == 409
            assert (
                auth.action(work, "documents", {"workspace_id": auth.context(work)["home"]})[
                    "documents"
                ]
                == []
            )
            page = await c.get(PATH, headers=h)
            assert "&lt;danger&gt;" in page.text
            result = await c.get("/search/semantic?q=draft-canary", headers=h)
            assert "draft-canary" not in json.dumps(json.loads(result.text)["results"])
            assert (await c.post(PATH + "/logout", headers=h)).status == 303
            assert "Continue with GitHub" in (await c.get(PATH, headers=h)).text

    asyncio.run(run())


def test_quota_never_prevents_logout(auth, monkeypatch):
    monkeypatch.setattr(oauth.Provider, "identify", lambda *_: ("person", "Person"))
    monkeypatch.setattr(time, "time", lambda: 1000000)
    token = logged(auth, "github", "one")
    with pytest.raises(TeamError) as rejected:
        for _ in range(121):
            auth.action(token, "me", {})
    assert rejected.value.status == 429
    auth.action(token, "logout", {})
    assert auth.context(token) is None
