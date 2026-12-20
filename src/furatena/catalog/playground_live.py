"""Single-use, deadline-bound HTTPS transport for approved playground operations."""

from __future__ import annotations

import asyncio
import base64
import io
import ipaddress
import json
import re
import socket
import ssl
from http.client import HTTPException, parse_headers
from typing import Any
from urllib.parse import quote_plus, urlencode, urlsplit

_TIMEOUT = 10.0
_MAX_BYTES = 256 * 1024
_MAX_HEADERS = 16 * 1024
_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_PATH = re.compile(r"/[a-zA-Z0-9_~./-]*")


class LiveError(Exception):
    """Public transport failure without upstream details."""

    def __init__(self, status: int = 502) -> None:
        self.status = status
        super().__init__("Upstream timed out" if status == 504 else "Upstream request failed")


PUBLIC_HEADERS = frozenset(
    {
        "Accept-Language",
        "X-Request-ID",
        "If-None-Match",
        "If-Match",
        "Prefer",
        "X-GitHub-Api-Version",
    }
)


def valid_headers(
    values: object, allowed: tuple[str, ...] | frozenset[str] = PUBLIC_HEADERS
) -> bool:
    return isinstance(values, dict) and all(
        name in allowed and isinstance(value, str) and re.fullmatch(r"[ -~]{1,512}", value)
        for name, value in values.items()
    )


def auth_header(
    header: str, scheme: str, cookie: str, credential: str
) -> tuple[str, tuple[str, ...]]:
    """Return one operator-pinned header and all secret forms to check for echoes."""
    if not re.fullmatch(r"[!-~]+", credential):
        raise ValueError("Supply a nonempty credential using printable ASCII without spaces.")
    if header == "Authorization":
        if scheme in {"bearer", "oauth2"}:
            return "Authorization: Bearer " + credential, (credential,)
        if scheme == "basic":
            user, _, password = credential.partition(":")
            if user and password:
                encoded = base64.b64encode(credential.encode("ascii")).decode()
                return "Authorization: Basic " + encoded, (credential, password, encoded)
    if scheme == "api_key" and header == "X-API-Key":
        return "X-API-Key: " + credential, (credential,)
    if (
        scheme == "cookie"
        and header == "Cookie"
        and re.fullmatch(r"[\w.-]{1,64}", cookie, re.ASCII)
        and not any(c in credential for c in '";,\\')
    ):
        return f"Cookie: {cookie}={credential}", (credential,)
    raise ValueError("Check the upstream authentication scheme, header and credential format.")


def _public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address) and (
        ip.is_site_local or ip.ipv4_mapped or ip.scope_id
    ):
        return False
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


def _safe_path(path: str) -> bool:
    return (
        bool(_PATH.fullmatch(path))
        and "//" not in path
        and not {".", ".."}.intersection(path.split("/"))
    )


def validate_base_url(base_url: str) -> str:
    """Normalize an operator's HTTPS origin and optional fixed path prefix."""
    invalid = "Expected a public HTTPS base URL with an optional path prefix"
    if (
        not isinstance(base_url, str)
        or not re.fullmatch(r"[!-~]+", base_url)
        or any(c in base_url for c in "?#@%\\")
    ):
        raise ValueError(invalid)
    try:
        url = urlsplit(base_url)
        host = url.hostname
        port = url.port
    except ValueError:
        raise ValueError(invalid) from None
    if (
        url.scheme != "https"
        or not host
        or port == 0
        or url.netloc.endswith(":")
        or not _safe_path(url.path or "/")
    ):
        raise ValueError(invalid)
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        labels = host.split(".")
        if (
            len(host) > 253
            or len(labels) < 2
            or re.fullmatch(r"0x[0-9a-f]+|[0-9]+", labels[-1])
            or labels[-1] in {"localhost", "local", "internal"}
            or not all(_LABEL.fullmatch(label) for label in labels)
        ):
            raise ValueError(invalid) from None
        authority = host
    else:
        if not _public(host):
            raise ValueError(invalid)
        authority = f"[{address}]" if address.version == 6 else str(address)
    if port and port != 443:
        authority += f":{port}"
    return "https://" + authority + url.path.rstrip("/")


