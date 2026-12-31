"""Static export (link phase) tests."""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

import pytest

REPO = Path(__file__).resolve().parents[1]
APP_ROOT = REPO / "app"
FROZEN_DIR = Path(os.environ.get("FURA_TEST_FROZEN_DIR", APP_ROOT / "frozen"))

sys.path.insert(0, str(REPO / "src"))

from furatena.catalog.catalog_shards import catalog_shard_path, catalog_shard_url
from furatena.catalog.docs_app import DocsApp
from furatena.catalog.registry import CatalogRegistry, MountConfig
from furatena.catalog.runtime import ServeConfig, ServeMode
from furatena.catalog.static_export import (
    StaticExportOptions,
    export_static_site,
    normalize_base_path,
    prefix_markdown_links,
    prefix_root_paths,
    url_path_to_output_file,
)
from tests.support import copy_app_theme, write_inline_mounts, write_minimal_docs_yaml


class TestStaticExportHelpers:
    def test_catalog_shard_paths_reject_traversal(self) -> None:
        assert catalog_shard_url("shared") == "/catalog/mounts/shared.json"
        assert catalog_shard_path("shared") == Path("catalog/mounts/shared.json")
        assert catalog_shard_url("../escape") is None
        assert catalog_shard_path("shared/../escape") is None

    def test_url_path_to_output_file(self) -> None:
        assert url_path_to_output_file("/") == Path("index.html")
        assert url_path_to_output_file("/docs/foo/") == Path("docs/foo/index.html")
        assert url_path_to_output_file("/search.json") == Path("search.json")
        assert url_path_to_output_file("/docs/foo/index.txt") == Path("docs/foo/index.txt")
        assert url_path_to_output_file("/docs/foo.md") == Path("docs/foo.md")
        assert url_path_to_output_file("/docs/foo/index.md") == Path("docs/foo/index.md")

    def test_normalize_base_path(self) -> None:
        assert normalize_base_path("") == ""
        assert normalize_base_path("/") == ""
        assert normalize_base_path("/chirp") == "/chirp"
        assert normalize_base_path("chirp/") == "/chirp"

    def test_prefix_root_paths(self) -> None:
        html = (
            '<a href="/docs/">Home</a><link rel="stylesheet" href="/static/app.css">'
            '{"url":"/api/","href":"/guide/","download_url":"/artifact/",'
            '"self":"/chirp/already/"}'
        )
        out = prefix_root_paths(html, "/chirp")
        assert 'href="/chirp/docs/"' in out
        assert 'href="/chirp/static/app.css"' in out
        assert '"url":"/chirp/api/"' in out
        assert '"href":"/chirp/guide/"' in out
        assert '"download_url":"/chirp/artifact/"' in out
        assert '"self":"/chirp/already/"' in out

    def test_prefix_markdown_links(self) -> None:
        text = (
            "- [Home](/)\n"
            "- [Quickstart](/docs/get-started/quickstart/)\n"
            "- Example: `[raw](/docs/example/)`\n"
        )
        out = prefix_markdown_links(text, "/chirp")
        assert "[Home](/chirp/)" in out
        assert "(/chirp/docs/get-started/quickstart/)" in out
        assert "`[raw](/docs/example/)`" in out


