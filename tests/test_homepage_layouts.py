"""Homepage contract across readers, collection membership and frozen exports."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from pathlib import Path

import pytest
from chirp.testing.client import TestClient

from furatena.catalog.config import load_docs_config
from furatena.catalog.static_export import StaticExportOptions, export_static_site
from tests.test_builtin_layouts import _app, _write_site


def site(tmp_path: Path, home: str = "", layout: str = "docs"):
    root, _ = _write_site(tmp_path)
    with (root / "docs.yaml").open("a") as f:
        f.write(f"presentation: {{layout: {layout}}}\nsite:\n  name: Garden\n{home}")
    (root / "content/secret.md").write_text(
        "---\ntitle: Closed Orchard\nvisibility: private\n---\nRestricted draft."
    )
    return root


def read(root: Path, route: str = "/", fragment: bool = False) -> str:
    async def get():
        config = load_docs_config(root / "docs.yaml")
        async with TestClient(_app(config, root.parent).create_app()) as client:
            response = await client.get(route, headers={"HX-Request": "true"} if fragment else {})
            assert response.status == 200
            return response.text

    return asyncio.run(get())


@pytest.mark.parametrize("pack", ["docs", "vanilla"])
def test_default_search_is_native_and_keeps_the_article(tmp_path, pack):
    root = site(tmp_path, layout=pack)
    for fragment in (False, True):
        html = read(root, fragment=fragment)
        assert 'data-home-layout="search"' in html
        assert 'class="landing-find"' in html and 'name="q"' in html
        assert 'action="/search"' in html
        assert "Welcome" in html
        assert "Closed Orchard" not in html
        assert 'href="/docs/get-started/"' not in html
        assert ("<html" in html) != fragment


def test_search_home_uses_specific_title_and_distinct_sections(tmp_path):
    root = site(tmp_path)
    config = root / "docs.yaml"
    config.write_text(config.read_text().replace("name: Garden", "name: Docs"))
    (root / "content/_index.md").write_text("---\ntitle: Garden Docs\nlayout: home\n---\n")
    for slug in ("a", "a/b", "a/c", "a/d", "z"):
        folder = root / "content" / slug
        folder.mkdir(parents=True)
        (folder / "_index.md").write_text(
            f"---\ntitle: Topic {slug}\nsection_root: true\nweight: 5\n---\n"
        )
    html = read(root)
    assert '<h1 class="landing-title">Garden Docs</h1>' in html
    links = html.split('aria-label="Quick links"', 1)[1].split("</nav>", 1)[0]
    assert 'href="/z/"' in links and links.index("/z/") < links.index("/a/b/")


def test_collection_is_ordered_and_missing_members_do_not_expand(tmp_path):
    root = site(tmp_path)
    path = root / "content/guide.md"
    path.write_text(
        "---\nlayout: home\nhome_layout: library\ncollection: sample\ntitle: Guide\n---\n"
    )
    html = read(root, "/guide/").split('<article class="fura-landing"', 1)[1].split("</article>")[0]
    assert 'data-home-layout="library"' in html
    assert html.index('href="/doc/"') < html.index('href="/page/"')
    assert 'href="/section/"' not in html
    path.write_text(path.read_text().replace("sample", "missing"))
    html = read(root, "/guide/").split('<article class="fura-landing"', 1)[1].split("</article>")[0]
    assert 'data-home-layout="search"' in html and 'href="/doc/"' not in html


@pytest.mark.parametrize("layout", ["product", "platform"])
def test_examples_are_escaped_and_search_can_be_disabled(tmp_path, layout):
    root = site(
        tmp_path,
        f"""  home:
    layout: {layout}
    hero: {{title: Grow, emphasis: together}}
    search: false
    example:
      - {{label: First, code: '<script>bad()</script>'}}
      - {{label: Second, code: 'print("ok")'}}
