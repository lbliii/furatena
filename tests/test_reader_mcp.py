"""The hosted tools share the reader's search and never grant author access."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from chirp.testing import TestClient
from milo.jsonrpc import MCP_PROTOCOL_VERSION_META_KEY, MCP_VERSION

from furatena.cli.main import main
from tests.test_reader_questions import _docs

PATH = "/mcp/docs"


async def call(client, name="", **args):
    method = "tools/call" if name else "tools/list"
    params = {
        "_meta": {
            MCP_PROTOCOL_VERSION_META_KEY: MCP_VERSION,
            "io.modelcontextprotocol/clientCapabilities": {},
            "io.modelcontextprotocol/clientInfo": {"name": "reader", "version": "1"},
        }
    }
    headers = {
        "accept": "application/json, text/event-stream",
        "mcp-protocol-version": MCP_VERSION,
        "mcp-method": method,
        "content-type": "application/json",
    }
    if name:
        headers["mcp-name"] = name
        params.update({"name": name, "arguments": args})
    response = await client.post(
        PATH,
        headers=headers,
        body=json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode(),
    )
    assert response.status == 200, response.text
    assert "no-store" in dict(response.headers)["cache-control"]
    result = json.loads(response.text)["result"]
    return result["structuredContent"] if name else result["tools"]


async def test_hosted_reader_tools(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    root = tmp_path / "site"
    main(["init", str(root)])
    monkeypatch.setenv("CHIRP_SKIP_CONTRACT_CHECKS", "1")
    monkeypatch.delenv("FURA_READER_MCP", raising=False)
    source = root / "content/docs/server.md"
    source.write_text(
        "---\ntitle: Server\n---\n\n## Start the server\n\nRun the server with the cobalt command.\n"
    )
    hidden = root / "content/docs/secret.md"
    hidden.write_text(
        "---\ntitle: Secret\nvisibility: draft\ndraft: true\n---\n\nAn emerald elephant is here.\n"
    )
    assert (await TestClient(_docs(root, preview=True).create_app()).post(PATH)).status == 404
    monkeypatch.setenv("FURA_READER_MCP", "1")
    assert PATH not in (await TestClient(_docs(root).create_app()).get("/routes.json")).text
    with monkeypatch.context() as static:
        static.setenv("FURA_STATIC", "1")
        assert (await TestClient(_docs(root, preview=True).create_app()).post(PATH)).status == 404
    client = TestClient(_docs(root, preview=True).create_app())
    assert {tool["name"] for tool in await call(client)} == {"ask_docs", "read_citation"}
    assert (await client.post(PATH, body=b" " * 17000)).status == 413
    assert (await client.post(PATH, headers={"Origin": "https://unrelated.example"})).status == 403
    question = "How do I start the server?"
    answer = await call(client, "ask_docs", question=question)
    assert answer["status"] == "answered" and "cobalt" in answer["passage"]
    fragment = await client.get("/search/suggest?q=How+do+I+start+the+server%3F")
    assert answer["passage"] in fragment.text and answer["url"] in fragment.text
    assert (await call(client, "ask_docs", question=question, edition="missing")) == {
        "status": "unanswered"
    }
    assert (await call(client, "ask_docs", question="What is an emerald elephant?")) == {
        "status": "unanswered"
    }
    pin = {"node_id": answer["node_id"], "revision": answer["revision"]}
    assert "cobalt" in (await call(client, "read_citation", **pin))["markdown"]
    for change in ("Edited after search.", "---\nvisibility: private\n---\n\nNow restricted."):
        source.write_text(change)
        other = TestClient(_docs(root, preview=True).create_app())
        assert (await call(other, "read_citation", **pin)) == {"status": "unavailable"}
