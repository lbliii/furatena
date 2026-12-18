"""Generation-scoped validation snapshot behavior and surface agreement."""

from __future__ import annotations

import asyncio
import io
import json
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from chirp.testing import TestClient

import furatena.catalog.validation as validation_module
from furatena.catalog.author_benchmarks import (
    _write_author_config,
    generate_author_corpus,
    instrument_author_runtime,
)
from furatena.catalog.check import check_catalog
from furatena.catalog.config import load_docs_config
from furatena.catalog.docs_app import DocsApp
from furatena.catalog.mcp import FuraMCPServer
from furatena.catalog.runtime import ServeConfig, ServeMode
from furatena.catalog.validation import ValidationSnapshotService
from tests.support import copy_app_theme

REPO = Path(__file__).resolve().parents[1]
APP_ROOT = REPO / "app"


class _Catalog:
    def __init__(self, root: Path) -> None:
        self.generation = 1
        self.inventory_store = None
        self.repo_root = root


def _service_fixture(tmp_path: Path) -> tuple[_Catalog, ValidationSnapshotService, Path]:
    content_root = generate_author_corpus(tmp_path / "source", page_count=2)
    docs_yaml = _write_author_config(tmp_path / "app", content_root)
    config = load_docs_config(docs_yaml)
    template = config.theme_dir / "views" / "doc.html"
    template.parent.mkdir(parents=True, exist_ok=True)
    template.write_text("{% block page_root %}doc{% endblock %}\n", encoding="utf-8")
    catalog = _Catalog(tmp_path)
    service = ValidationSnapshotService(
        catalog,
        views=SimpleNamespace(),
        docs=config,
        theme=SimpleNamespace(template_roots=(config.theme_dir,)),
    )
    return catalog, service, template


def test_snapshot_reuses_content_and_config_until_their_keys_change(tmp_path: Path) -> None:
    catalog, service, template = _service_fixture(tmp_path)
    content_results = [(["content-1"], []), (["content-2"], [])]
    config_results = [([], ["config-1"]), ([], ["config-2"])]

    with (
        patch.object(
            validation_module,
            "check_catalog_content",
            side_effect=content_results,
        ) as content_check,
        patch.object(
            validation_module,
            "check_catalog_configuration",
            side_effect=config_results,
        ) as config_check,
    ):
        first = service.snapshot()
        assert service.snapshot() is first
        assert content_check.call_count == 1
        assert config_check.call_count == 1

        catalog.generation += 1
        content_changed = service.snapshot()
        assert content_changed.catalog_generation == 2
        assert content_changed.errors == ("content-2",)
        assert content_check.call_count == 2
        assert config_check.call_count == 1

        template.write_text("{% block page_root %}changed{% endblock %}\n", encoding="utf-8")
        stamp = max(template.stat().st_mtime_ns + 1_000_000, os.stat(template).st_mtime_ns)
        os.utime(template, ns=(stamp, stamp))
        config_changed = service.snapshot()
        assert config_changed.configuration_fingerprint != first.configuration_fingerprint
        assert config_changed.warnings == ("config-2",)
        assert content_check.call_count == 2
        assert config_check.call_count == 2


def test_snapshot_publication_is_single_compute_under_concurrency(tmp_path: Path) -> None:
    _catalog, service, _template = _service_fixture(tmp_path)
    with (
        patch.object(
            validation_module,
            "check_catalog_content",
            return_value=([], []),
        ) as content_check,
        patch.object(
            validation_module,
            "check_catalog_configuration",
            return_value=([], []),
        ) as config_check,
        ThreadPoolExecutor(max_workers=8) as executor,
    ):
        snapshots = tuple(executor.map(lambda _index: service.snapshot(), range(16)))

    assert all(snapshot is snapshots[0] for snapshot in snapshots)
    assert content_check.call_count == 1
    assert config_check.call_count == 1


