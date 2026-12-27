"""Grouped publication uses editor-owned sources and conditional, reversible writes."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from chirp.testing import TestClient

from furatena.cli.main import main
from tests.test_reader_questions import _docs, _headers

ROUTE = "/docs/_author/transition"


def test_group_publication(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "site"
    main(["init", str(root)])
    monkeypatch.setenv("CHIRP_SKIP_CONTRACT_CHECKS", "1")
    first = root / "content/docs/one.md"
    second = root / "content/docs/two.md"
    header = "---\nvisibility: draft\ndraft: true\nreviewed_at: 2020-01-01\n---\n\n"
    first.write_text(header + "[Two](/docs/two/)\n")
    second.write_text(header + "Second page\n")
    docs = _docs(root)
    client = TestClient(docs.create_app())
    headers = _headers(client)

    def post(action: str, status: int = 200, **fields: str):
        response = asyncio.run(
            client.post(ROUTE, headers=headers, data={"release": action, **fields})
        )
        assert response.status == status, response.text
        assert "no-store" in dict(response.headers)["cache-control"]
        return json.loads(response.text)

    assert {p["slug"] for p in post("list")["pages"]} >= {"docs/one", "docs/two"}
    single = post("review", pages=json.dumps({"docs/one": ""}))["pages"][0]
    assert any(issue["blocking"] for issue in single["issues"])
    post("publish", 422, pages=json.dumps({"docs/one": single["revision"]}), confirmed="1")
    pair = json.dumps({"docs/one": "", "docs/two": ""})
    pages = post("review", pages=pair)["pages"]
    assert all(not issue["blocking"] for p in pages for issue in p["issues"])
    assert "Last reviewed" in pages[0]["issues"][0]["message"]
    changes = json.dumps({p["slug"]: p["revision"] for p in pages})
    post("publish", 400, pages=changes)
    originals = [first.read_text(), second.read_text()]
    second.write_text(header + "Changed")
    post("publish", 409, pages=changes, confirmed="1")
    assert first.read_text() == originals[0]
    second.write_text(originals[1])
    receipt = post("publish", pages=changes, confirmed="1")["receipt"]
    assert post("list")["history"][0]["id"] == receipt
    published = [first.read_text(), second.read_text()]
    assert all("visibility: public" in source for source in published)
    second.write_text(published[1] + "New edit")
    post("rollback", 409, receipt=receipt, confirmed="1")
    assert first.read_text() == published[0]
    second.write_text(published[1])
    post("rollback", receipt=receipt, confirmed="1")
    assert [first.read_text(), second.read_text()] == originals
    assert post("list")["history"] == []