class TestMiniStaticExport:
    def test_export_writes_html_and_sidecars(self, tmp_path: Path) -> None:
        content = tmp_path / "content"
        docs_dir = content / "docs"
        docs_dir.mkdir(parents=True)
        (docs_dir / "hello.md").write_text(
            "---\ntitle: Hello\n---\n# Hello\n\nBody. [Self](/docs/hello/)\n",
            encoding="utf-8",
        )
        (docs_dir / "v1.2.md").write_text("---\ntitle: Release\n---\nVersioned guide.\n")
        (docs_dir / "index.md").write_text("---\ntitle: Named index\n---\nIndex guide.\n")
        (content / "_index.md").write_text(
            "---\ntitle: Home\n---\n# Home\n",
            encoding="utf-8",
        )

        registry = CatalogRegistry(
            (
                MountConfig(
                    id="chirp",
                    label="Chirp",
                    content_root=content,
                    default=True,
                ),
            ),
            repo_root=tmp_path,
            autodoc=False,
        )
        frozen = tmp_path / "frozen"
        mount_dir = frozen / "mounts" / "chirp"
        pages = mount_dir / "pages"
        pages.mkdir(parents=True)
        shard_graph = {
            "schema_version": 2,
            "version": 2,
            "channel": "latest",
            "edition": "latest",
            "page_count": 0,
            "pages": [],
            "edges": [],
            "namespaces": [],
            "mount": "chirp",
        }
        merged_graph = {
            "schema_version": 2,
            "version": 2,
            "channel": "latest",
            "edition": "latest",
            "page_count": 0,
            "pages": [],
            "edges": [],
            "namespaces": [],
        }
        for node in registry.nodes:
            slug_path = node.slug or "index"
            target = pages / f"{slug_path}.html"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(node.body_html + "\n", encoding="utf-8")
            record = {
                "node_id": node.node_id,
                "url": node.url,
                "slug": node.slug,
                "title": node.title,
                "description": node.description,
                "section": node.section,
                "weight": node.weight,
                "tags": [],
                "source_path": node.source_path,
                "source": "markdown",
                "body_md": node.body_md,
                "body_source": node.body_md,
                "doc_version": None,
                "mount": node.mount,
                "edition": node.edition,
                "section_root": node.section_root,
                "toc": [],
                "backlinks": [],
            }
            if node.slug == "docs/hello":
                record["redirect_from"] = ["/docs/old/", "/docs/index/", "/docs/../escape/"]
            shard_graph["pages"].append(record)
            merged_graph["pages"].append(record)
        shard_graph["page_count"] = len(shard_graph["pages"])
        merged_graph["page_count"] = len(merged_graph["pages"])
        (mount_dir / "catalog.json").write_text(json.dumps(shard_graph), encoding="utf-8")
        (frozen / "catalog.json").write_text(json.dumps(merged_graph), encoding="utf-8")
        (frozen / "registry.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "mounts": [
                        {"id": "chirp", "label": "Chirp", "url_prefix": "/", "default": True}
                    ],
                }
            ),
            encoding="utf-8",
        )

        app_root = tmp_path / "app"
        app_root.mkdir()
        copy_app_theme(app_root, APP_ROOT)
        write_minimal_docs_yaml(app_root / "docs.yaml")
        write_inline_mounts(app_root / "docs.yaml", content)

        from furatena.catalog.config import load_docs_config

        config = load_docs_config(app_root / "docs.yaml")
        docs = DocsApp(
            config,
            repo_root=tmp_path,
            autodoc=False,
            serve=ServeConfig(ServeMode.PREVIEW, frozen, True, False),
        )
        generated = next(
            m.directory for m in docs.theme.static_mounts if m.url_prefix == "/docs-theme/generated"
        )
        (generated / "theme.unused.css").write_text("/* previous build */")
        out = tmp_path / "public"
        result = export_static_site(
            docs,
            StaticExportOptions(
                output_dir=out,
                base_path="",
                site_url="http://127.0.0.1:8080",
                include_index_txt=True,
                include_portal=False,
                include_search=False,
            ),
        )
        stub = (out / "docs/old/index.html").read_text()
        assert 'content="0;url=/docs/hello/"' in stub and "noindex" in stub
        assert not (out / "escape").exists()
        assert not list(out.rglob("theme.unused.css"))
        assert (out / "docs-theme/generated/theme-preset.css").is_file()
        assert result.page_count >= 2
        assert (out / "index.html").is_file()
        assert (out / "docs/hello/index.html").is_file()
        assert (out / "docs/hello.md").is_file()
        assert (out / "docs/hello/index.md").is_file()
        hello_html = (out / "docs/hello/index.html").read_text(encoding="utf-8")
        hello_markdown = (out / "docs/hello.md").read_text(encoding="utf-8")
        assert "# Hello" in hello_markdown
        assert "complete documentation index is available at [llms.txt](/llms.txt)" in (
            hello_markdown
        )
        assert "Body." in (out / "docs/hello/index.md").read_text(encoding="utf-8")
        assert 'id="fura-llms-index"' in hello_html
        assert 'href="/llms.txt"' in hello_html
        assert 'id="fura-page-markdown"' in hello_html
        assert "http://127.0.0.1:8080/docs/hello.md" in hello_html
        assert '<aside id="fura-agent-discovery" hidden' in hello_html
        assert (out / "catalog.json").is_file()
        shard_path = out / "catalog" / "mounts" / "chirp.json"
        assert shard_path.is_file()
        assert json.loads(shard_path.read_text(encoding="utf-8"))["mount"] == "chirp"
        assert (out / "channels.json").is_file()
        assert (out / "deployment-profiles.json").is_file()
        assert (out / "routes.json").is_file()
        assert (out / "llms.txt").is_file()
        llms = (out / "llms.txt").read_text(encoding="utf-8")
        assert "\n> " in llms
        assert "\n## " in llms
        assert "](/llms/chirp.txt)" in llms
        index_text = (out / "llms/chirp.txt").read_text(encoding="utf-8")
        assert "](/docs/hello.md)" in index_text
        for slug, body in (("v1.2", "Versioned guide."), ("index", "Index guide.")):
            url = f"/docs/{slug}/index.md"
            assert f"]({url})" in index_text
            assert body in (out / url.lstrip("/")).read_text(encoding="utf-8")
            html = (out / f"docs/{slug}/index.html").read_text(encoding="utf-8")
            assert f"http://127.0.0.1:8080{url}" in html
        assert "Versioned guide." in (out / "docs/v1.2.md").read_text()
        sitemap = (out / "sitemap.xml").read_text(encoding="utf-8")
        assert "/sitemaps/chirp.xml</loc>" in sitemap
        assert "/docs/hello/</loc>" in (out / "sitemaps/chirp.xml").read_text(encoding="utf-8")
        assert (out / "robots.txt").read_text() == (
            "User-agent: *\nAllow: /\n\nSitemap: http://127.0.0.1:8080/sitemap.xml\n"
        )
        assert (out / ".nojekyll").is_file()
        profiles = json.loads((out / "deployment-profiles.json").read_text(encoding="utf-8"))
        profile_ids = {item["id"] for item in profiles["profiles"]}
        assert "static-pages" in profile_ids
        assert profiles["links"]["self"] == "http://127.0.0.1:8080/deployment-profiles.json"
        channels = json.loads((out / "channels.json").read_text(encoding="utf-8"))
        deployment = json.loads((out / "export.manifest.json").read_text(encoding="utf-8"))
        channel_ids = {item["id"] for item in channels["channels"]}
        assert {"static", "agent", "pdf"} <= channel_ids
        assert deployment["schema_version"] == 3
        assert deployment["manifest_type"] == "furatena.deployment"
        assert deployment["target"] == "static"
        assert deployment["fingerprints"]["routes"]
        assert deployment["sync"]["incremental"] is False
        assert {item["path"] for item in deployment["artifacts"]} >= {
            "catalog.json",
            "channels.json",
        }
        sizes = {item["path"]: item.get("bytes") for item in deployment["artifacts"]}
        assert sizes["channels.json"] == (out / "channels.json").stat().st_size
        hashes = {item["path"]: item.get("fingerprint") for item in deployment["artifacts"]}
        for name in ("catalog.json", "llms.txt", "llms/chirp.txt", "channels.json", "routes.json"):
            assert hashes[name] == "sha256:" + hashlib.sha256((out / name).read_bytes()).hexdigest()
        assert channels["mode"] == "static"
        assert channels["base_url"] == "http://127.0.0.1:8080"
        assert "catalog.json" in channels["channels"][1]["artifacts"]
        agent = next(item for item in channels["channels"] if item["id"] == "agent")
        shard_output = next(item for item in agent["outputs"] if item.get("mount") == "chirp")
        assert shard_output["url"].endswith("/catalog/mounts/chirp.json")
        assert shard_output["fingerprint"]
        assert "catalog/mounts/chirp.json" in channels["channels"][1]["artifacts"]
        routes = json.loads((out / "routes.json").read_text(encoding="utf-8"))
        assert routes["schema_version"] == 1
        assert routes["route_count"] >= 40
        home = (out / "index.html").read_text(encoding="utf-8")
        assert "Home" in home
        assert 'id="page-root"' in home

        # Same-size damage must not become the next build's trusted fingerprint.
        index = out / "llms.txt"
        original = index.read_bytes()
        index.write_bytes(b"?" + original[1:])
        assets = [path for path in out.rglob("*.css") if path.is_file()]
        assert assets
        asset = assets[0]
        css = asset.read_bytes()
        asset.write_bytes(b"!" + css[1:])
        export_static_site(
            docs,
            StaticExportOptions(
                output_dir=out,
                base_path="",
                site_url="http://127.0.0.1:8080",
                include_index_txt=True,
                include_portal=False,
                include_search=False,
                incremental=True,
            ),
        )
        assert index.read_bytes() == original
        assert asset.read_bytes() == css
        fresh = json.loads((out / "export.manifest.json").read_text())
        fingerprints = {item["path"]: item.get("fingerprint") for item in fresh["artifacts"]}
        assert fingerprints["llms.txt"] == hashes["llms.txt"]
        assert (
            fingerprints[asset.relative_to(out).as_posix()]
            == "sha256:" + hashlib.sha256(css).hexdigest()
        )

        pages_out = tmp_path / "pages-public"
        export_static_site(
            docs,
            StaticExportOptions(
                output_dir=pages_out,
                base_path="/chirp",
                site_url="https://example.github.io/chirp",
                include_index_txt=True,
                include_portal=False,
                include_search=False,
            ),
        )
        assert (pages_out / "robots.txt").read_text() == (
            "User-agent: *\nAllow: /\n\nSitemap: https://example.github.io/chirp/sitemap.xml\n"
        )
        page_html = (pages_out / "docs/hello/index.html").read_text(encoding="utf-8")
        assert "](/chirp/docs/v1.2/index.md)" in (pages_out / "llms/chirp.txt").read_text()
        page_markdown = (pages_out / "docs/hello/index.md").read_text(encoding="utf-8")
        assert "https://example.github.io/chirp/docs/hello/index.txt" in page_html
        assert "https://example.github.io/chirp/chirp/" not in page_html
        assert "[Self](/chirp/docs/hello/)" in page_markdown
        pages_channels = json.loads((pages_out / "channels.json").read_text(encoding="utf-8"))
        assert pages_channels["base_url"] == "https://example.github.io/chirp"
        assert "https://example.github.io/chirp/chirp/" not in json.dumps(pages_channels)
        prefixed = json.loads((pages_out / "export.manifest.json").read_text())
        index_record = next(item for item in prefixed["artifacts"] if item["path"] == "llms.txt")
        assert index_record["fingerprint"] == (
            "sha256:" + hashlib.sha256((pages_out / "llms.txt").read_bytes()).hexdigest()
        )
        assert index_record["fingerprint"] != hashes["llms.txt"]


