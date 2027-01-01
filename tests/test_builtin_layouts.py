"""Packaged docs and vanilla complete-layout conformance."""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import replace
from pathlib import Path

import pytest
from chirp.testing.client import TestClient

from furatena.catalog.config import PresentationConfig, load_docs_config
from furatena.catalog.docs_app import DocsApp
from furatena.catalog.pdf_export import PDFExportOptions, export_pdfs
from furatena.catalog.presentation_pack import discover_presentation_packs
from furatena.catalog.runtime import ServeConfig, ServeMode
from furatena.catalog.static_export import StaticExportOptions, export_static_site
from furatena.catalog.theme_init import init_theme_pack
from furatena.catalog.theme_lint import check_theme_assets
from furatena.catalog.view_kinds import VIEW_KINDS
from furatena.catalog.view_lint import check_view_templates
from tests.support import write_inline_mounts, write_minimal_docs_yaml

REPO = Path(__file__).resolve().parents[1]
DOCS_PACK = REPO / "src" / "furatena" / "themes" / "docs"
APP_THEME = REPO / "app" / "theme"


def _write_site(tmp_path: Path):
    app_root = tmp_path / "app"
    content = app_root / "content"
    (content / "section").mkdir(parents=True)
    pages = {
        "_index.md": "---\ntitle: Home\nlayout: home\n---\n# Welcome\n",
        "doc.md": "---\ntitle: Document\nlayout: doc\n---\n# Document\n\n## Details\n",
        "section/_index.md": ("---\ntitle: Section\nlayout: doc_list\n---\n# Section\n"),
        "collection.md": (
            "---\ntitle: Collection\nlayout: collection\ncollection: sample\n---\n# Collection\n"
        ),
        "changelog.md": "---\ntitle: Changelog\nlayout: changelog\n---\n# Changelog\n",
        "api.md": "---\ntitle: API\nlayout: api_reference\n---\n# API\n",
        "page.md": "---\ntitle: Page\nlayout: page\n---\n# Page\n",
    }
    for relative, source in pages.items():
        path = content / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    write_minimal_docs_yaml(app_root / "docs.yaml")
    with (app_root / "docs.yaml").open("a", encoding="utf-8") as handle:
        handle.write("compose:\n  collection:\n    data: collections.yaml\n")
    (app_root / "collections.yaml").write_text(
        "sample:\n  title: Sample\n  nodes: [doc, page]\n",
        encoding="utf-8",
    )
    write_inline_mounts(app_root / "docs.yaml", content)
    return app_root, load_docs_config(app_root / "docs.yaml")


def _app(config, tmp_path: Path) -> DocsApp:
    return DocsApp(
        config,
        repo_root=tmp_path,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )


def test_packaged_layout_manifests_own_every_view_kind(tmp_path: Path) -> None:
    _app_root, config = _write_site(tmp_path)
    packs = {pack.id: pack for pack in discover_presentation_packs(config)}
    expected = {spec.kind for spec in VIEW_KINDS}

    assert {"docs", "vanilla"} <= packs.keys()
    for identity in ("docs", "vanilla"):
        pack = packs[identity]
        assert pack.kind == "layout"
        assert pack.source == "packaged"
        assert {name for name, _path in pack.templates} == expected


def test_docs_pack_is_extracted_from_proven_app_templates() -> None:
    pairs = [
        (APP_THEME / "shell.html", DOCS_PACK / "shell.html"),
        (APP_THEME / "search.html", DOCS_PACK / "search.html"),
        (
            APP_THEME / "partials" / "docs_head_assets.html",
            DOCS_PACK / "partials" / "docs_head_assets.html",
        ),
        (
            APP_THEME / "partials" / "docs_runtime_scripts.html",
            DOCS_PACK / "partials" / "docs_runtime_scripts.html",
        ),
    ]
    for directory in ("layouts", "views", "templates"):
        for source in sorted((APP_THEME / directory).rglob("*.html")):
            pairs.append((source, DOCS_PACK / source.relative_to(APP_THEME)))

    assert pairs
    for source, packaged in pairs:
        assert packaged.read_bytes() == source.read_bytes(), source


