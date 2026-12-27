"""Reader questions require an explicit submission and stay in the private Pages inbox."""

from __future__ import annotations

import asyncio
import re
from dataclasses import replace
from pathlib import Path

import pytest
from chirp.testing import TestClient

from furatena.catalog import _studio_questions
from furatena.catalog.access import AccessRole, AccessSubject
from furatena.catalog.docs_app import DocsApp
from furatena.catalog.runtime import ServeConfig, ServeMode
from furatena.cli.main import main

ENDPOINT = "/search/questions"
PAGES = "/docs/_author/dashboard"


def _docs(root: Path, *, preview: bool = False, reader: bool = False) -> DocsApp:
    return DocsApp.from_paths(
        root / "docs.yaml",
        repo_root=root,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW if preview else ServeMode.AUTHOR, None, False, False),
        author_subject=AccessSubject.from_values(actor="visitor", roles=[AccessRole.READER])
        if reader
        else None,
    )


def _headers(client: TestClient) -> dict[str, str]:
    page = asyncio.run(client.get("/docs/get-started/"))
    match = re.search(r'<meta name="csrf-token" content="([^"]+)">', page.text)
    assert match
    cookie = dict(page.headers)["set-cookie"].split(";", 1)[0]
    return {"Cookie": cookie, "X-CSRF-Token": match[1], "X-Fura-Question": "1"}


def test_author_question_round_trip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "site"
    main(["init", str(root)])
    monkeypatch.setenv("CHIRP_SKIP_CONTRACT_CHECKS", "1")
    author = TestClient(_docs(root).create_app())
    reader = TestClient(_docs(root, reader=True).create_app())
    proof = _headers(reader)
    question = {"question": "Can I use <script>here</script> on a train?", "edition": "v2"}
    assert "data-reader-questions" not in asyncio.run(author.get(PAGES)).text
    assert asyncio.run(reader.post(ENDPOINT, data=question)).status == 403
    assert (
        asyncio.run(reader.post(ENDPOINT, headers=proof, data={"question": "?" * 181})).status
        == 422
    )
    for _ in range(2):
        sent = asyncio.run(reader.post(ENDPOINT, headers=proof, data=question))
        assert sent.status == 200 and "no-store" in dict(sent.headers)["cache-control"]
    assert asyncio.run(reader.get(PAGES)).status == 403
    page = asyncio.run(author.get(PAGES))
    assert page.text.count("data-resolve-question=") == 1
    assert "<script>here</script>" not in page.text
    assert "&lt;script&gt;here" in page.text and "channel=v2" in page.text
    key = re.search(r'data-resolve-question="([a-f0-9]+)"', page.text)
    assert key
    action = {"resolve": key[1]}
    assert asyncio.run(reader.post(ENDPOINT, headers=proof, data=action)).status == 403
    assert "data-reader-questions" in asyncio.run(author.get(PAGES)).text
    assert asyncio.run(author.post(ENDPOINT, headers=_headers(author), data=action)).status == 200
    assert "data-reader-questions" not in asyncio.run(author.get(PAGES)).text


def test_public_inbox_is_opt_in_and_submission_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "site"
    main(["init", str(root)])
    monkeypatch.setenv("CHIRP_SKIP_CONTRACT_CHECKS", "1")
    monkeypatch.setenv("FURA_RUNTIME_STATE_ROOT", str(tmp_path / "state"))
    monkeypatch.delenv("FURA_QUESTION_INBOX", raising=False)
    reader = TestClient(_docs(root, preview=True).create_app())
    data = {"question": "How do I use this on a train?"}
    headers = {"X-Fura-Question": "1"}
    assert asyncio.run(reader.post(ENDPOINT, headers=headers, data=data)).status == 404
    assert ENDPOINT not in asyncio.run(reader.get("/routes.json")).text
    monkeypatch.setenv("FURA_QUESTION_INBOX", str(tmp_path / "inbox"))
    reader = TestClient(_docs(root, preview=True).create_app())
    assert ENDPOINT in asyncio.run(reader.get("/routes.json")).text
    with monkeypatch.context() as static:
        static.setenv("FURA_STATIC", "1")
        export = TestClient(_docs(root, preview=True).create_app())
        assert ENDPOINT not in asyncio.run(export.get("/routes.json")).text
    assert asyncio.run(reader.post(ENDPOINT, data=data)).status == 403
    assert (
        asyncio.run(
            reader.post(ENDPOINT, headers={**headers, "Sec-Fetch-Site": "cross-site"}, data=data)
        ).status
        == 403
    )
    assert asyncio.run(reader.post(ENDPOINT, headers=headers, data=data)).status == 200
    assert (
        asyncio.run(reader.post(ENDPOINT, headers=headers, data={"resolve": "abc"})).status == 403
    )
    assert asyncio.run(reader.get(PAGES)).status == 404
    docs = _docs(root)
    assert _studio_questions.inbox(docs)[0]["title"] == data["question"]
    other = _docs(root)
    other.config = replace(other.config, identity=replace(other.config.identity, site="other"))
    assert not _studio_questions.inbox(other)
    now = _studio_questions.time.time()
    monkeypatch.setattr(_studio_questions.time, "time", lambda: now + 31 * 86400)
    assert not _studio_questions.inbox(docs)


