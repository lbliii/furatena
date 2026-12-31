"""`fura build` then `fura serve`: the newcomer path must keep serving edits and 404s.

Guards the class of bug where serve picked a frozen-baseline mode from whatever was
on disk, the first edit after a build crashed the live overlay, and every request,
including requests for missing pages, came back as a 500.
"""

from __future__ import annotations

import asyncio
import os
import time
from pathlib import Path
from typing import Any

import pytest
from chirp.testing import TestClient

from furatena.catalog.docs_app import DocsApp
from furatena.catalog.loader import DocCatalog
from furatena.catalog.runtime import ServeMode
from furatena.cli.main import main, run_command

PAGE = "/docs/get-started/"
MISSING = "/docs/no-such-page/"


@pytest.fixture
def built_site(tmp_path: Path) -> Path:
    app_root = tmp_path / "docs-site"
    main(["init", str(app_root), "--name", "Edit After Build"])
    main(["--app-root", str(app_root), "build", "--base-path", ""])
    assert (app_root / "public" / "index.html").is_file()
    assert (app_root / "frozen" / "catalog.json").is_file()
    return app_root


def _serve(app_root: Path, monkeypatch: pytest.MonkeyPatch) -> DocsApp:
    """Run `fura serve` up to the point where it would start listening."""
    started: list[DocsApp] = []
    monkeypatch.setenv("CHIRP_SKIP_CONTRACT_CHECKS", "1")
    monkeypatch.setattr(DocsApp, "run_serve", lambda self, **_: started.append(self))
    main(["--app-root", str(app_root), "serve", "--no-autodoc"])
    (docs,) = started
    return docs


def _edit(app_root: Path, old: str, new: str) -> None:
    page = app_root / "content" / "docs" / "get-started.md"
    text = page.read_text(encoding="utf-8")
    assert old in text
    page.write_text(text.replace(old, new, 1), encoding="utf-8")
    # Ensure the edit is newer than the indexed source on coarse-mtime filesystems.
    later = time.time() + 2
    os.utime(page, (later, later))


def _get(docs: DocsApp, *paths: str) -> list[Any]:
    client = TestClient(docs.create_app())

    async def fetch() -> list[Any]:
        return [await client.get(path) for path in paths]

    return asyncio.run(fetch())


def _eventually(probe: Any, done: Any, *, timeout: float = 10.0) -> Any:
    """The source watcher polls; give it a bounded window to notice an edit."""
    deadline = time.monotonic() + timeout
    while True:
        value = probe()
        if done(value) or time.monotonic() > deadline:
            return value
        time.sleep(0.2)


def _first_heading(app_root: Path) -> str:
    text = (app_root / "content" / "docs" / "get-started.md").read_text(encoding="utf-8")
    body = text.split("---", 2)[2]
    return next(line for line in body.splitlines() if line.strip())


