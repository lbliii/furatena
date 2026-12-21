"""Public HTTP boundary for the shared docs and standalone API playground."""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from chirp.testing import TestClient

from furatena.catalog import playground
from furatena.catalog.playground_policy import ROUTE, public_endpoint
from furatena.cli.main import main

_ORIGIN = "https://docs.example.org"
_HEADERS = {"origin": _ORIGIN}
_NODE = {"operation_id": "getWidget", "node_id": "docs:latest:widgets/get"}
_SCOPE = {"tenant": "default", "site": "default", "mount": "docs", "edition": "latest"}
_ROUTE = {"method": "GET", "path": "/widgets/{id}"}
_EXEC = {**_NODE, "action": "execute", "path_params": {"id": "abc"}}
_ENV = {"READER": "r" * 32, "UPSTREAM": "server-only"}


def _settings():
    return {
        **_SCOPE,
        "origins": [_ORIGIN, "https://example.github.io"],
        "operations": {
            "getWidget": {**_ROUTE, "collection": "widgets", "query": ["q"], "live": True}
        },
        "seed": {"widgets": [{"id": "abc", "name": "Demo"}]},
        "live": {
            "enabled": True,
            "base_url": "https://api.example.org/v2",
            "access_token_env": "READER",
            "credential_env": "UPSTREAM",
        },
    }


def _export():
    return {
        "schema_version": 1,
        "operations": [
            {
                **_NODE,
                **_ROUTE,
                "auth": ["apiKey"],
                "provenance": {**_SCOPE, "provider": "openapi"},
                "try_it": {"modes": [{"id": "live", "available": True, "proxy_path": ROUTE}]},
            }
        ],
    }


def _client(config=None):
    return TestClient(
        playground.standalone(playground.Playground(config or _settings(), _export(), _ENV))
    )


def test_cors_and_request_limits():
    async def prove():
        client = _client()
        assert (await client.get("/healthz")).json == {"ok": True}
        options = await client.request(
            "OPTIONS",
            ROUTE,
            headers={
                **_HEADERS,
                "access-control-request-method": "POST",
                "access-control-request-headers": "authorization, content-type",
            },
        )
        assert options.status == 204
        assert options.header("Access-Control-Allow-Origin") == _ORIGIN
        assert options.header("Access-Control-Allow-Methods") == "POST"
        assert options.header("Access-Control-Allow-Credentials") is None
        for origin in ("", "null", "https://docs.example.org.other.example"):
            response = await client.post(
                ROUTE, headers={"origin": origin}, json={**_NODE, "action": "create"}
            )
            assert response.status == 403
            assert response.header("Access-Control-Allow-Origin") is None
        assert (await client.post(ROUTE, headers=_HEADERS, body=b"{}")).status == 415
        for body in (b"{", b"null", b'{"a":NaN}', b'{"x":"\\ud800"}'):
            failed = await client.post(
                ROUTE, headers={**_HEADERS, "content-type": "application/json"}, body=body
            )
            assert failed.status == 400
        assert (await client.post(ROUTE, headers=_HEADERS, json={"x": "a" * 32768})).status == 413

    asyncio.run(prove())


def test_sandbox_never_calls_upstream(monkeypatch):
    upstream = AsyncMock()
    monkeypatch.setattr(playground, "execute_live", upstream)
    config = _settings()
    del config["live"]
    client = _client(config)

    async def post(action, **fields):
        return await client.post(
            ROUTE, headers=_HEADERS, json={**_NODE, "action": action, **fields}
        )

    async def prove():
        description = await post("describe")
        assert description.json["sandbox"] and not description.json["live"]
        assert description.json["live_base_url"] is None
        assert description.header("Cache-Control") == "no-store"
        assert (await post("create", node_id="other")).status == 403
        assert (await post("create", operation_id="other")).status == 403
        assert (await post("execute", mode="live", path_params={"id": "abc"})).status == 403
        session = (await post("create")).json["session"]
        request = {**_EXEC, "mode": "sandbox", "session": session}
        other = await client.post(
            ROUTE, headers={"origin": "https://example.github.io"}, json=request
        )
        assert other.status == 410
        assert (await client.post(ROUTE, headers=_HEADERS, json=request)).json == {
            "status": 200,
            "body": {"id": "abc", "name": "Demo"},
        }
        fresh = (await post("reset", session=session)).json["session"]
        assert fresh != session
        assert (await client.post(ROUTE, headers=_HEADERS, json=request)).status == 410
        assert (await post("close", session=fresh)).json == {"closed": True}
        assert (await post("reset", session=fresh)).status == 410
        upstream.assert_not_awaited()

    asyncio.run(prove())


