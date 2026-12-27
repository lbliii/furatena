"""Offline Studio review rehearsal with real Git objects and a local GitHub API double."""

from __future__ import annotations

import asyncio
import base64
import json
import subprocess
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import unquote

import pytest
from chirp.testing import TestClient

from furatena.catalog import _studio_publication
from furatena.catalog.author_github import GitHubAPI, GitHubReviewTransport
from furatena.catalog.author_review import (
    AuthorReviewConfigError,
    AuthorReviewError,
    AuthorReviewService,
    ReviewSubmission,
    author_review_from_environment,
)
from furatena.catalog.author_store import source_revision
from furatena.catalog.content_deployment import ContentDeploymentStore
from furatena.catalog.docs_app import DocsApp
from furatena.catalog.runtime import ServeConfig, ServeMode
from tests.test_content_deployment import _config

PAGE = "app/content/docs/start.md"
REPO = "example/docs"
SECRET = "editorial-review-key-" * 2
PUBLIC = "---\ntitle: Getting started\nvisibility: public\ndraft: false\n---\n\n"


def submission(text: str, path: str = PAGE) -> ReviewSubmission:
    return ReviewSubmission(
        REPO,
        "main",
        "docs/start.md",
        "docs/start",
        source_revision(text),
        text,
        "writer",
        path,
        True,
    )


class Repository(GitHubAPI):
    """Imitate the small GitHub REST surface while Git handles trees, commits and refs."""

    def __init__(self, path: Path):
        self.path = path
        path.mkdir()
        self.git("init", "--initial-branch=main")
        self.git("config", "user.name", "Studio fixture")
        self.git("config", "user.email", "studio@example.com")
        (path / PAGE).parent.mkdir(parents=True)
        (path / PAGE).write_text(PUBLIC + "Original instructions.\n")
        (path / "app/docs.yaml").write_text("presentation: {layout: docs}\n")
        self.git("add", "app")
        self.git("commit", "-m", "Original")
        self.base = self.git("rev-parse", "HEAD")
        self.repo = {"full_name": REPO, "private": True}
        self.pull: dict[str, Any] = {}
        self.reviews: list[dict[str, Any]] = []
        self.calls = []
        self.lag: dict[str, Any] | None = None
        self.lose_response = False
        self.env = {
            "FURA_STUDIO_REVIEW_REPOSITORY": REPO,
            "FURA_STUDIO_REVIEW_BASE": "main",
            "FURA_STUDIO_REVIEW_TRANSPORT": "github",
            "FURA_STUDIO_REVIEW_TOKEN": "test-credential",
            "FURA_STUDIO_REVIEW_SECRET": SECRET,
            "FURA_STUDIO_REVIEW_PREFIX": "app/content",
            "FURA_STUDIO_REVIEW_BASE_SHA": self.base,
        }

    def git(self, *args, body=None):
        return subprocess.check_output(
            ["git", "-C", str(self.path), *args], input=body, text=True
        ).strip()

    def service(self) -> AuthorReviewService:
        service = author_review_from_environment(self.env)
        assert service and isinstance(service.transport, GitHubReviewTransport)
        service.transport.api = self
        return service

    def request(self, method: str, path: str, data: dict[str, Any] | None = None) -> Any:
        url = path
        self.calls.append((method, url))
        if method == "GET":
            if not url:
                return self.repo
            if url.startswith("/git/ref/"):
                ref = "refs/" + url.removeprefix("/git/ref/")
                sha = self.git("for-each-ref", "--format=%(objectname)", ref)
                return {"ref": ref, "object": {"type": "commit", "sha": sha}} if sha else None
            if url.startswith("/git/trees/"):
                entries = []
                for line in self.git("ls-tree", url.split("/")[-1]).splitlines():
                    meta, name = line.split("\t")
                    _, kind, sha = meta.split()
                    entries.append({"path": name, "type": kind, "sha": sha})
                return {"truncated": False, "tree": entries}
            if url.startswith("/git/commits/"):
                sha = url.split("/")[-1]
                return {
                    "sha": sha,
                    "message": self.git("show", "-s", "--format=%B", sha),
                    "tree": {"sha": self.git("rev-parse", sha + "^{tree}")},
                    "parents": [
                        {"sha": v} for v in self.git("show", "-s", "--format=%P", sha).split()
                    ],
                }
            if url.startswith("/pulls?"):
                return [self.pull] if self.pull else []
            if url == "/pulls/9/reviews?per_page=100":
                return self.reviews
            if url == "/pulls/9":
                if self.lag:
                    old, self.lag = self.lag, None
                    return old
                return self.pull
            if url.startswith("/contents/"):
                path, sha = unquote(url.removeprefix("/contents/")).split("?ref=")
                content = subprocess.check_output(
                    ["git", "-C", str(self.path), "show", sha + ":" + path]
                )
                return {
                    "type": "file",
                    "path": path,
                    "encoding": "base64",
                    "content": base64.b64encode(content).decode(),
                }
        assert data is not None
        if (method, url) == ("POST", "/git/trees"):
            self.git("read-tree", data["base_tree"])
            for file in data["tree"]:
                assert file["path"] in (
                    PAGE,
                    "app/content/docs/next.md",
                    "changelog.d/9.changed.md",
                )
                blob = self.git("hash-object", "-w", "--stdin", body=file["content"])
                self.git("update-index", "--add", "--cacheinfo", file["mode"], blob, file["path"])
            updated = self.git("write-tree")
            self.git("read-tree", self.base)
            return {"sha": updated}
        if (method, url) == ("POST", "/git/commits"):
            return {
                "sha": self.git(
                    "commit-tree", data["tree"], "-p", data["parents"][0], "-m", data["message"]
                )
            }
        if (method, url) == ("POST", "/git/refs"):
            assert data["ref"].startswith("refs/heads/furatena/studio/")
            self.git("update-ref", data["ref"], data["sha"], "0" * 40)
            return {}
        if method == "PATCH" and url.startswith("/git/refs/heads/furatena/studio/"):
            assert data["force"] is False
            self.lag = self.pull
            self.git("update-ref", url.removeprefix("/git/"), data["sha"], self.pull["head"]["sha"])
            self.pull = {**self.pull, "head": {**self.pull["head"], "sha": data["sha"]}}
            return {}
        if (method, url) == ("POST", "/pulls"):
            assert data["draft"] is True and SECRET not in str(data)
            self.pull = {
                "state": "open",
                "number": 9,
                "draft": True,
                "user": {"id": 1},
                "merged": False,
                "base": {"repo": self.repo, "ref": "main"},
                "head": {
                    "ref": data["head"],
                    "sha": self.git("rev-parse", data["head"]),
                    "repo": self.repo,
                },
            }
            if self.lose_response:
                raise AuthorReviewError("No reply", rule_id="test", next_action="Retry")
            return self.pull
        raise AssertionError((method, url))

    def checkout(self, target, *, requested_commit=None):
        sha = self.git("rev-parse", "main")
        assert not requested_commit or requested_commit == sha
        for name in self.git("ls-tree", "-r", "--name-only", sha).splitlines():
            out = target / name
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(
                subprocess.check_output(["git", "-C", str(self.path), "show", sha + ":" + name])
            )
        return sha


