"""Exercise Studio, Git objects and the managed reader together without production access."""

from __future__ import annotations

import asyncio
import json
import subprocess
import time
from email.message import Message
from types import SimpleNamespace

import pytest
from chirp.testing import TestClient

from furatena.catalog import _studio_delivery
from furatena.catalog.author_review import AuthorReviewConfigError
from furatena.catalog.content_deployment import (
    ContentDeploymentConfig,
    ContentDeploymentError,
    ContentDeploymentStore,
)
from furatena.catalog.content_refresh import ContentRefreshService
from furatena.catalog.docs_app import DocsApp
from furatena.catalog.runtime import ServeConfig, ServeMode
from tests.test_author_github import PAGE, PUBLIC, Repository
from tests.test_author_review import _csrf
from tests.test_content_deployment import _config

TOKEN = "delivery-operator-credential-for-tests"


def test_delivery_is_explicit_and_private(tmp_path):
    repo = Repository(tmp_path / "repo")
    repo.env["FURA_STUDIO_DELIVERY_TOKEN"] = TOKEN
    for extra in (
        {"FURA_STUDIO_REVIEWER_IDS": "2"},
        {"FURA_STUDIO_REVIEW_LIVE_ORIGIN": "https://docs.example.com"},
        {
            "FURA_STUDIO_REVIEWER_IDS": "2",
            "FURA_STUDIO_REVIEW_LIVE_ORIGIN": "https://docs.example.com",
            "FURA_STUDIO_REVIEW_PUBLIC_PATH": PAGE,
        },
    ):
        with pytest.raises(AuthorReviewConfigError):
            repo.env = {
                k: v
                for k, v in repo.env.items()
                if k not in ("FURA_STUDIO_REVIEWER_IDS", "FURA_STUDIO_REVIEW_LIVE_ORIGIN")
            } | extra
            repo.service()


def test_github_read_access_is_scoped(tmp_path, monkeypatch):
    token = "github_pat_test"
    env = {
        "FURA_CONTENT_GITHUB_TOKEN": token,
        "FURA_CONTENT_REPOSITORY": "https://github.com/example/docs.git",
        "FURA_CONTENT_STATE_ROOT": str(tmp_path),
    }
    with pytest.raises(ContentDeploymentError):
        ContentDeploymentConfig.from_environment(
            env
            | {
                "FURA_CONTENT_REPOSITORY": "https://example.com/docs.git",
                "FURA_CONTENT_ALLOWED_HOSTS": "example.com",
            }
        )
    config = ContentDeploymentConfig.from_environment(env)
    assert config and token not in repr(config)
    for name, value in env.items():
        monkeypatch.setenv(name, value)

    def run(command, *, env, **kw):
        assert token not in repr(command)
        assert env["GIT_CONFIG_KEY_0"] == "http.https://github.com/example/docs.git.extraHeader"
        assert env["GIT_CONFIG_VALUE_1"] == "false"
        return SimpleNamespace(returncode=1, stderr=token)

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(ContentDeploymentError) as caught:
        ContentDeploymentStore(config)._checkout(tmp_path / "work")
    assert token not in str(caught.value)