def test_live_uses_only_approved_route_and_server_secret(monkeypatch):
    upstream = AsyncMock(return_value=(422, {"message": "Invalid input"}))
    monkeypatch.setattr(playground, "execute_live", upstream)
    client = _client()
    auth = {**_HEADERS, "authorization": "Bearer " + _ENV["READER"]}
    request = {**_EXEC, "mode": "live", "query": {"q": "blue & green"}}

    async def prove():
        info = await client.post(ROUTE, headers=_HEADERS, json={**_NODE, "action": "describe"})
        assert info.json["live"] and info.json["query"] == ["q"]
        assert not any(secret in info.text for secret in _ENV.values())
        assert (await client.post(ROUTE, headers=_HEADERS, json=request)).status == 401
        for fields in (
            {"headers": {}},
            {"method": "POST"},
            {"url": "https://other.example"},
            {"session": "other"},
            {"query": {"other": "value"}},
            {"body": {}},
            {"path_params": {}},
            {"path_params": {"id": ".."}},
            {"path_params": {"id": "x%2fy"}},
        ):
            assert (
                await client.post(ROUTE, headers=auth, json={**request, **fields})
            ).status == 400
        upstream.assert_not_awaited()
        reply = await client.post(ROUTE, headers=auth, json=request)
        assert reply.json == {"status": 422, "body": {"message": "Invalid input"}}
        upstream.assert_awaited_once_with(
            method="GET",
            target="/widgets/abc?q=blue+%26+green",
            body=None,
            base_url="https://api.example.org/v2",
            credential=_ENV["UPSTREAM"],
            header="Authorization",
        )
        upstream.side_effect = playground.LiveError(504)
        assert (await client.post(ROUTE, headers=auth, json=request)).status == 504

    asyncio.run(prove())


def test_policy_fails_closed():
    config, manifest = _settings(), _export()
    for change in (
        {"origins": ["*"]},
        {"tenant": "other"},
        {"edition": "old"},
        {"seed": {}},
        {"operations": {"getWidget": {"method": "POST", "path": "/widgets/{id}"}}},
        {"live": {**config["live"], "credential_env": "READER"}},
        {"live": {**config["live"], "access_token_env": "UNKNOWN"}},
    ):
        with pytest.raises(ValueError):
            playground.Playground({**config, **change}, manifest, _ENV)
    manifest["operations"][0]["try_it"]["modes"][0]["available"] = False
    with pytest.raises(ValueError, match="live proxy"):
        playground.Playground(config, manifest, _ENV)
    for url in (
        "//bad.example" + ROUTE,
        "https://a@b.example" + ROUTE,
        "http://example.org" + ROUTE,
        ROUTE + "?key=123",
    ):
        with pytest.raises(ValueError):
            public_endpoint(url)


def test_incremental_export_retires_previous_gateway(tmp_path: Path, monkeypatch):
    site = tmp_path / "portal"
    main(["init", str(site), "--name", "Atlas", "--starter", "api-portal"])
    args = ["--app-root", str(site)]
    main([*args, "build", "--catalog-only", "--workers", "1"])
    page = site / "public/api/rest/atlas-api/listwidgets/index.html"
    # A private runtime policy is never needed to publish or withdraw a URL.
    monkeypatch.setenv("FURA_PLAYGROUND_CONFIG", str(tmp_path / "absent.json"))
    for endpoint in (_ORIGIN + ROUTE, "https://new.example.org" + ROUTE, ""):
        monkeypatch.setenv("FURA_PLAYGROUND_URL", endpoint)
        main([*args, "build", "--incremental"])
        html = page.read_text(encoding="utf-8")
        assert f'data-playground-url="{endpoint}"' in html
        assert ('name="api-mode"' in html) == bool(endpoint)
        assert ("Playground access token" in html) == bool(endpoint)
        assert "absent.json" not in html