def _verify_serving(generation: Path, expected: str, absent: str) -> None:
    source = generation.resolve() / "source"
    frozen = generation.resolve() / "frozen"
    app = DocsApp.from_paths(
        source / "app/docs.yaml",
        repo_root=source,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, frozen, True, False),
    )
    client = TestClient(app.create_app())

    async def verify() -> None:
        for media in ("text/html", "text/markdown"):
            page = await client.get("/docs/start/", headers={"Accept": media})
            assert page.status == 200 and page.content_type.startswith(media)
            assert expected in page.text and absent not in page.text
        agent = await client.get("/llms-full.txt")
        assert agent.status == 200 and expected in agent.text and absent not in agent.text

    asyncio.run(verify())


def test_review_replay_update_merge_deploy_and_rollback(tmp_path, monkeypatch):
    repo = Repository(tmp_path / "repository")
    repo.repo["private"] = False
    repo.env["FURA_STUDIO_REVIEW_PUBLIC_PATH"] = PAGE
    deploy = ContentDeploymentStore(_config(tmp_path / "state", max_bytes=8_000_000, max_files=300))
    monkeypatch.setattr(deploy, "_checkout", repo.checkout)
    monkeypatch.setenv("FURA_RUNTIME_STATE_ROOT", str(tmp_path / "runtime"))
    monkeypatch.setenv("FURA_OUTPUT_ROOT", str(tmp_path / "public"))
    monkeypatch.setenv("FURA_IMAGE_DIGEST", "sha256:" + "c" * 64)
    monkeypatch.setenv("FURA_BUILD_GIT_SHA", "d" * 40)
    deploy.refresh()
    original = deploy.active.resolve()
    draft = submission(PUBLIC + "First revision.\n")
    repo.lose_response = True
    assert not repo.service().submit(draft).ok
    service = repo.service()
    first = service.submit(draft)
    assert first.ok and first.opened_remotely
    assert first == service.submit(draft)
    assert repo.calls.count(("POST", "/pulls")) == 1
    before = len(repo.calls)
    assert (
        service.read_preview(9, first.source_revision[7:], token="invalid").status == "unauthorized"
    )
    assert len(repo.calls) == before
    assert (
        service.read_preview(9, first.source_revision[7:], token=first.preview_token).source_text
        == draft.source_text
    )
    with pytest.raises(AuthorReviewError):
        service.record_review(9, first.source_revision, reviewer="someone")
    assert not service.merge_gate(9).allowed
    change = submission(PUBLIC + "Reviewed replacement.\n")
    latest = service.submit(change)
    assert (
        latest.ok
        and latest.pull_number == first.pull_number
        and latest.head_commit != first.head_commit
    )
    assert repo.calls.count(("POST", "/git/commits")) == 2
    assert not service.read_preview(
        9, first.source_revision[7:], token=first.preview_token
    ).source_text
    assert repo.git("diff", "--name-only", "main", latest.head_commit) == PAGE
    assert original == deploy.active.resolve()
    assert repo.git("rev-parse", "main") == repo.base
    # A separate reviewer merges in the fixture. Studio can only read the result.
    repo.git("merge", "--no-ff", "-m", "Reviewed", latest.head_commit)
    merged = repo.git("rev-parse", "main")
    repo.pull.update(state="closed", merged=True, merge_commit_sha=merged)
    repo.calls.clear()
    observed = repo.service().submit(change, status_only=True)
    assert observed.merged and observed.merge_commit == merged
    assert not observed.preview_url and not observed.preview_token
    assert not service.read_preview(
        9, latest.source_revision[7:], token=latest.preview_token
    ).source_text
    assert all(method == "GET" for method, _ in repo.calls)
    assert not observed.deployment_status
    repo.pull["merge_commit_sha"] = repo.base
    assert not service.submit(change, status_only=True).ok
    assert deploy.active.resolve() == original
    receipt = deploy.refresh(
        expected_active_commit=repo.base, requested_commit=observed.merge_commit
    )
    assert receipt["resolved_ref"] == merged
    _verify_serving(deploy.active, "Reviewed replacement.", "Original instructions.")
    repo.pull.update(merge_commit_sha=merged, draft=False, merged_at="2026-10-04T01:00:00Z")
    repo.env["FURA_STUDIO_REVIEW_LIVE_ORIGIN"] = "https://docs.example.com"
    repo.reviews = [
        {
            "commit_id": latest.head_commit,
            "state": "APPROVED",
            "submitted_at": "2026-10-04T00:00:00Z",
            "user": {"type": "User", "id": 2},
        }
    ]
    monkeypatch.setenv("FURA_CONTENT_STATE_ROOT", str(tmp_path / "state"))
    _check_studio_deployment(repo, deploy.active, monkeypatch, "verified")

    deploy.rollback(actor="release-manager", reason="Rehearse recovery")
    assert deploy.active.resolve() == original
    _verify_serving(deploy.active, "Original instructions.", "Reviewed replacement.")
    _check_studio_deployment(repo, deploy.active, monkeypatch, "rollback")


