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
    first.write_text(header + "[Two](/docs/two/)\n\n[Old heading](/docs/two/#removed)\n")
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
    assert any("Check section" in i["message"] for i in pages[0]["issues"])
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


def test_public_edits_are_private_revision_bound_and_reversible(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from furatena.catalog.author_store import source_revision

    root = tmp_path / "site"
    main(["init", str(root)])
    monkeypatch.setenv("CHIRP_SKIP_CONTRACT_CHECKS", "1")
    page = root / "content/docs/public.md"
    other = root / "content/docs/private.md"
    page.write_text("---\ntitle: Public\n---\n\nOld version\n")
    other.write_text(
        "---\ntitle: Unrelated\nvisibility: draft\ndraft: true\n---\n\nUnrelated draft\n"
    )
    original = page.read_text()
    client = TestClient(_docs(root).create_app())
    owner = _headers(client)
    stranger = _headers(client)

    def call(headers: dict[str, str], status: int = 200, **fields: str):
        endpoint = "/docs/_author/studio/save" if "recovery" in fields else ROUTE
        response = asyncio.run(client.post(endpoint, headers=headers, data=fields))
        assert response.status == status, response.text
        return json.loads(response.text)

    copy = {
        "recovery": "put",
        "copy": "a" * 32,
        "slug": "docs/public",
        "title": "Public",
        "source_revision": source_revision(original),
    }
    call(owner, **copy, source=original + "First edit")
    assert any(row["edit"] for row in call(owner, release="list")["pages"])
    assert not any(row["edit"] for row in call(stranger, release="list")["pages"])
    body = json.dumps({"docs/public": ""})
    call(stranger, 409, release="review", pages=body)

    def reviewed():
        data = call(owner, release="review", pages=body)
        assert data["pages"][0]["edit"]
        return json.dumps({"docs/public": data["pages"][0]["revision"]})

    changes = reviewed()
    assert (
        "First edit" in call(owner, release="preview", pages=changes, path="/docs/public/")["html"]
    )
    call(owner, 422, release="preview", pages=changes, path="/docs/private/")
    call(owner, 422, release="preview", pages=changes, path="/docs/_author/dashboard")
    call(owner, **copy, source=original + "Second edit")
    call(owner, 409, release="publish", pages=changes, confirmed="1")
    call(owner, 409, release="preview", pages=changes, path="/docs/public/")
    assert page.read_text() == original
    receipt = call(owner, release="publish", pages=reviewed(), confirmed="1")["receipt"]
    assert call(owner, recovery="list")["copies"] == []
    assert call(stranger, release="list")["history"] == []
    call(stranger, 409, release="rollback", receipt=receipt, confirmed="1")
    assert page.read_text() == original + "Second edit"
    call(owner, release="rollback", receipt=receipt, confirmed="1")
    assert page.read_text() == original
    assert call(owner, recovery="list")["copies"] == []
    call(owner, 409, release="rollback", receipt=receipt, confirmed="1")


def test_release_requires_publisher_and_author_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from furatena.catalog.access import AccessRole, AccessSubject

    root = tmp_path / "site"
    main(["init", str(root)])
    monkeypatch.setenv("CHIRP_SKIP_CONTRACT_CHECKS", "1")
    author = _docs(root)
    author.author_subject = AccessSubject.from_values(
        actor="author", roles=[AccessRole.CONTRIBUTOR]
    )
    for docs in [author, _docs(root, reader=True), _docs(root, preview=True)]:
        client = TestClient(docs.create_app())
        headers = _headers(client) if docs._is_author_mode() else {}
        assert (
            "data-open-release"
            not in asyncio.run(client.get("/docs/_author/dashboard", headers=headers)).text
        )
        response = asyncio.run(client.post(ROUTE, headers=headers, data={"release": "list"}))
        assert response.status in {403, 404}
