"""Tests for the declarative per-page optional asset registry and manifest (#857)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from furatena.catalog.config import load_docs_config
from furatena.catalog.docs_app import DocsApp
from furatena.catalog.freeze import FreezeCatalogOptions, freeze_catalog
from furatena.catalog.page_assets import (
    OPTIONAL_ASSET_URLS,
    OPTIONAL_VENDOR_URLS,
    PAGE_ASSET_MANIFEST_PATH,
    PAGE_ASSET_MANIFEST_URL,
    OptionalAssetSpec,
    build_page_asset_manifest,
    detect_html_features,
    detect_node_features,
    record_for_features,
)
from furatena.catalog.runtime import ServeConfig, ServeMode
from furatena.catalog.static_export import StaticExportOptions, _ExportClient, export_static_site
from furatena.cli.main import main as cli_main


def _make_site(tmp_path: Path, *, with_mermaid: bool) -> Path:
    site = tmp_path / ("mermaid_site" if with_mermaid else "plain_site")
    cli_main(["init", str(site), "--starter", "minimal"])
    if with_mermaid:
        (site / "content" / "docs" / "diagram.md").write_text(
            "---\ntitle: Architecture Diagram\n---\n\n# Architecture\n\n"
            "```mermaid\nflowchart LR\n  A[Start] --> B[End]\n```\n",
            encoding="utf-8",
        )
    return site


def test_minimal_site_omits_unused_optional_assets_and_vendor(tmp_path: Path) -> None:
    site = _make_site(tmp_path, with_mermaid=False)
    out = tmp_path / "public"
    docs = DocsApp(load_docs_config(site / "docs.yaml"), repo_root=site)
    export_static_site(docs, StaticExportOptions(output_dir=out))

    # No unused optional vendor or runtime assets are exported.
    for unused_url in OPTIONAL_VENDOR_URLS | OPTIONAL_ASSET_URLS:
        assert not (out / unused_url.lstrip("/")).exists(), f"Unused asset exported: {unused_url}"

    # No HTML page references fura-mermaid.js or mermaid.min.js.
    html_files = list(out.rglob("*.html"))
    assert html_files
    for html_file in html_files:
        text = html_file.read_text(encoding="utf-8")
        assert "fura-mermaid.js" not in text
        assert "mermaid.min.js" not in text

    manifest_path = out / PAGE_ASSET_MANIFEST_PATH
    assert manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["schema_version"] == 1
    assert manifest["used_features"] == []
    assert manifest["assets"] == {}


def test_mermaid_loaded_only_on_diagram_page_and_parity_with_live(tmp_path: Path) -> None:
    site = _make_site(tmp_path, with_mermaid=True)
    out = tmp_path / "public"
    docs = DocsApp(load_docs_config(site / "docs.yaml"), repo_root=site)
    export_static_site(docs, StaticExportOptions(output_dir=out))

    # Mermaid vendor and runtime script are exported.
    assert (out / "docs-vendor" / "mermaid.min.js").is_file()
    assert (out / "docs-theme" / "local" / "js" / "fura-mermaid.js").is_file()
    # Unused optional scripts are still omitted.
    assert not (out / "docs-theme" / "local" / "js" / "reference-cli.js").exists()
    assert not (out / "docs-theme" / "local" / "js" / "reference-python.js").exists()

    diagram_html = (out / "docs" / "diagram" / "index.html").read_text(encoding="utf-8")
    plain_html = (out / "docs" / "get-started" / "index.html").read_text(encoding="utf-8")
    assert "fura-mermaid.js?v=" in diagram_html
    assert "data-fura-page-assets" in diagram_html
    assert "fura-mermaid.js" not in plain_html
    assert "mermaid.min.js" not in plain_html

    # Manifest records content-hashed URLs and matches live serve.
    static_manifest = json.loads((out / PAGE_ASSET_MANIFEST_PATH).read_text(encoding="utf-8"))
    assert static_manifest["used_features"] == ["mermaid"]
    assert "/docs-vendor/mermaid.min.js" in static_manifest["assets"]
    assert "?v=" in static_manifest["assets"]["/docs-vendor/mermaid.min.js"]
    assert static_manifest["pages"]["/docs/diagram/"]["features"] == ["mermaid"]
    assert static_manifest["pages"]["/docs/get-started/"]["features"] == []

    async def _fetch_live() -> tuple[dict, str, str]:
        client = _ExportClient(docs.app)
        m_resp = await client.get(PAGE_ASSET_MANIFEST_URL)
        d_resp = await client.get("/docs/diagram/")
        p_resp = await client.get("/docs/get-started/")
        return json.loads(m_resp.text), d_resp.text, p_resp.text

    live_manifest, live_diagram, live_plain = asyncio.run(_fetch_live())
    assert live_manifest["pages"]["/docs/diagram/"] == static_manifest["pages"]["/docs/diagram/"]
    assert (
        live_manifest["pages"]["/docs/get-started/"]
        == static_manifest["pages"]["/docs/get-started/"]
    )
    assert "fura-mermaid.js?v=" in live_diagram
    assert "fura-mermaid.js" not in live_plain


def test_manifest_deterministic_and_incremental_preserves_mermaid(tmp_path: Path) -> None:
    site = _make_site(tmp_path, with_mermaid=True)
    out1 = tmp_path / "public1"
    out2 = tmp_path / "public2"
    docs = DocsApp(load_docs_config(site / "docs.yaml"), repo_root=site)
    export_static_site(docs, StaticExportOptions(output_dir=out1))
    export_static_site(docs, StaticExportOptions(output_dir=out2))
    assert (out1 / PAGE_ASSET_MANIFEST_PATH).read_bytes() == (
        out2 / PAGE_ASSET_MANIFEST_PATH
    ).read_bytes()

    # Incremental re-export skips unchanged pages and keeps mermaid.min.js.
    export_static_site(docs, StaticExportOptions(output_dir=out1, incremental=True))
    assert (out1 / "docs-vendor" / "mermaid.min.js").is_file()
    assert (out1 / "docs-theme" / "local" / "js" / "fura-mermaid.js").is_file()


def test_declarative_optional_asset_spec_extensibility() -> None:
    custom = (
        OptionalAssetSpec(
            feature="charts",
            scripts=("/docs-theme/local/js/charts.js",),
            styles=("/docs-assets/components/charts.css",),
            vendor_files=("/docs-vendor/chart.min.js",),
            detect_node=lambda node, _ctx: "charts" in getattr(node, "features", ()),
            detect_html=lambda html: "data-fura-chart" in html,
        ),
    )

    class _Node:
        features = frozenset({"charts"})

    assert detect_node_features(_Node(), specs=custom) == ("charts",)
    assert detect_html_features("<div data-fura-chart></div>", specs=custom) == ("charts",)
    rec = record_for_features("/chart/", ("charts",), specs=custom)
    manifest = build_page_asset_manifest([rec])
    assert manifest.used_optional_urls == frozenset(
        {
            "/docs-theme/local/js/charts.js",
            "/docs-assets/components/charts.css",
            "/docs-vendor/chart.min.js",
        }
    )


def test_frozen_preview_and_export_load_mermaid_like_live(tmp_path: Path) -> None:
    site = _make_site(tmp_path, with_mermaid=True)
    frozen = site / "frozen"
    freeze_catalog(
        FreezeCatalogOptions(
            docs_config=site / "docs.yaml",
            app_root=site,
            repo_root=site,
            output_dir=frozen,
            autodoc=False,
        )
    )
    docs = DocsApp.from_paths(
        site / "docs.yaml",
        repo_root=site,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, frozen, True, False),
    )
    node = docs.catalog.get("/docs/diagram/")
    assert node is not None
    assert not node.body_html  # frozen bodies load lazily, so detection must resolve them

    async def _fetch() -> tuple[dict, str, str]:
        client = _ExportClient(docs.create_app())
        m_resp = await client.get(PAGE_ASSET_MANIFEST_URL)
        d_resp = await client.get("/docs/diagram/")
        p_resp = await client.get("/docs/get-started/")
        return json.loads(m_resp.text), d_resp.text, p_resp.text

    manifest, diagram, plain = asyncio.run(_fetch())
    assert manifest["pages"]["/docs/diagram/"]["features"] == ["mermaid"]
    assert "fura-mermaid.js?v=" in diagram
    assert "fura-mermaid.js" not in plain

    out = tmp_path / "frozen-public"
    export_static_site(docs, StaticExportOptions(output_dir=out, frozen_dir=frozen))
    exported = (out / "docs" / "diagram" / "index.html").read_text(encoding="utf-8")
    assert "fura-mermaid.js?v=" in exported
    assert "fura-mermaid.js" not in (out / "docs" / "get-started" / "index.html").read_text(
        encoding="utf-8"
    )