def test_rank_claim_recheck_and_resolve(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import json

    root = tmp_path / "site"
    main(["init", str(root)])
    monkeypatch.setenv("CHIRP_SKIP_CONTRACT_CHECKS", "1")
    monkeypatch.setenv("FURA_RUNTIME_STATE_ROOT", str(tmp_path / "state"))
    source = root / "content/docs/server.md"
    source.write_text(
        "---\ntitle: Server\n---\n\n## Start the server\n\nRun the server with the cobalt command.\n"
    )
    docs = _docs(root)
    client = TestClient(docs.create_app())
    headers = _headers(client)

    def post(expected=200, **fields):
        response = asyncio.run(client.post(ENDPOINT, headers=headers, data=fields))
        assert response.status == expected, response.text
        return json.loads(response.text)

    question = "How do I start the server?"
    post(question=question)
    post(question=question, edition="missing")
    post(question=question)
    top, other = _studio_questions.inbox(docs)
    assert top["reports"] == "2" and top["edition"] == "latest"
    assert other["reports"] == "1" and other["edition"] == "missing"
    assert post(check=other["id"])["answer"] == {"status": "unanswered"}
    key = top["id"]
    assert post(claim=key)["owner"]
    post(422, claim=key)
    post(422, claim=key, resolve=key)
    assert post(release=key)["owner"] == ""
    proof = post(check=key)["answer"]
    assert "cobalt" in proof["passage"]
    post(409, resolve=key, revision="stale")
    reader = TestClient(_docs(root, reader=True).create_app())
    for action in ("check", "claim", "release", "resolve"):
        assert (
            asyncio.run(reader.post(ENDPOINT, headers=_headers(reader), data={action: key})).status
            == 403
        )
    post(resolve=key, revision=proof["revision"])
    assert _studio_questions.inbox(docs) == [other]


def test_search_summary_counts_public_queries_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from furatena.catalog.retrieval_feedback import (
        MemoryRetrievalFeedbackSink,
        RetrievalFeedbackCollector,
        RetrievalFeedbackPolicy,
    )

    root = tmp_path / "site"
    main(["init", str(root)])
    monkeypatch.setenv("CHIRP_SKIP_CONTRACT_CHECKS", "1")
    docs = _docs(root)
    client = TestClient(docs.create_app())
    assert "data-search-summary" not in asyncio.run(client.get(PAGES)).text
    docs.retrieval_feedback = RetrievalFeedbackCollector(
        policy=RetrievalFeedbackPolicy(enabled=True, query_mode="raw"),
        sink=MemoryRetrievalFeedbackSink(),
    )
    for query in ("qqqunfindable", "guide", "privateonly&include_private=1"):
        assert asyncio.run(client.get("/search?q=" + query)).status == 200
    docs.retrieval_feedback.record_query(
        "outside",
        tenant=docs.config.identity.tenant,
        surface="browser",
        result_count=0,
        metadata={"public": True, "site": "another", "workspace": docs.config.identity.workspace},
    )
    dashboard = asyncio.run(client.get(PAGES)).text
    assert "1 of 2 searches returned no results" in dashboard, _studio_questions.search_summary(
        docs
    )
    assert "qqqunfindable" not in dashboard and "privateonly" not in dashboard