def _check_studio_deployment(repo, active, monkeypatch, expected):
    from tests.test_author_review import _csrf, _revision

    generation = active.resolve()
    monkeypatch.setenv("FURA_ACTIVE_CONTENT_GENERATION", generation.name)
    source = generation / "source"
    live = DocsApp.from_paths(
        source / "app/docs.yaml",
        repo_root=source,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, generation / "frozen", True, False),
    )
    reader = TestClient(live.create_app())
    reads = []

    def read(origin, path, media, deadline):
        assert origin == "https://docs.example.com"
        reads.append((path, media))
        with monkeypatch.context() as live_env:
            live_env.setenv("FURA_CONTENT_REPOSITORY", "https://github.com/example/docs.git")
            response = asyncio.run(reader.get(path, headers={"Accept": media}))
        assert response.status == 200 and response.content_type.startswith(media)
        return response.text

    monkeypatch.setattr(_studio_publication, "_read", read)
    studio = DocsApp.from_paths(
        repo.path / "app/docs.yaml",
        repo_root=repo.path,
        autodoc=False,
        serve=ServeConfig(ServeMode.AUTHOR, None, False, False),
        studio_review=repo.service(),
    )
    client = TestClient(studio.create_app())

    async def check():
        page = await client.get("/docs/_author/studio?slug=docs/start")
        token, cookie = _csrf(page)
        result = await client.post(
            "/docs/_author/studio/review",
            headers={"Cookie": cookie, "X-CSRF-Token": token, "Accept": "text/html"},
            data={
                "slug": "docs/start",
                "source_revision": _revision(page),
                "review_action": "status",
            },
        )
        assert result.status == 200
        assert f'data-deployment-status="{expected}"' in result.text, result.text.partition(
            "data-deployment-status="
        )[2][:500]
        assert ("https://docs.example.com/docs/start/" in result.text) is (expected == "verified")
        assert "test-credential" not in result.text

    asyncio.run(check())
    assert reads[0] == ("/meta.json", "application/json")
    if expected == "verified":
        assert ("/docs/start/", "text/markdown") in reads
        assert ("/docs/start/", "text/html") in reads
        assert reads[-1] == reads[0]