def test_site_without_templates_renders_every_layout_surface(tmp_path: Path) -> None:
    app_root, docs_config = _write_site(tmp_path)
    vanilla_config = replace(
        docs_config,
        presentation=PresentationConfig(layout="vanilla"),
    )
    assert not (app_root / "theme").exists()
    assert not (app_root / "templates").exists()

    routes = (
        "/",
        "/doc/",
        "/section/",
        "/collection/",
        "/changelog/",
        "/api/",
        "/page/",
        "/portal/",
        "/search?q=document",
        "/missing/",
    )

    async def render(config):
        docs = _app(config, tmp_path)
        client = TestClient(docs.create_app())
        responses = [await client.get(route) for route in routes]
        fragment = await client.get("/doc/", headers={"HX-Request": "true"})
        return docs, responses, fragment

    docs_app, docs_responses, docs_fragment = asyncio.run(render(docs_config))
    vanilla_app, vanilla_responses, vanilla_fragment = asyncio.run(render(vanilla_config))

    for responses in (docs_responses, vanilla_responses):
        assert [response.status for response in responses] == [
            200,
            200,
            200,
            200,
            200,
            200,
            200,
            200,
            200,
            404,
        ]
        assert all('id="page-root"' in response.text for response in responses)
    assert "chirp-theme-docs-layout" in docs_responses[1].text
    assert '<form action="/search" method="get"' in vanilla_responses[1].text
    assert all("/docs-static/" not in response.text for response in vanilla_responses)
    assert all('data-chirp="htmx"' not in response.text for response in vanilla_responses)
    for page in (docs_responses[1], docs_fragment):
        assert page.text.count("<h1") == 1
        assert (
            '<h1 data-fura-part="article-title" class="fura-hero__title" id="document">Document</h1>'
            in page.text
        )
        assert 'id="details"' in page.text
    for page in (vanilla_responses[1], vanilla_fragment):
        assert page.text.count("<h1") == 1
        assert '<h1 id="document">Document</h1>' in page.text
        assert 'href="#details"' in page.text
    assert 'href="/api/"' in vanilla_responses[1].text.split("</aside>")[0]
    for pages in (docs_responses, vanilla_responses):
        assert pages[6].text.count("<h1") == 1
        assert '<h1 id="page">Page</h1>' in pages[6].text
    assert vanilla_responses[8].text.count('role="search"') == 1
    assert 'href="/api/"' in vanilla_responses[8].text.split("</aside>")[0]
    assert docs_fragment.status == 200 and "chirp-theme-docs-layout" in docs_fragment.text
    assert "<html" not in docs_fragment.text
    assert vanilla_fragment.status == 200 and "<article" in vanilla_fragment.text
    assert "<html" not in vanilla_fragment.text
    assert vanilla_app.theme.stylesheet_hrefs == ("/docs-presentation/vanilla/styles/vanilla.css",)
    assert docs_app.theme.presentation.layout.id == "docs"


