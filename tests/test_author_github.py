"""Offline Studio review rehearsal with real Git objects and a local GitHub API double."""

from __future__ import annotations

import asyncio
import base64
import subprocess
from dataclasses import replace
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import pytest
from chirp.testing import TestClient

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
        (path / "app/docs.yaml").write_text("mounts: mounts.yaml\npresentation: {layout: docs}\n")
        (path / "app/mounts.yaml").write_text(
            "mounts:\n  - id: docs\n    label: Docs\n    content_root: content\n    default: true\n"
        )
        self.git("add", "app")
        self.git("commit", "-m", "Original")
        self.base = self.git("rev-parse", "HEAD")
        self.repo = {"full_name": REPO, "private": True}
        self.pull: dict[str, Any] = {}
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
            [file] = data["tree"]
            assert file["path"] in (PAGE, "changelog.d/9.changed.md")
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
    repo.pull["merge_commit_sha"] = repo.base
    assert not service.submit(change, status_only=True).ok
    assert deploy.active.resolve() == original
    receipt = deploy.refresh(
        expected_active_commit=repo.base, requested_commit=observed.merge_commit
    )
    assert receipt["resolved_ref"] == merged
    _verify_serving(deploy.active, "Reviewed replacement.", "Original instructions.")
    deploy.rollback(actor="release-manager", reason="Rehearse recovery")
    assert deploy.active.resolve() == original
    _verify_serving(deploy.active, "Original instructions.", "Reviewed replacement.")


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
