"""Real Studio release, frozen Chirp site and credentials, with offline GitHub reads."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
import pytest
from chirp.testing import TestClient

from furatena.catalog.author_review import AuthorReviewConfigError
from furatena.catalog.content_deployment import ContentDeploymentStore
from furatena.catalog.docs_app import DocsApp
from furatena.catalog.runtime import ServeConfig, ServeMode
from furatena.catalog.studio_preview import StudioPreview
from tests.test_author_github import PAGE, PUBLIC, REPO, SECRET, Repository
from tests.test_author_review import _csrf, _revision

ORIGIN = "https://preview.example.com"
KEY = "private-hosted-preview-test-secret"


def test_host_requires_separate_secrets_and_origin(tmp_path, monkeypatch):
    repo = Repository(tmp_path / "repo")
    for origin, secret in [
        (ORIGIN, ""),
        ("", KEY),
        ("http://example.com", KEY),
        (ORIGIN, SECRET),
        ("https://docs.example.com", KEY),
    ]:
        repo.env.update(
            FURA_STUDIO_REVIEW_LIVE_ORIGIN="https://docs.example.com",
            FURA_STUDIO_PREVIEW_ORIGIN=origin,
            FURA_STUDIO_PREVIEW_SECRET=secret,
        )
        with pytest.raises(AuthorReviewConfigError):
            repo.service()
    monkeypatch.setenv("FURA_CONTENT_REFRESH_TOKEN", "forbidden")
    with pytest.raises(ValueError):
        StudioPreview()


def test_full_site_and_revocation(tmp_path, monkeypatch):
    repo = Repository(tmp_path / "repo")
    page = repo.path / PAGE
    page.with_name("linked.md").write_text(
        PUBLIC.replace("Getting started", "Linked") + "Unchanged target.\n"
    )
    page.with_name("private.md").write_text(
        "---\ntitle: Classified\nvisibility: private\n---\n\nPRIVATE_CANARY\n"
    )
    repo.git("add", "app")
    repo.git("commit", "-m", "Site")
    repo.base = repo.git("rev-parse", "HEAD")
    repo.env.update(
        FURA_STUDIO_REVIEW_BASE_SHA=repo.base,
        FURA_STUDIO_PREVIEW_ORIGIN=ORIGIN,
        FURA_STUDIO_PREVIEW_SECRET=KEY,
        FURA_STUDIO_REVIEW_LIVE_ORIGIN="https://docs.example.com",
        FURA_STUDIO_DELIVERY_TOKEN="independent-delivery-test-credential",
        FURA_STUDIO_REVIEWER_IDS="2",
    )
    for k, v in dict(
        FURA_RUNTIME_STATE_ROOT=tmp_path / "state",
        FURA_OUTPUT_ROOT=tmp_path / "out",
        CHIRP_SKIP_CONTRACT_CHECKS="1",
        FURA_PLATFORM_ROOT=Path.cwd() / "app",
        FURA_BASE_URL=ORIGIN,
        FURA_STUDIO_PREVIEW_ORIGIN=ORIGIN,
        FURA_STUDIO_PREVIEW_SECRET=KEY,
        FURA_CONTENT_REPOSITORY="https://github.com/" + REPO + ".git",
        FURA_CONTENT_GITHUB_TOKEN="ghp_example",
        FURA_CONTENT_STATE_ROOT=tmp_path / "host",
    ).items():
        monkeypatch.setenv(k, str(v))

    page.write_text(PUBLIC + "Proposed change.\n\n[Other](/docs/linked/)\n")
    app = DocsApp.from_paths(
        repo.path / "app/docs.yaml",
        repo_root=repo.path,
        autodoc=False,
        serve=ServeConfig(ServeMode.AUTHOR, None, False, False),
        studio_review=repo.service(),
    )
    client = TestClient(app.create_app())
    csrf, cookie = _csrf(asyncio.run(client.get("/docs/_author/dashboard")))

    def post(action, pages):
        res = asyncio.run(
            client.post(
                "/docs/_author/transition",
                headers={"X-CSRF-Token": csrf, "Cookie": cookie},
                data={"release": action, "confirmed": "1", "pages": json.dumps(pages)},
            )
        )
        assert res.status == 200, res.text
        return json.loads(res.text)

    plan = post("review", {"docs/start": ""})
    receipt = post("submit", {"docs/start": plan["pages"][0]["revision"]})["review"]
    url, password, head = receipt["preview_url"], receipt["preview_token"], receipt["head_commit"]
    assert receipt["full_site_preview"] and url.startswith(ORIGIN + "/?") and password not in url
    # The public single-page editor can reopen the very same full-site review.
    editor = asyncio.run(client.get("/docs/_author/studio?slug=docs/start"))
    token, session = _csrf(editor)
    status = asyncio.run(
        client.post(
            "/docs/_author/studio/review",
            headers={"Cookie": session, "X-CSRF-Token": token, "Accept": "text/html"},
            data={
                "slug": "docs/start",
                "source_revision": _revision(editor),
                "review_action": "status",
            },
        )
    )
    assert status.status == 200 and ORIGIN + "/?review=" in status.text and password in status.text
    page.write_text(PUBLIC + "LOCAL_CANARY\n")
    host = StudioPreview()
    assert KEY not in repr(host.issuer)
    requests = []

    def request(method, path):
        requests.append(path)
        assert method == "GET" and path == "/pulls/" + str(receipt["pull_number"])
        return repo.pull

    for side in ("head", "base"):
        repo.pull[side]["repo"]["private"] = True
    monkeypatch.setattr(host.api, "request", request)
    builds = []

    def checkout(store, target):
        assert store.config.ref == f"refs/pull/{receipt['pull_number']}/head"
        builds.append(target)
        repo.git("worktree", "add", "--detach", str(target), head)
        return head

    monkeypatch.setattr(ContentDeploymentStore, "_checkout", checkout)

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=host), base_url=ORIGIN) as c:
            auth = ("preview", password)
            for path in [
                url,
                "/docs/start/",
                "/search.json",
                "/docs/start.md",
                "/preview-manifest.json",
            ]:
                assert (await c.get(path)).status_code == 401
            assert (await c.get(url, auth=("preview", password + "a"))).status_code == 401
            assert (await c.get(url.replace(head, "f" * 40), auth=auth)).status_code == 401
            assert (await c.post("/_fura/content/refresh", auth=auth)).status_code == 405
            assert (await c.get("/_fura/content/status", auth=auth)).status_code == 404
            assert (
                await c.get(url, headers={"host": "other.example.com"}, auth=auth)
            ).status_code == 421
            assert not requests
            repo.pull["head"]["repo"]["private"] = False
            assert (await c.get(url, auth=auth)).status_code == 404
            repo.pull["head"]["repo"]["private"] = True
            assert not builds
            with monkeypatch.context() as patch:
                patch.setattr(ContentDeploymentStore, "_checkout", lambda *_: "0" * 40)
                assert (await c.get(url, auth=auth)).status_code == 503
            res = await c.get(url, auth=auth)
            assert res.status_code == 303 and res.headers["location"] == "/docs/start/"
            for path, text in (
                ("/docs/start/", "Proposed change"),
                ("/docs/linked/", "Unchanged target"),
                ("/docs/start.md", "Proposed change"),
                ("/search.json", "Proposed change"),
                ("/preview-manifest.json", head),
            ):
                res = await c.get(path, headers={"Authorization": "Bearer " + password})
                assert res.status_code == 200 and text in res.text
                assert (
                    "no-store" in res.headers["cache-control"]
                    and "noindex" in res.headers["x-robots-tag"]
                )
                assert all(
                    secret not in res.text
                    for secret in (password, KEY, "LOCAL_CANARY", "PRIVATE_CANARY")
                )
            assert len(builds) == 1
            assert (await c.get("/docs/private/", auth=auth)).status_code in (403, 404)

            def unavailable(*args):
                raise OSError("Provider unavailable")

            with monkeypatch.context() as patch:
                patch.setattr(host.api, "request", unavailable)
                assert (await c.get("/search.json", auth=auth)).status_code == 503
            repo.pull["head"]["sha"] = "f" * 40
            assert (await c.get("/docs/start/", auth=auth)).status_code == 404
            repo.pull["head"]["sha"] = head
            repo.pull["state"] = "closed"
            assert (await c.get("/search.json", auth=auth)).status_code == 404
            assert len(builds) == 1

    asyncio.run(exercise())
