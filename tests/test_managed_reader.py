"""One listener for verified publications, recovery and long-running requests."""

import asyncio
import json

import pytest
from chirp.app import App
from chirp.config import AppConfig
from chirp.testing import TestClient

from furatena.catalog import route_registrars
from furatena.catalog.content_deployment import (
    ContentDeploymentError,
    ContentDeploymentStore,
    current_generation,
)
from furatena.catalog.managed_reader import ManagedReader
from furatena.cli.main import main
from tests.test_author_github import PAGE, PUBLIC, Repository
from tests.test_content_deployment import _config
from tests.test_content_refresh import COMMIT_A, COMMIT_B, _managed_store


def test_reader_drains_requests_and_rejects_failed_startup(tmp_path, monkeypatch):
    store = _managed_store(tmp_path, monkeypatch)
    store.refresh(requested_commit=COMMIT_A)
    first = store.active_selection()
    started, release, stopped = asyncio.Event(), asyncio.Event(), asyncio.Event()
    initial = App(AppConfig(debug=False, skip_contract_checks=True))

    @initial.route("/")
    async def slow():
        started.set()
        await release.wait()
        return current_generation()

    initial.on_shutdown(stopped.set)
    fail = False

    def build(selection):
        app = App(initial.config)

        @app.on_worker_startup
        async def startup():
            if fail:
                raise RuntimeError("injected startup failure")

        @app.route("/")
        def page():
            return current_generation()

        return app

    reader = ManagedReader(first.generation, initial, build)
    store.handoff = reader

    async def exercise():
        nonlocal fail
        async with TestClient(reader) as client:
            in_flight = asyncio.create_task(client.get("/"))
            await asyncio.wait_for(started.wait(), 3)
            await asyncio.to_thread(store.refresh, requested_commit=COMMIT_B)
            second = store.active_selection()
            assert (await client.get("/")).text == second.generation
            assert reader.pinned() == {first.generation, second.generation}
            assert not stopped.is_set()
            release.set()
            assert (await in_flight).text == first.generation
            await asyncio.wait_for(stopped.wait(), 3)
            fail = True
            with pytest.raises(ContentDeploymentError, match="start the selected reader"):
                await asyncio.to_thread(store.rollback)
            assert store.active_selection() == second
            assert (await client.get("/")).text == second.generation
            assert not store.status()["rollback_hold"]
            fail = False
            await asyncio.to_thread(store.rollback)
            assert (await client.get("/")).text == first.generation
        assert not reader.pinned()

    asyncio.run(exercise())


def test_managed_cli_switches_revision_and_rolls_back_without_restart(tmp_path, monkeypatch):
    repo = Repository(tmp_path / "source")
    root = tmp_path / "deployment"
    config = _config(root, max_bytes=8_000_000, max_files=300, refresh_on_start=False)
    token = "reader-test-token-" * 3
    for k, v in {
        "FURA_CONTENT_REPOSITORY": config.repository,
        "FURA_CONTENT_STATE_ROOT": root,
        "FURA_CONTENT_REFRESH_TOKEN": token,
        "FURA_CONTENT_REFRESH_ON_START": "0",
        "FURA_CONTENT_RESTART_AFTER_PROMOTION": "1",
        "FURA_PLATFORM_ROOT": repo.path / "app",
        "FURA_RUNTIME_STATE_ROOT": tmp_path / "runtime",
        "FURA_OUTPUT_ROOT": tmp_path / "output",
        "FURA_BUILD_GIT_SHA": "c" * 40,
        "FURA_IMAGE_DIGEST": "sha256:" + "d" * 64,
        "FURA_SERVER_WORKERS": "1",
    }.items():
        monkeypatch.setenv(k, str(v))
    monkeypatch.setattr(
        ContentDeploymentStore, "_checkout", lambda self, *a, **kw: repo.checkout(*a, **kw)
    )
    restarts = []
    monkeypatch.setattr(route_registrars, "_schedule_content_restart", lambda: restarts.append(1))
    store = ContentDeploymentStore(config)
    store.refresh()
    first = store.active_selection()
    monkeypatch.setenv("FURA_ACTIVE_CONTENT_GENERATION", first.generation)
    monkeypatch.setenv("FURA_FROZEN_DIR", str(root / "active/frozen"))
    (repo.path / PAGE).write_text(PUBLIC + "Replacement instructions.\n")
    repo.git("commit", "-am", "Reviewed correction")
    target = repo.git("rev-parse", "HEAD")
    headers = {"Authorization": "Bearer " + token}
    request = {
        "schema_version": 1,
        "record_type": "furatena.content-refresh.request",
        "expected_active_commit": repo.base,
        "requested_commit": target,
        "idempotency_key": "test-first-publication",
    }

    async def exercise(reader):
        async with TestClient(reader) as client:

            async def verify(commit, text):
                assert (await client.get("/readyz")).status == 200
                content = json.loads((await client.get("/meta.json")).text)["build"]["content"]
                assert content["resolved_ref"] == commit
                assert not content["activation_pending_restart"]
                assert text in (await client.get("/docs/start/")).text
                assert text in (await client.get("/llms-full.txt")).text

            await verify(repo.base, "Original instructions.")
            response = await client.post("/_fura/content/refresh", headers=headers, json=request)
            assert response.status == 202, response.text
            path = json.loads(response.text)["status_url"]
            async with asyncio.timeout(20):
                while True:
                    receipt = json.loads((await client.get(path, headers=headers)).text)
                    if receipt["terminal"]:
                        break
                    assert (await client.get("/readyz")).status == 200
                    await asyncio.sleep(0.02)
            assert receipt["state"] == "ready", receipt
            assert not receipt["restart_required"] and not receipt["restart_scheduled"]
            await verify(target, "Replacement instructions.")
            rollback = "/_fura/content/rollback"
            pair: dict[str, object] = {
                "expected_generations": [receipt["generation"], first.generation]
            }
            assert (await client.post(rollback, headers=headers, json=pair)).status == 409
            await verify(target, "Replacement instructions.")
            pair["reason"] = "Restore previous release"
            restored = await client.post(rollback, headers=headers, json=pair)
            assert restored.status == 200 and not json.loads(restored.text)["restart_scheduled"]
            assert (await client.post(rollback, headers=headers, json=pair)).status == 409
            await verify(repo.base, "Original instructions.")
            assert store.status()["rollback_hold"]

    monkeypatch.setattr(ManagedReader, "run", lambda self, **kw: asyncio.run(exercise(self)))
    main(["--app-root", str(first.site_root), "serve", "--preview", "--workers", "1"])
    assert not restarts