@pytest.mark.parametrize("skin", ["", "vanilla"])
def test_packaged_docs_layout_renders_kida_home_and_marketing_page(
    tmp_path: Path, skin: str
) -> None:
    app_root = tmp_path / "app"
    content = app_root / "content"
    content.mkdir(parents=True)
    (content / "_index.md").write_text(
        "---\ntitle: Welcome\nlayout: home\n---\nWelcome.\n", encoding="utf-8"
    )
    (content / "platform.md").write_text(
        "---\ntitle: Platform overview\nlayout: marketing_page\n---\nTake the tour.\n",
        encoding="utf-8",
    )
    (app_root / "docs.yaml").write_text(
        ""
        "views: {home: views/home.html, marketing_page: views/marketing_page.html}\n"
        "site:\n  home:\n    cta_primary: {label: Start the tour, href: /platform/}\n"
        "presentation:\n  layout: docs\n" + ("  skin: vanilla\n" if skin else ""),
        encoding="utf-8",
    )
    write_inline_mounts(app_root / "docs.yaml", content)
    assert not (app_root / "theme").exists()
    assert not (app_root / "templates").exists()

    async def render() -> None:
        client = TestClient(_app(load_docs_config(app_root / "docs.yaml"), tmp_path).create_app())
        home = await client.get("/")
        marketing = await client.get("/platform/")
        assert home.status == marketing.status == 200
        assert re.search(
            r'<a class="fura-marketing-button fura-marketing-button--primary" '
            r'href="/platform/"[^>]*>Start the tour</a>',
            home.text,
        )
        assert (
            '<h1 class="fura-marketing-page-hero__title">Platform overview</h1>' in marketing.text
        )

        for page in (home, marketing):
            # The print runtime is an external file; the page loads it exactly once.
            print_srcs = re.findall(
                r'<script src="(/docs-theme/local/js/fura-print-runtime[.]js[^"]*)"', page.text
            )
            assert len(print_srcs) == 1
            print_runtime = (await client.get(print_srcs[0])).text
            assert print_runtime.count("window.addEventListener('beforeprint'") == 1
            assert "function preparePrintPublication()" in print_runtime
            styles = re.findall(r'<link\b(?=[^>]*rel="stylesheet")[^>]*href="(/[^"]+)"', page.text)
            assert any(
                href.partition("?")[0] == "/docs-theme/local/styles.css" for href in styles
            ) == bool(skin)
            css = []
            for href in styles:
                response = await client.get(href)
                assert response.status == 200, href
                css.append(response.text)
            assert any(re.search(r"\.fura-marketing-button\s*\{", sheet) for sheet in css)
            assert any(re.search(r"\.fura-marketing-page-hero__title\s*\{", sheet) for sheet in css)

    asyncio.run(render())


def test_both_layouts_pass_existing_typed_view_contract(tmp_path: Path) -> None:
    _app_root, docs_config = _write_site(tmp_path)
    for identity in ("docs", "vanilla"):
        config = replace(
            docs_config,
            presentation=(
                PresentationConfig(layout=identity)
                if identity == "vanilla"
                else PresentationConfig()
            ),
        )
        docs = _app(config, tmp_path)
        errors, _warnings = check_view_templates(
            config,
            docs.theme,
            strict=True,
            repo_root=tmp_path,
            catalog=docs.catalog,
        )
        assert not errors, f"{identity}:\n" + "\n".join(errors)


def test_view_contract_requires_a_renderable_root_in_the_layout_chain(tmp_path: Path) -> None:
    root, config = _write_site(tmp_path)
    view = root / "templates" / "views" / "doc.html"
    view.parent.mkdir(parents=True)
    for source, missing in (
        ('{% extends "layouts/docs_catalog.html" %}{% block catalog_article %}Doc{% end %}', False),
        ("{% block catalog_article %}Doc{% end %}", True),
    ):
        view.write_text(source, encoding="utf-8")
        docs = _app(config, tmp_path)
        errors, _ = check_view_templates(config, docs.theme, repo_root=tmp_path)
        assert (
            any("views/doc.html: missing required blocks: page_root" in e for e in errors)
            == missing
        )


def test_vanilla_passes_theme_asset_lint_without_a_skin(tmp_path: Path) -> None:
    _app_root, docs_config = _write_site(tmp_path)
    config = replace(
        docs_config,
        presentation=PresentationConfig(layout="vanilla"),
    )

    errors, _warnings = check_theme_assets(config)

    assert errors == []


def test_project_template_shadows_packaged_layout_without_mutating_it(
    tmp_path: Path,
) -> None:
    app_root, docs_config = _write_site(tmp_path)
    override = app_root / "templates" / "views" / "doc.html"
    override.parent.mkdir(parents=True)
    override.write_text(
        '{% extends "layouts/docs_catalog.html" %}\n'
        "{% block catalog_article %}"
        '<article data-adopter-override="true"><h1>{{ node.title }}</h1></article>'
        "{% end %}\n",
        encoding="utf-8",
    )

    async def render() -> str:
        client = TestClient(_app(docs_config, tmp_path).create_app())
        return (await client.get("/doc/")).text

    before = (DOCS_PACK / "views" / "doc.html").read_bytes()
    html = asyncio.run(render())

    assert 'data-adopter-override="true"' in html
    assert (DOCS_PACK / "views" / "doc.html").read_bytes() == before