async def _connect(host: str, port: int) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    # Reject mixed answers too. Connect to a numeric address only, retaining
    # the configured hostname for both SNI and certificate verification.
    loop = asyncio.get_running_loop()
    answers = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    if not answers or not all(_public(str(answer[4][0])) for answer in answers):
        raise LiveError()
    family, _, _, _, endpoint = answers[0]
    return await asyncio.open_connection(
        str(endpoint[0]),
        port,
        family=family,
        flags=socket.AI_NUMERICHOST,
        ssl=await asyncio.to_thread(ssl.create_default_context),
        server_hostname=host,
        ssl_shutdown_timeout=1,
        limit=_MAX_HEADERS,
    )


async def _read_body(reader: asyncio.StreamReader, length: str | None, transfer: str) -> bytes:
    if transfer:
        if transfer != "chunked" or length is not None:
            raise LiveError()
        data = bytearray()
        overhead = 0
        while True:
            line = await reader.readuntil(b"\r\n")
            overhead += len(line) + 2
            size = line[:-2].partition(b";")[0]
            if overhead > _MAX_HEADERS or not re.fullmatch(rb"[0-9a-fA-F]+", size):
                raise LiveError()
            count = int(size, 16)
            if count > _MAX_BYTES - len(data):
                raise LiveError()
            data.extend(await reader.readexactly(count))
            if await reader.readexactly(2) != b"\r\n":
                raise LiveError()
            if not count:
                return bytes(data)
    if length is not None:
        if not re.fullmatch(r"[0-9]+", length) or int(length) > _MAX_BYTES:
            raise LiveError()
        return await reader.readexactly(int(length))

    # No framing length. Only EOF completes a connection-close response.
    data = bytearray()
    while block := await reader.read(_MAX_BYTES + 1 - len(data)):
        data.extend(block)
        if len(data) > _MAX_BYTES:
            raise LiveError()
    return bytes(data)


def _echo(value: object, secret: str) -> bool:
    if isinstance(value, dict):
        return any(secret in str(key) or _echo(item, secret) for key, item in value.items())
    if isinstance(value, list):
        return any(_echo(item, secret) for item in value)
    return secret in str(value)


async def _response(reader: asyncio.StreamReader, secrets: tuple[str, ...]) -> tuple[int, object]:
    head = await reader.readuntil(b"\r\n\r\n")
    if len(head) > _MAX_HEADERS:
        raise LiveError()
    line, _, fields = head.partition(b"\r\n")
    match = re.fullmatch(rb"HTTP/1\.[01] ([245][0-9]{2})(?: .*)?", line)
    if not match:
        raise LiveError()
    status = int(match[1])
    if status in (204, 205):
        return status, None
    headers = parse_headers(io.BytesIO(fields))
    if headers.defects or any(
        len(headers.get_all(name, [])) > 1
        for name in ("Content-Type", "Content-Encoding", "Transfer-Encoding", "Content-Length")
    ):
        raise LiveError()
    mime = headers.get_content_type()
    if mime != "application/json" and not (
        mime.startswith("application/") and mime.endswith("+json")
    ):
        raise LiveError()
    if headers.get("Content-Encoding", "identity").lower() != "identity":
        raise LiveError()
    raw = await _read_body(
        reader, headers.get("Content-Length"), headers.get("Transfer-Encoding", "").lower()
    )
    result = json.loads(raw.decode("utf-8"))
    # Reject non-finite numbers, lone surrogates and credentials, including
    # credentials that were escaped in the incoming JSON.
    json.dumps(result, allow_nan=False, ensure_ascii=False).encode()
    if any(secret.encode() in raw or _echo(result, secret) for secret in secrets):
        raise LiveError()
    return status, result