def test_studio_delivery(tmp_path, monkeypatch):
    repo = Repository(tmp_path / "repo")
    origin = "https://docs.example.com"
    repo.env.update(
        FURA_STUDIO_REVIEW_LIVE_ORIGIN=origin,
        FURA_STUDIO_DELIVERY_TOKEN=TOKEN,
        FURA_STUDIO_REVIEWER_IDS="2",
    )
    state = tmp_path / "deployment"
    cfg = _config(state, max_bytes=8_000_000, max_files=300, refresh_on_start=False)
    for name, val in dict(
        FURA_RUNTIME_STATE_ROOT=tmp_path / "state",
        CHIRP_SKIP_CONTRACT_CHECKS="1",
        FURA_OUTPUT_ROOT=tmp_path / "public",
        FURA_BASE_URL=origin,
        FURA_IMAGE_DIGEST="sha256:" + "c" * 64,
        FURA_BUILD_GIT_SHA="d" * 40,
        FURA_CONTENT_STATE_ROOT=state,
        FURA_CONTENT_REFRESH_TOKEN=TOKEN,
        FURA_CONTENT_RESTART_AFTER_PROMOTION="0",
        FURA_CONTENT_REFRESH_ON_START="0",
        FURA_READER_MCP="1",
    ).items():
        monkeypatch.setenv(name, str(val))
    store = ContentDeploymentStore(cfg)
    monkeypatch.setattr(
        ContentDeploymentStore, "_checkout", lambda self, *a, **kw: repo.checkout(*a, **kw)
    )
    store.refresh()
    original = store.active.resolve()
    extra = (repo.path / PAGE).with_name("next.md")
    extra.write_text("---\ntitle: Next\nvisibility: draft\ndraft: true\n---\n\nAnother guide.\n")
    app = DocsApp.from_paths(
        repo.path / "app/docs.yaml",
        repo_root=repo.path,
        autodoc=False,
        serve=ServeConfig(ServeMode.AUTHOR, None, False, False),
        studio_review=repo.service(),
    )
    client = TestClient(app.create_app())
    csrf, cookie = _csrf(asyncio.run(client.get("/docs/_author/dashboard")))

    def post(action, code=200, **fields):
        response = asyncio.run(
            client.post(
                "/docs/_author/transition",
                headers={"X-CSRF-Token": csrf, "Cookie": cookie},
                data={"release": action, **fields},
            )
        )
        assert TOKEN not in response.text
        assert response.status == code, response.text
        return json.loads(response.text)

    def restart():
        selection = store.active_selection()
        monkeypatch.setenv("FURA_ACTIVE_CONTENT_GENERATION", selection.generation)
        ContentRefreshService(store).reconcile_startup()
        docs = DocsApp.from_paths(
            selection.site_root / "docs.yaml",
            repo_root=selection.checkout_root,
            autodoc=False,
            serve=ServeConfig(ServeMode.PREVIEW, selection.frozen_root, True, False),
        )
        return TestClient(docs.create_app())

    monkeypatch.setenv("FURA_PLATFORM_ROOT", str(repo.path / "app"))
    monkeypatch.setenv("FURA_CONTENT_REPOSITORY", cfg.repository)
    reader = restart()
    writes = []

    class Connection:
        def __init__(self, host, timeout):
            assert host == "docs.example.com"

        def request(self, method, path, *, headers, body=""):
            if method == "POST":
                assert isinstance(body, str)
            if path in ("/_fura/content/refresh", "/_fura/content/rollback"):
                assert headers["Authorization"] == "Bearer " + TOKEN
                writes.append((path, json.loads(body)))
            else:
                assert "Authorization" not in headers
            if method == "POST":
                self.response = asyncio.run(reader.post(path, headers=headers, body=body.encode()))
            else:
                self.response = asyncio.run(reader.get(path, headers=headers))

        def getresponse(self):
            response = self.response
            headers = Message()
            headers["Content-Type"] = response.content_type
            return SimpleNamespace(
                status=response.status, headers=headers, read=lambda n: response.text.encode()[:n]
            )

        def close(self):
            pass

    monkeypatch.setattr(_studio_delivery.http.client, "HTTPSConnection", Connection)
    policy = {
        "required_pull_request_reviews": {
            "dismiss_stale_reviews": True,
            "required_approving_review_count": 1,
        },
        "enforce_admins": {"enabled": True},
    }
    original_request = repo.request

    def request(method, path, data=None):
        if path == "/branches/main/protection":
            return policy
        return original_request(method, path, data)

    monkeypatch.setattr(repo, "request", request)
    assert post("list")["managed"]
    for index, command in enumerate(("cobalt", "violet", "jade")):
        base = repo.git("rev-parse", "main")
        (repo.path / PAGE).write_text(
            PUBLIC + f"## Start the server\n\nRun the server with the {command} command.\n"
        )
        selected = {"docs/start": ""}
        if index:
            selected["docs/next"] = ""
        plan = post("review", pages=json.dumps(selected))
        pages = json.dumps({row["slug"]: row["revision"] for row in plan["pages"]})
        opened = post("submit", confirmed="1", pages=pages)["review"]
        head = opened["head_commit"]
        link = opened["preview_url"]
        assert asyncio.run(client.get(link)).status == 401
        credential = {"Authorization": "Bearer " + opened["preview_token"]}
        protected = asyncio.run(client.get(link, headers=credential))
        assert protected.status == 200 and command in protected.text
        assert "no-store" in dict(protected.headers)["cache-control"]
        assert repo.git("rev-parse", head + "^") == base
        merged = repo.git(
            "commit-tree",
            repo.git("rev-parse", head + "^{tree}"),
            "-p",
            base,
            "-p",
            head,
            "-m",
            "Approved",
        )
        repo.git("update-ref", "refs/heads/main", merged)
        repo.pull.update(
            state="closed",
            merged=True,
            draft=False,
            merged_at="2026-10-04T01:00:00Z",
            merge_commit_sha=merged,
        )
        repo.reviews = [
            {
                "commit_id": head,
                "state": "APPROVED",
                "submitted_at": "2026-10-04T00:00:00Z",
                "user": {"type": "User", "id": 3},
            }
        ]

        def status(pages=pages):
            return post("status", pages=pages)["review"]

        assert asyncio.run(client.get(link, headers=credential)).status == 404
        assert status()["deployment_status"] == "review_unverified"
        repo.reviews[0]["user"]["id"] = 2
        policy["enforce_admins"]["enabled"] = False
        assert status()["deployment_status"] == "policy"
        policy["enforce_admins"]["enabled"] = True
        # A branch advance after review must prevent deployment, even when the selected files match.
        if not index:
            advanced = repo.git(
                "commit-tree",
                repo.git("rev-parse", merged + "^{tree}"),
                "-p",
                merged,
                "-m",
                "Independent release",
            )
            repo.git("update-ref", "refs/heads/main", advanced)
            assert status()["deployment_status"] == "policy"
            repo.git("update-ref", "refs/heads/main", merged)
        ready = status()
        assert ready["deployment_status"] == "ready", ready
        ticket = ready["deploy"]
        post("deploy", 400, pages=pages, receipt=ticket)
        post("deploy", 409, pages=pages, receipt="wrong", confirmed="1")
        repo.reviews[0]["state"] = "DISMISSED"
        post("deploy", 403, pages=pages, receipt=ticket, confirmed="1")
        repo.reviews[0]["state"] = "APPROVED"
        assert len(writes) == (index + 1 if index == 2 else index)
        assert (
            post("deploy", pages=pages, receipt=ticket, confirmed="1")["review"][
                "deployment_status"
            ]
            == "deploying"
        )
        assert writes[-1][1]["requested_commit"] == merged
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline:
            latest = ContentRefreshService(store).latest()
            if latest and latest.state.value not in ("queued", "staging", "promoted"):
                break
            time.sleep(0.05)
        assert latest and latest.state.value == "activation_pending_restart", latest
        assert status()["deployment_status"] == "deploying"
        reader = restart()
        verified = status()
        assert verified["deployment_status"] == "verified", verified
        post("deploy", 409, pages=pages, receipt=ticket, confirmed="1")
        answer = post("answer", pages=pages, confirmed="1", question="How do I start the server?")[
            "review"
        ]["answer"]
        assert command in answer["passage"]
        assert answer["url"].startswith(origin + "/docs/start/")
        post("answer", 409, pages=pages, confirmed="1", question="Configure a billing console?")
        if not index:
            repo.git("update-ref", "-d", "refs/heads/" + repo.pull["head"]["ref"])
            repo.pull = {}
            first = store.active.resolve()
            continue
        if index == 2:
            assert not store.status()["rollback_hold"]
            assert "jade" in asyncio.run(reader.get("/docs/start/")).text
            break
        assert store.active.resolve() != first != original
        post("restore", 409, pages=pages, confirmed="1", receipt="wrong")
        saved = (repo.path / PAGE).read_text()
        (repo.path / PAGE).write_text(saved + "Another local change.\n")
        post("status", 409, pages=pages)
        recovery = post("recovery", pages=pages)["review"]
        assert recovery["restore"] == verified["restore"]
        result = post("restore", pages=pages, confirmed="1", receipt=recovery["restore"])
        assert result["review"]["deployment_status"] == "restoring"
        assert store.active.resolve() == first
        reader = restart()
        assert post("recovery", pages=pages)["review"]["deployment_status"] == "restored"
        (repo.path / PAGE).write_text(saved)
        assert status()["deployment_status"] == "restored"
        assert "cobalt" in asyncio.run(reader.get("/docs/start/")).text
        post("restore", 409, pages=pages, confirmed="1", receipt=verified["restore"])
        assert len(writes) == 3
        replay = asyncio.run(
            reader.post(
                "/_fura/content/rollback",
                headers={"Authorization": "Bearer " + TOKEN},
                body=json.dumps(writes[-1][1]).encode(),
            )
        )
        assert replay.status == 409 and store.active.resolve() == first

        assert asyncio.run(reader.get("/docs/next/")).status == 404
        repo.git("update-ref", "-d", "refs/heads/" + repo.pull["head"]["ref"])
        repo.pull = {}
