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


async def test_reader_keeps_requested_edition_after_default_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Two legitimate answers differ by edition. A repointed default cannot retarget a citation."""
    import subprocess

    from furatena.catalog.docs_app import DocsApp
    from furatena.catalog.freeze import FreezeCatalogOptions, freeze_catalog
    from furatena.catalog.runtime import ServeConfig, ServeMode
    from tests.support import copy_app_theme, write_minimal_docs_yaml

    monkeypatch.setenv("CHIRP_SKIP_CONTRACT_CHECKS", "1")
    monkeypatch.setenv("FURA_READER_MCP", "1")
    remote = tmp_path / "remote"
    content = remote / "docs"
    content.mkdir(parents=True)

    def git(*args: str):
        subprocess.run(
            (
                "git",
                "-c",
                "user.name=Tests",
                "-c",
                "user.email=tests@example.org",
                "-c",
                "commit.gpgsign=false",
                *args,
            ),
            cwd=remote,
            check=True,
            capture_output=True,
        )

    git("init", "-b", "main")
    for command in ("indigo", "cobalt"):
        (content / "server.md").write_text(
            "---\ntitle: Server\n---\n\n## Start the server\n\n"
            f"Run the server with the {command} command.\n"
        )
        git("add", "docs")
        git("commit", "-m", command)
        if command == "indigo":
            git("tag", "v1.0.0")

    def serving(generation: str):
        root = tmp_path / generation
        root.mkdir()
        copy_app_theme(root, Path(__file__).resolve().parents[1] / "app")
        config = root / "docs.yaml"
        write_minimal_docs_yaml(config)
        with config.open("a") as stream:
            stream.write(
                "mounts:\n  - id: docs\n    label: Docs\n    default: true\n"
                f"    source:\n      provider: git\n      repo: {remote}\n      ref: main\n      path: docs\n"
                "    editions:\n      source: tags\n      count: 1\n"
            )
        frozen = root / "frozen"
        freeze_catalog(FreezeCatalogOptions(config, root, tmp_path, frozen, autodoc=False))

        docs = DocsApp.from_paths(
            config,
            repo_root=tmp_path,
            autodoc=False,
            serve=ServeConfig(ServeMode.PREVIEW, frozen, True, False),
        )
        return TestClient(docs.create_app())

    question = "How do I start the server?"
    monkeypatch.setenv("FURA_CHANNEL", "latest")
    reader = serving("before")
    first = await call(reader, "ask_docs", question=question, edition="1.0.0")
    assert first["status"] == "answered" and "indigo" in first["passage"]
    (content / "server.md").write_text(
        (content / "server.md").read_text().replace("cobalt", "vermilion")
    )
    git("add", "docs")
    git("commit", "-m", "Update the default release")
    reader = serving("after")
    latest = await call(reader, "ask_docs", question=question)
    assert "vermilion" in latest["passage"]
    assert first == await call(reader, "ask_docs", question=question, edition="1.0.0")
    pin = {"node_id": first["node_id"], "revision": first["revision"]}
    assert "indigo" in (await call(reader, "read_citation", **pin))["markdown"]
    browser = await reader.get("/search/suggest?q=How+do+I+start+the+server%3F&edition=1.0.0")
    assert "channel=1.0.0" in browser.text
    assert first["passage"] in browser.text and "vermilion" not in browser.text
    full = await reader.get("/search?q=How+do+I+start+the+server%3F&channel=1.0.0")
    assert first["passage"] in full.text and "vermilion" not in full.text

    # Feed the real responses for both releases through the site check.
    from furatena.catalog.site_evals import SiteOptions, run_site_evals

    answers = {"1.0.0": first, "latest": latest}
    citations = {
        item["node_id"]: await call(
            reader, "read_citation", node_id=item["node_id"], revision=item["revision"]
        )
        for item in answers.values()
    }

    def replay(origin, name, arguments):
        if name == "ask_docs":
            return answers[arguments["edition"]]
        return citations[arguments["node_id"]]

    monkeypatch.setattr("furatena.catalog.reader_client.reader_tool", replay)
    questions = tmp_path / "questions.json"
    cases = [
        {
            "id": edition,
            "question": question,
            "edition": edition,
            "targets": [answer["url"]],
            "required": ["agent"],
        }
        for edition, answer in answers.items()
    ]
    questions.write_text(json.dumps({"version": 1, "cases": cases}))
    options = SiteOptions(reader="https://reader.test")
    report = run_site_evals(questions, options)
    assert report["ok"], report
    answers["1.0.0"] = latest
    assert not run_site_evals(questions, options)["ok"]
