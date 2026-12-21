"""Exercise project hosting through the same starter, freeze and export paths as CI."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from xml.etree import ElementTree

import pytest

from furatena.catalog.artifact_audit import audit_static_artifacts
from furatena.catalog.packaging import prefix_markdown_links
from furatena.catalog.paths import BROWSER_ASSETS
from furatena.catalog.sources.scanner import FilesystemScanner
from furatena.catalog.sources.types import MountSourceConfig
from furatena.cli.main import run_command


def _starter(tmp_path: Path) -> Path:
    root = tmp_path / "manual"
    run_command(["init", str(root), "--with-og-images", "--name", "Manual"])
    return root


def _export(root: Path, *args: str) -> Path:
    run_command(["--app-root", str(root), "build", *args])
    return root / "public"


def _assert_public_urls(public: Path, base: str, prefix: str) -> None:
    html = (public / "docs/get-started/index.html").read_text()
    assert f'rel="canonical" href="{base}/docs/get-started/"' in html
    assert f'property="og:url" content="{base}/docs/get-started/"' in html
    assert f'type="text/markdown" href="{base}/docs/get-started.md"' in html
    assert f'href="{prefix}/docs/guides/"' in html
    assert f"Sitemap: {base}/sitemap.xml\n" in (public / "robots.txt").read_text()
    assert json.loads((public / "channels.json").read_text())["base_url"] == base
    for sitemap in (public / "sitemap.xml", *(public / "sitemaps").glob("*.xml")):
        urls = ElementTree.parse(sitemap).findall(".//{*}loc")
        assert urls
        for loc in urls:
            assert loc.text and loc.text.startswith(base + "/")
            path = public / loc.text.removeprefix(base + "/")
            assert (path / "index.html" if loc.text.endswith("/") else path).is_file()


@pytest.mark.parametrize(
    ("url", "path", "expected"),
    [
        ("https://example.org", "", ""),
        ("https://example.org", "teams/docs/manual/", "/teams/docs/manual"),
        ("https://example.org/manual/", "/manual", "/manual"),
        ("https://example.org/manual/", None, "/manual"),
    ],
)
def test_public_urls(tmp_path: Path, url: str, path: str | None, expected: str) -> None:
    root = _starter(tmp_path)
    args = ["--base-url", url, "--full"]
    if path is not None:
        args.extend(["--base-path", path])
    public = _export(root, *args)
    _assert_public_urls(public, "https://example.org" + expected, expected)


def test_starter_uses_pages_url_and_incremental_relocation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _starter(tmp_path)
    workflow = (root / ".github/workflows/docs.yml").read_text()
    assert "GITHUB_REPOSITORY_OWNER" in workflow
    assert "vars.FURA_BASE_URL" in workflow
    monkeypatch.delenv("FURA_BASE_PATH", raising=False)
    monkeypatch.setenv("FURA_BASE_URL", "https://owner.github.io/manual")
    public = _export(root, "--full")
    _assert_public_urls(public, "https://owner.github.io/manual", "/manual")
    _export(root, "--incremental", "--base-url", "https://example.org/books/new")
    _assert_public_urls(public, "https://example.org/books/new", "/books/new")
    for name in ("search.json", "tools.json", "catalog/api-operations.json"):
        assert "owner.github.io" not in (public / name).read_text()


def test_section_links_preserve_suffix_in_html_and_markdown(tmp_path: Path) -> None:
    root = _starter(tmp_path)
    source = root / "content/docs/get-started.md"
    with source.open("a") as stream:
        stream.write(
            "\n[[docs/guides/_index|Guides]] and [[guides/_index.md?mode=a:b#guides|Jump]].\n"
        )
    public = _export(root, "--base-url", "https://example.org", "--base-path", "/teams/docs")
    html = (public / "docs/get-started/index.html").read_text()
    markdown = (public / "docs/get-started/index.md").read_text()
    for label, suffix in (("Guides", ""), ("Jump", "?mode=a:b#guides")):
        url = "/teams/docs/docs/guides/" + suffix
        assert f'href="{url}"' in html
        assert f"[{label}]({url})" in markdown
    assert "/guides/_index" not in html
    assert 'id="guides"' in (public / "docs/guides/index.html").read_text()


def test_incremental_preserves_only_deployable_assets(tmp_path: Path) -> None:
    root = _starter(tmp_path)
    (root / "theme/assets/branding/private.html").write_text("private template")
    manifest_path = Path("branding/site.webmanifest")
    (root / "theme/assets" / manifest_path).write_text(
        '{"icons":[{"src":"/docs-theme/branding/favicon.svg"},{"src":"favicon.svg"}]}'
    )
    args = ["--base-url", "https://example.org/manual"]
    public = _export(root, "--full", *args)
    assets = {
        p.relative_to(public) for p in public.rglob("*") if p.suffix in {".css", ".js", ".woff2"}
    }
    assert assets
    for warm in (False, True):
        if warm:
            (public / "docs-theme/local").mkdir(parents=True, exist_ok=True)
            (public / "docs-theme/local/AGENTS.md").write_text("stale")
            _export(root, "--incremental", *args)
        web = json.loads((public / "docs-theme" / manifest_path).read_text())
        version = hashlib.sha256(
            (public / "docs-theme/branding/favicon.svg").read_bytes()
        ).hexdigest()[:12]
        assert [icon["src"] for icon in web["icons"]] == [
            f"/manual/docs-theme/branding/favicon.svg?v={version}",
            f"favicon.svg?v={version}",
        ]
        manifest = json.loads((public / "export.manifest.json").read_text())
        files = {p.relative_to(public) for p in public.rglob("*") if p.is_file()}
        assert assets <= files
        assert not any(
            p.suffix in {".py", ".pyc"} or p.name == "AGENTS.md" or "__pycache__" in p.parts
            for p in files
        )
        documents = {
            p for p in files if p.suffix == ".html" and p.parts[0] in {"static", "docs-theme"}
        }
        frames = Path("docs-theme/local/examples")
        assert documents == {frames / "runner.html", frames / "oauth.html"}
        for document in documents:
            source = BROWSER_ASSETS / "examples" / document.name
            assert (public / document).read_bytes() == source.read_bytes()
        assert set(map(Path, manifest["paths"])) == files - {Path("export.manifest.json")}
        for artifact in manifest["artifacts"]:
            assert artifact["bytes"] == (public / artifact["path"]).stat().st_size

    marker = public / "docs-assets/release.json"
    previous = json.loads(marker.read_text())["release"]
    icon = root / "theme/assets/branding/favicon.svg"
    icon.write_text(icon.read_text().replace("<svg ", "<svg  ", 1))
    os.utime(icon, (1, 1))
    _export(root, "--incremental", "--frozen", str(root / "frozen"), *args)
    assert json.loads(marker.read_text())["release"] == previous
    _export(root, "--incremental", *args)
    current = json.loads(marker.read_text())["release"]
    assert current != previous
    html = (public / "docs/get-started/index.html").read_text()
    assert f'name="furatena:release" content="{current}"' in html
    assert f"favicon.svg?v={hashlib.sha256(icon.read_bytes()).hexdigest()[:12]}" in html


def test_already_scoped_markdown_and_network_paths() -> None:
    source = "[Guide](/chirp/docs/guide/?v=1#intro) [Home](/chirp#top) [CDN](//cdn.example/a)"
    assert prefix_markdown_links(source, "/chirp") == source
    assert prefix_markdown_links("[Guide](/chirp/docs/guide/)", "/teams/chirp") == (
        "[Guide](/teams/chirp/docs/guide/)"
    )


def test_audit_detects_escaped_manifest_icon(tmp_path: Path) -> None:
    (tmp_path / "site.webmanifest").write_text('{"icons":[{"src":"/images/icon.png"}]}')
    audit = audit_static_artifacts(tmp_path, base_path="/manual", site_url="https://example.org")
    assert [finding.code for finding in audit.findings] == ["escaped-base-path"]


def test_section_aliases_respect_mount_and_exact_routes(tmp_path: Path) -> None:
    (tmp_path / "page.md").write_text(
        "[[sdk:guide/_index?lang=en#intro|SDK]] [[guide/_index|Exact]] [[absent/_index|Unknown]]"
    )
    scanner = FilesystemScanner(MountSourceConfig())
    (resolved,) = scanner.resolve_wikilinks(
        scanner.scan(tmp_path),
        {"docs/guide": "/docs/guide/", "docs/guide/_index": "/literal/"},
        federated_slug_urls={"sdk:docs/guide": "/sdk/docs/guide/"},
    )
    assert resolved.body.strip() == (
        "[SDK](/sdk/docs/guide/?lang=en#intro) [Exact](/literal/) [Unknown](/docs/absent/_index/)"
    )


def test_project_and_section_with_the_same_name(tmp_path: Path) -> None:
    from furatena.catalog.preview_audit import main

    root = _starter(tmp_path)
    base = "https://example.org/docs"
    public = _export(root, "--base-url", base, "--full")
    _assert_public_urls(public, base, "/docs")
    paths = [page["url"] for page in json.loads((public / "catalog.json").read_text())["pages"]]
    assert paths.count("/docs/") == paths.count("/docs/docs/") == 1
    assert main([str(public), "--site-url", base]) == 0
    assert 'href="/docs/docs/get-started/"' in (public / "index.html").read_text()
    audit = audit_static_artifacts(public, base_path="/docs", site_url=base)
    assert audit.ok, [f.format() for f in audit.findings]


def test_local_search_matches_pinned_routes_after_translation_edit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from furatena.catalog import static_export

    root = _starter(tmp_path)
    config = root / "docs.yaml"
    config.write_text(
        config.read_text()
        + """