@pytest.mark.slow
class TestFullStaticExportSmoke:
    def test_export_frozen_catalog(self, tmp_path: Path) -> None:
        if not (FROZEN_DIR / "catalog.json").is_file():
            pytest.skip("no frozen catalog")
        docs = DocsApp.from_paths(
            APP_ROOT / "docs.yaml",
            repo_root=REPO,
            autodoc=False,
            serve=ServeConfig(ServeMode.PREVIEW, FROZEN_DIR, True, False),
        )
        out = tmp_path / "public"
        result = export_static_site(
            docs,
            StaticExportOptions(
                output_dir=out,
                base_path="/furatena",
                site_url="https://example.github.io/furatena",
                include_index_txt=False,
                include_portal=True,
                include_search=True,
            ),
        )
        assert result.page_count >= max(160, len(docs.catalog.nodes))
        skin = out / "docs-theme" / "local" / "skin"
        for finish in ("valley", "gilded", "engraved"):
            for scene in ("day", "night"):
                assert (skin / f"{finish}-{scene}.svg").is_file()
        assert (skin / "ribbon.svg").is_file()
        home = (out / "index.html").read_text()
        for name in ("product.css", "stories.css"):
            assert (skin / name).is_file()
            assert f'href="/furatena/docs-theme/local/skin/{name}?v=' in home
        assert (skin / "explorer.css").is_file()
        assert (skin.parent / "js/catalog-explorer.js").is_file()
        reader = (out / "docs/get-started/quickstart/index.html").read_text()
        for page in (home, reader, (out / "404.html").read_text()):
            assert 'readerIndex:"/furatena/_search/v1.bin"' in page
        directory = json.loads(gzip.decompress((out / "_search/v1.bin").read_bytes()))
        records = json.loads((out / "search.json").read_bytes())["entries"]
        assert [row["url"] for row in directory["entries"]] == [r["url"] for r in records]
        assert all(
            urlsplit(row["url"]).path.startswith("/furatena/") for row in directory["entries"]
        )
        assert sum(count for _, count, _ in directory["parts"]) == len(records)
        release = json.loads((out / "docs-assets/release.json").read_text())["release"]
        assert release == docs.asset_release.identity
        assert f'<meta name="furatena:release" content="{release}">' in home
        assert f'<meta name="furatena:release" content="{release}">' in reader
        assert 'src="/furatena/docs-theme/local/js/fura-static-search.js?v=' in reader
        assert "skin/fonts.css?v=" in (skin.parent / "styles.css").read_text()
        assert "inter-400.woff2?v=" in (skin / "fonts.css").read_text()
        assert "ridge.svg?v=" in (skin / "stories.css").read_text()
        assert "catalog-explorer.js?v=" in (skin.parent / "js/docs-enhance.js").read_text()
        assert "mermaid.min.js?v=" in (skin.parent / "js/fura-mermaid.js").read_text()
        assert "fura-root" in reader.partition("<body ")[2].partition(">")[0]
        assert "fura-root" in home.partition("<body ")[2].partition(">")[0]
        assert 'href="/furatena/catalog.json"' in reader
        assert 'data-catalog-explorer="connections"' in reader
        assert 'data-catalog-explorer="passages"' in reader
        portal = (out / "portal/index.html").read_text()
        assert 'data-catalog-explorer="map"' in portal
        assert (out / "semantic.json").is_file()
        assert not (out / "semantic.tfidf").exists()
        for mark in ("ridge", "ridge-small-dark", "ridge-small-light"):
            assert (skin / f"{mark}.svg").is_file()
        assert (skin / "ridge.svg").read_bytes() == (
            APP_ROOT / "theme/assets/branding/mark.svg"
        ).read_bytes()
        for slug in ("platform", "product/editions", "use-cases/api-changes", "enterprise"):
            story = (out / slug / "index.html").read_text()
            assert "valley-study" in story
            assert 'href="/furatena/start/"' in story
            assert 'href="#example"' in story
            assert "fura-doc-tabs" in story
        assert (out / "index.html").is_file()
        assert (out / "api" / "index.html").is_file()
        assert (out / "search/index.html").is_file()
        assert (out / "sitemap.xml").is_file()
        html = (out / "index.html").read_text(encoding="utf-8")
        assert 'href="/furatena/docs/' in html
        assert "https://example.github.io/furatena/" in html