def test_visibility_agent_static_and_pdf_outputs_are_layout_independent(
    tmp_path: Path,
) -> None:
    _app_root, docs_config = _write_site(tmp_path)
    vanilla_config = replace(
        docs_config,
        presentation=PresentationConfig(layout="vanilla"),
    )
    docs_app = _app(docs_config, tmp_path)
    vanilla_app = _app(vanilla_config, tmp_path)

    async def agent_payloads(app: DocsApp):
        client = TestClient(app.create_app())
        catalog = await client.get("/catalog.json")
        llms = await client.get("/llms.txt")
        return json.loads(catalog.text), llms.text

    assert asyncio.run(agent_payloads(docs_app)) == asyncio.run(agent_payloads(vanilla_app))

    docs_static = tmp_path / "docs-public"
    vanilla_static = tmp_path / "vanilla-public"
    export_static_site(
        docs_app,
        StaticExportOptions(
            output_dir=docs_static,
            include_index_txt=False,
            include_portal=False,
            include_search=False,
        ),
    )
    export_static_site(
        vanilla_app,
        StaticExportOptions(
            output_dir=vanilla_static,
            include_index_txt=False,
            include_portal=False,
            include_search=False,
        ),
    )
    assert (docs_static / "catalog.json").read_bytes() == (
        vanilla_static / "catalog.json"
    ).read_bytes()
    article = (vanilla_static / "doc" / "index.html").read_text(encoding="utf-8")
    assert "/docs-static/" not in article
    assert 'data-chirp="htmx"' not in article
    assert 'role="search"' not in article
    assert article.count("<h1") == 1
    assert 'href="#details"' in article
    assert 'href="/api/"' in article.split("</aside>")[0]

    docs_pdf = export_pdfs(
        docs_app.catalog,
        config=docs_config,
        options=PDFExportOptions(output_dir=tmp_path / "docs-pdf", update_channel_manifest=False),
    )
    vanilla_pdf = export_pdfs(
        vanilla_app.catalog,
        config=vanilla_config,
        options=PDFExportOptions(
            output_dir=tmp_path / "vanilla-pdf",
            update_channel_manifest=False,
        ),
    )
    assert docs_pdf.node_count == vanilla_pdf.node_count
    assert docs_pdf.page_count == vanilla_pdf.page_count


@pytest.mark.parametrize("layout, skin", [("docs", None), ("docs", "linen"), ("vanilla", None)])
def test_reader_is_independent_of_installed_skins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, layout: str, skin: str | None
) -> None:
    from furatena.catalog import theme_pack
    from furatena.catalog.directives.manifest import validate_directive_manifest
    from furatena.catalog.paths import BROWSER_ASSETS

    class UnavailableSkin:
        name = "unrelated"
        value = "unavailable:PACK"

        def load(self):
            pytest.fail("An unselected skin was loaded")

    monkeypatch.setattr(theme_pack, "_theme_entry_points", lambda: (UnavailableSkin(),))
    app_root, config = _write_site(tmp_path)
    if skin:
        init_theme_pack(app_root / "presentation" / skin)
    config = replace(
        config,
        presentation=PresentationConfig(
            layout=layout,
            skin=skin,
            trusted_capabilities=frozenset({"scripts"}) if skin else frozenset(),
        ),
    )
    assert check_theme_assets(config)[0] == []
    assert validate_directive_manifest() == ([], [])
    docs = _app(config, app_root)
    prefix = "/docs-theme/local/js/"
    files = {url: file for url, file in docs.asset_release.files.items() if url.startswith(prefix)}
    assert files[prefix + "fura-static-search.js"] == BROWSER_ASSETS / "js/fura-static-search.js"
    assert all(file.parent == BROWSER_ASSETS / "js" for file in files.values())
    if layout == "docs":
        assert prefix + "catalog-explorer.js" in files
    else:
        assert len(files) == 1

    async def fetch_scripts():
        async with TestClient(docs.create_app()) as client:
            page = await client.get("/doc/")
            if layout == "docs":
                assert page.text.count("data-reader-bar") == 1
                assert "data-reader-focus" in page.text
                assert 'class="docs-field-guide"' in page.text
                fragment = await client.get("/doc/", headers={"HX-Request": "true"})
                assert "data-reader-guide" in fragment.text
                assert "data-reader-bar" in (await client.get("/search")).text
            urls = re.findall(r'<script src="(/docs-theme/local/js/[^"]+)"', page.text)
            if layout == "docs":
                loaded = {url.partition("?")[0] for url in urls}
                assert {
                    prefix + name
                    for name in (
                        "fura-utils.js",
                        "fura-toc.js",
                        "fura-nav.js",
                        "docs-enhance.js",
                        "fura-theme.js",
                    )
                } <= loaded
                assert not loaded & {
                    prefix + name
                    for name in ("fura-mermaid.js", "reference-cli.js", "reference-python.js")
                }
            else:
                assert not urls
            return {url: await client.get(url) for url in urls}

    scripts = asyncio.run(fetch_scripts())
    for url, response in scripts.items():
        assert response.status == 200, url
    out = tmp_path / "script-export"
    export_static_site(docs, StaticExportOptions(output_dir=out, base_path="/handbook"))
    exported = {path.name for path in (out / prefix.strip("/")).glob("*.js")}
    optional = {"fura-mermaid.js", "reference-cli.js", "reference-python.js"}
    assert exported == {path.name for path in files.values()} - optional
    for url, response in scripts.items():
        assert "?v=" in url
        assert (out / url.partition("?")[0].lstrip("/")).read_text() == response.text