async def test_live_budget_shared_by_all_allowed_origins(monkeypatch):
    upstream = AsyncMock(return_value=(204, None))
    monkeypatch.setattr(playground, "execute_live", upstream)
    client = _client()
    headers = {**_HEADERS, "authorization": "Bearer " + _ENV["READER"]}
    for _ in range(60):
        assert (
            await client.post(ROUTE, headers=headers, json={**_EXEC, "mode": "live"})
        ).status == 200
    headers["origin"] = "https://example.github.io"
    assert (await client.post(ROUTE, headers=headers, json={**_EXEC, "mode": "live"})).status == 429
    assert upstream.await_count == 60
    assert (
        await client.post(ROUTE, headers=headers, json={**_NODE, "action": "create"})
    ).status == 200


async def test_approved_live_service_still_requires_per_operation_opt_in(monkeypatch):
    upstream = AsyncMock()
    monkeypatch.setattr(playground, "execute_live", upstream)
    config = _settings()
    del config["operations"]["getWidget"]["live"]
    client = _client(config)
    headers = {**_HEADERS, "authorization": "Bearer " + _ENV["READER"]}
    response = await client.post(ROUTE, headers=headers, json={**_EXEC, "mode": "live"})
    assert response.status == 403
    upstream.assert_not_awaited()


def test_public_get_demo_is_opt_in_and_credential_free(monkeypatch):
    upstream = AsyncMock(return_value=(200, {"name": "Widget"}))
    monkeypatch.setattr(playground, "execute_live", upstream)
    manifest = _export()
    config = _settings()
    config["demo"] = {"enabled": True, "base_url": "https://public.example.org"}
    rule = {
        **_ROUTE,
        "demo": True,
        "query": ["q"],
        "query_defaults": {"q": "blue"},
        "required_query": ["q"],
    }
    config["operations"]["getWidget"] = rule
    with pytest.raises(ValueError, match="public GET"):
        playground.Playground(config, manifest, _ENV)
    manifest["operations"][0]["auth"] = []
    for change in (
        {"credential_env": "UPSTREAM"},
        {"live": True},
        {"query_defaults": {"other": "red"}},
    ):
        with pytest.raises(ValueError):
            playground.Playground(
                {**config, "operations": {"getWidget": {**rule, **change}}}, manifest, _ENV
            )
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        with pytest.raises(ValueError, match="public GET"):
            playground.Playground(
                {**config, "operations": {"getWidget": {**rule, "method": method}}},
                {
                    "schema_version": 1,
                    "operations": [{**manifest["operations"][0], "method": method}],
                },
                _ENV,
            )

    async def prove():
        request = {**_EXEC, "mode": "demo", "query": {"q": "blue & green"}}
        for enabled in (False, True):
            config["demo"]["enabled"] = enabled
            client = TestClient(
                playground.standalone(playground.Playground(config, manifest, _ENV))
            )
            info = (
                await client.post(ROUTE, headers=_HEADERS, json={**_NODE, "action": "describe"})
            ).json
            assert info["demo"] is enabled and not info["live"]
            if not enabled:
                assert (await client.post(ROUTE, headers=_HEADERS, json=request)).status == 403
                continue
            assert info["query_defaults"] == {"q": "blue"}
            for change in (
                {"body": {}},
                {"session": "unexpected"},
                {"query": {}},
                {"query": {"q": " "}},
                {"query": {"key": "x"}},
                {"url": "https://example.org"},
            ):
                assert (
                    await client.post(ROUTE, headers=_HEADERS, json={**request, **change})
                ).status == 400
            assert (
                await client.post(
                    ROUTE, headers={**_HEADERS, "Authorization": "Bearer reader"}, json=request
                )
            ).status == 403
            upstream.assert_not_called()
            assert (await client.post(ROUTE, headers=_HEADERS, json=request)).json["status"] == 200
            upstream.assert_awaited_once_with(
                base_url=info["demo_base_url"],
                method="GET",
                target="/widgets/abc?q=blue+%26+green",
                body=None,
                credential=None,
                header="Authorization",
            )

    asyncio.run(prove())


