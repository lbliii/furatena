"""Network-free contract tests of live playground HTTPS egress."""

from __future__ import annotations

import asyncio
import socket
import ssl
from unittest.mock import AsyncMock, Mock

import pytest

from furatena.catalog import playground_live as live

_BASE = "https://api.example.test:9443/v1/"
_JSON = b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
_OK = _JSON + b"Content-Length: 11\r\n\r\n" + b'{"ok":true}'
_SECRET = "operator-only-key"


def test_normalized_authority_and_prefix() -> None:
    assert live.validate_base_url(_BASE) == _BASE.rstrip("/")
    assert live.validate_base_url("https://API.example.test:443/") == "https://api.example.test"
    assert (
        live.validate_base_url("https://[2001:4860:4860::8888]") == "https://[2001:4860:4860::8888]"
    )


@pytest.mark.parametrize(
    "url",
    [
        "http://api.example.test",
        "https://user:pass@api.example.test",
        "https://localhost",
        "https://api.example.test:0",
        "https://api.example.test:65536",
        "https://api.example.test/../hidden",
        "https://api.example.test/%2f/",
        "https://api.example.test/v1?key=private",
        "https://api.example.test/#anchor",
        "https://api.example.test\\path",
        "https://api.example.test\r\n",
        "https://127.0.0.1",
        "https://127.1",
        "https://0x7f.0x01",
        "https://[::1]",
        "https://[fec0::1]",
        "https://[::ffff:224.0.0.1]",
        "https://[::ffff:10.0.0.1]",
        "https://[64:ff9b::a9fe:a9fe]",
        "https://224.0.0.1",
        "https://169.254.169.254",
    ],
)
def test_invalid_base_url(url: str) -> None:
    with pytest.raises(ValueError):
        live.validate_base_url(url)


def _reader(wire: bytes) -> asyncio.StreamReader:
    reader = asyncio.StreamReader(limit=live._MAX_HEADERS)
    reader.feed_data(wire)
    reader.feed_eof()
    return reader


def _writer() -> Mock:
    return Mock(drain=AsyncMock())


async def _call(
    *,
    method: str = "GET",
    target: str = "/books/7?fields=name%2Cauthor",
    body: dict[str, object] | None = None,
    credential: str | None = _SECRET,
    header: str = "Authorization",
) -> tuple[int, object]:
    return await live.execute_live(
        base_url=_BASE,
        method=method,
        target=target,
        body=body,
        credential=credential,
        header=header,
    )


def _address(ip: str):
    family = socket.AF_INET6 if ":" in ip else socket.AF_INET
    return family, socket.SOCK_STREAM, 6, "", (ip, 9443)


async def test_pin_public_answer_with_original_tls_name_and_operator_headers(monkeypatch) -> None:
    dns = AsyncMock(return_value=[_address("8.8.8.8")])
    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", dns)
    writer = _writer()
    connect = AsyncMock(return_value=(_reader(_OK), writer))
    monkeypatch.setattr(asyncio, "open_connection", connect)
    assert await _call() == (200, {"ok": True})
    dns.assert_awaited_once_with("api.example.test", 9443, type=socket.SOCK_STREAM)
    assert connect.await_args is not None
    assert connect.await_args.args == ("8.8.8.8", 9443)
    options = connect.await_args.kwargs
    assert options["flags"] == socket.AI_NUMERICHOST
    assert options["server_hostname"] == "api.example.test"
    assert options["ssl"].check_hostname
    assert options["ssl"].verify_mode == ssl.CERT_REQUIRED
    assert writer.write.call_args.args[0].split(b"\r\n") == [
        b"GET /v1/books/7?fields=name%2Cauthor HTTP/1.1",
        b"Host: api.example.test:9443",
        b"Connection: close",
        b"Accept: application/json",
        b"Accept-Encoding: identity",
        b"Authorization: Bearer operator-only-key",
        b"",
        b"",
    ]
    writer.close.assert_called_once()