def test_no_writes_on_private_source_or_other_repository(tmp_path):
    repo = Repository(tmp_path / "repository")
    repo.repo["private"] = False
    draft = submission(PUBLIC + "Preview\n")
    assert not repo.service().submit(draft).ok
    repo.env["FURA_STUDIO_REVIEW_PUBLIC_PATH"] = PAGE
    service = repo.service()
    for unsafe in (
        replace(draft, public_eligible=False),
        replace(draft, repository="other/site"),
        replace(draft, repository_path="app/content/../config.md"),
        replace(draft, repository_path="app/content/another.md"),
        submission(PUBLIC.replace("draft: false", "draft: true")),
        submission(PUBLIC.replace("public", "private")),
        submission("No visibility metadata"),
    ):
        assert not service.submit(unsafe).ok
    assert all(method == "GET" for method, _ in repo.calls)
    repo.env["FURA_STUDIO_REVIEW_PUBLIC_PATH"] = "../sample.md"
    with pytest.raises(AuthorReviewConfigError):
        repo.service()


def test_divergent_head_and_closed_review_stop_before_writing(tmp_path):
    repo = Repository(tmp_path / "repository")
    service = repo.service()
    first = service.submit(submission("Private guide\n"))
    assert first.ok
    repo.calls.clear()
    repo.pull["state"] = "closed"
    assert not service.submit(submission("Later edit")).ok
    repo.pull["state"] = "open"
    branch = repo.pull["head"]["ref"]
    foreign = repo.git(
        "commit-tree", repo.base + "^{tree}", "-p", first.head_commit, "-m", "Independent change"
    )
    repo.git("update-ref", "refs/heads/" + branch, foreign)
    repo.pull["head"]["sha"] = foreign
    assert not service.submit(submission("Later edit")).ok
    assert not service.submit(submission("Private guide\n"), status_only=True).ok
    assert not service.read_preview(
        9, first.source_revision[7:], token=first.preview_token
    ).source_text
    assert all(method == "GET" for method, _ in repo.calls)


def test_optional_towncrier_note_is_once_per_draft_and_survives_new_edits(tmp_path):
    repo = Repository(tmp_path / "repository")
    repo.env["FURA_STUDIO_REVIEW_CHANGELOG"] = "towncrier"
    first = repo.service().submit(submission("One"))
    assert first.ok
    assert repo.git("diff", "--name-only", "main", first.head_commit).splitlines() == [
        PAGE,
        "changelog.d/9.changed.md",
    ]
    assert repo.service().submit(submission("One")) == first
    second = repo.service().submit(submission("Two"))
    assert second.ok and second.pull_number == first.pull_number
    assert (
        repo.git("show", second.head_commit + ":changelog.d/9.changed.md")
        == "Updated the start documentation."
    )
    assert repo.calls.count(("POST", "/pulls")) == 1
    assert repo.calls.count(("POST", "/git/commits")) == 3


def test_after_base_advances_only_the_missing_note_can_be_added(tmp_path):
    repo = Repository(tmp_path / "repository")
    current = repo.service().submit(submission("One"))
    repo.git("commit", "--allow-empty", "-m", "Unrelated update")
    repo.env["FURA_STUDIO_REVIEW_CHANGELOG"] = "towncrier"
    result = repo.service().submit(submission("One"))
    assert (
        result.ok
        and repo.git("diff", "--name-only", current.head_commit, result.head_commit)
        == "changelog.d/9.changed.md"
    )
    repo.calls.clear()
    assert not repo.service().submit(submission("Two")).ok
    assert all(method == "GET" for method, _ in repo.calls)


@pytest.mark.parametrize("listed", [True, False])
def test_studio_checks_curated_navigation_before_remote_review(tmp_path, listed):
    repo = Repository(tmp_path / "repository")
    config = repo.path / "app/docs.yaml"
    page = "operations/start" if listed else "operations/other"
    with config.open("a") as stream:
        stream.write(
            "catalog:\n  append_unlisted: false\n  sections:\n"
            f"    - id: publish\n      pages: [{page}]\n"
        )
    path = repo.path / PAGE
    target = path.parent / "operations/start.md"
    target.parent.mkdir()
    path.rename(target)
    docs = DocsApp.from_paths(
        config,
        repo_root=repo.path,
        autodoc=False,
        serve=ServeConfig(ServeMode.AUTHOR, None, False, False),
        studio_review=repo.service(),
    )
    client = TestClient(docs.create_app())
    response = asyncio.run(client.get("/docs/_author/studio?slug=docs/operations/start"))
    assert response.status == 200
    assert "Submit for review" in response.text
    assert ('data-review-navigation="unlisted"' in response.text) is not listed
    assert not repo.calls


