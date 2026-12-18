"""Single docs.yaml config (inline mounts) and content-derived navigation."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from chirp.testing import TestClient

from furatena.catalog.config import load_docs_config
from furatena.catalog.docs_app import DocsApp
from furatena.catalog.exceptions import CatalogConfigError
from furatena.catalog.mounts import load_mounts
from furatena.catalog.runtime import ServeConfig, ServeMode
from furatena.cli.main import run_command


def test_fresh_init_has_single_docs_yaml_and_no_legacy_mounts_file(tmp_path: Path) -> None:
    site = tmp_path / "starter"
    init_res = run_command(["init", str(site), "--name", "Single Config", "--json"])
    assert init_res is not None and init_res.ok
    assert (site / "docs.yaml").is_file()
    assert not (site / ("mounts" + ".yaml")).exists()

    docs_text = (site / "docs.yaml").read_text(encoding="utf-8")
    assert "navigation:" not in docs_text

    check_res = run_command(["--app-root", str(site), "check", "--json"])
    assert check_res is not None and check_res.ok

    build_res = run_command(["--app-root", str(site), "build", "--json"])
    assert build_res is not None and build_res.ok


def test_legacy_mounts_file_and_string_indirection_fail_with_inline_example(tmp_path: Path) -> None:
    legacy_name = "mounts" + ".yaml"

    # Case 1: mounts: <string> in docs.yaml
    site_str = tmp_path / "str-site"
    site_str.mkdir()
    (site_str / "docs.yaml").write_text(f"mounts: {legacy_name}\n", encoding="utf-8")
    with pytest.raises(CatalogConfigError, match=r"inline in docs\.yaml"):
        load_docs_config(site_str / "docs.yaml")

    # Case 2: separate legacy mounts file next to docs.yaml
    site_file = tmp_path / "file-site"
    site_file.mkdir()
    (site_file / "docs.yaml").write_text("site:\n  name: Test\n", encoding="utf-8")
    (site_file / legacy_name).write_text("mounts: []\n", encoding="utf-8")
    with pytest.raises(CatalogConfigError, match=r"inline in docs\.yaml"):
        load_docs_config(site_file / "docs.yaml")

    # Case 3: direct load_mounts call on legacy filename
    with pytest.raises(CatalogConfigError, match=r"inline in docs\.yaml"):
        load_mounts(site_file / legacy_name)


def test_content_changes_update_header_sidebar_breadcrumbs_and_prev_next(tmp_path: Path) -> None:
    site = tmp_path / "dynamic"
    assert run_command(["init", str(site), "--name", "Dynamic Docs", "--json"]).ok

    # Add a new section with front matter order: 5 (no docs.yaml edit!)
    tutorials = site / "content" / "docs" / "tutorials"
    tutorials.mkdir(parents=True)
    (tutorials / "_index.md").write_text(
        "---\ntitle: Tutorials\ndescription: Hands-on tutorials.\norder: 5\n---\n# Tutorials\n",
        encoding="utf-8",
    )
    (tutorials / "first.md").write_text(
        "---\ntitle: First Tutorial\norder: 10\n---\n# First Tutorial\n",
        encoding="utf-8",
    )

    # Verify live server AND static build both derive Tutorials in header and sidebar
    docs = DocsApp.from_paths(
        site / "docs.yaml",
        repo_root=site,
        autodoc=False,
        serve=ServeConfig(ServeMode.AUTHOR, None, False, False),
    )

    async def check_live() -> str:
        async with TestClient(docs.create_app()) as client:
            home = await client.get("/")
            assert home.status == 200
            assert "/docs/tutorials/" in home.text
            assert "Tutorials" in home.text
            first = await client.get("/docs/tutorials/first/")
            assert first.status == 200
            assert "Tutorials" in first.text  # breadcrumb + sidebar
            return home.text

    asyncio.run(check_live())

    # Check prev_next includes the new tutorial
    tut_node = docs.catalog.get("/docs/tutorials/first/")
    assert tut_node is not None
    prev_node, next_node = docs.catalog.prev_next(tut_node)
    assert prev_node is not None or next_node is not None

    # Static build matches live server
    build_res = run_command(["--app-root", str(site), "build", "--json"])
    assert build_res is not None and build_res.ok
    built_home = (site / "public" / "index.html").read_text(encoding="utf-8")
    assert "/docs/tutorials/" in built_home


def test_catalog_overrides_rename_reorder_hide_and_add_external_link(tmp_path: Path) -> None:
    site = tmp_path / "overrides"
    assert run_command(["init", str(site), "--name", "Override Docs", "--json"]).ok

    with (site / "docs.yaml").open("a", encoding="utf-8") as stream:
        stream.write(
            "\ncatalog:\n"
            "  sections:\n"
            "    - id: reference\n"
            "      label: API & Specs\n"
            "      order: 1\n"
            "    - id: guides\n"
            "      hidden: true\n"
            "    - id: community\n"
            "      label: Community\n"
            "      href: https://example.org/community\n"
            "      order: 99\n"
        )

    docs = DocsApp.from_paths(
        site / "docs.yaml",
        repo_root=site,
        autodoc=False,
        serve=ServeConfig(ServeMode.AUTHOR, None, False, False),
    )
    site_nav = docs.render_context.site_context()["site_nav"]
    links = site_nav.documentation.links
    labels = [link.label for link in links]
    hrefs = [link.href for link in links]

    assert labels[0] == "API & Specs"
    assert "/docs/guides/" not in hrefs
    assert "https://example.org/community" in hrefs
    assert "Community" in labels