def test_frozen_rail_preserves_short_labels_across_incremental_exports(tmp_path: Path) -> None:
    from furatena.catalog.freeze import FreezeCatalogOptions, freeze_catalog

    config = tmp_path / "docs.yaml"
    content = tmp_path / "content"
    section = content / "docs" / "guides"
    section.mkdir(parents=True)
    write_minimal_docs_yaml(config)
    write_inline_mounts(config, content)
    (content / "_index.md").write_text("---\ntitle: Home\n---\nWelcome.\n")
    (section / "_index.md").write_text("---\ntitle: Guides\n---\nGuides.\n")
    (section / "intro.md").write_text("---\ntitle: Introduction\n---\nHello.\n")
    (section / "unpublished-reader-canary.md").write_text(
        "---\ntitle: Private reader canary\ndraft: true\nnav_title: Unpublished label\n---\nDraft canary.\n"
    )
    frozen = tmp_path / "frozen"
    public = tmp_path / "public"
    for label in ("Install", "Set up"):
        (section / "install.md").write_text(
            f"---\ntitle: Installing the package\nnav_title: {label}\n---\nInstructions.\n"
        )
        freeze_catalog(FreezeCatalogOptions(config, tmp_path, tmp_path, frozen, autodoc=False))
        assert (frozen / "semantic.tfidf").is_file()
        docs = DocsApp.from_paths(
            config,
            repo_root=tmp_path,
            autodoc=False,
            serve=ServeConfig(ServeMode.PREVIEW, frozen, True, False),
        )
        export_static_site(
            docs, StaticExportOptions(output_dir=public, frozen_dir=frozen, incremental=True)
        )
        sidebar = (
            (public / "docs/guides/intro/index.html")
            .read_text()
            .split('id="docs-sidebar"', 1)[1]
            .split("</aside>", 1)[0]
        )
        fragment = (public / "_nav/en/docs-guides/sidebar.html").read_text()
        assert f">{label}</span>" in sidebar and f">{label}</span>" in fragment
        assert "Installing the package" not in sidebar
        assert "Installing the package" in (public / "docs/guides/install/index.html").read_text()
        assert "Installing the package" in (public / "search.json").read_text()
        scope = frozen / "mounts/chirp/document-scope.json"
        assert "Unpublished label" not in scope.read_text()


