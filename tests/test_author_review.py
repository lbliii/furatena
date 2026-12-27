"""Local Studio submit-for-review contract. No GitHub or Railway calls."""

from __future__ import annotations

import asyncio
import re
import socket
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from chirp.testing import TestClient

from furatena.catalog.access import AccessRole, AccessSubject
from furatena.catalog.author_review import (
    AuthorReviewConfigError,
    AuthorReviewError,
    AuthorReviewService,
    AuthorReviewTarget,
    MemoryReviewTransport,
    ReviewSubmission,
    author_review_from_environment,
)
from furatena.catalog.author_store import source_revision
from furatena.catalog.capability_policy import Capability, capability_for_author_operation
from furatena.catalog.docs_app import DocsApp
from furatena.catalog.export import llms_full_txt, llms_txt, search_json
from furatena.catalog.runtime import ServeConfig, ServeMode
from furatena.cli.main import main

_REPO = "example/docs"
_BASE = "main"


def _service(transport: MemoryReviewTransport | None = None) -> AuthorReviewService:
    return AuthorReviewService(
        AuthorReviewTarget(_REPO, _BASE), transport or MemoryReviewTransport()
    )


def _submission(
    text: str, *, actor: str = "writer", key: str = "docs/guide.md"
) -> ReviewSubmission:
    return ReviewSubmission(
        repository=_REPO,
        base_ref=_BASE,
        source_key=key,
        slug="docs/guide",
        source_revision=source_revision(text),
        source_text=text,
        actor=actor,
    )


def test_second_edit_keeps_the_pull_number_and_invalidates_the_previous_preview() -> None:
    service = _service()
    first_text = "# Guide\n\nFIRST_REVIEW_SENTENCE_ALPHA\n"
    second_text = "# Guide\n\nSECOND_REVIEW_SENTENCE_BETA\n"
    first = service.submit(_submission(first_text))
    retry = service.submit(_submission(first_text))
    second = service.submit(_submission(second_text))

    assert first.ok and retry.ok and second.ok
    assert first.pull_number == retry.pull_number == second.pull_number
    assert first.preview_token == retry.preview_token
    assert second.preview_token != first.preview_token
    assert first.opened_remotely is False
    assert first.merged is False
    assert first.review_required is True
    assert first.state == "open"

    current = service.read_preview(
        first.pull_number or 0,
        second.source_revision.removeprefix("sha256:"),
        token=second.preview_token,
    )
    previous = service.read_preview(
        first.pull_number or 0,
        first.source_revision.removeprefix("sha256:"),
        token=first.preview_token,
    )
    assert current.status == "current"
    assert current.source_text == second_text
    assert previous.status == "invalid"
    assert previous.source_text == ""
    assert previous.current_revision == second.source_revision


def test_stale_and_self_approval_cannot_open_the_merge_gate() -> None:
    service = _service()
    first_text = "# Guide\n\nfirst\n"
    second_text = "# Guide\n\nsecond\n"
    first = service.submit(_submission(first_text, actor="writer"))
    assert first.pull_number is not None
    blocked = service.merge_gate(first.pull_number)
    assert blocked.allowed is False
    assert blocked.publishes is False
    assert "required before merge" in blocked.reason

    approved = service.record_review(first.pull_number, first.source_revision, reviewer="reviewer")
    assert approved.allowed is True
    assert approved.publishes is False
    assert service.merge_gate(first.pull_number).allowed is True

    second = service.submit(_submission(second_text, actor="writer"))
    assert second.pull_number == first.pull_number
    stale = service.merge_gate(second.pull_number or 0)
    assert stale.allowed is False
    assert stale.publishes is False
    assert "previous revision" in stale.reason

    own = service.record_review(second.pull_number or 0, second.source_revision, reviewer="writer")
    assert own.allowed is False
    assert "cannot approve their own" in own.reason
    fresh = service.record_review(
        second.pull_number or 0, second.source_revision, reviewer="reviewer"
    )
    assert fresh.allowed is True
    assert fresh.publishes is False
    record = service.transport.get(second.pull_number or 0)
    assert record is not None and record.merged is False


