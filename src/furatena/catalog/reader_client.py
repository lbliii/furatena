"""Anonymous public reader calls shared by Studio and release checks."""

import http.client
import json
from typing import Any
from urllib.parse import urlsplit


def reader_tool(origin: str, name: str, arguments: dict[str, str]) -> dict[str, Any]:
    """Run a public reader question without sending the deployment credential."""
    from milo.jsonrpc import MCP_PROTOCOL_VERSION_META_KEY, MCP_VERSION

    parsed = urlsplit(origin)
    if (
        parsed.username is not None
        or not parsed.hostname
        or parsed.path.strip("/")
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Supply the public reader origin without credentials, query or path.")
    if parsed.scheme == "https":
        conn: http.client.HTTPConnection = http.client.HTTPSConnection(parsed.netloc, timeout=5)
    elif parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost", "::1"}:
        conn = http.client.HTTPConnection(parsed.netloc, timeout=5)
    else:
        raise ValueError("Use HTTPS or a local loopback reader for testing.")
    try:
        params = {
            "_meta": {
                MCP_PROTOCOL_VERSION_META_KEY: MCP_VERSION,
                "io.modelcontextprotocol/clientCapabilities": {},
                "io.modelcontextprotocol/clientInfo": {"name": "studio", "version": "1"},
            },
            "name": name,
            "arguments": arguments,
        }
        conn.request(
            "POST",
            "/mcp/docs",
            body=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params}),
            headers={
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
                "mcp-protocol-version": MCP_VERSION,
                "mcp-method": "tools/call",
                "mcp-name": name,
            },
        )
        response = conn.getresponse()
        if response.status != 200 or response.headers.get_content_type() != "application/json":
            raise ValueError("Check that public reader tools are enabled on this site.")
        raw = response.read(2_000_001)
        if len(raw) > 2_000_000:
            raise ValueError("The reader response exceeds the two megabyte limit.")
        result = json.loads(raw)["result"]
        if result.get("isError") or not isinstance(result.get("structuredContent"), dict):
            raise ValueError("Check that the reader tool returned a structured response.")
        return result["structuredContent"]
    finally:
        conn.close()