@pytest.mark.parametrize(
    ("policy", "expected"),
    [
        ("default-src 'self'", "default-src 'self'; connect-src 'self' https://demo.example.org"),
        (
            "connect-src 'self'; img-src data:",
            "connect-src 'self' https://demo.example.org; img-src data:",
        ),
        ("connect-src 'none'", "connect-src 'none'"),
    ],
)
def test_external_gateway_csp_is_scoped_and_idempotent(policy, expected):
    from chirp.http.response import Response

    from furatena.catalog.csp import ShellStylesCSPMiddleware

    async def prove():
        response = Response("").with_header("Content-Security-Policy", policy)

        async def endpoint(_request):
            return response

        for url in ("", ROUTE):
            assert await ShellStylesCSPMiddleware(url)(None, endpoint) is response
        middleware = ShellStylesCSPMiddleware("https://demo.example.org" + ROUTE)
        for _ in range(2):
            response = await middleware(None, endpoint)
            assert dict(response.headers)["Content-Security-Policy"] == expected

    asyncio.run(prove())


async def test_live_header_policy_and_cookie_configuration(monkeypatch) -> None:
    config = _settings()
    rule = config["operations"]["getWidget"]
    rule["headers"] = ["Host"]
    with pytest.raises(ValueError):
        _client(config)
    rule["headers"] = ["Accept-Language"]
    config["live"].update(scheme="cookie", cookie_name="session")
    upstream = AsyncMock(return_value=(200, {}))
    monkeypatch.setattr(playground, "execute_live", upstream)
    client = _client(config)
    auth = {**_HEADERS, "authorization": "Bearer " + _ENV["READER"]}
    info = await client.post(ROUTE, headers=_HEADERS, json={**_NODE, "action": "describe"})
    assert info.json["live_auth"] == "cookie"
    assert info.json["headers"] == ["Accept-Language"]
    assert _ENV["UPSTREAM"] not in info.text
    for bad in (
        {"Cookie": "other"},
        {"Prefer": "respond-async"},
        {"Accept-Language": "en\r\nX: 1"},
    ):
        reply = await client.post(
            ROUTE, headers=auth, json={**_EXEC, "mode": "live", "headers": bad}
        )
        assert reply.status == 400
    upstream.assert_not_awaited()
    headers = {"Accept-Language": "de"}
    reply = await client.post(
        ROUTE, headers=auth, json={**_EXEC, "mode": "live", "headers": headers}
    )
    assert reply.status == 200
    assert upstream.await_args is not None
    assert upstream.await_args.kwargs["headers"] == headers
    assert upstream.await_args.kwargs["cookie_name"] == "session"


def _oauth_policy():
    config = _settings()
    config["live"].pop("credential_env")
    config["live"].update(
        scheme="oauth2",
        oauth2={
            "client_id": "atlas",
            "client_secret_env": "UPSTREAM",
            "token_url": "https://identity.example.org/token",
            "authorization_url": "https://identity.example.org/authorize",
            "scopes": ["read", "write"],
            "grants": ["authorization_code", "client_credentials"],
            "redirect_path": "/project/docs-theme/local/examples/oauth.html",
        },
    )
    return config


