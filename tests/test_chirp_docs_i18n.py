"""Internationalization tests for Furatena."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
APP_ROOT = REPO / "app"

sys.path.insert(0, str(REPO / "src"))

from furatena.catalog.export import search_json
from furatena.catalog.i18n import (
    LocaleResolutionService,
    build_translation_index,
    collect_i18n_export_routes,
    detect_lang_from_path,
    load_i18n_config,
    locale_context,
    locale_slug,
    locale_url,
    resolve_localized_node,
    resolve_translation_key,
)
from furatena.catalog.loader import DocCatalog
from furatena.catalog.registry import CatalogRegistry, load_mounts
from furatena.catalog.sitemap import sitemap_xml
from tests.support import parse_html, write_inline_mounts


def _write_docs_tree(root: Path) -> None:
    docs = root / "docs"
    docs.mkdir(parents=True)
    (docs / "hello.md").write_text(
        "---\ntitle: Hello\n---\n\nEnglish body.\n",
        encoding="utf-8",
    )
    locale = root / "_locale" / "es" / "docs"
    locale.mkdir(parents=True)
    (locale / "hello.md").write_text(
        "---\ntitle: Hola\nlang: es\n---\n\nCuerpo en español.\n",
        encoding="utf-8",
    )


def _write_i18n_docs_yaml(path: Path) -> None:
    path.write_text(
        """
shell: shell.html
views:
  doc: views/doc.html
  default: views/doc.html
theme:
  use: vanilla
  id: furatena
  templates: theme/templates
i18n:
  default_language: en
  languages:
    - { code: en, name: English }
    - { code: es, name: Español }