""",
    )
    html = read(root)
    assert f'data-home-layout="{layout}"' in html
    assert "Grow <em>together</em>" in html
    assert "&lt;script&gt;bad()&lt;/script&gt;" in html
    assert 'class="landing-find"' not in html
    assert html.count('name="home-sample"') == 2
    assert (
        'href="/docs/get-started/"'
        not in html.split('<article class="fura-landing"', 1)[1].split("</article>")[0]
    )


@pytest.mark.parametrize(
    ("bad", "message"),
    [
        ("layout: ../../home", "site.home.layout"),
        ("layout: product, example: []", "two samples"),
        ("layout: platform, hero: broken", "site.home.hero"),
        ("layout: library, search: sometimes", "site.home.search"),
    ],
)
def test_bad_preset_names_do_not_select_files(tmp_path, bad, message):
    root = site(tmp_path, "  home: {" + bad + "}\n")
    with pytest.raises(ValueError, match=message):
        load_docs_config(root / "docs.yaml")


def test_export_under_prefix_without_search_and_incremental_switch(tmp_path):
    root = site(tmp_path)
    public = tmp_path / "public"

    def build(include):
        config = load_docs_config(root / "docs.yaml")
        export_static_site(
            _app(config, tmp_path),
            StaticExportOptions(
                output_dir=public, base_path="/guide", include_search=include, incremental=True
            ),
        )
        return (public / "index.html").read_text()

    before = build(False)
    assert 'class="landing-find"' not in before
    assert 'href="/guide/section/"' in before
    assert 'action="/guide/search"' in build(True)
    with (root / "docs.yaml").open("a") as f:
        f.write("  home: {layout: library}\n")
    library = build(True)
    assert 'data-home-layout="library"' in library
    assert build(True) == library
    section = root / "content/section/_index.md"
    section.write_text(section.read_text().replace("Section", "Renamed"))
    assert "<strong>Renamed</strong>" in build(True)


def test_theme_workflow_reports_home_override(tmp_path):
    root = site(tmp_path)

    def command(*args):
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                "from furatena.cli.main import main; main()",
                "--app-root",
                str(root),
                "theme",
                *args,
                "--json",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        return json.loads(result.stdout)["data"]

    assert {item["name"] for item in command("list")["home_layouts"]} == {
        "library",
        "product",
        "platform",
        "search",
    }
    inspection = command("inspect", "views/home.html")["home"]
    assert inspection["preset"] == "search"
    assert inspection["shared_partial"] and "platform" in inspection["presets"]
    view = root / "templates/views/home.html"
    view.parent.mkdir(parents=True)
    view.write_text(
        '{% extends "layouts/docs_app.html" %}{% block app_content %}My own home{% end %}'
    )
    custom = command("inspect", "views/home.html")["home"]
    assert custom["project_override"] and not custom["presets"]
    assert "My own home" in read(root)


def test_vanilla_static_search_binds_an_exported_script(tmp_path):
    root = site(tmp_path, layout="vanilla")
    public = tmp_path / "vanilla"
    config = load_docs_config(root / "docs.yaml")
    export_static_site(
        _app(config, tmp_path), StaticExportOptions(output_dir=public, base_path="/garden")
    )
    html = (public / "search/index.html").read_text()
    assert 'id="search-page-input"' in html and 'id="search-results-panel"' in html
    js = public / "docs-theme/local/js"
    assert [x.name for x in js.glob("*.js")] == ["fura-static-search.js"]
    assert 'src="/garden/docs-theme/local/js/fura-static-search.js?v=' in html


def test_legacy_home_keeps_its_cta_until_layout_is_selected(tmp_path):
    root = site(tmp_path, "  home:\n    cta_primary: {label: Pick a plant, href: /doc/}\n")
    html = read(root)
    assert "data-home-layout=" not in html and "Pick a plant" in html


def test_data_file_options_and_degraded_preset(tmp_path):
    root = site(tmp_path, "  home: {data: landing.yaml, layout: platform}\n")
    (root / "landing.yaml").write_text("layout: library\nsearch: false\n")
    (root / "content/_index.md").write_text(
        "---\ntitle: Garden\nlayout: home\ncollection: missing\n---\n# Garden\n\nStart small."
    )
    html = read(root)
    assert 'data-home-layout="search"' in html
    assert 'class="landing-find"' not in html
    assert '<h1 id="garden">' in html and "Start small." in html


def test_new_layout_pack_follows_the_site_preset(tmp_path):
    from furatena.catalog.theme_init import init_theme_pack

    root = site(tmp_path, "  home: {layout: library}\n", "garden")
    init_theme_pack(root / "presentation/garden", kind="layout", identity="garden")
    assert 'data-home-layout="library"' in read(root)
    assert 'id="search-page-input"' in read(root, "/search")