class TestBodyMdFreeze:
    def test_frozen_catalog_restores_body_md(self) -> None:
        if not (FROZEN_DIR / "catalog.json").is_file():
            pytest.skip("no frozen catalog")
        import json

        from furatena.catalog.loader import DocCatalog

        graph = json.loads((FROZEN_DIR / "catalog.json").read_text(encoding="utf-8"))
        sample = next((page for page in graph.get("pages", []) if page.get("body_md")), None)
        if sample is None:
            pytest.skip("frozen catalog missing body_md — run fura build")
        mount = sample.get("mount") or "chirp"
        shard_dir = FROZEN_DIR / "mounts" / mount
        if not shard_dir.is_dir():
            pytest.skip("missing mount shard")
        catalog = DocCatalog.from_frozen(shard_dir, mount=mount)
        node = catalog.get_by_slug(sample["slug"])
        assert node is not None
        assert node.body_md.strip()


class TestIncrementalExport:
    def test_incremental_skips_unchanged_pages(self, tmp_path: Path) -> None:
        if not (FROZEN_DIR / "catalog.json").is_file():
            pytest.skip("no frozen catalog")
        from furatena.catalog.docs_app import DocsApp

        out = tmp_path / "public"
        docs = DocsApp.from_paths(
            APP_ROOT / "docs.yaml",
            repo_root=REPO,
            autodoc=False,
            serve=ServeConfig(ServeMode.PREVIEW, FROZEN_DIR, True, False),
        )
        first = export_static_site(
            docs,
            StaticExportOptions(
                output_dir=out,
                base_path="/chirp",
                frozen_dir=FROZEN_DIR,
                include_index_txt=False,
            ),
        )
        second = export_static_site(
            docs,
            StaticExportOptions(
                output_dir=out,
                base_path="/chirp",
                frozen_dir=FROZEN_DIR,
                include_index_txt=False,
                incremental=True,
            ),
        )
        assert first.page_count > 0
        assert second.page_count == 0
        assert second.skipped_count >= first.page_count