def test_author_requests_reuse_snapshot_and_content_edit_refreshes_diagnostics(
    tmp_path: Path,
) -> None:
    content_root = generate_author_corpus(tmp_path / "source", page_count=3)
    app_root = tmp_path / "app"
    docs_yaml = _write_author_config(app_root, content_root)
    copy_app_theme(app_root, APP_ROOT)
    docs = DocsApp.from_paths(
        docs_yaml,
        repo_root=REPO,
        autodoc=False,
        serve=ServeConfig(ServeMode.AUTHOR, None, False, True),
        workers=1,
    )
    output = io.StringIO()
    with redirect_stdout(output), redirect_stderr(output):
        docs.app.freeze()
    # Warm the snapshot once (in live serve mode, run_docs_dev_server does this
    # asynchronously after bind) so the block below verifies steady-state reuse.
    docs.validation.snapshot()
    if docs.catalog._watcher is not None:
        docs.catalog._watcher.stop()
        docs.catalog._watcher = None
    client = TestClient(docs.create_app())

    async def _request(path: str):
        return await client.get(path)

    with instrument_author_runtime() as cached_counts:
        page = asyncio.run(_request("/docs/page-00001/"))
        first_status = asyncio.run(_request("/docs/_author/page.json?slug=docs/page-00001"))
        second_status = asyncio.run(_request("/docs/_author/page.json?slug=docs/page-00001"))
    assert page.status == first_status.status == second_status.status == 200
    assert cached_counts.docs_app_constructions == 0
    assert cached_counts.full_validation_calls == 0

    with instrument_author_runtime() as forced_counts:
        forced = asyncio.run(_request("/docs/_author/page.json?slug=docs/page-00001&validate=1"))
    assert forced.status == 200
    assert forced_counts.docs_app_constructions == 0
    assert forced_counts.full_validation_calls == 1

    before = json.loads(second_status.text)
    source = content_root / "docs" / "page-00001.md"
    source.write_text(
        source.read_text(encoding="utf-8") + "\n[Missing](/docs/does-not-exist/).\n",
        encoding="utf-8",
    )
    stamp = source.stat().st_mtime_ns + 1_000_000
    os.utime(source, ns=(stamp, stamp))
    refreshed_response = asyncio.run(_request("/docs/_author/page.json?slug=docs/page-00001"))
    refreshed = json.loads(refreshed_response.text)
    assert (
        refreshed["validation"]["catalog_generation"] > before["validation"]["catalog_generation"]
    )
    assert refreshed["validation"]["error_count"] >= 1

    snapshot = docs.validation.snapshot()
    mcp_report = FuraMCPServer(docs).validation_report()
    dashboard_response = asyncio.run(_request("/docs/_author/dashboard?json=1"))
    dashboard = json.loads(dashboard_response.text)["data"]
    direct_errors, direct_warnings = check_catalog(
        docs.catalog,
        views=docs.views,
        docs=docs.config,
        theme=docs.theme,
        inventory_store=docs.catalog.inventory_store,
        template_env=docs._validation_template_env(),
    )
    assert tuple(direct_errors) == snapshot.errors
    assert tuple(direct_warnings) == snapshot.warnings
    assert [item["message"] for item in mcp_report["errors"]] == list(snapshot.errors)
    assert [item["message"] for item in mcp_report["warnings"]] == list(snapshot.warnings)
    assert dashboard["catalog_generation"] == snapshot.catalog_generation
    assert {item["raw_message"] for item in dashboard["diagnostics"]} == {
        *snapshot.errors,
        *snapshot.warnings,
    }


