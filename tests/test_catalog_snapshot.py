"""Tests for the immutable CatalogSnapshot and atomic publication (#858)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from furatena.catalog import docs_app as docs_app_mod
from furatena.catalog import registry as registry_mod
from furatena.catalog.config import load_docs_config
from furatena.catalog.docs_app import DocsApp
from furatena.catalog.export import catalog_graph, llms_txt, search_json
from furatena.catalog.freeze import FreezeCatalogOptions, freeze_catalog
from furatena.catalog.registry import CatalogRegistry, MountConfig
from furatena.catalog.snapshot import CatalogSnapshot, build_catalog_snapshot
from furatena.catalog.watch import SourceWatcher
from furatena.cli.main import main as cli_main


def _init_minimal(tmp_path: Path, name: str = "site") -> Path:
    site = tmp_path / name
    cli_main(["init", str(site), "--starter", "minimal"])
    return site


def test_snapshot_is_immutable_and_old_read_pin_deleted(tmp_path: Path) -> None:
    assert not hasattr(CatalogRegistry, "read_snapshot")
    assert not hasattr(registry_mod, "_CatalogReadSnapshotContext")
    assert not hasattr(docs_app_mod, "_CatalogReadSnapshotMiddleware")

    site = _init_minimal(tmp_path)
    docs = DocsApp(load_docs_config(site / "docs.yaml"), repo_root=site)
    snap = docs.catalog.snapshot()
    assert isinstance(snap, CatalogSnapshot)
    assert snap.generation == docs.catalog.generation
    assert snap.build_identity
    assert callable(build_catalog_snapshot)

    with pytest.raises(FrozenInstanceError):
        snap.generation = 999  # type: ignore[misc]

    with pytest.raises(TypeError):
        snap.shards["injected"] = None  # type: ignore[index]

    with pytest.raises(TypeError):
        snap.pages_by_url["/injected/"] = None  # type: ignore[index]

    with pytest.raises(TypeError):
        snap.backlinks["/injected/"] = ()  # type: ignore[index]


def test_snapshot_n_isolated_while_refresh_publishes_n_plus_1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    watchers: list[SourceWatcher] = []
    monkeypatch.setattr(SourceWatcher, "start", lambda watcher: watchers.append(watcher))
    content = tmp_path / "content"
    content.mkdir()
    page = content / "guide.md"
    page.write_text("---\ntitle: Version One\n---\n# Version One\n", encoding="utf-8")

    catalog = CatalogRegistry(
        (MountConfig("docs", "Docs", content, default=True),),
        repo_root=tmp_path,
        app_root=tmp_path,
        autodoc=False,
        auto_reload=True,
        workers=1,
    )
    (watcher,) = watchers
    snap_n = catalog.snapshot()
    assert snap_n.generation == 1
    node_n = snap_n.get("/guide/")
    assert node_n is not None and node_n.title == "Version One"

    # Modify content and publish generation N+1.
    page.write_text("---\ntitle: Version Two\n---\n# Version Two\n", encoding="utf-8")
    watcher.note_dirty(page)
    assert catalog.refresh_if_stale()
    snap_n1 = catalog.snapshot()
    assert snap_n1.generation == 2
    assert snap_n1.build_identity != snap_n.build_identity

    # Snapshot N remains intact and readable without locks while N+1 is live.
    assert snap_n.generation == 1
    assert snap_n.get("/guide/").title == "Version One"
    assert "Version One" in snap_n.body_html(node_n)
    assert snap_n1.get("/guide/").title == "Version Two"

    # Exporters and search read directly from snapshot N and N+1 independently.
    assert "Version One" in llms_txt(snap_n, site_name="Docs")
    assert "Version Two" in llms_txt(snap_n1, site_name="Docs")
    assert any(e["title"] == "Version One" for e in search_json(snap_n)["entries"])
    assert any(e["title"] == "Version Two" for e in search_json(snap_n1)["entries"])
    assert catalog_graph(snap_n)["pages"][0]["title"] == "Version One"
    assert catalog_graph(snap_n1)["pages"][0]["title"] == "Version Two"


def test_parallel_and_sequential_freeze_produce_byte_identical_output(tmp_path: Path) -> None:
    site = _init_minimal(tmp_path)
    out_seq = tmp_path / "frozen_seq"
    out_par = tmp_path / "frozen_par"

    freeze_catalog(
        FreezeCatalogOptions(
            docs_config=site / "docs.yaml",
            repo_root=site,
            app_root=site,
            output_dir=out_seq,
            workers=1,
        )
    )
    freeze_catalog(
        FreezeCatalogOptions(
            docs_config=site / "docs.yaml",
            repo_root=site,
            app_root=site,
            output_dir=out_par,
            workers=4,
        )
    )

    def _tree_bytes(root: Path) -> dict[str, bytes]:
        return {
            p.relative_to(root).as_posix(): p.read_bytes()
            for p in sorted(root.rglob("*"))
            if p.is_file() and p.name != "freeze.manifest.json"
        }

    assert _tree_bytes(out_seq) == _tree_bytes(out_par)


def test_lock_free_concurrent_reads_on_shared_snapshot(tmp_path: Path) -> None:
    site = _init_minimal(tmp_path)
    docs = DocsApp(load_docs_config(site / "docs.yaml"), repo_root=site)
    snap = docs.catalog.snapshot()

    def _read_worker(_idx: int) -> tuple[int, int, str]:
        nodes = snap.doc_nodes()
        hits = snap.search("start")
        graph = catalog_graph(snap)
        return (len(nodes), len(hits), graph["pages"][0]["url"])

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(_read_worker, range(32)))
    assert len(set(results)) == 1