def test_review_status_tracks_feedback_for_the_saved_commit(tmp_path):
    repo = Repository(tmp_path / "repository")
    service = repo.service()
    page = submission("Corrected instructions")
    first = service.submit(page)
    assert first.review_status == "draft"
    assert not any("/reviews?" in url for _, url in repo.calls)
    repo.pull["draft"] = False
    repo.calls.clear()

    def status():
        result = service.submit(page, status_only=True)
        assert result.ok and result.review_required and not result.merged
        assert result.preview_token == first.preview_token
        assert "private feedback" not in str(result.to_dict())
        assert all(method == "GET" for method, _ in repo.calls)
        return result.review_status

    approval = {
        "commit_id": first.head_commit,
        "state": "APPROVED",
        "user": {"type": "User", "id": 2},
        "body": "private feedback",
    }
    assert status() == "waiting"
    repo.reviews = [
        approval | {"user": {"type": "User", "id": 1}},
        approval | {"user": {"type": "Bot", "id": 3}},
        approval | {"state": "COMMENTED"},
    ]
    assert status() == "waiting"
    repo.reviews.append(approval | {"commit_id": repo.base})
    assert status() == "outdated"
    repo.reviews.append(approval)
    assert status() == "approval_recorded"
    repo.reviews.append(
        approval | {"user": {"type": "User", "id": 4}, "state": "CHANGES_REQUESTED"}
    )
    assert status() == "changes_requested"
    repo.reviews.append(approval | {"user": {"type": "User", "id": 4}})
    assert status() == "approval_recorded"
    assert not service.merge_gate(9).allowed
    repo.reviews = [approval, approval | {"state": "DISMISSED"}]
    assert status() == "waiting"
    repo.reviews = [
        approval | {"state": "CHANGES_REQUESTED"},
        approval | {"state": "DISMISSED", "commit_id": repo.base},
    ]
    assert status() == "changes_requested"
    repo.reviews = [approval] * 100
    assert status() == "unavailable"
    repo.reviews = [approval | {"user": None}]
    assert status() == "unavailable"


def test_review_lookup_failure_preserves_saved_preview(tmp_path, monkeypatch):
    repo = Repository(tmp_path / "repository")
    service = repo.service()
    page = submission("Saved page")
    first = service.submit(page)
    repo.pull["draft"] = False
    request = repo.request
    repo.calls.clear()

    def unavailable(method, path, data=None):
        assert method == "GET"
        if "/reviews?" in path:
            raise AuthorReviewError("private error", rule_id="provider", next_action="retry")
        return request(method, path, data)

    monkeypatch.setattr(repo, "request", unavailable)
    result = service.submit(page, status_only=True)
    assert result.ok and result.review_status == "unavailable"
    assert result.preview_token == first.preview_token
    assert "private error" not in str(result.to_dict())


def test_status_detects_a_new_head_during_review_lookup(tmp_path, monkeypatch):
    repo = Repository(tmp_path / "repository")
    service = repo.service()
    page = submission("Saved page")
    first = service.submit(page)
    repo.pull["draft"] = False
    request = repo.request

    def race(method, path, data=None):
        if "/reviews?" in path:
            repo.pull["head"]["sha"] = repo.base
            return [
                {
                    "commit_id": first.head_commit,
                    "state": "APPROVED",
                    "user": {"type": "User", "id": 2},
                }
            ]
        return request(method, path, data)

    monkeypatch.setattr(repo, "request", race)
    status = service.submit(page, status_only=True)
    assert not status.ok and status.failure == "conflict"
    assert not status.preview_token and not status.review_status


def test_studio_publication_needs_current_pre_merge_review(tmp_path):
    repo = Repository(tmp_path / "repo")
    repo.env["FURA_STUDIO_REVIEW_LIVE_ORIGIN"] = "https://docs.example.com"
    service = repo.service()
    page = submission(PUBLIC + "Reviewed content.\n")
    first = service.submit(page)
    repo.git("merge", "--no-ff", "-m", "Reviewed", first.head_commit)
    repo.pull.update(
        state="closed",
        draft=False,
        merged=True,
        merged_at="2026-10-04T01:00:00Z",
        merge_commit_sha=repo.git("rev-parse", "main"),
    )
    repo.calls.clear()
    approval = {
        "state": "APPROVED",
        "submitted_at": "2026-10-04T00:00:00Z",
        "user": {"type": "User", "id": 2},
        "commit_id": first.head_commit,
    }
    for changes in (
        {"commit_id": repo.base},
        {"submitted_at": "2026-10-05T00:00:00Z"},
        {"submitted_at": None},
        {"user": {"type": "User", "id": 1}},
        {"state": "CHANGES_REQUESTED"},
        {"state": "DISMISSED"},
    ):
        repo.reviews = [approval | changes]
        result = service.submit(page, status_only=True)
        assert result.merged and result.review_status != "approval_recorded"
    repo.reviews = [approval]
    result = service.submit(page, status_only=True)
    assert result.merged and result.review_status == "approval_recorded"
    assert all(method == "GET" for method, _ in repo.calls)


@pytest.mark.parametrize(
    "origin",
    [
        "http://site.test",
        "https://user:token@site.test",
        "https://site.test/path",
        "https://site.test?q=test",
    ],
)
def test_studio_live_origin_is_operator_bound(tmp_path, origin):
    repo = Repository(tmp_path / "repo")
    repo.env["FURA_STUDIO_REVIEW_LIVE_ORIGIN"] = origin
    with pytest.raises(AuthorReviewConfigError):
        repo.service()