async def execute_live(
    *,
    base_url: str,
    method: str,
    target: str,
    body: dict[str, object] | None,
    credential: str | None,
    header: str = "Authorization",
    scheme: str = "",
    cookie_name: str = "",
    headers: dict[str, str] | None = None,
) -> tuple[int, object]:
    """Submit one approved operation. Never follow redirects or forward browser headers."""
    try:
        base = urlsplit(validate_base_url(base_url))
        if (
            not base.hostname
            or method not in {"GET", "POST", "PUT", "PATCH", "DELETE"}
            or (method in {"GET", "DELETE"} and body is not None)
            or not _safe_path(target.partition("?")[0])
            or not re.fullmatch(r"[!-~]+", target)
            or "#" in target
            or "\\" in target
            or header not in {"Authorization", "X-API-Key", "Cookie"}
            or (headers is not None and not valid_headers(headers))
        ):
            raise LiveError()
        request = [
            f"{method} {base.path}{target} HTTP/1.1",
            f"Host: {base.netloc}",
            "Connection: close",
            "Accept: application/json",
            "Accept-Encoding: identity",
        ]
        request.extend(f"{key}: {value}" for key, value in (headers or {}).items())
        secrets: tuple[str, ...] = ()
        if credential is not None:
            scheme = scheme or ("api_key" if header == "X-API-Key" else "bearer")
            line, secrets = auth_header(header, scheme, cookie_name, credential)
            request.append(line)
        payload = b""
        if body is not None:
            payload = json.dumps(body, allow_nan=False, separators=(",", ":")).encode()
            request.extend(("Content-Type: application/json", f"Content-Length: {len(payload)}"))
        wire = ("\r\n".join(request) + "\r\n\r\n").encode("ascii") + payload

        return await _send(base.hostname, base.port or 443, wire, secrets)
    except ValueError, TypeError, RecursionError:
        raise LiveError() from None


async def exchange_token(
    endpoint: str, fields: dict[str, str], client: str, secret: str, auth: str
) -> dict[str, Any]:
    """POST only to the pinned token endpoint, with the same DNS, TLS and response limits."""
    url = urlsplit(validate_base_url(endpoint))
    if not url.hostname:
        raise LiveError()
    request = [
        f"POST {url.path or '/'} HTTP/1.1",
        f"Host: {url.netloc}",
        "Connection: close",
        "Accept: application/json",
        "Accept-Encoding: identity",
        "Content-Type: application/x-www-form-urlencoded",
    ]
    form = fields.copy()
    if auth == "client_secret_basic":
        pair = quote_plus(client) + ":" + quote_plus(secret)
        request.append("Authorization: Basic " + base64.b64encode(pair.encode()).decode())
    else:
        form["client_id"] = client
        if auth == "client_secret_post":
            form["client_secret"] = secret
    body = urlencode(form).encode()
    request.append(f"Content-Length: {len(body)}")
    wire = ("\r\n".join(request) + "\r\n\r\n").encode("ascii") + body
    status, result = await _send(url.hostname, url.port or 443, wire, ())
    if status != 200 or not isinstance(result, dict) or "error" in result:
        raise LiveError()
    keys = ("access_token", "token_type", "expires_in", "refresh_token", "scope")
    return {name: value for name, value in result.items() if isinstance(name, str) and name in keys}


async def _send(host: str, port: int, wire: bytes, secrets: tuple[str, ...]) -> tuple[int, object]:
    try:
        async with asyncio.timeout(_TIMEOUT):
            reader, writer = await _connect(host, port)
            try:
                writer.write(wire)
                await writer.drain()
                return await _response(reader, secrets)
            finally:
                writer.close()
    except TimeoutError:
        raise LiveError(504) from None
    except (
        OSError,
        ValueError,
        TypeError,
        RecursionError,
        EOFError,
        asyncio.LimitOverrunError,
        HTTPException,
    ):
        raise LiveError() from None
