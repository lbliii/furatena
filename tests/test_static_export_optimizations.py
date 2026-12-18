"""Tests for static export size, RTL, script externalization, and concurrency optimizations."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

from chirp.testing import TestClient

from furatena.catalog.config import load_docs_config
from furatena.catalog.docs_app import DocsApp
from furatena.catalog.static_export import StaticExportOptions, export_static_site
from tests.support import write_mounts_yaml


def _write_i18n_site(root: Path) -> Path:
    (root / "docs" / "guides").mkdir(parents=True)
    (root / "_locale" / "fa" / "docs" / "guides").mkdir(parents=True)
    write_mounts_yaml(root / "mounts.yaml", root)
    docs_yaml = root / "docs.yaml"
    docs_yaml.write_text(
        """
site:
  name: Test Docs
  url: https://docs.example.com
theme:
  id: docs
i18n:
  default_language: en
  languages:
    - { code: en, name: English }
    - { code: fa, name: فارسی, direction: rtl }
mounts: mounts.yaml
""".lstrip(),
        encoding="utf-8",
    )
    (root / "_index.md").write_text("---\ntitle: Home\n---\n\n# Home\n", encoding="utf-8")
    (root / "docs" / "_index.md").write_text("---\ntitle: Docs\n---\n\n# Docs\n", encoding="utf-8")
    (root / "docs" / "guides" / "_index.md").write_text(
        "---\ntitle: Guides\n---\n\n# Guides\n", encoding="utf-8"
    )
    (root / "docs" / "guides" / "intro.md").write_text(
        "---\ntitle: Intro\n---\n\n# Intro\n\nHello world.\n", encoding="utf-8"
    )
    (root / "docs" / "guides" / "second.md").write_text(
        "---\ntitle: Second\n---\n\n# Second\n\nSecond page.\n", encoding="utf-8"
    )
    (root / "_locale" / "fa" / "docs" / "guides" / "intro.md").write_text(
        "---\ntitle: مقدمه\nlang: fa\n---\n\n# مقدمه\n\nسلام دنیا.\n",  # noqa: RUF001
        encoding="utf-8",
    )
    return docs_yaml


def test_externalized_sidebar_nav_static_vs_live(tmp_path: Path) -> None:
    cfg = _write_i18n_site(tmp_path)
    out = tmp_path / "public"
    docs_app = DocsApp(load_docs_config(cfg), repo_root=tmp_path)

    export_static_site(docs_app, StaticExportOptions(output_dir=out))

    en_nav = out / "_nav" / "en" / "sidebar.html"
    fa_nav = out / "_nav" / "fa" / "sidebar.html"
    assert en_nav.is_file()
    assert fa_nav.is_file()
    assert 'data-chirp-theme-doc-nav="catalog"' in en_nav.read_text(encoding="utf-8")
    assert 'data-chirp-theme-doc-nav="catalog"' in fa_nav.read_text(encoding="utf-8")

    en_section_nav = out / "_nav" / "en" / "docs-guides" / "sidebar.html"
    assert en_section_nav.is_file()
    assert 'data-chirp-theme-doc-nav="catalog"' in en_section_nav.read_text(encoding="utf-8")

    en_page = (out / "docs" / "guides" / "intro" / "index.html").read_text(encoding="utf-8")
    assert 'data-fura-nav-src="/_nav/en/docs-guides/sidebar.html"' in en_page
    assert "fura-sidebar--fallback" in en_page
    assert "/sitemap.xml" in en_page
    assert 'data-chirp-theme-doc-nav="catalog"' not in en_page

    fa_page = (out / "fa" / "docs" / "guides" / "intro" / "index.html").read_text(encoding="utf-8")
    assert 'data-fura-nav-src="/_nav/fa/' in fa_page

    async def _check_live() -> str:
        async with TestClient(docs_app.create_app()) as client:
            resp = await client.get("/docs/guides/intro/")
            assert resp.status == 200
            return resp.text

    live_html = asyncio.run(_check_live())
    assert 'data-chirp-theme-doc-nav="catalog"' in live_html
    assert "data-fura-nav-src" not in live_html


def test_externalized_runtime_scripts_and_csp(tmp_path: Path) -> None:
    cfg = _write_i18n_site(tmp_path)
    out = tmp_path / "public"
    docs_app = DocsApp(load_docs_config(cfg), repo_root=tmp_path)

    export_static_site(docs_app, StaticExportOptions(output_dir=out))

    en_page = (out / "docs" / "guides" / "intro" / "index.html").read_text(encoding="utf-8")
    js_dir = out / "docs-theme" / "local" / "js"
    js_files = {p.name for p in js_dir.iterdir() if p.is_file()}
    for stem in (
        "fura-search-runtime",
        "fura-tabs-runtime",
        "fura-print-runtime",
        "fura-shell-runtime",
    ):
        assert any(name.startswith(stem) and name.endswith(".js") for name in js_files), stem
        assert stem in en_page, f"{stem} script tag missing from HTML"

    assert "fura-author-runtime" not in en_page

    async def _check_csp() -> None:
        async with TestClient(docs_app.create_app()) as client:
            resp = await client.get("/docs/guides/intro/")
            assert resp.status == 200
            csp = dict((k.lower(), v) for k, v in resp.headers).get("content-security-policy", "")
            assert "script-src" in csp

    asyncio.run(_check_csp())


def test_single_mount_catalog_shard_is_deduped_pointer(tmp_path: Path) -> None:
    cfg = _write_i18n_site(tmp_path)
    out = tmp_path / "public"
    docs_app = DocsApp(load_docs_config(cfg), repo_root=tmp_path)

    export_static_site(docs_app, StaticExportOptions(output_dir=out))

    catalog_json = out / "catalog.json"
    mount_dir = out / "catalog" / "mounts"
    mount_files = list(mount_dir.glob("*.json"))
    assert catalog_json.is_file()
    assert len(mount_files) == 1

    full_payload = json.loads(catalog_json.read_text(encoding="utf-8"))
    shard_payload = json.loads(mount_files[0].read_text(encoding="utf-8"))
    assert len(full_payload.get("pages", [])) >= 3
    assert shard_payload["alias_of"] == "/catalog.json"
    assert shard_payload["canonical_url"] == "/catalog.json"
    assert "pages" not in shard_payload
    assert mount_files[0].stat().st_size < 500


def test_rtl_dir_attribute_on_html_element(tmp_path: Path) -> None:
    cfg = _write_i18n_site(tmp_path)
    out = tmp_path / "public"
    docs_app = DocsApp(load_docs_config(cfg), repo_root=tmp_path)

    export_static_site(docs_app, StaticExportOptions(output_dir=out))

    en_html = (out / "docs" / "guides" / "intro" / "index.html").read_text(encoding="utf-8")
    fa_html = (out / "fa" / "docs" / "guides" / "intro" / "index.html").read_text(encoding="utf-8")
    assert '<html lang="en" data-fura-native-directives>' in en_html
    assert 'dir="rtl"' not in en_html.split(">", 2)[1]
    assert '<html lang="fa" dir="rtl" data-fura-native-directives>' in fa_html


def test_parallel_export_matches_serial_and_skips_contract_checks(
    tmp_path: Path, monkeypatch
) -> None:
    site = tmp_path / "site"
    cfg = _write_i18n_site(site)
    out_serial = tmp_path / "public-serial"
    out_parallel = tmp_path / "public-parallel"
    monkeypatch.delenv("CHIRP_SKIP_CONTRACT_CHECKS", raising=False)

    monkeypatch.setenv("FURA_EXPORT_WORKERS", "1")
    r1 = export_static_site(
        DocsApp(load_docs_config(cfg), repo_root=site),
        StaticExportOptions(output_dir=out_serial),
    )
    assert "CHIRP_SKIP_CONTRACT_CHECKS" not in os.environ

    monkeypatch.setenv("FURA_EXPORT_WORKERS", "4")
    r4 = export_static_site(
        DocsApp(load_docs_config(cfg), repo_root=site),
        StaticExportOptions(output_dir=out_parallel),
    )
    assert "CHIRP_SKIP_CONTRACT_CHECKS" not in os.environ

    assert r1.page_count == r4.page_count
    assert r1.sidecar_count == r4.sidecar_count
    serial_files = sorted(
        str(p.relative_to(out_serial)) for p in out_serial.rglob("*") if p.is_file()
    )
    parallel_files = sorted(
        str(p.relative_to(out_parallel)) for p in out_parallel.rglob("*") if p.is_file()
    )
    assert serial_files == parallel_files