_EXPORT_ENV_KEYS = ("FURA_BASE_URL", "FURA_BASE_PATH", "FURA_STATIC")


def _export_env_values() -> dict[str, str | None]:
    return {key: os.environ.get(key) for key in _EXPORT_ENV_KEYS}


@pytest.mark.parametrize(
    "seeded",
    [
        {},
        {
            "FURA_BASE_URL": "https://seed.example",
            "FURA_BASE_PATH": "",
            "FURA_STATIC": "0",
        },
    ],
    ids=["absent", "seeded"],
)
@pytest.mark.parametrize("stage", ["fingerprint", "configuration"])
def test_export_static_site_restores_environment_after_setup_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    seeded: dict[str, str],
    stage: str,
) -> None:
    for key in _EXPORT_ENV_KEYS:
        if key in seeded:
            monkeypatch.setenv(key, seeded[key])
        else:
            monkeypatch.delenv(key, raising=False)
    original = _export_env_values()
    content = tmp_path / "content"
    content.mkdir()
    (content / "_index.md").write_text("---\ntitle: Home\n---\n# Home\n", encoding="utf-8")
    write_minimal_docs_yaml(tmp_path / "docs.yaml")
    write_inline_mounts(tmp_path / "docs.yaml", content)
    docs = DocsApp.from_paths(
        tmp_path / "docs.yaml",
        repo_root=tmp_path,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )

    def fail_fingerprint(*_args: object, **_kwargs: object) -> str:
        raise OSError("renderer fingerprint unavailable")

    with monkeypatch.context() as patch:
        if stage == "fingerprint":
            patch.setattr(
                "furatena.catalog.renderer_fingerprint.renderer_fingerprint", fail_fingerprint
            )
            expected = pytest.raises(OSError, match="renderer fingerprint unavailable")
            failing_path = "/failed"
        else:
            expected = pytest.raises(ValueError, match="null")
            failing_path = "/failed\x00path"
        with expected:
            export_static_site(
                docs,
                StaticExportOptions(
                    output_dir=tmp_path / "failed",
                    base_path=failing_path,
                    site_url="https://failed.example.invalid/failed",
                ),
            )
    assert _export_env_values() == original

    export_static_site(
        docs,
        StaticExportOptions(
            output_dir=tmp_path / "second",
            base_path="/second",
            site_url="https://success.example.invalid/second",
        ),
    )
    second = tmp_path / "second"
    exported = (second / "index.html").read_text(encoding="utf-8")
    assert 'href="/second/' in exported
    manifest = json.loads((second / "export.manifest.json").read_text(encoding="utf-8"))
    assert manifest["base_path"] == "/second"
    sitemap = (second / "sitemap.xml").read_text(encoding="utf-8")
    assert "<loc>https://success.example.invalid/second/sitemaps/chirp.xml</loc>" in sitemap
    assert _export_env_values() == original