def test_serve_after_build_uses_live_source_and_serves_edits(
    built_site: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    docs = _serve(built_site, monkeypatch)
    assert docs.serve.mode == ServeMode.AUTHOR
    assert docs.serve.frozen_dir is None

    page, missing = _get(docs, PAGE, MISSING)
    assert page.status == 200
    assert missing.status == 404

    line = _first_heading(built_site)
    _edit(built_site, line, line + " edited-after-build-sentinel")
    page, missing = _eventually(
        lambda: _get(docs, PAGE, MISSING),
        lambda responses: "edited-after-build-sentinel" in responses[0].text,
    )
    assert page.status == 200
    assert "edited-after-build-sentinel" in page.text
    assert missing.status == 404


def test_failed_refresh_keeps_last_good_generation_and_real_404s(
    built_site: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    docs = _serve(built_site, monkeypatch)
    (before,) = _get(docs, PAGE)
    assert before.status == 200

    def broken(self: DocCatalog, changed_paths: object = None) -> DocCatalog | None:
        raise RuntimeError("simulated rebuild failure")

    monkeypatch.setattr(DocCatalog, "with_refreshed_sources", broken)
    line = _first_heading(built_site)
    _edit(built_site, line, line + " never-published-sentinel")

    def refresh_failures() -> list[dict[str, Any]]:
        _get(docs, PAGE)
        return [
            mount
            for mount in docs.catalog.source_health()["mounts"]
            if mount.get("index", {}).get("stage") == "live_refresh"
        ]

    failed = _eventually(refresh_failures, bool)
    assert failed, docs.catalog.source_health()["mounts"]
    page, missing = _get(docs, PAGE, MISSING)
    assert page.status == 200
    assert "never-published-sentinel" not in page.text
    assert missing.status == 404
    assert failed[0]["index"]["error"]["message"] == "simulated rebuild failure"


def test_preview_serves_exactly_what_build_wrote(
    built_site: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from furatena.catalog.sources.scanner import FilesystemScanner

    def unexpected_scan(*args, **kwargs):
        pytest.fail("A frozen preview must resolve links without scanning live sources")

    started: list[DocsApp] = []
    monkeypatch.setenv("CHIRP_SKIP_CONTRACT_CHECKS", "1")
    monkeypatch.setattr(FilesystemScanner, "scan", unexpected_scan)
    monkeypatch.setattr(DocsApp, "run_serve", lambda self, **_: started.append(self))
    main(["--app-root", str(built_site), "serve", "--preview", "--no-autodoc"])
    (docs,) = started
    assert docs.serve.mode == ServeMode.PREVIEW
    assert docs.serve.frozen_dir == built_site / "frozen"
    target = docs.catalog.resolve_link("docs:docs/get-started")
    assert target is not None and target.url == PAGE

    line = _first_heading(built_site)
    _edit(built_site, line, line + " unbuilt-sentinel")
    page, missing = _get(docs, PAGE, MISSING)
    assert page.status == 200
    assert "unbuilt-sentinel" not in page.text
    assert missing.status == 404


@pytest.mark.parametrize("removed", ["freeze", "export"])
def test_build_replaces_freeze_and_export(removed: str) -> None:
    with pytest.raises(SystemExit) as raised:
        main([removed, "--help"])
    assert raised.value.code == 2


def test_catalog_only_build_writes_no_site(tmp_path: Path) -> None:
    app_root = tmp_path / "docs-site"
    main(["init", str(app_root), "--name", "Catalog Only"])
    result = run_command(["--app-root", str(app_root), "build", "--catalog-only", "--json"])
    assert result is not None and result.ok
    assert (app_root / "frozen" / "catalog.json").is_file()
    assert not (app_root / "public").exists()


def test_pinned_catalog_must_exist(tmp_path: Path) -> None:
    app_root = tmp_path / "docs-site"
    main(["init", str(app_root), "--name", "Pinned"])
    result = run_command(
        ["--app-root", str(app_root), "build", "--frozen", str(tmp_path / "missing"), "--json"]
    )
    assert result is not None and not result.ok
    assert "Pinned catalog not found" in result.summary


def test_author_server_prepares_live_search_before_listening(
    built_site: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from unittest.mock import patch

    from furatena.catalog.embeddings import EmbeddingIndex

    _serve(built_site, monkeypatch)
    assert (built_site / ".docs-cache/author.tfidf").is_file()
    assert not (built_site / "public/author.tfidf").exists()
    line = _first_heading(built_site)
    _edit(built_site, line, line + " liveindexcanary")
    docs = _serve(built_site, monkeypatch)
    with (
        patch.object(EmbeddingIndex, "_build", side_effect=AssertionError),
        patch("furatena.catalog.registry.build_graph_edges", side_effect=AssertionError),
    ):
        assert docs.embedding_index.search("liveindexcanary")
        assert docs.catalog.graph_edges()
        assert _get(docs, MISSING)[0].status == 404