def test_live_check_rejects_stale_content_and_a_deployment_change(monkeypatch):
    commit = "a" * 40
    origin = "https://docs.example.com"
    path = "/docs/start/"
    body = "<p>Correction</p>"
    html = f'<div class="docs-content chirp-theme-docs-layout__content">{body}</div>'
    build: dict[str, object] = {
        "content": {"status": "embedded", "resolved_ref": commit},
        "railway": {"build_commit": commit, "deployment_commit": commit},
    }
    responses = {
        ("/readyz", "application/json"): '{"ok": true}',
        (path, "text/html"): html,
        (path, "text/markdown"): "Correction",
    }

    def read(host, url, media, deadline):
        assert host == origin
        if url == "/meta.json":
            return json.dumps({"build": build})
        return responses[url, media]

    monkeypatch.setattr(_studio_publication, "_read", read)

    def check():
        return _studio_publication._check(origin, commit, path, body, "Correction")

    assert check() == "verified"
    responses[path, "text/markdown"] = "Old"
    assert check() == "mismatch"
    responses[path, "text/markdown"] = "Correction"
    responses[path, "text/html"] = html.replace(body, body + "<p>Old</p>")
    assert check() == "mismatch"
    responses[path, "text/html"] = html
    assert (
        _studio_publication._check(origin, "b" * 40, path, body, "Correction")
        == "different_revision"
    )

    def redeploy(host, url, media, deadline):
        if media == "text/markdown":
            build["freeze_fingerprint"] = "different"
        return read(host, url, media, deadline)

    monkeypatch.setattr(_studio_publication, "_read", redeploy)
    assert check() == "unavailable"


def test_unapproved_or_restricted_page_never_reaches_live_site(tmp_path, monkeypatch):
    repo = Repository(tmp_path / "repo")
    service = repo.service()
    page = submission(PUBLIC + "Instructions.")
    head = service.submit(page).head_commit
    repo.pull.update(state="closed", merged=True, merge_commit_sha=head)
    receipt = service.submit(page, status_only=True)
    assert receipt.merged
    node = SimpleNamespace(meta={}, url="/docs/start/", body_md="Instructions.", layout="doc")
    origin = "https://docs.example.com"

    def fail(*args):
        pytest.fail("Unexpected live request")

    monkeypatch.setattr(_studio_publication, "_read", fail)

    def verify(source):
        return _studio_publication.verify_publication(origin, receipt, None, node, source)

    assert verify(page.source_text).deployment_status == "review_unverified"
    receipt = replace(receipt, review_status="approval_recorded")
    for source in ("Private", PUBLIC.replace("public", "private"), PUBLIC.replace("false", "true")):
        assert verify(source).deployment_status == "restricted"
    node.meta = {"visibility": "private"}
    assert verify(page.source_text).deployment_status == "restricted"
    node.meta = {}
    node.url = "//other.test/path/"
    assert verify(page.source_text).deployment_status == "unavailable"


def test_production_probe_uses_only_anonymous_get_and_rejects_redirects(monkeypatch):
    calls = []

    class Redirect:
        status = 302

    class Connection:
        def __init__(self, host, timeout):
            assert host == "docs.example.com" and 0 < timeout <= 3

        def request(self, method, path, headers):
            calls.append((method, path, headers))

        def getresponse(self):
            return Redirect()

        def close(self):
            pass

    monkeypatch.setattr(_studio_publication.http.client, "HTTPSConnection", Connection)
    with pytest.raises(ValueError):
        _studio_publication._check(
            "https://docs.example.com", "a" * 40, "/docs/start/", "body", "md"
        )
    assert calls == [
        ("GET", "/meta.json", {"Accept": "application/json", "Cache-Control": "no-cache"})
    ]


def test_live_article_requires_the_exact_promoted_heading():
    hero = '<h1 data-fura-part="article-title" class="fura-hero__title" id="start">Start</h1>'
    article = '<div class="docs-content chirp-theme-docs-layout__content"><p>First</p></div>'
    expected = '<h1 id="start">Start</h1>\n<p>First</p>'
    assert _studio_publication._article_matches(article + hero, expected)
    for wrong in ("", hero.replace("Start", "Other"), hero.replace("start", "another")):
        assert not _studio_publication._article_matches(wrong + article, expected)
    assert not _studio_publication._article_matches(
        hero + article, expected.replace("First", "Last")
    )


def test_live_search_index_has_its_own_bounded_read(monkeypatch):
    import time
    from email.message import Message

    size = 3_100_000

    class Connection:
        status = 200
        headers = Message()
        headers["Content-Type"] = "application/json"

        def request(self, *args, **kwargs):
            pass

        def getresponse(self):
            return self

        def read(self, limit):
            return b" " * min(limit, size)

        def close(self):
            pass

    monkeypatch.setattr(
        _studio_publication.http.client, "HTTPSConnection", lambda *a, **kw: Connection()
    )

    def read(path):
        return _studio_publication._read(
            "https://docs.example.com", path, "application/json", time.monotonic() + 10
        )

    assert len(read("/search.json")) == size
    with pytest.raises(ValueError):
        read("/meta.json")
    size = 8_000_001
    with pytest.raises(ValueError):
        read("/search.json")