@pytest.mark.parametrize("unsafe", ["10.0.0.1", "169.254.169.254", "::1", "ff02::1", "100.64.0.1"])
async def test_mixed_dns_answers_fail_before_connect(monkeypatch, unsafe) -> None:
    dns = AsyncMock(return_value=[_address("8.8.8.8"), _address(unsafe)])
    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", dns)
    connect = AsyncMock()
    monkeypatch.setattr(asyncio, "open_connection", connect)
    with pytest.raises(live.LiveError) as failed:
        await _call()
    assert failed.value.status == 502
    connect.assert_not_awaited()


@pytest.mark.parametrize(
    "changes",
    [
        {"method": "CONNECT"},
        {"method": "GET", "body": {}},
        {"method": "DELETE", "body": {"id": 1}},
        {"target": "//other.example.test/path"},
        {"target": "https://other.example.test/path"},
        {"target": "/path/../admin"},
        {"target": "/path/%2e%2e/admin"},
        {"target": "/path?x=1\r\nHost: other"},
        {"credential": "secret\r\nCookie: session"},
        {"header": "Host"},
    ],
)
async def test_invalid_request_does_not_connect(monkeypatch, changes) -> None:
    connect = AsyncMock()
    monkeypatch.setattr(live, "_connect", connect)
    with pytest.raises(live.LiveError):
        await _call(**changes)
    connect.assert_not_awaited()


async def test_json_body_alternate_auth_and_chunked_problem(monkeypatch) -> None:
    wire = (
        b"HTTP/1.1 422 Unprocessable Content\r\nContent-Type: application/problem+json\r\n"
        b"Transfer-Encoding: chunked\r\n\r\n"
        b'5\r\n{"bad\r\n7\r\n":true}\r\n0\r\n\r\n'
    )
    writer = _writer()
    monkeypatch.setattr(live, "_connect", AsyncMock(return_value=(_reader(wire), writer)))
    assert await _call(method="POST", body={"id": 7}, header="X-API-Key") == (422, {"bad": True})
    request = writer.write.call_args.args[0]
    assert b"Authorization:" not in request
    assert b"X-API-Key: operator-only-key\r\n" in request
    assert request.endswith(b'Content-Type: application/json\r\nContent-Length: 8\r\n\r\n{"id":7}')


@pytest.mark.parametrize(
    "wire",
    [
        b"HTTP/1.1 307 Temporary Redirect\r\nLocation: https://elsewhere.test/\r\n\r\n",
        b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n\r\n{}",
        _JSON + b"Content-Encoding: gzip\r\n\r\n{}",
        _JSON + b"Content-Length: 999999\r\n\r\n",
        _JSON + b"Content-Length: 3\r\n\r\n{}",
        _JSON + b"Content-Length: 2\r\nContent-Length: 2\r\n\r\n{}",
        _JSON + b"Transfer-Encoding: chunked\r\nContent-Length: 2\r\n\r\n{}",
        _JSON + b"Transfer-Encoding: chunked\r\n\r\n80000\r\n",
        _JSON + b"X-Fill: " + b"a" * live._MAX_HEADERS + b"\r\n\r\n{}",
        _JSON + b"\r\n" + b" " * live._MAX_BYTES + b"{}",
        _JSON + b"\r\n{bad}",
        _JSON + b"\r\n[1e9999]",
        _JSON + b'\r\n{"value":["Bearer operator-only-key"]}',
        _JSON + b'\r\n{"operator-only-\\u006bey": true}',
    ],
    ids=[
        "redirect",
        "html",
        "encoding",
        "oversize-declared",
        "incomplete",
        "duplicate-length",
        "ambiguous-framing",
        "oversize-chunk",
        "oversize-headers",
        "oversize-eof",
        "invalid-json",
        "nonfinite",
        "echo",
        "escaped-key-echo",
    ],
)
async def test_untrusted_response_discarded(monkeypatch, wire) -> None:
    writer = _writer()
    connect = AsyncMock(return_value=(_reader(wire), writer))
    monkeypatch.setattr(live, "_connect", connect)
    with pytest.raises(live.LiveError) as failed:
        await _call()
    assert failed.value.status == 502
    assert _SECRET not in str(failed.value)
    connect.assert_awaited_once()
    writer.close.assert_called_once()