i18n:
  default_language: en
  languages:
    - {code: en, name: English}
    - {code: es, name: Español}
    - {code: fr, name: Français}
"""
    )
    page = root / "content/_locale/es/docs/get-started.md"
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text("---\ntitle: Hola\nlang: es\ntags: [inicio]\n---\n\nPrimera versión.\n")
    calls = []
    original = static_export._ExportClient.get

    async def capture(self, path, **kwargs):
        if path.endswith("/search.json"):
            calls.append(path)
        return await original(self, path, **kwargs)

    monkeypatch.setattr(static_export._ExportClient, "get", capture)
    base = ("--base-url", "https://example.org/manual")
    public = _export(root, "--incremental", *base)
    es = public / "es/search.json"
    assert "inicio" in json.loads(es.read_bytes())["facets"]["tags"]
    page.write_text(page.read_text().replace("inicio", "nuevo"))
    _export(root, "--incremental", *base)
    assert not calls
    indexes = {p: p.read_bytes() for p in [public / "search.json", es, public / "fr/search.json"]}
    assert "nuevo" in json.loads(indexes[es])["facets"]["tags"]
    assert b"inicio" not in indexes[es]
    _export(root, "--full", "--frozen", str(root / "frozen"), *base)
    assert "/es/search.json" in calls
    for path, data in indexes.items():
        assert path.read_bytes() == data


def test_export_hashes_cover_entire_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from furatena.catalog.static_export import _file_hashes

    monkeypatch.setenv("FURA_EXPORT_WORKERS", "2")
    expected = {}
    for number, size in enumerate([*range(256), 65535, 65536, 65537, 1048577]):
        data = b"x" * size
        name = f"{number}.txt"
        (tmp_path / name).write_bytes(data)
        expected[name] = "sha256:" + hashlib.sha256(data).hexdigest()
    assert _file_hashes(tmp_path, set(map(Path, expected))) == expected


def test_parallel_freeze_publishes_one_section_owner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from furatena.catalog.exceptions import CatalogLoadError
    from furatena.catalog.loader import DocCatalog

    monkeypatch.setenv("FURA_WORKERS", "4")
    root = _starter(tmp_path)
    leaf = root / "content/docs/setup.md"
    leaf.write_text("---\ntitle: Old leaf\n---\n" + "Ignored text. " * 2000)
    section = root / "content/docs/setup/_index.md"
    section.parent.mkdir()
    section.write_text("---\ntitle: Landing\nsection_root: true\n---\n" + "Selected text. " * 2000)
    public = _export(root, "--incremental", "--base-url", "https://example.org")
    shard = root / "frozen/mounts/docs"
    graph = json.loads((shard / "catalog.json").read_bytes())
    (owner,) = [p for p in graph["pages"] if p["slug"] == "docs/setup"]
    assert owner["source_path"] == "docs/setup/_index.md"
    assert owner["ast_path"].endswith(".json.gz")
    catalog = DocCatalog.from_frozen(shard, mount="docs")
    page = catalog.get("/docs/setup/")
    assert page is not None and page.title == "Landing"
    assert "Selected text." in catalog.body_html(page)
    html = (public / "docs/setup/index.html").read_text()
    assert "Selected text." in html and "Ignored text." not in html
    search = json.loads((public / "search.json").read_bytes())
    assert [e["title"] for e in search["entries"] if e["url"].endswith("/docs/setup/")] == [
        "Landing"
    ]

    graph["pages"].append(owner)
    graph["page_count"] = len(graph["pages"])
    (shard / "catalog.json").write_text(json.dumps(graph))
    with pytest.raises(CatalogLoadError, match="Multiple frozen pages"):
        DocCatalog.from_frozen(shard, mount="docs")


@pytest.mark.parametrize("collision", ["root", "ambiguous"])
def test_conflicting_filenames_preserve_previous_publication(
    tmp_path: Path, collision: str
) -> None:
    root = _starter(tmp_path)
    public = _export(root, "--incremental")
    files = [public / "export.manifest.json", root / "frozen/catalog.json", public / "index.html"]
    before = [p.read_bytes() for p in files]
    if collision == "root":
        (root / "content/index.md").write_text("---\ntitle: Another index\n---\nConflicting.")
        expected = "index.html"
    else:
        folder = root / "content/docs/get-started"
        folder.mkdir(exist_ok=True)
        (folder / "_index.md").write_text("---\ntitle: Another guide\n---\nConflicting.")
        expected = "get-started.md"
    result = run_command(["--app-root", str(root), "build", "--incremental"])
    assert result is not None and result.exit_code
    assert expected in result.summary
    retry = run_command(["--app-root", str(root), "build", "--incremental"])
    assert retry is not None and retry.exit_code and expected in retry.summary
    assert [p.read_bytes() for p in files] == before


def test_renderer_update_reprojects_frozen_downloads(tmp_path: Path) -> None:
    from unittest.mock import patch

    from furatena.catalog import static_export

    root = _starter(tmp_path)
    args = ("--base-path", "/manual", "--base-url", "https://example.org/manual")
    public = _export(root, "--full", *args)
    source = root / "frozen/llms-full.txt"
    frozen = source.read_bytes()
    original = (public / "llms-full.txt").read_text()

    # Same source files and origin, but a new Markdown publishing policy.
    def revised(body: str, base_path: str, *, routes: frozenset[str]) -> str:
        return prefix_markdown_links(body, base_path, routes=routes) + "\nUpdated rendering.\n"

    with (
        patch(
            "furatena.catalog.renderer_fingerprint.read_renderer_fingerprint",
            return_value="new-renderer",
        ),
        patch.object(static_export, "prefix_markdown_links", revised),
    ):
        _export(root, "--incremental", "--frozen", str(root / "frozen"), *args)
    assert source.read_bytes() == frozen
    assert (public / "llms-full.txt").read_text() == original + "\nUpdated rendering.\n"