def test_studio_release_review_and_verify(tmp_path, monkeypatch):
    """Use actual Git trees, a second reader checkout and the public Studio endpoints."""
    from tests.test_author_review import _csrf
    from tests.test_reader_mcp import call

    repo = Repository(tmp_path / "work")
    repo.env["FURA_STUDIO_REVIEW_LIVE_ORIGIN"] = "https://docs.example.com"
    monkeypatch.setenv("FURA_RUNTIME_STATE_ROOT", str(tmp_path / "state"))
    monkeypatch.setenv("CHIRP_SKIP_CONTRACT_CHECKS", "1")
    state = tmp_path / "deployment"
    deploy = ContentDeploymentStore(_config(state, max_bytes=8_000_000, max_files=300))
    monkeypatch.setattr(deploy, "_checkout", repo.checkout)
    monkeypatch.setenv("FURA_OUTPUT_ROOT", str(tmp_path / "public"))
    monkeypatch.setenv("FURA_BASE_URL", "https://docs.example.com")
    monkeypatch.setenv("FURA_IMAGE_DIGEST", "sha256:" + "c" * 64)
    monkeypatch.setenv("FURA_BUILD_GIT_SHA", "d" * 40)
    deploy.refresh()
    original = deploy.active.resolve()
    start = repo.path / PAGE
    start.write_text(
        PUBLIC.replace("title:", "redirect_from: [/docs/old/]\ntitle:") + "[[docs/next|Next]]\n"
    )
    second = start.with_name("next.md")
    second.write_text("---\ntitle: Next\nvisibility: draft\ndraft: true\n---\n\nSecond page.\n")
    app = DocsApp.from_paths(
        repo.path / "app/docs.yaml",
        repo_root=repo.path,
        autodoc=False,
        serve=ServeConfig(ServeMode.AUTHOR, None, False, False),
        studio_review=repo.service(),
    )
    client = TestClient(app.create_app())
    token, cookie = _csrf(asyncio.run(client.get("/docs/_author/dashboard")))
    headers = {"X-CSRF-Token": token, "Cookie": cookie}

    def post(action, expected=200, **fields):
        response = asyncio.run(
            client.post(
                "/docs/_author/transition", headers=headers, data={"release": action, **fields}
            )
        )
        assert response.status == expected, response.text
        return json.loads(response.text)

    def prepare():
        review = post("review", pages=json.dumps({"docs/next": "", "docs/start": ""}))
        assert review["repository"] == REPO
        return json.dumps({p["slug"]: p["revision"] for p in review["pages"]})

    pages = prepare()
    post("submit", 400, pages=pages)
    assert not repo.calls
    repo.lose_response = True
    post("submit", 409, pages=pages, confirmed="1")
    assert prepare() == pages
    first = post("submit", pages=pages, confirmed="1")["review"]
    assert repo.calls.count(("POST", "/pulls")) == 1
    assert repo.calls.count(("POST", "/git/trees")) == 1
    assert repo.git("diff", "--name-only", "main", first["head_commit"]).splitlines() == [
        "app/content/docs/next.md",
        PAGE,
    ]
    assert "draft: true" in second.read_text()
    assert post("list")["reviews"][0]["versions"] == json.loads(pages)

    def preview(review):
        return asyncio.run(
            client.get(
                review["preview_url"],
                headers={"Authorization": "Bearer " + review["preview_token"]},
            )
        )

    result = preview(first)
    assert result.status == 200 and "Second page." in result.text and "/docs/next/" in result.text
    second.write_text(
        second.read_text()
        + "\nNew edit.\n\n## Start the server\n\nRun the server with the cobalt command.\n"
    )
    post("submit", 409, pages=pages, confirmed="1")
    pages = prepare()
    latest = post("submit", pages=pages, confirmed="1")["review"]
    assert latest["head_commit"] != first["head_commit"]
    assert preview(first).status == 404
    assert "New edit." in preview(latest).text
    repo.pull["draft"] = False
    approval = {
        "state": "APPROVED",
        "user": {"id": 2, "type": "User"},
        "submitted_at": "2026-10-04T00:00:00Z",
        "commit_id": first["head_commit"],
    }
    repo.reviews = [approval]
    assert post("status", pages=pages)["review"]["review_status"] == "outdated"
    merged = repo.git(
        "commit-tree",
        repo.git("rev-parse", latest["head_commit"] + "^{tree}"),
        "-p",
        repo.base,
        "-p",
        latest["head_commit"],
        "-m",
        "Reviewed",
    )
    repo.git("update-ref", "refs/heads/main", merged)
    repo.pull.update(
        state="closed", merged=True, merged_at="2026-10-04T01:00:00Z", merge_commit_sha=merged
    )
    monkeypatch.setenv("FURA_BASE_URL", "https://docs.example.com")
    deploy.refresh(expected_active_commit=repo.base, requested_commit=merged)
    monkeypatch.setenv("FURA_CONTENT_STATE_ROOT", str(state))

    def serving():
        generation = deploy.active.resolve()
        monkeypatch.setenv("FURA_ACTIVE_CONTENT_GENERATION", generation.name)
        checkout = generation / "source"
        live = DocsApp.from_paths(
            checkout / "app/docs.yaml",
            repo_root=checkout,
            autodoc=False,
            serve=ServeConfig(ServeMode.PREVIEW, generation / "frozen", True, False),
        )
        return TestClient(live.create_app())

    monkeypatch.setenv("FURA_READER_MCP", "1")
    reader = serving()
    reads = []
    failures = set()

    def read(origin, path, media, deadline):
        assert origin == "https://docs.example.com"
        reads.append((path, media))
        with monkeypatch.context() as live_env:
            live_env.setenv("FURA_CONTENT_REPOSITORY", "https://github.com/example/docs.git")
            response = asyncio.run(reader.get(path, headers={"Accept": media}))
        if path in failures:
            return "stale"
        if media == "redirect":
            assert response.status == 307
            return dict(response.headers)["location"]
        assert response.status == 200 and response.content_type.startswith(media), (
            path,
            response.status,
            response.content_type,
        )
        return response.text

    monkeypatch.setattr(_studio_publication, "_read", read)
    repo.calls.clear()
    assert post("status", pages=pages)["review"]["deployment_status"] == "review_unverified"
    assert not reads
    repo.reviews = [approval | {"commit_id": latest["head_commit"]}]
    verified = post("status", pages=pages)["review"]
    assert verified["deployment_status"] == "verified", (verified["checks"], reads)
    assert len(verified["checks"]) == 2
    assert {check["title"]: check["live_url"] for check in verified["checks"]} == {
        "Next": "https://docs.example.com/docs/next/",
        "Getting started": "https://docs.example.com/docs/start/",
    }
    question = "How do I start the server?"
    answer = asyncio.run(call(reader, "ask_docs", question=question))
    assert answer["status"] == "answered" and "cobalt" in answer["passage"]
    search = asyncio.run(reader.get("/search/suggest?q=How+do+I+start+the+server%3F"))
    assert answer["passage"] in search.text and answer["url"] in search.text
    pin = {"node_id": answer["node_id"], "revision": answer["revision"]}
    assert "cobalt" in asyncio.run(call(reader, "read_citation", **pin))["markdown"]
    for target in ("/docs/next.md", "/docs/old/", "/docs/start/", "/search.json"):
        failures.clear()
        failures.add(target)
        result = post("status", pages=pages)["review"]
        assert result["deployment_status"] != "verified"
        assert not any(c.get("live_url") for c in result["checks"])
    failures.clear()
    deploy.rollback(actor="release-manager", reason="Check whole-set recovery")
    assert deploy.active.resolve() == original
    reader = serving()
    assert post("status", pages=pages)["review"]["deployment_status"] == "rollback"
    assert asyncio.run(reader.get("/docs/next/")).status == 404
    restored = asyncio.run(reader.get("/search/suggest?q=How+do+I+start+the+server%3F"))
    assert (
        restored.status == 200
        and "cobalt" not in restored.text
        and "/docs/next/" not in restored.text
    )
    assert asyncio.run(call(reader, "read_citation", **pin)) == {"status": "unavailable"}
    assert asyncio.run(call(reader, "ask_docs", question=question)) == {"status": "unanswered"}
    assert "Original instructions." in asyncio.run(reader.get("/docs/start/")).text
    repo.pull["merge_commit_sha"] = first["head_commit"]
    post("status", 409, pages=pages)
    assert all(method == "GET" for method, _ in repo.calls)


@pytest.mark.parametrize("problem", ["public", "prefix", "duplicate", "tamper"])
def test_no_release_writes_for_unapproved_files(tmp_path, problem):
    from furatena.catalog.author_github import release_manifest

    repo = Repository(tmp_path / "repository")
    if problem == "public":
        repo.env["FURA_STUDIO_REVIEW_PUBLIC_PATH"] = PAGE
        repo.repo["private"] = False
    second = {"prefix": "other/docs/next.md", "duplicate": PAGE}.get(
        problem, "app/content/docs/next.md"
    )
    files = tuple(sorted([(PAGE, PUBLIC + "First"), (second, PUBLIC + "Second")]))
    key, manifest = release_manifest(files)
    if problem == "tamper":
        files = (*files[:1], (PAGE, PUBLIC + "Changed"))
    review = replace(submission(manifest, key), files=files)
    assert not repo.service().submit(review).ok
    assert not repo.calls