def test_closed_review_is_not_reused_and_other_repositories_are_rejected() -> None:
    transport = MemoryReviewTransport()
    service = _service(transport)
    opened = service.submit(_submission("# One\n"))
    assert opened.pull_number == 1
    service.close(1)
    again = service.submit(_submission("# Two\n"))
    assert again.ok
    assert again.pull_number == 2

    wrong = service.submit(
        ReviewSubmission(
            repository="other/repo",
            base_ref=_BASE,
            source_key="docs/guide.md",
            slug="docs/guide",
            source_revision=source_revision("# No\n"),
            source_text="# No\n",
            actor="writer",
        )
    )
    assert wrong.ok is False
    assert wrong.pull_number is None
    assert wrong.diagnostics[0].rule_id == "fura.studio_review.rejected"
    assert "example/docs" in wrong.diagnostics[0].message


def test_submit_does_not_open_a_socket(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse_socket(*_args: object, **_kwargs: object) -> socket.socket:
        raise AssertionError("review submission opened a socket")

    monkeypatch.setattr(socket, "socket", refuse_socket)
    receipt = _service().submit(_submission("# Offline\n"))
    assert receipt.ok is True
    assert receipt.opened_remotely is False


def test_failed_transport_does_not_create_a_review() -> None:
    class Broken:
        def upsert(self, _submission: ReviewSubmission) -> None:
            raise AuthorReviewError(
                "The local review transport could not store the submission.",
                rule_id="fura.studio_review.rejected",
                next_action="Retry the same saved revision. The page source was not changed.",
            )

        def get(self, _pull_number: int) -> None:
            return None

        def approve(self, *_args: object, **_kwargs: object) -> tuple[None, bool]:
            raise AuthorReviewError(
                "The local review transport could not store the review.",
                rule_id="fura.studio_review.rejected",
                next_action="Retry after the local review store is available.",
            )

    service = AuthorReviewService(AuthorReviewTarget(_REPO, _BASE), Broken())
    receipt = service.submit(_submission("# Still here\n"))
    assert receipt.ok is False
    assert receipt.failure == "rejected"
    assert service.read_preview(1, "a" * 64, token="token").status == "absent"


def test_environment_refuses_remote_transport_and_tokens() -> None:
    assert author_review_from_environment({}) is None
    with pytest.raises(AuthorReviewConfigError, match="FURA_STUDIO_REVIEW_TOKEN"):
        author_review_from_environment({"FURA_STUDIO_REVIEW_TOKEN": "secret"})
    with pytest.raises(AuthorReviewConfigError, match="memory"):
        author_review_from_environment(
            {
                "FURA_STUDIO_REVIEW_REPOSITORY": _REPO,
                "FURA_STUDIO_REVIEW_BASE": _BASE,
                "FURA_STUDIO_REVIEW_TRANSPORT": "github",
            }
        )
    service = author_review_from_environment(
        {"FURA_STUDIO_REVIEW_REPOSITORY": _REPO, "FURA_STUDIO_REVIEW_BASE": _BASE}
    )
    assert service is not None
    assert isinstance(service.transport, MemoryReviewTransport)


def test_submit_review_uses_the_request_review_capability() -> None:
    assert capability_for_author_operation("submit_review") == Capability.REQUEST_REVIEW


def test_concurrent_edits_share_one_pull_number() -> None:
    service = _service()

    def send(index: int):
        return service.submit(_submission(f"# Guide\n\nedit {index}\n"))

    with ThreadPoolExecutor(max_workers=8) as executor:
        receipts = list(executor.map(send, range(8)))
    numbers = {receipt.pull_number for receipt in receipts}
    assert numbers == {1}
    assert all(receipt.ok and receipt.merged is False for receipt in receipts)


def _subject(role: AccessRole) -> AccessSubject:
    return AccessSubject.from_values(actor=f"test-{role.value}", roles=[role])


def _csrf(response) -> tuple[str, str]:
    match = re.search(r'<meta name="csrf-token" content="([^"]+)">', response.text)
    assert match is not None
    headers = {str(key).lower(): str(value) for key, value in response.headers}
    return match.group(1), headers["set-cookie"].split(";", 1)[0]


def _revision(response) -> str:
    match = re.search(r'name="source_revision" value="([^"]+)"', response.text)
    assert match is not None
    return match.group(1)


def _header(response, name: str) -> str:
    for key, value in response.headers:
        if str(key).lower() == name:
            return str(value)
    raise AssertionError(name)


def _attr(text: str, name: str) -> str:
    match = re.search(rf'{name}="([^"]*)"', text)
    assert match is not None, name
    return match.group(1)


_UNSET = object()


def _app(
    tmp_path: Path,
    *,
    role: AccessRole = AccessRole.CONTRIBUTOR,
    service: AuthorReviewService | None | object = _UNSET,
) -> DocsApp:
    app_root = tmp_path / "docs-site"
    app_root.parent.mkdir(parents=True, exist_ok=True)
    main(["init", str(app_root), "--name", "Review Pilot"])
    kwargs = {}
    if service is not _UNSET:
        kwargs["studio_review"] = service
    return DocsApp.from_paths(
        app_root / "docs.yaml",
        repo_root=app_root,
        autodoc=False,
        serve=ServeConfig(ServeMode.AUTHOR, None, False, False),
        author_subject=_subject(role),
        **kwargs,
    )


def test_studio_submit_updates_the_same_review_and_protects_the_preview(tmp_path: Path) -> None:
    service = _service()
    docs = _app(tmp_path, service=service)
    page_path = tmp_path / "docs-site" / "content" / "docs" / "get-started.md"
    original = page_path.read_text(encoding="utf-8")
    client = TestClient(docs.create_app())

    async def run() -> None:
        page = await client.get("/docs/_author/studio?slug=docs/get-started")
        token, cookie = _csrf(page)
        revision = _revision(page)
        assert "Submit for review" in page.text
        assert (
            'class="chirp-theme-author-studio__button chirp-theme-author-studio__button--secondary"'
        ) in page.text
        assert (
            '<a class="chirp-theme-author-studio__button chirp-theme-author-studio__button--secondary"'
        ) in page.text
        assert (
            '<button class="chirp-theme-author-studio__button '
            'chirp-theme-author-studio__button--primary" form="author-studio-form"'
        ) in page.text
        assert (
            "fura-btn"
            not in page.text.split('id="author-studio-workspace"', 1)[1].split("</main>", 1)[0]
        )
        assert 'form="author-studio-review"' in page.text
        assert 'hx-post="/docs/_author/studio/review"' in page.text
        assert 'hx-target="#author-studio-workspace"' in page.text
        assert 'hx-swap="outerHTML"' in page.text
        assert 'hx-select=""' in page.text
        headers = {"Cookie": cookie, "X-CSRF-Token": token, "HX-Request": "true"}
        first_source = original + "\nFIRST_REVIEW_SENTENCE_ALPHA\n"
        saved = await client.post(
            "/docs/_author/studio/save",
            headers=headers,
            data={
                "slug": "docs/get-started",
                "mode": "edit",
                "title": "Get started",
                "source": first_source,
                "source_revision": revision,
            },
        )
        assert saved.status == 200
        submitted = await client.post(
            "/docs/_author/studio/review",
            headers=headers,
            data={
                "slug": "docs/get-started",
                "source_revision": _revision(saved),
            },
        )
        assert submitted.status == 200
        assert "Submitted for review as #1" in submitted.text
        assert "Protected preview" in submitted.text
        assert "chirp-theme-author-studio__button--secondary" in submitted.text
        assert "chirp-theme-author-studio__button--primary" in submitted.text
        assert _attr(submitted.text, "data-review-pull-number") == "1"
        assert _attr(submitted.text, "data-review-remote") == "false"
        assert _attr(submitted.text, "data-review-merged") == "false"
        assert _attr(submitted.text, "data-review-required") == "true"
        preview_token = _attr(submitted.text, "data-review-share-code")
        preview_url = _attr(submitted.text, "data-review-preview-url")
        assert preview_token not in preview_url

        hidden = await client.get(preview_url)
        assert hidden.status == 401
        assert "FIRST_REVIEW_SENTENCE_ALPHA" not in hidden.text
        basic = await client.get(
            preview_url, headers={"Authorization": f"Basic {_basic(preview_token)}"}
        )
        bearer = await client.get(preview_url, headers={"Authorization": f"Bearer {preview_token}"})
        assert basic.status == 200
        assert bearer.status == 200
        assert "FIRST_REVIEW_SENTENCE_ALPHA" in bearer.text
        assert _attr(bearer.text, "data-preview-status") == "current"
        assert _header(bearer, "cache-control") == "private, no-store"
        assert "noindex" in _header(bearer, "x-robots-tag")

        second_source = original + "\nSECOND_REVIEW_SENTENCE_BETA\n"
        saved_again = await client.post(
            "/docs/_author/studio/save",
            headers=headers,
            data={
                "slug": "docs/get-started",
                "mode": "edit",
                "title": "Get started",
                "source": second_source,
                "source_revision": _revision(saved),
            },
        )
        assert saved_again.status == 200
        updated = await client.post(
            "/docs/_author/studio/review",
            headers=headers,
            data={
                "slug": "docs/get-started",
                "source_revision": _revision(saved_again),
            },
        )
        assert updated.status == 200
        assert _attr(updated.text, "data-review-pull-number") == "1"
        assert _attr(updated.text, "data-review-revision") != _attr(
            submitted.text, "data-review-revision"
        )
        stale = await client.get(preview_url, headers={"Authorization": f"Bearer {preview_token}"})
        assert stale.status == 410
        assert "FIRST_REVIEW_SENTENCE_ALPHA" not in stale.text
        assert "SECOND_REVIEW_SENTENCE_BETA" not in stale.text
        assert "no longer current" in stale.text
        fresh_token = _attr(updated.text, "data-review-share-code")
        fresh = await client.get(
            _attr(updated.text, "data-review-preview-url"),
            headers={"Authorization": f"Bearer {fresh_token}"},
        )
        assert fresh.status == 200
        assert "SECOND_REVIEW_SENTENCE_BETA" in fresh.text
        assert _attr(fresh.text, "data-preview-revision") == _attr(
            updated.text, "data-review-revision"
        )

    asyncio.run(run())
    gate = service.merge_gate(1)
    assert gate.allowed is False
    assert gate.publishes is False
    assert page_path.read_text(encoding="utf-8").endswith("SECOND_REVIEW_SENTENCE_BETA\n")


def test_reader_cannot_submit_and_unconfigured_studio_explains_recovery(tmp_path: Path) -> None:
    denied = _app(tmp_path / "denied", role=AccessRole.READER, service=_service())
    open_app = _app(tmp_path / "open", service=None)
    denied_client = TestClient(denied.create_app())
    open_client = TestClient(open_app.create_app())

    async def run() -> None:
        page = await denied_client.get("/docs/get-started/")
        token, cookie = _csrf(page)
        saved = (
            tmp_path / "denied" / "docs-site" / "content" / "docs" / "get-started.md"
        ).read_text(encoding="utf-8")
        response = await denied_client.post(
            "/docs/_author/studio/review",
            headers={"Cookie": cookie, "X-CSRF-Token": token},
            data={"slug": "docs/get-started", "source_revision": source_revision(saved)},
        )
        assert response.status == 403
        assert "fura.author.authorization" in response.text

        studio = await open_client.get("/docs/_author/studio?slug=docs/get-started")
        assert "Submit for review" not in studio.text
        token, cookie = _csrf(studio)
        missing = await open_client.post(
            "/docs/_author/studio/review",
            headers={"Cookie": cookie, "X-CSRF-Token": token},
            data={"slug": "docs/get-started", "source_revision": _revision(studio)},
        )
        assert missing.status == 422
        assert "Configure one GitHub repository" in missing.text
        assert "FURA_STUDIO_REVIEW_REPOSITORY" in missing.text

    asyncio.run(run())


def test_failed_submission_leaves_the_saved_source_in_place(tmp_path: Path) -> None:
    class Broken:
        def upsert(self, _submission: ReviewSubmission) -> None:
            raise AuthorReviewError(
                "The local review transport could not store the submission.",
                rule_id="fura.studio_review.rejected",
                next_action="Retry the same saved revision. The page source was not changed.",
            )

        def get(self, _pull_number: int) -> None:
            return None

        def approve(self, *_args: object, **_kwargs: object) -> tuple[None, bool]:
            raise AuthorReviewError(
                "unavailable",
                rule_id="fura.studio_review.rejected",
                next_action="Retry the same saved revision.",
            )

    docs = _app(
        tmp_path,
        service=AuthorReviewService(AuthorReviewTarget(_REPO, _BASE), Broken()),
    )
    page_path = tmp_path / "docs-site" / "content" / "docs" / "get-started.md"
    before = page_path.read_text(encoding="utf-8")
    client = TestClient(docs.create_app())

    async def run() -> None:
        page = await client.get("/docs/get-started/")
        token, cookie = _csrf(page)
        response = await client.post(
            "/docs/_author/studio/review",
            headers={"Cookie": cookie, "X-CSRF-Token": token},
            data={"slug": "docs/get-started", "source_revision": _revision(page)},
        )
        assert response.status == 422
        assert "could not store the submission" in response.text

    asyncio.run(run())
    assert page_path.read_text(encoding="utf-8") == before


def test_review_module_does_not_call_github_or_railway() -> None:
    source = Path("src/furatena/catalog/author_review.py").read_text(encoding="utf-8")
    for banned in ("httpx", "urllib", "requests", "subprocess", "railway", "api.github.com"):
        assert banned not in source


def _basic(token: str) -> str:
    import base64

    return base64.b64encode(f"preview:{token}".encode()).decode("ascii")


def test_returning_to_previous_text_requires_a_new_approval_and_token() -> None:
    service = _service()
    first = service.submit(_submission("original"))
    assert first.pull_number is not None
    assert service.record_review(
        first.pull_number, first.source_revision, reviewer="second"
    ).allowed
    service.submit(_submission("changed"))
    restored = service.submit(_submission("original"))
    assert restored.pull_number == first.pull_number
    assert not service.merge_gate(first.pull_number).allowed
    revision = first.source_revision.removeprefix("sha256:")
    assert (
        service.read_preview(first.pull_number, revision, token=first.preview_token).status
        == "unauthorized"
    )
    assert (
        service.read_preview(first.pull_number, revision, token=restored.preview_token).status
        == "current"
    )


@pytest.mark.parametrize("role", [AccessRole.CONTRIBUTOR, AccessRole.PUBLISHER])
def test_studio_public_output_comparison(tmp_path: Path, role: AccessRole) -> None:
    docs = _app(tmp_path, role=role)
    path = tmp_path / "docs-site/content/docs/get-started.md"
    original = (
        "---\ntitle: First steps\ndescription: Old summary\n---\n## Setup\n\nInstall alpha.\n"
    )
    path.write_text(original)
    assert docs.catalog.apply_source_changes([path])
    client = TestClient(docs.create_app())

    async def run() -> None:
        page = await client.get("/docs/_author/studio?slug=docs/get-started")
        token, cookie = _csrf(page)
        headers = {"Cookie": cookie, "X-CSRF-Token": token}
        url = "/docs/_author/studio/save?impact=1"
        updated = original.replace("alpha", "beta").replace("Old summary", "New summary")
        data = {
            "slug": "docs/get-started",
            "mode": "preview",
            "source_revision": _revision(page),
            "projection": "impact",
            "source": updated,
        }
        assert (await client.post(url, data=data, headers={"Cookie": cookie})).status == 403
        response = await client.post(url, data=data, headers=headers)
        assert response.status == (403 if role == AccessRole.CONTRIBUTOR else 200), response.text[
            :250
        ]
        assert "no-store" in _header(response, "cache-control")
        if role == AccessRole.CONTRIBUTOR:
            assert "data-impact " not in page.text
            assert response.status == 403
            assert "alpha" not in response.text
            return
        assert response.status == 200, response.text
        surfaces = response.json["surfaces"]
        assert [row["name"] for row in surfaces] == ["Website", "Search", "AI"]
        for row in surfaces:
            assert row["state"] == "Updated"
            assert any(
                "alpha" in (item["before"] or "") and "beta" in (item["after"] or "")
                for item in row["fields"]
            )
        ai = {field["name"]: field["after"] for field in surfaces[-1]["fields"]}
        saved_ai = {field["name"]: field["before"] for field in surfaces[-1]["fields"]}
        assert saved_ai["llms.txt"] in llms_txt(docs.catalog)
        assert saved_ai["llms-full.txt"] in llms_full_txt(docs.catalog)
        saved_search = {field["name"]: field["before"] for field in surfaces[1]["fields"]}
        entries = search_json(docs.catalog)["entries"]
        indexed = next(entry for entry in entries if entry["title"] == "First steps")
        assert saved_search["Snippet"] == indexed["snippet"]
        assert indexed["sections"][0]["body"] in saved_search["#setup"]
        assert "New summary" in ai["llms.txt"]
        assert "Install beta" in ai["llms-full.txt"]
        assert "Install beta" in ai["Retrieval · #setup"]
        assert path.read_text() == original
        for overrides, status in (
            ({"source_revision": "stale"}, 409),
            ({"source": "---\ninvalid: [\n---\ntext"}, 422),
            ({"source": "X" * 524289}, 413),
            ({"operation": "unpublish"}, 409),
            ({"operation": "erase"}, 400),
        ):
            error = await client.post(url, data={**data, **overrides}, headers=headers)
            assert error.status == status
            assert "alpha" not in error.text
        plan = {**data, "operation": "unpublish", "source": original}
        response = await client.post(url, data=plan, headers=headers)
        assert response.status == 200, response.text
        assert all(row["state"] == "Removed" for row in response.json["surfaces"])
        assert path.read_text() == original
        draft = original.replace("title:", "draft: true\ntitle:")
        path.write_text(draft)
        stale = await client.post(
            "/docs/_author/transition",
            data={
                "slug": plan["slug"],
                "source_revision": plan["source_revision"],
                "operation": "unpublish",
                "dry_run": "false",
                "confirmed": "true",
                "return_to": "studio",
            },
            headers=headers,
        )
        assert stale.status == 409
        assert path.read_text() == draft
        plan.update(source_revision=source_revision(draft), source=draft, operation="edit")
        excluded = await client.post(url, data=plan, headers=headers)
        assert excluded.status == 200
        assert "alpha" not in excluded.text
        assert all(row["state"] == "Excluded" for row in excluded.json["surfaces"])
        plan["operation"] = "publish"
        publishing = await client.post(url, data=plan, headers=headers)
        assert publishing.status == 200, publishing.text
        assert all(row["state"] == "Added" for row in publishing.json["surfaces"])
        candidate = {**plan, "source": draft.replace("alpha", "candidate")}
        preview = await client.post(url, data=candidate, headers=headers)
        assert preview.status == 200
        assert "candidate" in preview.text
        invalid = await client.post(url, data={**plan, "source": original}, headers=headers)
        assert invalid.status == 409
        assert path.read_text() == draft
        blocked = draft.replace("draft: true", "draft: true\naccess:\n  admin_only: true")
        path.write_text(blocked)
        denied = await client.post(url, data=plan, headers=headers)
        assert denied.status in {403, 409}
        assert "alpha" not in denied.text

    asyncio.run(run())