""".strip()
        + "\n",
        encoding="utf-8",
    )


def _write_mounts(path: Path, content_root: Path) -> None:
    write_inline_mounts(path, content_root)


class TestI18nConfig:
    def test_disabled_with_single_language(self) -> None:
        config = load_i18n_config({"default_language": "en", "languages": ["en"]})
        assert config.enabled is False

    def test_enabled_with_multiple_languages(self) -> None:
        config = load_i18n_config(
            {
                "default_language": "en",
                "languages": [{"code": "en", "name": "English"}, {"code": "es", "name": "Español"}],
            }
        )
        assert config.enabled is True
        assert config.language_codes() == frozenset({"en", "es"})


class TestI18nHelpers:
    def test_locale_url_prefix_for_non_default(self) -> None:
        config = load_i18n_config(
            {"default_language": "en", "languages": ["en", "es"], "strategy": "subdir"}
        )
        assert locale_url("/docs/hello/", "es", config) == "/es/docs/hello/"
        assert locale_url("/docs/hello/", "en", config) == "/docs/hello/"

    def test_locale_slug(self) -> None:
        config = load_i18n_config(
            {"default_language": "en", "languages": ["en", "es"], "strategy": "subdir"}
        )
        assert locale_slug("docs/hello", "es", config) == "es/docs/hello"
        assert locale_slug("docs/hello", "en", config) == "docs/hello"

    def test_detect_lang_from_path(self) -> None:
        config = load_i18n_config(
            {"default_language": "en", "languages": ["en", "es"], "strategy": "subdir"}
        )
        assert detect_lang_from_path("/es/docs/hello/", config) == "es"
        assert detect_lang_from_path("/docs/hello/", config) == "en"

    def test_translation_key_defaults_to_canonical_slug(self) -> None:
        config = load_i18n_config(
            {"default_language": "en", "languages": ["en", "es"], "strategy": "subdir"}
        )
        key = resolve_translation_key({}, slug="es/docs/hello", lang="es", config=config)
        assert key == "docs/hello"


class TestLocaleOverlayScan:
    def test_indexes_english_and_spanish_pages(self, tmp_path: Path) -> None:
        content = tmp_path / "content"
        _write_docs_tree(content)
        config = load_i18n_config(
            {"default_language": "en", "languages": ["en", "es"], "strategy": "subdir"}
        )
        catalog = DocCatalog(content, i18n_config=config)

        en = catalog.get_by_slug("docs/hello")
        es = catalog.get_by_slug("es/docs/hello")
        assert en is not None
        assert es is not None
        assert en.lang == "en"
        assert es.lang == "es"
        assert en.url == "/docs/hello/"
        assert es.url == "/es/docs/hello/"
        assert en.translation_key == es.translation_key == "docs/hello"

    def test_translation_index_links_locales(self, tmp_path: Path) -> None:
        content = tmp_path / "content"
        _write_docs_tree(content)
        config = load_i18n_config(
            {"default_language": "en", "languages": ["en", "es"], "strategy": "subdir"}
        )
        catalog = DocCatalog(content, i18n_config=config)
        index = build_translation_index(catalog.nodes)
        assert index["docs/hello"]["en"] == "/docs/hello/"
        assert index["docs/hello"]["es"] == "/es/docs/hello/"

    def test_doc_nodes_filtered_by_language(self, tmp_path: Path) -> None:
        content = tmp_path / "content"
        _write_docs_tree(content)
        config = load_i18n_config(
            {"default_language": "en", "languages": ["en", "es"], "strategy": "subdir"}
        )
        catalog = DocCatalog(content, i18n_config=config)
        en_nodes = catalog.doc_nodes(lang="en")
        es_nodes = catalog.doc_nodes(lang="es")
        assert all(node.lang == "en" for node in en_nodes)
        assert all(node.lang == "es" for node in es_nodes)


def _bootstrap_app_root(app_root: Path, content: Path) -> None:
    _write_i18n_docs_yaml(app_root / "docs.yaml")
    _write_mounts(app_root / "docs.yaml", content)
    theme_src = APP_ROOT / "theme"
    if theme_src.is_dir():
        shutil.copytree(theme_src, app_root / "theme")
    locales_src = APP_ROOT / "locales"
    if locales_src.is_dir():
        shutil.copytree(locales_src, app_root / "locales")


class TestI18nRouting:
    def test_spanish_doc_route(self, tmp_path: Path) -> None:
        import asyncio

        from chirp.testing import TestClient

        app_root = tmp_path / "app"
        app_root.mkdir()
        content = app_root / "content"
        _write_docs_tree(content)
        _bootstrap_app_root(app_root, content)

        from furatena.catalog.docs_app import DocsApp

        docs = DocsApp.from_paths(
            app_root / "docs.yaml",
            repo_root=app_root,
            autodoc=False,
        )
        client = TestClient(docs.create_app())

        async def _fetch() -> str:
            resp = await client.get("/es/docs/hello/")
            assert resp.status == 200
            return resp.text

        assert "Hola" in asyncio.run(_fetch())

    def test_locale_context_in_page(self, tmp_path: Path) -> None:
        import asyncio

        from chirp.testing import TestClient

        app_root = tmp_path / "app"
        app_root.mkdir()
        content = app_root / "content"
        _write_docs_tree(content)
        _bootstrap_app_root(app_root, content)

        from furatena.catalog.docs_app import DocsApp

        docs = DocsApp.from_paths(
            app_root / "docs.yaml",
            repo_root=app_root,
            autodoc=False,
        )
        client = TestClient(docs.create_app())

        async def _fetch() -> str:
            resp = await client.get("/docs/hello/")
            assert resp.status == 200
            return resp.text

        assert 'hreflang="es"' in asyncio.run(_fetch())


class TestRegistryI18n:
    def test_registry_passes_i18n_to_shards(self, tmp_path: Path) -> None:
        app_root = tmp_path / "app"
        app_root.mkdir()
        content = app_root / "content"
        _write_docs_tree(content)
        _write_mounts(app_root / "docs.yaml", content)
        config = load_i18n_config(
            {"default_language": "en", "languages": ["en", "es"], "strategy": "subdir"}
        )
        mounts = load_mounts(app_root / "docs.yaml", repo_root=app_root)
        registry = CatalogRegistry(mounts, repo_root=app_root, i18n_config=config, autodoc=False)
        assert registry.i18n_config.enabled
        assert registry.get_by_slug("es/docs/hello") is not None
        ctx = locale_context(
            config,
            active_lang="en",
            node=registry.get_by_slug("docs/hello"),
            translation_index=registry.translation_index,
        )
        assert len(ctx["doc_languages"]) == 2
        es_entry = next(item for item in ctx["doc_languages"] if item["code"] == "es")
        assert es_entry["href"] == "/es/docs/hello/"


class TestI18nFallback:
    def test_resolve_fallback_for_missing_translation(self, tmp_path: Path) -> None:
        content = tmp_path / "content"
        _write_docs_tree(content)
        (content / "docs" / "only-en.md").write_text(
            "---\ntitle: Only EN\n---\n\n## Untranslated heading\n\nEnglish only.\n",
            encoding="utf-8",
        )
        config = load_i18n_config(
            {"default_language": "en", "languages": ["en", "es"], "strategy": "subdir"}
        )
        catalog = DocCatalog(content, i18n_config=config)
        match = resolve_localized_node(
            catalog,
            "es/docs/only-en",
            requested_lang="es",
            config=config,
        )
        assert match is not None
        assert match.fallback is True
        assert match.node.lang == "en"
        assert match.requested_url == "/es/docs/only-en/"

        service = LocaleResolutionService(config)
        service_match = service.resolve_page(catalog, "/es/docs/only-en/")
        assert service_match == match
        assert service.request_language(path="/es/docs/only-en/") == "es"
        context = service.template_context(
            catalog,
            path="/es/docs/only-en/",
            node=service_match.node,
            locale_match=service_match,
        )
        assert context["active_language"] == "es"
        assert context["doc_languages"][1]["active"] is True
        assert service.fallback_context(service_match)["i18n_fallback_active"] is True

    def test_collect_export_routes_for_fallback_pages(self, tmp_path: Path) -> None:
        content = tmp_path / "content"
        _write_docs_tree(content)
        config = load_i18n_config(
            {"default_language": "en", "languages": ["en", "es"], "strategy": "subdir"}
        )
        catalog = DocCatalog(content, i18n_config=config)
        routes = collect_i18n_export_routes(catalog, config)
        assert "/es/docs/hello/" not in routes
        (content / "docs" / "only-en.md").write_text(
            "---\ntitle: Only EN\n---\n\n## Untranslated heading\n\nEnglish only.\n",
            encoding="utf-8",
        )
        catalog = DocCatalog(content, i18n_config=config)
        routes = collect_i18n_export_routes(catalog, config)
        assert "/es/docs/only-en/" in routes

    def test_fallback_route_renders_banner(self, tmp_path: Path) -> None:
        import asyncio

        from chirp.testing import TestClient

        app_root = tmp_path / "app"
        app_root.mkdir()
        content = app_root / "content"
        _write_docs_tree(content)
        (content / "docs" / "only-en.md").write_text(
            "---\ntitle: Only EN\n---\n\nEnglish only page.\n",
            encoding="utf-8",
        )
        _bootstrap_app_root(app_root, content)

        from furatena.catalog.docs_app import DocsApp

        docs = DocsApp.from_paths(
            app_root / "docs.yaml",
            repo_root=app_root,
            autodoc=False,
        )
        client = TestClient(docs.create_app())

        async def _check_pages() -> None:
            for path, fallback in (("/docs/only-en/", False), ("/es/docs/only-en/", True)):
                response = await client.get(path)
                assert response.status == 200
                document = parse_html(response.text)
                heading = document.find(".//h1")
                assert heading is not None and "Only EN" in "".join(heading.itertext())
                original = document.find(".//*[@role='status']//a[@hreflang='en']")
                if fallback:
                    assert original is not None and original.get("href") == "/docs/only-en/"
                    banner = document.find(".//*[@role='status']//p/a[@hreflang='en']/..")
                    assert banner is not None
                    assert (
                        "Esta página aún no está disponible en Español. Mostrando la versión en English."
                        in " ".join("".join(banner.itertext()).split())
                    )
                else:
                    assert original is None

        asyncio.run(_check_pages())


class TestI18nSitemapAndSearch:
    def test_sitemap_includes_hreflang(self, tmp_path: Path) -> None:
        content = tmp_path / "content"
        _write_docs_tree(content)
        config = load_i18n_config(
            {"default_language": "en", "languages": ["en", "es"], "strategy": "subdir"}
        )
        catalog = DocCatalog(content, i18n_config=config)
        xml = sitemap_xml(catalog)
        assert 'hreflang="en"' in xml
        assert 'hreflang="es"' in xml

    def test_search_json_includes_lang(self, tmp_path: Path) -> None:
        content = tmp_path / "content"
        _write_docs_tree(content)
        config = load_i18n_config(
            {"default_language": "en", "languages": ["en", "es"], "strategy": "subdir"}
        )
        catalog = DocCatalog(content, i18n_config=config)
        payload = search_json(catalog)
        langs = {entry["lang"] for entry in payload["entries"]}
        assert langs == {"en", "es"}
        assert "lang" in payload["facets"]


def test_freeze_preserves_live_languages_and_alternate_links(tmp_path: Path) -> None:
    from furatena.catalog.docs_app import DocsApp
    from furatena.catalog.freeze import FreezeCatalogOptions, freeze_catalog
    from furatena.catalog.runtime import ServeConfig, ServeMode

    app = tmp_path / "app"
    app.mkdir()
    content = tmp_path / "content"
    _write_docs_tree(content)
    _bootstrap_app_root(app, content)
    config = app / "docs.yaml"
    frozen = tmp_path / "frozen"
    live = DocsApp.from_paths(
        config,
        repo_root=tmp_path,
        autodoc=False,
        serve=ServeConfig(ServeMode.AUTHOR, None, False, False),
    )
    freeze_catalog(
        FreezeCatalogOptions(
            docs_config=config,
            app_root=app,
            repo_root=tmp_path,
            output_dir=frozen,
            workers=1,
            autodoc=False,
        )
    )
    preview = DocsApp.from_paths(
        config,
        repo_root=tmp_path,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, frozen, True, False),
    )
    expected = {"en": "/docs/hello/", "es": "/es/docs/hello/"}
    for docs in (live, preview):
        assert docs.catalog.translation_index["docs/hello"] == expected
        for language, url in expected.items():
            node = docs.catalog.get(url)
            assert node and node.lang == language
            links = docs.locale_service.template_context(docs.catalog, node=node)["alternate_links"]
            assert {link["hreflang"]: link["href"] for link in links} == expected


class TestI18nExportAndOverlayFixes:
    def test_locale_overlay_not_double_indexed(self, tmp_path: Path) -> None:
        content = tmp_path / "content"
        _write_docs_tree(content)
        config = load_i18n_config(
            {"default_language": "en", "languages": ["en", "es"], "strategy": "subdir"}
        )
        catalog = DocCatalog(content, i18n_config=config)
        urls = [node.url for node in catalog.nodes]
        assert not any(url.startswith("/_locale/") for url in urls)
        assert "/docs/hello/" in urls
        assert "/es/docs/hello/" in urls

    def test_overlay_uses_one_scan_and_retains_mount_paths(self, tmp_path: Path) -> None:
        from unittest.mock import patch

        from furatena.catalog.sources import FilesystemScanner

        content = tmp_path / "content"
        _write_docs_tree(content)
        index = content / "_locale/es/docs/_index.md"
        index.write_text("---\ntitle: Documentación\n---\nGuía")
        config = load_i18n_config({"default_language": "en", "languages": ["en", "es"]})
        scan = FilesystemScanner.scan
        with patch.object(FilesystemScanner, "scan", autospec=True, side_effect=scan) as scanner:
            catalog = DocCatalog(content, i18n_config=config, url_prefix="/manual/")
        scanner.assert_called_once()
        page = catalog.get("/es/manual/docs/")
        assert page is not None and page.slug == "es/docs"
        assert page.source_path == "_locale/es/docs/_index.md"
        assert page.lang == "es"
        assert catalog.get("/es/manual/docs/hello/") is not None
        index.write_text("---\ntitle: Navegación\n---\nGuía")
        revised = catalog.with_refreshed_sources({index})
        assert revised is not None
        updated = revised.get(page.url)
        assert updated is not None and updated.title == "Navegación"

    def test_bcp47_rtl_subtag_detection(self) -> None:
        config = load_i18n_config(
            {"default_language": "en", "languages": ["en", "fa-ir", "ar-sa"], "strategy": "subdir"}
        )
        fa = config.language("fa-ir")
        ar = config.language("ar-sa")
        assert fa is not None and fa.direction == "rtl"
        assert ar is not None and ar.direction == "rtl"

    def test_static_export_emits_fallback_routes_and_per_locale_sidecars(
        self, tmp_path: Path
    ) -> None:
        import json

        from furatena.catalog.docs_app import DocsApp
        from furatena.catalog.static_export import StaticExportOptions, export_static_site

        app_root = tmp_path / "app"
        app_root.mkdir()
        content = app_root / "content"
        _write_docs_tree(content)
        (content / "_index.md").write_text("---\ntitle: Home\n---\n\nHome.\n", encoding="utf-8")
        (content / "docs" / "only-en.md").write_text(
            "---\ntitle: Only EN\n---\n\n## Untranslated heading\n\nEnglish only.\n",
            encoding="utf-8",
        )
        _bootstrap_app_root(app_root, content)

        docs = DocsApp.from_paths(app_root / "docs.yaml", repo_root=app_root, autodoc=False)
        out_dir = tmp_path / "public"
        export_static_site(
            docs,
            StaticExportOptions(output_dir=out_dir, include_portal=False),
        )
        assert (out_dir / "es" / "docs" / "only-en" / "index.html").is_file()
        assert (out_dir / "es" / "docs" / "only-en.md").is_file()
        es_catalog = json.loads((out_dir / "es" / "catalog.json").read_text(encoding="utf-8"))
        assert all(page["lang"] == "es" for page in es_catalog["pages"])
        es_search = json.loads((out_dir / "es" / "search.json").read_text(encoding="utf-8"))
        assert es_search["facets"]["lang"] == ["es"]
        assert (out_dir / "es" / "llms.txt").is_file()

        assert es_catalog["structure_index"]["heading_count"] == 0
        (content / "_locale/es/docs/hello.md").write_text(
            "---\ntitle: Más información\nlang: es\n---\n\n## Sección\n\nTexto nuevo.\n"
        )
        (content / "docs/only-en.md").write_text(
            "---\ntitle: Only EN\n---\n\nRevised default text.\n"
        )
        export_static_site(
            DocsApp.from_paths(app_root / "docs.yaml", repo_root=app_root, autodoc=False),
            StaticExportOptions(output_dir=out_dir, include_portal=False, incremental=True),
        )
        for route in ("es/catalog.json", "es/search.json", "search.json", "es/llms.txt"):
            assert "Más información" in (out_dir / route).read_text(), route
        updated = json.loads((out_dir / "es/catalog.json").read_text())
        assert updated["structure_index"]["heading_count"] == 1
        for route in ("es/docs/only-en/index.html", "es/docs/only-en.md"):
            assert "Revised default text." in (out_dir / route).read_text(), route
