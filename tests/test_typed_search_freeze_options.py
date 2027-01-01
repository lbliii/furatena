"""Typed search and freeze option objects replace boolean flag clusters."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from furatena.catalog.freeze_incremental import FreezeTrigger, mount_source_statuses
from furatena.catalog.models import DocNode
from furatena.catalog.search import LifecycleFilter, search_nodes


def _node(**kwargs) -> DocNode:
    values = dict(
        url="/docs/page/",
        slug="docs/page",
        title="Install",
        description="",
        layout="doc",
        weight=1,
        section="docs",
        tags=frozenset(),
        body_md="# Install\n",
        body_html="",
        toc=(),
        source_path="docs/page.md",
        meta={},
        body_text="install the package",
    )
    values.update(kwargs)
    return DocNode(**values)


def test_lifecycle_filter_selects_preview_and_eol_hits() -> None:
    current = _node()
    preview = replace(current, edition="next", url="/docs/preview/", slug="docs/preview")
    eol = replace(current, edition="0.1", url="/docs/eol/", slug="docs/eol")
    nodes = [current, preview, eol]

    def status_for(node: DocNode) -> str:
        if node.edition == "next":
            return "preview"
        if node.edition == "0.1":
            return "eol"
        return "current"

    default_ids = [
        hit.node.node_id for hit in search_nodes(nodes, "install", status_for=status_for)
    ]
    preview_ids = [
        hit.node.node_id
        for hit in search_nodes(
            nodes,
            "install",
            status_for=status_for,
            lifecycle=LifecycleFilter(include_preview=True),
        )
    ]
    eol_ids = [
        hit.node.node_id
        for hit in search_nodes(
            nodes,
            "install",
            status_for=status_for,
            lifecycle=LifecycleFilter(include_eol=True),
        )
    ]
    preview_only = [
        hit.node.node_id
        for hit in search_nodes(
            nodes,
            "install",
            status_for=status_for,
            lifecycle=LifecycleFilter(status="preview"),
        )
    ]

    assert default_ids == [current.node_id]
    assert preview_ids == [current.node_id, preview.node_id]
    assert eol_ids == [current.node_id, eol.node_id]
    assert preview_only == [preview.node_id]


def test_freeze_trigger_marks_rebuild_reasons(tmp_path: Path) -> None:
    from furatena.catalog.config import load_docs_config
    from furatena.catalog.freeze import FreezeCatalogOptions, freeze_catalog
    from furatena.catalog.registry import CatalogRegistry
    from furatena.cli.main import main

    site = tmp_path / "site"
    main(["init", str(site), "--name", "Typed freeze"])
    frozen = tmp_path / "frozen"
    freeze_catalog(
        FreezeCatalogOptions(site / "docs.yaml", site, site, frozen, workers=1, autodoc=False)
    )
    docs = load_docs_config(site / "docs.yaml")
    registry = CatalogRegistry(docs.mounts, repo_root=site, app_root=site, autodoc=False)

    unchanged = mount_source_statuses(
        registry,
        frozen,
        renderer_fingerprint="renderer",
        trigger=FreezeTrigger(renderer_changed=False),
    )
    rebuilt = mount_source_statuses(
        registry,
        frozen,
        renderer_fingerprint="renderer",
        trigger=FreezeTrigger(renderer_changed=True, full_rebuild=True, autodoc_changed=True),
    )
    unchanged_status = next(iter(unchanged.values()))
    rebuilt_status = next(iter(rebuilt.values()))
    assert unchanged_status["dirty"] is False
    assert rebuilt_status["dirty"] is True
    assert rebuilt_status["drift_reasons"] == ["full_rebuild", "renderer", "autodoc"]