async def test_oauth_connections_are_bound_single_use_and_server_only(monkeypatch):
    import base64
    import hashlib
    from urllib.parse import parse_qs, urlsplit

    from furatena.catalog import playground_oauth

    client = _client(_oauth_policy())
    exchange = AsyncMock(
        return_value={
            "access_token": "server-bearer",
            "refresh_token": "server-refresh",
            "token_type": "Bearer",
            "expires_in": 900,
        }
    )
    upstream = AsyncMock(return_value=(200, {}))
    monkeypatch.setattr(playground_oauth, "exchange_token", exchange)
    monkeypatch.setattr(playground, "execute_live", upstream)
    headers = {**_HEADERS, "authorization": "Bearer " + _ENV["READER"]}

    async def call(action, *, auth=headers, status=200, **kwargs):
        reply = await client.post(ROUTE, headers=auth, json={**_NODE, "action": action, **kwargs})
        assert reply.status == status
        for value in (*_ENV.values(), "server-bearer", "server-refresh"):
            assert value not in reply.text
        return reply.json

    def start(**args):
        return call("oauth_start", grant="authorization_code", scopes=["read"], **args)

    assert (await call("describe", auth=_HEADERS))["oauth"]["scopes"] == ["read", "write"]
    await start(auth=_HEADERS, status=401)
    await start(status=400, token_url="https://other.test/token")
    await call("oauth_start", grant="client_credentials", scopes=["admin"], status=400)
    await call("execute", mode="live", path_params={"id": "abc"}, status=410)
    pending = await start()
    params = parse_qs(urlsplit(pending["url"]).query)
    assert params["redirect_uri"] == [_ORIGIN + "/project/docs-theme/local/examples/oauth.html"]
    assert params["code_challenge_method"] == ["S256"]
    assert params["scope"] == ["read"]
    await call(
        "oauth_finish", connection=pending["connection"], state="wrong", code="a", status=400
    )
    exchange.assert_not_awaited()
    pending = await start()
    params = parse_qs(urlsplit(pending["url"]).query)
    args = {"connection": pending["connection"], "state": pending["state"], "code": "example"}
    await call(
        "oauth_finish", auth={**headers, "origin": "https://example.github.io"}, status=410, **args
    )
    session = await call("oauth_finish", **args)
    assert exchange.await_args is not None
    form = exchange.await_args.args[1]
    assert form["grant_type"] == "authorization_code"
    digest = hashlib.sha256(form["code_verifier"].encode()).digest()
    assert params["code_challenge"] == [base64.urlsafe_b64encode(digest).decode().rstrip("=")]
    assert session["refreshable"]
    await call("oauth_finish", **args, status=410)
    rotated = await call("oauth_refresh", connection=session["connection"])
    assert exchange.await_args is not None
    assert exchange.await_args.args[1]["refresh_token"] == "server-refresh"
    await call("oauth_refresh", connection=session["connection"], status=410)
    execute = {"mode": "live", "connection": rotated["connection"], "path_params": {"id": "abc"}}
    await call("execute", **execute)
    assert upstream.await_args is not None
    assert upstream.await_args.kwargs["credential"] == "server-bearer"
    await call("oauth_disconnect", connection=rotated["connection"])
    await call("execute", **execute, status=410)
    machine = await call("oauth_start", grant="client_credentials", scopes=["read"])
    assert exchange.await_args is not None
    assert exchange.await_args.args[1] == {"grant_type": "client_credentials", "scope": "read"}
    assert not machine["refreshable"]
    exchange.return_value = {**exchange.return_value, "scope": "write"}
    await call("oauth_start", grant="client_credentials", scopes=["read"], status=502)


@pytest.mark.parametrize(
    "patch",
    [
        {"grants": ["password"]},
        {"authorization_url": "http://id.example.org"},
        {"token_url": "https://127.0.0.1"},
        {"client_secret_env": "READER"},
        {"redirect_path": "//external.example.org/docs-theme/local/examples/oauth.html"},
        {"scopes": ["read write"]},
        {"token_auth": "none"},
    ],
)
def test_reject_unsafe_oauth_policy(patch):
    config = _oauth_policy()
    config["live"]["oauth2"].update(patch)
    with pytest.raises(ValueError):
        _client(config)