def test_script_override_replaces_only_the_selected_file(tmp_path: Path) -> None:
    root, config = _write_site(tmp_path)
    scripts = root / "custom"
    scripts.mkdir()
    custom = scripts / "fura-nav.js"
    custom.write_text("window.customNavigation = true;")
    config = replace(
        config,
        presentation=PresentationConfig(layout="docs"),
        theme=replace(config.theme, overrides=replace(config.theme.overrides, js="custom")),
    )
    docs = _app(config, root)
    prefix = "/docs-theme/local/js/"
    assert docs.asset_release.files[prefix + custom.name] == custom

    async def fetch():
        async with TestClient(docs.create_app()) as client:
            for name in (custom.name, "fura-utils.js"):
                url = prefix + name
                response = await client.get(docs.asset_release.url(url))
                assert response.status == 200
                assert response.text == docs.asset_release.files[url].read_text()

    asyncio.run(fetch())
    out = tmp_path / "public"
    export_static_site(docs, StaticExportOptions(output_dir=out, base_path="/handbook"))
    assert (out / prefix.strip("/") / custom.name).read_text() == custom.read_text()
    assert (out / prefix.strip("/") / "fura-utils.js").is_file()


def test_ambient_ui_package_cannot_change_live_or_exported_site(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # An unrelated installation must never add loaders, assets or scripts.
    (tmp_path / "chirp_ui.py").write_text("raise AssertionError('unexpected import')")
    monkeypatch.syspath_prepend(str(tmp_path))
    app_root, config = _write_site(tmp_path)
    docs = _app(config, app_root)

    async def read_site():
        async with TestClient(docs.create_app()) as client:
            return await client.get("/doc/"), await client.get("/static/chirpui.css")

    page, sheet = asyncio.run(read_site())
    assert page.status == 200 and sheet.status == 404
    out = tmp_path / "site-export"
    export_static_site(docs, StaticExportOptions(output_dir=out, base_path="/handbook"))
    for html in (page.text, (out / "doc/index.html").read_text()):
        assert "chirpui" not in html.lower()
    assert not (out / "static/chirpui.css").exists()


def test_packaged_shell_respects_a_sparse_navigation_override(tmp_path: Path) -> None:
    app_root, config = _write_site(tmp_path)
    config = replace(config, presentation=PresentationConfig(layout="docs"))

    async def home() -> str:
        response = await TestClient(_app(config, tmp_path).create_app()).get("/")
        assert response.status == 200
        return response.text

    packaged = asyncio.run(home())
    assert "data-fura-primary-nav" in packaged
    assert "data-fura-notifications" in packaged
    assert 'x-data="chirpuiToastStack' not in packaged

    navbar = app_root / "templates" / "partials" / "docs_shell_nav.html"
    navbar.parent.mkdir(parents=True)
    navbar.write_text(
        '<nav aria-label="Project"><a href="/doc/">Project guide</a></nav>', encoding="utf-8"
    )
    overridden = asyncio.run(home())
    assert '<nav aria-label="Project"><a href="/doc/">Project guide</a></nav>' in overridden
    assert "data-fura-primary-nav" not in overridden
    assert "data-fura-notifications" in overridden


@pytest.mark.parametrize("tagline", ["", "Tools & craft"])
def test_docs_reader_uses_the_site_identity_without_a_logo(tmp_path: Path, tagline: str) -> None:
    app_root, _ = _write_site(tmp_path)
    with (app_root / "docs.yaml").open("a", encoding="utf-8") as stream:
        stream.write(
            f"site: {{name: Field Notes, tagline: '{tagline}'}}\n"
            "presentation: {layout: docs, skin: vanilla}\n"
        )
    config = load_docs_config(app_root / "docs.yaml")
    assert config.site.mark == "F"
    docs = _app(config, tmp_path)

    def check_reader(html: str) -> None:
        for marker in (
            'class="docs-bar"',
            'class="docs-guide"',
            "data-reader-focus",
            'id="reader-formats"',
            'id="reader-links"',
            'id="reader-sections"',
            '<span class="brand-word">Field Notes</span>',
        ):
            assert marker in html
        for foreign in (
            'href="/platform/"',
            'href="/docs/get-started/installation/"',
            'href="/docs/concepts/"',
            "Set up Furatena",
            'class="gilded-header"',
            "fonts.googleapis.com",
            "fonts.gstatic.com",
            "𐂛",
        ):
            assert foreign not in html

    async def exercise() -> None:
        client = TestClient(docs.create_app())
        for path in ("/doc/", "/api/", "/section/"):
            response = await client.get(path)
            assert response.status == 200
            check_reader(response.text)
            policy = response.header("Content-Security-Policy")
            assert policy
            assert "fonts.googleapis.com" not in policy
            assert "fonts.gstatic.com" not in policy
        fragment = await client.get("/doc/", headers={"HX-Request": "true"})
        check_reader(fragment.text)
        search = await client.get("/search?q=document")
        assert 'class="docs-bar"' in search.text
        assert "↗" not in search.text
        assert "Set up Furatena" not in search.text

    asyncio.run(exercise())
    output = tmp_path / "export"
    export_static_site(docs, StaticExportOptions(output_dir=output, base_path="/notes"))
    for route in ("doc", "api"):
        html = (output / route / "index.html").read_text()
        check_reader(html)
        # Static pages load the shared sidebar fragment client-side, so the
        # sidebar identity lives in the externalized fragment.
        nav_src = re.search(r'data-fura-nav-src="([^"]+)"', html)
        if nav_src:
            fragment_path = output / nav_src.group(1).removeprefix("/notes/").lstrip("/")
            html = html + fragment_path.read_text()
        assert "Field guide" not in html
        identity = (
            html.split('class="docs-field-guide"', 1)[1]
            .split("</button>", 1)[1]
            .split("</div>", 1)[0]
        )
        assert "<strong>Field Notes</strong>" in identity
        if tagline:
            assert "<span>Tools &amp; craft</span>" in identity
        else:
            assert "<span>" not in identity
        assert 'href="/notes/portal/"' in html
        assert 'href="/notes/catalog.json"' in html


def test_same_name_and_favicon_do_not_select_official_site_templates(tmp_path: Path) -> None:
    app_root, _ = _write_site(tmp_path)
    with (app_root / "docs.yaml").open("a", encoding="utf-8") as stream:
        stream.write("site: {name: Furatena, mark: X}\n")
    branding = app_root / "theme" / "assets" / "branding"
    branding.mkdir(parents=True)
    (branding / "favicon.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"/>')
    config = load_docs_config(app_root / "docs.yaml")

    async def exercise() -> None:
        client = TestClient(_app(config, tmp_path).create_app())
        for path in ("/", "/doc/", "/search"):
            response = await client.get(path)
            assert response.status == 200
            assert 'href="/platform/"' not in response.text
            assert "Set up Furatena" not in response.text
            assert "gilded-header" not in response.text

    asyncio.run(exercise())


def test_official_theme_showcase_links_the_sites_and_recipes() -> None:
    docs = DocsApp.from_paths(REPO / "app" / "docs.yaml", repo_root=REPO, autodoc=False)

    async def exercise() -> None:
        client = TestClient(docs.create_app())
        home = await client.get("/")
        assert 'href="/themes/"' in home.text
        assert home.text.count('class="gilded gilded-header"') == 1
        assert home.text.count('class="valley-footer"') == 1
        assert 'id="design"' not in home.text
        page = await client.get("/themes/")
        assert page.status == 200
        for repo, name in (
            ("rosettes", "engraving"),
            ("milo-cli", "cipher"),
            ("kida", "assembly"),
            ("patitas", "folio"),
        ):
            assert f'href="https://lbliii.github.io/{repo}/"' in page.text
            assert f'href="#{name}"' in page.text
            assert f'id="{name}"' in page.text
            assert f"github.com/lbliii/{repo}/tree/main/site/presentation/{name}" in page.text
            image = f"/docs-presentation/showcase/branding/theme-{repo}.jpg"
            assert image in page.text
            assert (await client.get(image)).status == 200

    asyncio.run(exercise())


def test_docs_does_not_decorate_links_with_generated_arrows() -> None:
    skin = Path(__file__).parents[1] / "app/theme/site"
    assert (skin / "styles.css").exists()
    for sheet in skin.rglob("*.css"):
        assert not re.search(r"""content:\s*["']\s*[→↗]\s*["']""", sheet.read_text()), sheet


@pytest.mark.parametrize("layout", ["docs", "vanilla"])
@pytest.mark.parametrize("prefix", ["", "/notes"])
def test_static_missing_page_uses_site_shell_and_exported_routes(
    tmp_path: Path, layout: str, prefix: str
) -> None:
    _, config = _write_site(tmp_path)
    config = replace(config, presentation=PresentationConfig(layout=layout))
    docs = _app(config, tmp_path)
    output = tmp_path / "output"
    options = StaticExportOptions(output_dir=output, base_path=prefix)
    export_static_site(docs, options)
    missing = output / "404.html"
    html = missing.read_text()
    assert "Page not found" in html and config.site.name in html
    assert 'name="robots" content="noindex' in html
    assert f'href="{prefix}/"' in html
    assert f'href="{prefix}/search/"' in html
    assert not re.search(r'<link\b[^>]*rel="canonical"', html)
    assert "Requested path:" not in html
    assert "/errors/suggest" not in html
    assert "404.html" in (output / "export.manifest.json").read_text()
    assert "404.html" not in (output / "sitemap.xml").read_text()
    missing.write_text("obsolete")
    export_static_site(
        docs, replace(options, incremental=True, include_search=False, include_portal=False)
    )
    html = missing.read_text()
    assert "Page not found" in html
    assert f'href="{prefix}/search/"' not in html
    assert f'action="{prefix}/search"' not in html
    assert f'href="{prefix}/search"' not in html
    assert 'class="nav-search-trigger' not in html
    assert f'href="{prefix}/portal/"' not in html


@pytest.mark.parametrize("layout", ["vanilla", "journal"])
def test_mixed_site_can_use_core_features_without_docs_or_a_skin(
    tmp_path: Path, layout: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A marketing home, post and guide share one shell, with different controls."""
    from furatena.catalog import theme_pack
    from tests.test_presentation_pack import _manifest

    monkeypatch.setattr(theme_pack, "_theme_entry_points", lambda: ())
    root, config = _write_site(tmp_path)
    if layout == "journal":
        templates = root / "presentation" / layout
        _manifest(
            templates,
            identity=layout,
            kind="layout",
            templates={spec.kind: spec.default_template for spec in VIEW_KINDS},
        )
        (templates / "shell.html").write_text(
            '{% extends "layouts/fura_shell.html" %}{% block scripts %}{% end %}'
            '{% block head %}{% include "partials/head_meta.html" %}{% end %}'
            '{% block shell %}<main id="main">{% block page_root %}{% end %}</main>{% end %}'
        )
        for view in (templates / "views").glob("*.html"):
            view.write_text(
                '{% extends "shell.html" %}{% block page_root %}<div id="page-root">'
                "{% block page_root_inner %}{% block page_content %}"
                "{% if node %}{{ node.title }}{% else %}Portal{% end %}{% end %}{% end %}</div>{% end %}"
            )
    else:
        templates = root / "templates"
        (templates / "views").mkdir(parents=True)

    for view, controls, runtime in (
        ("home", "", ""),
        ("page", "search_modal", "search"),
        ("doc", "reader_tools", "reader"),
    ):
        (templates / f"views/{view}.html").write_text(
            '{% extends "shell.html" %}{% block page_root %}<div id="page-root">'
            "{% block page_root_inner %}{% block page_content %}"
            "<article data-reader-article>{{ node.title }}</article>"
            + ('{% include "partials/' + controls + '.html" %}' if controls else "")
            + "{% end %}{% end %}</div>{% end %}{% block body_after %}"
            + ('{% include "runtime/' + runtime + '.html" %}' if runtime else "")
            + "{% end %}"
        )
    app = _app(replace(config, presentation=PresentationConfig(layout=layout)), root)
    assert app.theme.presentation.skin is None
    assert DOCS_PACK not in app.theme.template_roots
    assert check_theme_assets(app.config)[0] == []

    def check(home: str, post: str, guide: str, prefix: str) -> None:
        assert "data-reader-guide" not in home + post
        assert "docs-enhance.js" not in home + post
        assert 'id="search-modal"' in post
        # The search runtime moved from an inline script to a cacheable external file.
        assert "fura-search-runtime.js" in post
        assert "data-reader-guide" in guide and 'id="reader-formats"' in guide
        assert f'href="{prefix}/docs-assets/components/reader-tools.css' in guide
        assert guide.count(f'src="{prefix}/docs-theme/local/js/docs-enhance.js?v=') == 1
        assert "lagoon.js" not in home + post + guide

    async def fetch():
        async with TestClient(app.create_app()) as client:
            pages = []
            for path in ("/", "/page/", "/doc/"):
                response = await client.get(path)
                assert response.status == 200
                pages.append(response.text)
            check(*pages, "")
            assert (await client.get("/docs-assets/components/reader-tools.css")).status == 200
            for url in re.findall(r'<script src="(/docs-theme/local/js/[^"]+)"', pages[-1]):
                assert (await client.get(url)).status == 200
            fragment = await client.get("/doc/", headers={"HX-Request": "true"})
            assert "data-reader-guide" in fragment.text and "<script src=" not in fragment.text

    asyncio.run(fetch())
    out = tmp_path / "mixed"
    export_static_site(app, StaticExportOptions(output_dir=out, base_path="/site"))
    check(*((out / name / "index.html").read_text() for name in ("", "page", "doc")), "/site")
    assert (out / "docs-assets/components/reader-tools.css").is_file()
    assert (out / "docs-theme/local/js/catalog-explorer.js").is_file()


def test_motion_is_opt_in_and_portable(tmp_path: Path) -> None:
    app_root, config = _write_site(tmp_path)
    override = app_root / "templates/views/home.html"
    override.parent.mkdir(parents=True)
    override.write_text(
        '{% extends "layouts/docs_app.html" %}\n'
        '{% block page_root_inner %}<main data-plume-timeline="demo">Welcome</main>'
        '{% include "runtime/motion.html" %}{% end %}\n',
        encoding="utf-8",
    )
    docs = _app(config, tmp_path)
    recipes = "/docs-theme/local/js/fura-scenes.js"
    urls = (
        "/docs-theme/local/js/plume-motion.js",
        "/docs-assets/components/plume-motion.css",
        recipes,
    )

    async def live() -> None:
        async with TestClient(docs.create_app()) as client:
            home = (await client.get("/")).text
            assert 'id="fura-agent-discovery"' in home
            assert "plume-motion." not in (await client.get("/doc/")).text
            for url in urls:
                assert home.count(url) == 1
                asset = await client.get(url)
                assert asset.status == 200
                assert ("fura-fit" if url == recipes else "Plume Motion 0.5.0") in asset.text

    asyncio.run(live())
    out = tmp_path / "motion"
    export_static_site(docs, StaticExportOptions(output_dir=out, base_path="/book"))
    home = (out / "index.html").read_text()
    for url in urls:
        assert home.count(f"/book{url}?v=") == 1
        assert (out / url[1:]).is_file()
    article = (out / "doc/index.html").read_text()
    assert "plume-motion." not in article and recipes not in article
