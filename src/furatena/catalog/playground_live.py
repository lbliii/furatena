"""Single-use, deadline-bound HTTPS transport for approved playground operations."""

from __future__ import annotations

import asyncio
import io
import ipaddress
import json
import re
import socket
import ssl
from http.client import HTTPException, parse_headers
from urllib.parse import urlsplit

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


async def _response(reader: asyncio.StreamReader, secret: str | None) -> tuple[int, object]:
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
    if secret and (secret.encode() in raw or _echo(result, secret)):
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
            or header not in {"Authorization", "X-API-Key"}
        ):
            raise LiveError()
        request = [
            f"{method} {base.path}{target} HTTP/1.1",
            f"Host: {base.netloc}",
            "Connection: close",
            "Accept: application/json",
            "Accept-Encoding: identity",
        ]
        if credential is not None:
            if not re.fullmatch(r"[!-~]+", credential):
                raise LiveError()
            prefix = "Bearer " if header == "Authorization" else ""
            request.append(f"{header}: {prefix}{credential}")
        payload = b""
        if body is not None:
            payload = json.dumps(body, allow_nan=False, separators=(",", ":")).encode()
            request.extend(("Content-Type: application/json", f"Content-Length: {len(payload)}"))
        wire = ("\r\n".join(request) + "\r\n\r\n").encode("ascii") + payload

        async with asyncio.timeout(_TIMEOUT):
            reader, writer = await _connect(base.hostname, base.port or 443)
            try:
                writer.write(wire)
                await writer.drain()
                return await _response(reader, credential)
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