async def test_total_deadline_closes_partial_response(monkeypatch) -> None:
    reader = asyncio.StreamReader()
    reader.feed_data(_JSON + b"Content-Length: 20\r\n\r\n{")
    writer = _writer()
    monkeypatch.setattr(live, "_connect", AsyncMock(return_value=(reader, writer)))
    monkeypatch.setattr(live, "_TIMEOUT", 0.01)
    with pytest.raises(live.LiveError) as failed:
        await _call()
    assert failed.value.status == 504
    writer.close.assert_called_once()


async def test_tls_error_details_not_published(monkeypatch) -> None:
    monkeypatch.setattr(live, "_connect", AsyncMock(side_effect=ssl.SSLError(_SECRET)))
    with pytest.raises(live.LiveError) as failed:
        await _call()
    assert failed.value.status == 502
    assert _SECRET not in str(failed.value)
    assert failed.value.__suppress_context__


@pytest.mark.parametrize(
    ("wire", "expected"),
    [
        (b"HTTP/1.1 204 No Content\r\n\r\n", (204, None)),
        (_JSON + b"\r\n" + b'["ok"]', (200, ["ok"])),
    ],
)
async def test_optional_credentials_and_connection_close(monkeypatch, wire, expected) -> None:
    writer = _writer()
    monkeypatch.setattr(live, "_connect", AsyncMock(return_value=(_reader(wire), writer)))
    assert await _call(credential=None) == expected
    assert b"Authorization:" not in writer.write.call_args.args[0]
    assert b"X-API-Key:" not in writer.write.call_args.args[0]


async def test_dns_is_part_of_total_deadline(monkeypatch) -> None:
    async def blocked(*args, **kwargs):
        await asyncio.Event().wait()

    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", blocked)
    monkeypatch.setattr(live, "_TIMEOUT", 0.01)
    with pytest.raises(live.LiveError) as failed:
        await _call()
    assert failed.value.status == 504


@pytest.mark.parametrize(
    ("scheme", "header", "secret", "line"),
    [
        ("basic", "Authorization", "foo:bar", "Authorization: Basic Zm9vOmJhcg=="),
        ("oauth2", "Authorization", "sample", "Authorization: Bearer sample"),
        ("cookie", "Cookie", "sample", "Cookie: session=sample"),
    ],
)
async def test_live_auth_and_rejection_of_echoes(monkeypatch, scheme, header, secret, line) -> None:
    writer = _writer()
    connect = AsyncMock(return_value=(_reader(_OK), writer))
    monkeypatch.setattr(live, "_connect", connect)

    async def send():
        return await live.execute_live(
            base_url=_BASE,
            method="GET",
            target="/books",
            body=None,
            credential=secret,
            header=header,
            scheme=scheme,
            cookie_name="session",
            headers={"Prefer": "return=minimal"},
        )

    await send()
    wire = writer.write.call_args.args[0].split(b"\r\n")
    assert line.encode() in wire and b"Prefer: return=minimal" in wire
    for value in (secret, secret.split(":")[-1], line.split()[-1]):
        raw = b'"' + value.encode() + b'"'
        connect.return_value = (
            _reader(_JSON + f"Content-Length: {len(raw)}\r\n\r\n".encode() + raw),
            _writer(),
        )
        with pytest.raises(live.LiveError):
            await send()


async def test_oauth_form_transport(monkeypatch) -> None:
    writer = _writer()
    payload = b'{"access_token":"test", "extras":"drop"}'
    stream = _reader(_JSON + f"Content-Length: {len(payload)}\r\n\r\n".encode() + payload)
    monkeypatch.setattr(live, "_connect", AsyncMock(return_value=(stream, writer)))
    result = await live.exchange_token(
        "https://id.example.org/oauth/token",
        {"grant_type": "authorization_code", "code": "A&B=2"},
        "abc",
        "def",
        "client_secret_basic",
    )
    assert result == {"access_token": "test"}
    wire = writer.write.call_args.args[0]
    assert wire.startswith(b"POST /oauth/token HTTP/1.1\r\nHost: id.example.org\r\n")
    assert b"Authorization: Basic YWJjOmRlZg==\r\n" in wire
    assert wire.endswith(b"grant_type=authorization_code&code=A%26B%3D2")