def test_snapshot_nonblocking_returns_stale_immediately_and_refreshes_in_background(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import threading
    import time

    catalog, service, _template = _service_fixture(tmp_path)
    gate = threading.Event()
    started = threading.Event()
    calls = 0

    def slow_content(*_args, **_kwargs):
        nonlocal calls
        calls += 1
        if catalog.generation == 2:
            started.set()
            gate.wait(timeout=5.0)
        return ([f"gen-{catalog.generation}-err"], [])

    monkeypatch.setattr("furatena.catalog.validation.check_catalog_content", slow_content)
    monkeypatch.setattr(
        "furatena.catalog.validation.check_catalog_configuration", lambda *_a, **_k: ([], [])
    )
    notified: list[int] = []
    service.add_listener(lambda snap: notified.append(snap.catalog_generation))

    try:
        # Initial synchronous snapshot warms gen 1.
        first = service.snapshot()
        assert first.catalog_generation == 1
        assert notified == [1]

        # Advance generation; non-blocking call must return stale gen-1 snapshot immediately.
        catalog.generation = 2
        t0 = time.monotonic()
        stale_snap, is_stale = service.snapshot_nonblocking(trigger_refresh=True)
        elapsed = time.monotonic() - t0
        assert elapsed < 0.5
        assert is_stale is True
        assert stale_snap is not None
        assert stale_snap.catalog_generation == 1

        # Background worker is now running; unblock it and wait for fresh snapshot.
        assert started.wait(timeout=2.0)
        gate.set()
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            fresh_snap, still_stale = service.snapshot_nonblocking(trigger_refresh=False)
            if not still_stale and fresh_snap is not None and fresh_snap.catalog_generation == 2:
                break
            time.sleep(0.01)
        assert not still_stale
        assert fresh_snap is not None
        assert fresh_snap.errors == ("gen-2-err",)
        assert 2 in notified
    finally:
        gate.set()
        service.stop()


def test_incremental_validation_matches_full_check_across_edits(tmp_path: Path) -> None:
    from furatena.catalog.check import check_catalog_content

    content_root = generate_author_corpus(tmp_path / "source", page_count=4)
    app_root = tmp_path / "app"
    docs_yaml = _write_author_config(app_root, content_root)
    copy_app_theme(app_root, APP_ROOT)
    docs = DocsApp.from_paths(
        docs_yaml,
        repo_root=REPO,
        autodoc=False,
        serve=ServeConfig(ServeMode.AUTHOR, None, False, True),
        workers=1,
    )
    if docs.catalog._watcher is not None:
        docs.catalog._watcher.stop()
        docs.catalog._watcher = None

    def _assert_parity() -> None:
        snap = docs.validation.snapshot()
        full_err, full_warn = check_catalog_content(
            docs.catalog,
            views=docs.views,
            docs=docs.config,
            inventory_store=docs.catalog.inventory_store,
        )
        cfg_err, cfg_warn = docs.validation._configuration_results[snap.configuration_fingerprint]
        assert snap.errors == tuple(sorted((*full_err, *cfg_err)))
        assert snap.warnings == tuple(sorted((*full_warn, *cfg_warn)))

    def _touch(path: Path) -> None:
        stamp = path.stat().st_mtime_ns + 2_000_000
        os.utime(path, ns=(stamp, stamp))
        docs.catalog.refresh_if_stale()

    try:
        # 1. Cold baseline
        _assert_parity()
        assert docs.validation._incremental.last_mode == "full"

        # 2. Body prose edit -> incremental, 1 node rechecked
        p1 = content_root / "docs" / "page-00001.md"
        p1.write_text(p1.read_text(encoding="utf-8") + "\nExtra prose line.\n", encoding="utf-8")
        _touch(p1)
        _assert_parity()
        assert docs.validation._incremental.last_mode == "incremental"
        assert docs.validation._incremental.last_rechecked_count == 1

        # 3. Add a broken link -> incremental catches it
        p1.write_text(
            p1.read_text(encoding="utf-8") + "\n[Future](/docs/new-target/).\n",
            encoding="utf-8",
        )
        _touch(p1)
        _assert_parity()
        assert docs.validation._incremental.last_mode == "incremental"
        assert any("new-target" in e for e in docs.validation.snapshot().errors)

        # 4. Add the missing target page -> incremental clears broken link on p1!
        new_page = content_root / "docs" / "new-target.md"
        new_page.write_text("---\ntitle: New Target\n---\n\nHello target.\n", encoding="utf-8")
        docs.catalog.refresh_if_stale()
        _assert_parity()
        assert docs.validation._incremental.last_mode == "incremental"
        assert not any("new-target" in e for e in docs.validation.snapshot().errors)

        # 5. Delete the target page -> reverse-link index rechecks p1 and restores error!
        new_page.unlink()
        docs.catalog.refresh_if_stale()
        _assert_parity()
        assert docs.validation._incremental.last_mode == "incremental"
        assert any("new-target" in e for e in docs.validation.snapshot().errors)
    finally:
        docs.validation.stop()


def test_startup_preflight_does_not_block_on_full_content_validation(tmp_path: Path) -> None:
    from furatena.catalog.dev_banner import compose_serve_preflight

    content_root = generate_author_corpus(tmp_path / "source", page_count=3)
    app_root = tmp_path / "app"
    docs_yaml = _write_author_config(app_root, content_root)
    copy_app_theme(app_root, APP_ROOT)
    docs = DocsApp.from_paths(
        docs_yaml,
        repo_root=REPO,
        autodoc=False,
        serve=ServeConfig(ServeMode.AUTHOR, None, False, True),
        workers=1,
    )
    if docs.catalog._watcher is not None:
        docs.catalog._watcher.stop()
        docs.catalog._watcher = None

    with instrument_author_runtime() as counts:
        result = compose_serve_preflight(
            docs.app,
            docs.serve,
            page_count=len(docs.catalog.nodes),
            mount_count=len(docs.catalog.mounts),
            configured_url="http://127.0.0.1:8001/",
            run_contract_checks=True,
        )
    assert result.ok
    assert counts.full_validation_calls == 0
