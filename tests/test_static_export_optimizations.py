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
from tests.support import write_inline_mounts


def _write_i18n_site(root: Path) -> Path:
    (root / "docs" / "guides").mkdir(parents=True)
    (root / "_locale" / "fa" / "docs" / "guides").mkdir(parents=True)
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
""".lstrip(),
        encoding="utf-8",
    )
    write_inline_mounts(docs_yaml, root)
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


def test_first_incremental_build_reuses_fresh_pages_and_repairs_damage(
    tmp_path: Path, capsys
) -> None:
    from furatena.cli.main import main

    site = tmp_path / "site"
    main(["init", str(site), "--name", "Reuse"])
    config = site / "docs.yaml"
    config.write_text(config.read_text().replace("og_images: false", "og_images: true"))
    capsys.readouterr()
    args = [
        "--app-root",
        str(site),
        "build",
        "--base-path",
        "/guide",
        "--base-url",
        "https://example.com/guide",
        "--json",
    ]

    def build(*extra: str) -> dict:
        main([*args, *extra])
        return json.loads(capsys.readouterr().out)["data"]

    first = build()
    public = site / "public"
    assets = site / "frozen/assets/manifest.json"
    identity = assets.read_bytes()
    assert json.loads(identity)["renderer_fingerprint"]
    page = public / "docs/get-started/index.html"
    original = page.read_bytes()
    assert first["page_count"] > 0
    from unittest.mock import patch

    from furatena.catalog import preview_audit, static_export

    # A clean build must verify output bytes without cloning the publication
    # tree, re-rendering HTML, or decoding social images a second time.
    with (
        patch("furatena.catalog.static_export._export_async", side_effect=AssertionError),
        patch("furatena.catalog.atomic_directory.shutil.copytree", side_effect=AssertionError),
    ):
        assert build("--incremental")["page_count"] == 0
        before = (public / "export.manifest.json").stat().st_ino
        assert build("--incremental")["sidecar_count"] == 0
        assert (public / "export.manifest.json").stat().st_ino == before
    assert assets.read_bytes() == identity
    assert page.read_bytes() == original
    manifest = json.loads((public / "export.manifest.json").read_bytes())
    assert manifest["page_count"] == first["page_count"]
    assert manifest["sync"]["reused_page_count"] == first["page_count"]
    assert manifest["sync"]["rendered_page_count"] == 0
    asset = public / "docs-theme/branding/favicon.svg"
    expected = asset.read_bytes()
    stamp = asset.stat()
    asset.write_bytes(b"?" + expected[1:])
    os.utime(asset, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    assert build("--incremental")["page_count"] == 0
    assert asset.read_bytes() == expected

    image = next((public / "og").glob("*.jpg"))
    original_image = image.read_bytes()
    image.write_bytes(b"?" + original_image[1:])
    obsolete = public / "obsolete.txt"
    obsolete.write_text("stale")
    with patch.object(static_export, "render_images", wraps=static_export.render_images) as cards:
        build("--incremental")
        cards.assert_called_once()
        assert cards.call_args.args[1] == ("jpg",)
    assert image.read_bytes() == original_image
    assert not obsolete.exists()

    page.write_bytes(b"?" + original[1:])
    md = public / "docs/get-started.md"
    old_md = md.read_bytes()
    md.write_bytes(b"?" + old_md[1:])
    with (
        patch.object(preview_audit, "check_social_image", side_effect=AssertionError),
        patch.object(static_export, "render_images", side_effect=AssertionError),
    ):
        # Restoring the original bytes also restores their verified previews.
        assert build("--incremental")["page_count"] == 1
    assert page.read_bytes()[0] == original[0]
    assert md.read_bytes() == old_md
    with (site / "content/docs/get-started.md").open("a") as handle:
        handle.write("\n\nNewly published paragraph.\n")
    with (
        patch.object(
            preview_audit, "check_social_image", wraps=preview_audit.check_social_image
        ) as checked,
        patch.object(
            static_export, "_source_digest", wraps=static_export._source_digest
        ) as digests,
    ):
        edited = build("--incremental")
        ids = [item.args[0].node_id for item in digests.call_args_list]
        assert ids and len(ids) == len(set(ids))
        assert 0 < checked.call_count < 2 * first["page_count"]
    assert 0 < edited["page_count"] < first["page_count"]
    assert "Newly published paragraph." in page.read_text()
    assert "Newly published paragraph." in md.read_text()


def test_reader_index_reuse_requires_intact_projection_and_source(tmp_path: Path) -> None:
    from furatena.catalog.static_export import (
        _file_fingerprint,
        _reader_index_fingerprint,
        _reuse_reader_index,
        _write_reader_index,
    )

    source = tmp_path / "search.json"
    original = json.dumps({"entries": [{"title": "One", "url": "/manual/one/"}]})
    source.write_text(original)
    files = _write_reader_index(tmp_path)
    hashes = {p.as_posix(): _file_fingerprint(tmp_path / p) for p in files | {Path("search.json")}}
    key = _reader_index_fingerprint(hashes, files)
    assert _reuse_reader_index(tmp_path, "") == set()
    assert _reuse_reader_index(tmp_path, key) == files
    source.write_text(original.replace("One", "Two"))
    assert not _reuse_reader_index(tmp_path, key)
    source.write_text(original)
    chunk = tmp_path / next(path for path in files if path.name != "v1.bin")
    data = chunk.read_bytes()
    chunk.write_bytes(b"?" + data[1:])
    assert not _reuse_reader_index(tmp_path, key)
    chunk.unlink()
    assert not _reuse_reader_index(tmp_path, key)
    chunk.write_bytes(data)
    assert _reuse_reader_index(tmp_path, key) == files


def test_local_catalog_reuse_verifies_frozen_bytes_and_source_paths(tmp_path: Path) -> None:
    from unittest.mock import patch

    from furatena.catalog.freeze import FreezeCatalogOptions, freeze_catalog

    site = tmp_path / "site"
    root = site / "content"
    (root / "first").mkdir(parents=True)
    (site / "docs.yaml").write_text(
        "site:\n  name: Reuse\ntheme:\n  id: furatena\nmounts:\n"
        "  - id: docs\n    default: true\n    content_root: content\n"
    )
    original = root / "first/leaf.md"
    original.write_text("---\ntitle: Leaf\n---\nOriginal body.")
    out = site / "frozen"
    options = FreezeCatalogOptions(
        app_root=site,
        repo_root=site,
        docs_config=site / "docs.yaml",
        output_dir=out,
        cache_local_catalog=True,
        allow_lifecycle_errors=True,
    )
    assert freeze_catalog(options).frozen_mounts == ("docs",)
    with patch("furatena.catalog.freeze._freeze_catalog_locked", side_effect=AssertionError):
        assert not freeze_catalog(options).frozen_mounts
    page = out / "mounts/docs/pages/first/leaf.html"
    body = page.read_bytes()
    page.write_bytes(b"?" + body[1:])
    assert freeze_catalog(options).frozen_mounts == ("docs",)
    assert page.read_bytes() == body
    (root / "next").mkdir()
    original.rename(root / "next/leaf.md")
    assert freeze_catalog(options).frozen_mounts == ("docs",)
    assert not page.exists()
    assert (out / "mounts/docs/pages/next/leaf.html").is_file()


def test_static_html_is_reproducible_without_live_request_nonces(tmp_path: Path) -> None:
    from furatena.cli.main import main

    site = tmp_path / "site"
    main(["init", str(site), "--name", "Reproducible"])
    with (site / "content/docs/get-started.md").open("a") as stream:
        stream.write('\n\n`nonce="authored-example"`\n')
    first, second = tmp_path / "one", tmp_path / "two"
    for out in (first, second):
        main(["--app-root", str(site), "build", "--full", str(out)])
    for page in first.rglob("*.html"):
        assert page.read_bytes() == (second / page.relative_to(first)).read_bytes()
    assert "authored-example" in (first / "docs/get-started/index.html").read_text()
    assert (
        json.loads((first / "export.manifest.json").read_bytes())["artifacts"]
        == json.loads((second / "export.manifest.json").read_bytes())["artifacts"]
    )


def test_bulk_catalog_bytes_match_compact_responses(tmp_path: Path) -> None:
    from furatena.catalog.export import compact_json
    from furatena.catalog.freeze import _write_bulk_json

    payload = {
        "version": 3,
        "pages": [{"title": 'Café "한글" 🚀', "lines": ["one\ntwo", None, True]}] * 3000,
        "empty": [],
        "nested": {"key": {"child": []}},
        'label"quoted': (1.25, "العربية"),
    }
    output = tmp_path / "catalog.json"
    _write_bulk_json(output, payload)
    assert output.read_bytes() == compact_json(payload).encode()
    _write_bulk_json(output, {})
    assert output.read_bytes() == b"{}\n"


def test_single_paragraph_matches_full_build_and_respects_structural_changes(
    tmp_path: Path,
) -> None:
    from unittest.mock import patch

    from furatena.catalog import freeze
    from furatena.cli.main import main

    site = tmp_path / "site"
    main(["init", str(site), "--name", "Body edits"])
    source = site / "content/docs/leaf.md"
    original = "---\ntitle: Leaf\ndescription: Example\n---\n\n## Test\n\nFirst version.\n"
    source.write_text(original)
    # Datadog has multiple guides with identical bodies but distinct summaries.
    # The unique complete record must be enough to avoid a whole-site rebuild.
    twin = source.with_name("twin.md")
    twin.write_text(original.replace("description: Example", "description: Another"))
    args = [
        "--app-root",
        str(site),
        "build",
        "--base-path",
        "/docs-site",
        "--base-url",
        "https://example.org/docs-site",
    ]
    main([*args, "--full"])

    def snapshot() -> dict[str, bytes]:
        # These two files describe the *previous* generation as well.
        return {
            p.relative_to(site).as_posix(): p.read_bytes()
            for root in (site / "public", site / "frozen")
            for p in root.rglob("*")
            if p.is_file()
            and p.name not in {"freeze.manifest.json", "registry.json", "export.manifest.json"}
        }

    for text in (
        original.replace("First version.", ("Changed paragraph. " * 600).rstrip()),
        original,
    ):
        source.write_text(text)
        with (
            patch.object(freeze, "_freeze_shard", side_effect=AssertionError),
            patch.object(freeze, "_write_frozen_page", wraps=freeze._write_frozen_page) as write,
        ):
            main([*args, "--incremental"])
        assert [call.kwargs["slug_path"] for call in write.call_args_list] == ["docs/leaf"]
        incremental = snapshot()
        assert ("Changed paragraph" in (site / "public/docs/leaf/index.html").read_text()) == (
            text != original
        )
        main([*args, "--full"])
        full = snapshot()
        assert not [
            p for p in full.keys() | incremental.keys() if full.get(p) != incremental.get(p)
        ]

    for text in (original.replace("## Test", "## Renamed"), original.replace("Leaf", "New title")):
        source.write_text(text)
        with patch.object(freeze, "_freeze_shard", wraps=freeze._freeze_shard) as complete:
            main([*args, "--incremental"])
        complete.assert_called_once()

    # If even the header is identical, never guess which record to splice.
    source.write_text(original)
    twin.write_text(original)
    main([*args, "--full"])
    source.write_text(original.replace("First version.", "Only on the leaf."))
    with patch.object(freeze, "_freeze_shard", wraps=freeze._freeze_shard) as complete:
        main([*args, "--incremental"])
        complete.assert_called_once()
    corpus = (site / "public/llms-full.txt").read_text()
    assert corpus.count("Only on the leaf.") == 1
    assert corpus.count("First version.") == 1


def test_paragraph_edit_rebuilds_includes_and_rejects_damaged_cache(tmp_path: Path) -> None:
    from unittest.mock import patch

    from furatena.catalog import freeze
    from furatena.cli.main import main

    site = tmp_path / "site"
    main(["init", str(site), "--name", "Dependencies"])
    source = site / "content/docs/leaf.md"
    source.write_text("---\ntitle: Leaf\n---\n\nOriginal sentence.\n")
    outer = source.with_name("outer.md")
    outer.write_text("---\ntitle: Outer\n---\n\n:::{include} leaf.md\n:::\n")
    args = ["--app-root", str(site), "build"]
    main([*args, "--full"])
    source.write_text(source.read_text().replace("Original", "Replacement"))
    with patch.object(freeze, "_freeze_shard", wraps=freeze._freeze_shard) as complete:
        main([*args, "--incremental"])
    complete.assert_called_once()
    assert "Replacement sentence" in (site / "public/docs/outer/index.html").read_text()

    outer.write_text("---\ntitle: Outer\n---\n\nIndependent page.\n")
    main([*args, "--full"])
    sibling = site / "frozen/mounts/docs/pages/docs/outer.html"
    sibling.write_text("corrupt")
    source.write_text(source.read_text().replace("Replacement", "Edited"))
    with patch.object(freeze, "_freeze_shard", wraps=freeze._freeze_shard) as complete:
        main([*args, "--incremental"])
    complete.assert_called_once()
    assert "Independent page" in sibling.read_text()


def test_publication_rotates_verified_staging_only_for_independent_edits(tmp_path: Path) -> None:
    from unittest.mock import patch

    from furatena.catalog import static_export
    from furatena.catalog.atomic_directory import AtomicDirectoryTransaction
    from furatena.cli.main import main

    site = tmp_path / "site"
    main(["init", str(site), "--name", "Rotate"])
    config = site / "docs.yaml"
    config.write_text(config.read_text().replace("og_images: false", "og_images: true"))
    args = ["--app-root", str(site), "build", "--base-url", "https://example.org"]
    first = site / "content/docs/one.md"
    second = site / "content/docs/two.md"
    first.write_text("---\ntitle: One\n---\n\nInitial entry.\n")
    second.write_text("---\ntitle: Two\n---\n\nSecond entry.\n")
    (site / "content/docs/chart.md").write_text(
        "---\ntitle: Chart\n---\n\n```mermaid\ngraph TD\n  A --> B\n```\n"
    )
    public = site / "public"
    slot = site / ".docs-cache/export-stage"
    main([*args, "--full"])
    copied = []
    original = AtomicDirectoryTransaction._seed

    def observe(transaction: AtomicDirectoryTransaction) -> None:
        if transaction.operation == "export":
            copied.append(transaction.target)
        original(transaction)

    with patch.object(AtomicDirectoryTransaction, "_seed", observe):
        first.write_text(first.read_text().replace("Initial", "Revised"))
        with patch.object(
            static_export, "detect_html_features", wraps=static_export.detect_html_features
        ) as detect:
            main([*args, "--incremental"])
            assert detect.call_count == 1
        assert copied == [public.resolve()]
        assert (public / "og").is_dir()
        assert "Initial entry" in (slot / "docs/one/index.html").read_text()
        second.write_text(second.read_text().replace("Second", "Another"))
        with (
            patch.object(static_export, "_write_card", side_effect=AssertionError),
            patch.object(
                static_export, "detect_html_features", wraps=static_export.detect_html_features
            ) as detect,
        ):
            main([*args, "--incremental"])
            assert detect.call_count == 2
        assert (public / "docs-vendor/mermaid.min.js").is_file()
        assert copied == [public.resolve()]
        assert "Revised entry" in (public / "docs/one/index.html").read_text()
        assert "Another entry" in (public / "docs/two/index.html").read_text()
        assert "Second entry" in (slot / "docs/two/index.html").read_text()

        # Matching bytes cannot make a hard link safe for in-place writes.
        outside = tmp_path / "outside.html"
        outside.hardlink_to(slot / "docs/one/index.html")
        first.write_text(first.read_text().replace("Revised", "Third"))
        main([*args, "--incremental"])
        assert len(copied) == 2
        assert "Revised entry" in outside.read_text()
        assert "Third entry" in (public / "docs/one/index.html").read_text()

        (slot / "docs/two/index.html").write_text("corrupt")
        second.write_text(second.read_text().replace("Another", "Fourth"))
        main([*args, "--incremental"])
        assert len(copied) == 3
        assert "Fourth entry" in (public / "docs/two/index.html").read_text()

        first.write_text(first.read_text().replace("title: One", "title: Renamed"))
        main([*args, "--incremental"])
        assert not slot.exists()
        assert len(copied) == 4
        assert "Renamed" in (public / "docs/two/index.html").read_text()


def test_failed_recycled_export_leaves_previous_site_intact(tmp_path: Path) -> None:
    from unittest.mock import patch

    import pytest

    from furatena.cli.main import main

    site = tmp_path / "site"
    main(["init", str(site), "--name", "Rollback"])
    args = ["--app-root", str(site), "build", "--incremental"]
    source = site / "content/docs/leaf.md"
    source.write_text("---\ntitle: Leaf\n---\n\nFirst edit.\n")
    main(args)
    source.write_text(source.read_text().replace("First", "Second"))
    main(args)
    live = site / "public"

    def snapshot() -> dict[Path, bytes]:
        return {p.relative_to(live): p.read_bytes() for p in live.rglob("*") if p.is_file()}

    before = snapshot()
    source.write_text(source.read_text().replace("Second", "Third"))

    async def fail(app, options, *, verified):
        assert verified is not None
        (options.output_dir / "docs/leaf/index.html").write_text("unfinished")
        raise RuntimeError("Simulated failure during a recycled incremental site export.")

    with (
        patch("furatena.catalog.static_export._export_async", fail),
        pytest.raises(RuntimeError, match="Simulated failure"),
    ):
        main(args)
    assert snapshot() == before
    assert not list(site.glob(".public.export.pending.*"))
    main(args)
    assert "Third edit." in (live / "docs/leaf/index.html").read_text()
    result = snapshot()
    main([*args[:-1], "--full"])
    expected = snapshot()
    for files in (result, expected):
        files.pop(Path("export.manifest.json"))
    assert result.keys() == expected.keys()
    assert not [path for path in result if result[path] != expected[path]]


def test_local_edit_reuses_only_the_published_shard(tmp_path: Path) -> None:
    from collections import Counter
    from unittest.mock import patch

    from furatena.catalog import loader
    from furatena.cli.main import main

    site = tmp_path / "site"
    main(["init", str(site), "--name", "Reuse"])
    source = site / "content/docs/leaf.md"
    source.write_text("---\ntitle: Leaf\n---\n\nFirst version.\n")
    args = ["--app-root", str(site), "build"]
    main([*args, "--full"])
    shard = site / "frozen/mounts/docs"
    graph = shard / "catalog.json"
    paths = [
        row["ast_path"] for row in json.loads(graph.read_bytes())["pages"] if row.get("ast_path")
    ]
    assert len(paths) > 1
    source.write_text(source.read_text().replace("First", "Second"))
    with patch.object(loader, "read_sidecar", wraps=loader.read_sidecar) as read:
        main([*args, "--incremental"])
        counts = Counter(call.args[1] for call in read.call_args_list)
        assert counts == Counter([*paths, next(path for path in paths if "leaf" in path)])
    assert loader._FROZEN_PAGES.get() is None
    page = site / "public/docs/leaf/index.html"
    assert "Second version." in page.read_text()

    load = DocsApp.from_paths

    def swap(*args, **kwargs):
        # Equal size and mtime are insufficient to identify the generation.
        stamp = graph.stat()
        other = graph.with_suffix(".new")
        other.write_bytes(graph.read_bytes())
        os.utime(other, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        other.replace(graph)
        return load(*args, **kwargs)

    source.write_text(source.read_text().replace("Second", "Third"))
    with (
        patch.object(DocsApp, "from_paths", side_effect=swap),
        patch.object(loader, "read_sidecar", wraps=loader.read_sidecar) as read,
    ):
        main([*args, "--incremental"])
        assert Counter(call.args[1] for call in read.call_args_list) == Counter(paths * 2)
    assert "Third version." in page.read_text()
    assert loader._FROZEN_PAGES.get() is None


def test_local_policy_scan_rejects_inputs_changed_during_export(tmp_path: Path) -> None:
    from unittest.mock import patch

    import pytest

    from furatena.catalog import lifecycle, static_export
    from furatena.cli.main import main

    site = tmp_path / "site"
    main(["init", str(site), "--name", "Policy"])
    args = ["--app-root", str(site), "build", "--incremental"]
    source = site / "content/docs/leaf.md"
    source.write_text("---\ntitle: Leaf\n---\n\nFirst version.\n")
    with patch.object(
        lifecycle, "_collect_lifecycle_records", wraps=lifecycle._collect_lifecycle_records
    ) as survey:
        main(args)
        survey.assert_called_once()
        survey.reset_mock()
        main(args)
        survey.assert_called_once()

    live = site / "public/docs/leaf/index.html"
    original = live.read_bytes()
    write = static_export._write_hosting_files

    def change_visibility(*args, **kwargs):
        write(*args, **kwargs)
        source.write_text(source.read_text().replace("title:", "draft: true\ntitle:"))

    source.write_text(source.read_text().replace("First", "Second"))
    with (
        patch.object(static_export, "_write_hosting_files", change_visibility),
        pytest.raises(SystemExit),
    ):
        main(args)
    assert live.read_bytes() == original
    main(args)
    assert not live.exists()


def test_large_backlink_list_keeps_project_prefix_with_and_without_js(tmp_path: Path) -> None:
    cfg = _write_i18n_site(tmp_path)
    for i in range(51):
        (tmp_path / "docs" / f"source-{i}.md").write_text(
            f"---\ntitle: Source {i}\n---\n\n[Intro](/docs/guides/intro/)\n"
        )
    out = tmp_path / "public"
    app = DocsApp(load_docs_config(cfg), repo_root=tmp_path)
    export_static_site(app, StaticExportOptions(output_dir=out, base_path="/project"))

    page = (out / "docs/guides/intro/index.html").read_text()
    path = "_backlinks/en/docs/guides/intro/index.html"
    assert f'href="/project/{path}"' in page
    assert f'data-fura-backlinks-src="/project/{path}"' in page
    fragment = (out / path).read_text()
    assert "data-fura-backlinks-list" in fragment
    assert 'href="/project/docs/guides/intro/"' in fragment
    for i in range(51):
        assert f'href="/project/docs/source-{i}/"' in fragment


def test_batched_export_separates_request_contexts_and_reuses_loops() -> None:
    from concurrent.futures import ThreadPoolExecutor
    from contextvars import ContextVar

    from furatena.catalog.static_export import _render_batches

    state = ContextVar("state", default=-1)
    state.set(500)

    async def render(i: int):
        assert state.get() == 500
        state.set(i)
        await asyncio.sleep(0)
        return state.get(), asyncio.get_running_loop()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(_render_batches(pool, render, range(96), 2))
    assert [i for i, _ in results] == list(range(96))
    loops = {loop for _, loop in results}
    assert len(loops) < len(results)
    assert all(loop.is_closed() for loop in loops)
    assert state.get() == 500


def test_exported_assets_are_independent_even_when_cloning_is_unavailable(tmp_path: Path) -> None:
    from unittest.mock import patch

    from furatena.catalog import atomic_directory

    source = tmp_path / "source"
    source.write_bytes(b"original")
    clone = tmp_path / "clone"
    atomic_directory.copy_asset(source, clone)
    clone.write_bytes(b"updated")
    assert source.read_bytes() == b"original"

    fallback = tmp_path / "fallback"
    with (
        patch.object(atomic_directory.sys, "platform", "darwin"),
        patch.object(atomic_directory, "_clone_path", side_effect=OSError) as attempt,
    ):
        atomic_directory.copy_asset(source, fallback)
        attempt.assert_called_once_with(source, fallback)
    source.write_bytes(b"changed")
    assert fallback.read_bytes() == b"original"
    atomic_directory.copy_asset(source, clone)
    assert clone.read_bytes() == b"changed"


def test_body_edits_reuse_only_verified_unchanged_locales(tmp_path: Path) -> None:
    from unittest.mock import patch

    from furatena.catalog import static_export
    from furatena.cli.main import main

    site = tmp_path / "site"
    site.mkdir()
    (site / "docs.yaml").write_text("""\