def test_build_identity_covers_local_inputs_without_exposing_them(tmp_path: Path) -> None:
    from furatena.catalog.static_provenance import static_build_inputs

    app = tmp_path / "site"
    app.mkdir()
    (app / "docs.yaml").write_text("inventories: inventories.yaml\n")
    (app / "docs.yaml").write_text(
        "mounts:\n  - id: example\n    content_root: content\n    default: true\n"
    )
    (app / "inventories.yaml").write_text(
        "inventories:\n  - id: ext\n    format: sphinx-inventory\n    cache: cache/ext.inv\n"
    )
    (app / "config").mkdir()
    (app / "config/autodoc.yaml").write_text(
        "autodoc:\n  python:\n    source_dirs: [../src/example]\n"
    )
    paths = {
        "content/private.md": "sources",
        "../src/example/docs.py": "sources",
        "templates/layout.html": "configuration",
        "theme/site.css": "configuration",
        "data/glossary.yaml": "configuration",
        "../uv.lock": "dependencies",
        "cache/ext.inv": "inventories",
    }
    for name in paths:
        path = app / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("first")

    def capture():
        result = static_build_inputs(app, base_path="/docs", site_url="https://example.org")
        assert result is not None
        return result

    before = capture()
    assert "private.md" not in json.dumps(before)
    for name, category in paths.items():
        path = app / name
        stamp = path.stat().st_mtime_ns
        path.write_text("other")
        os.utime(path, ns=(stamp, stamp))
        current = capture()
        assert [key for key in before if before[key] != current[key]] == [category], name
        path.write_text("first")
    assert capture() == before


@pytest.mark.parametrize("broken", ["{", '{"page_count": 4055, "pages": []}'])
def test_incomplete_snapshot_cannot_replace_public_site(tmp_path: Path, broken: str) -> None:
    from furatena.catalog.exceptions import ExportError

    content = tmp_path / "content"
    content.mkdir()
    (content / "_index.md").write_text("---\ntitle: Home\n---\n# Published\n")
    write_minimal_docs_yaml(tmp_path / "docs.yaml")
    write_inline_mounts(tmp_path / "docs.yaml", content)
    public = tmp_path / "public"
    public.mkdir()
    (public / "index.html").write_text("last good release")
    frozen = tmp_path / "frozen"
    shard = frozen / "mounts/chirp"
    shard.mkdir(parents=True)
    (shard / "catalog.json").write_text(broken)
    docs = DocsApp.from_paths(
        tmp_path / "docs.yaml",
        repo_root=tmp_path,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, frozen, True, False),
    )
    options = StaticExportOptions(
        output_dir=public, frozen_dir=frozen, incremental=True, allow_lifecycle_errors=True
    )
    with pytest.raises(ExportError, match="frozen_load") as exc:
        export_static_site(docs, options)
    assert exc.value.mount == "chirp"
    assert (public / "index.html").read_text() == "last good release"
    assert not (public / "export.manifest.json").exists()