site:
  name: Localized test
theme:
  use: vanilla
  id: furatena
mounts:
  - id: docs
    label: Docs
    content_root: content
    default: true
i18n:
  default_language: en
  languages:
    - {code: en, name: English}
    - {code: fr, name: French}
""")
    en = site / "content/docs/start.md"
    fr = site / "content/_locale/fr/docs/start.md"
    for file, lang in ((en, "en"), (fr, "fr")):
        file.parent.mkdir(parents=True)
        (file.parents[1] / "_index.md").write_text(
            f"---\ntitle: Home {lang}\nlang: {lang}\n---\n\nWelcome.\n"
        )
        file.write_text(
            f"---\ntitle: Start {lang}\nlang: {lang}\ntranslation_key: docs/start\ndescription: Intro\n---\n\nFirst {lang} paragraph.\n"
        )
    args = ["--app-root", str(site), "build", "--base-path", "/manual"]
    main([*args, "--full"])
    files = [site / "public/fr" / name for name in ("catalog.json", "search.json")]
    initial = [p.read_bytes() for p in files]
    original_get = static_export._ExportClient.get

    async def guard(self, url_path, *args, **kwargs):
        assert url_path not in {"/fr/catalog.json", "/fr/search.json"}
        return await original_get(self, url_path, *args, **kwargs)

    en.write_text(en.read_text().replace("First", "Changed"))
    with patch.object(static_export._ExportClient, "get", guard):
        main([*args, "--incremental"])
    assert [p.read_bytes() for p in files] == initial
    fr.write_text(fr.read_text().replace("First", "Nouveau"))
    main([*args, "--incremental"])
    translated = [p.read_bytes() for p in files]
    assert all(b"Nouveau" in body for body in translated)
    # The reusable staging tree may be one publication behind. Preserve
    # the intermediate French change after a new English change.
    en.write_text(en.read_text().replace("Changed", "Again"))
    main([*args, "--incremental"])
    assert [p.read_bytes() for p in files] == translated
    main([*args, "--full"])
    assert [p.read_bytes() for p in files] == translated
    files[0].write_bytes(b"damaged")
    en.write_text(en.read_text().replace("Again", "Last"))
    main([*args, "--incremental"])
    assert [p.read_bytes() for p in files] == translated
    fr.write_text(fr.read_text().replace("title: Start fr", "title: Different"))
    main([*args, "--incremental"])
    assert all(b"Different" in p.read_bytes() for p in files)


def test_parallel_freeze_preserves_scores_and_aborts_failed_worker(tmp_path: Path) -> None:
    from dataclasses import replace
    from unittest.mock import patch

    import pytest

    from furatena.catalog import freeze
    from furatena.cli.main import main

    site = tmp_path / "docs-site"
    main(["init", str(site), "--name", "Parallel catalog"])
    options = freeze.FreezeCatalogOptions(
        app_root=site,
        repo_root=site,
        docs_config=site / "docs.yaml",
        output_dir=site / "frozen",
        full_rebuild=True,
        workers=1,
    )

    def projection() -> dict[str, bytes]:
        return {
            name: (options.output_dir / name).read_bytes()
            for name in ("semantic.json", "semantic.tfidf", "search.json", "catalog.json")
        }

    freeze.freeze_catalog(options)
    initial = projection()
    parallel = replace(options, workers=2)
    freeze.freeze_catalog(parallel)
    assert projection() == initial
    (site / "content/docs/change.md").write_text("---\ntitle: Change\n---\n\nDo not publish.")
    with (
        patch.object(freeze, "_write_semantic", side_effect=OSError("scoring failed")),
        pytest.raises(OSError, match="scoring failed"),
    ):
        freeze.freeze_catalog(parallel)
    assert projection() == initial
