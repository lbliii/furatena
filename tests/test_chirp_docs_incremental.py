"""Wave 12 tests for AST persistence and incremental invalidation."""

from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

REPO = Path(__file__).resolve().parents[1]
APP_ROOT = REPO / "app"

sys.path.insert(0, str(REPO / "src"))

from furatena.catalog.ast_store import document_from_json, document_to_json
from furatena.catalog.export import catalog_graph
from furatena.catalog.incremental import (
    htmx_swap_hints,
    invalidation_regions,
    is_partial_reload,
    needs_graph_rebuild,
)
from furatena.catalog.loader import DocCatalog
from furatena.catalog.render import DocsRenderer


class TestIncrementalInvalidation:
    def test_heading_change_invalidates_toc_not_graph_only(self) -> None:
        renderer = DocsRenderer()
        old_doc, _ = renderer.parse("# Title\n\nBody.\n")
        new_doc, _ = renderer.parse("# Title\n\n## Section\n\nBody.\n")
        regions = invalidation_regions(old_doc, new_doc)
        assert "toc" in regions
        assert "body" in regions
        assert htmx_swap_hints(regions) == ("toc-panel", "page-root")

    def test_partial_reload_detects_selective_hints(self) -> None:
        assert is_partial_reload(("toc-panel",))
        assert is_partial_reload(("page-root", "toc-panel"))
        assert not is_partial_reload(("page-root", "toc-panel", "head-meta", "docs-sidebar"))

    def test_identical_documents_invalidate_nothing(self) -> None:
        renderer = DocsRenderer()
        doc, _ = renderer.parse("# Same\n\nUnchanged.\n")
        assert invalidation_regions(doc, doc) == frozenset()
        assert not needs_graph_rebuild(frozenset())

    def test_new_page_invalidates_everything(self) -> None:
        renderer = DocsRenderer()
        doc, _ = renderer.parse("# New\n\n[Link](/docs/foo/).\n")
        regions = invalidation_regions(None, doc)
        assert "graph" in regions
        assert needs_graph_rebuild(regions)

    def test_link_change_invalidates_graph(self) -> None:
        renderer = DocsRenderer()
        old_doc, _ = renderer.parse("# Page\n\nStatic body.\n")
        new_doc, _ = renderer.parse("# Page\n\nSee [Docs](/docs/foo/).\n")
        regions = invalidation_regions(old_doc, new_doc)
        assert "graph" in regions
        assert needs_graph_rebuild(regions)

    def test_ast_json_round_trip(self) -> None:
        renderer = DocsRenderer()
        doc, _ = renderer.parse("# Hello\n\nWorld.\n")
        restored = document_from_json(document_to_json(doc))
        assert invalidation_regions(doc, restored) == frozenset()


class TestIncrementalReindex:
    def test_body_only_edit_skips_graph_rebuild(self, tmp_path: Path) -> None:
        content = tmp_path / "content"
        docs = content / "docs"
        docs.mkdir(parents=True)
        page = docs / "page.md"
        page.write_text("---\ntitle: Page\n---\n# Page\n\nHello.\n", encoding="utf-8")

        catalog = DocCatalog(content, autodoc=False, autodoc_config=None, auto_reload=True)
        first_backlinks = dict(catalog._backlinks)

        page.write_text("---\ntitle: Page\n---\n# Page\n\nHello world.\n", encoding="utf-8")
        with patch.object(catalog, "_finalize_graph", wraps=catalog._finalize_graph) as rebuild:
            catalog._reindex_paths({page})

        assert catalog.get_by_slug("docs/page") is not None
        rebuild.assert_not_called()
        assert "graph" not in catalog.invalidation_regions_for("docs/page")
        assert "nav" not in catalog.invalidation_regions_for("docs/page")
        assert catalog._backlinks == first_backlinks
        hints = catalog.invalidation_hints("docs/page")
        assert "page-root" in hints

    def test_frontmatter_edit_reports_metadata_and_nav_work(self, tmp_path: Path) -> None:
        content = tmp_path / "content"
        docs = content / "docs"
        docs.mkdir(parents=True)
        page = docs / "page.md"
        page.write_text("---\ntitle: Page\n---\n# Body heading\n\nHello.\n", encoding="utf-8")
        catalog = DocCatalog(content, autodoc=False, autodoc_config=None, auto_reload=True)

        page.write_text(
            "---\ntitle: Renamed page\n---\n# Body heading\n\nHello.\n",
            encoding="utf-8",
        )
        with patch.object(catalog, "_finalize_graph", wraps=catalog._finalize_graph) as rebuild:
            catalog._reindex_paths({page})

        assert catalog.invalidation_regions_for("docs/page") == frozenset({"meta", "nav"})
        assert catalog.invalidation_hints("docs/page") == ("head-meta", "docs-sidebar")
        rebuild.assert_called_once_with()

    def test_link_edit_reports_graph_work_and_rebuilds_once(self, tmp_path: Path) -> None:
        content = tmp_path / "content"
        docs = content / "docs"
        docs.mkdir(parents=True)
        page = docs / "page.md"
        page.write_text("---\ntitle: Page\n---\n# Page\n\nHello.\n", encoding="utf-8")
        catalog = DocCatalog(content, autodoc=False, autodoc_config=None, auto_reload=True)

        page.write_text(
            "---\ntitle: Page\n---\n# Page\n\nSee [target](/docs/target/).\n",
            encoding="utf-8",
        )
        with patch.object(catalog, "_finalize_graph", wraps=catalog._finalize_graph) as rebuild:
            catalog._reindex_paths({page})

        regions = catalog.invalidation_regions_for("docs/page")
        assert "graph" in regions
        assert "body" in regions
        rebuild.assert_called_once_with()
        hints = catalog.invalidation_hints("docs/page")
        assert "page-root" in hints

    def test_heading_edit_rebuilds_toc_hints(self, tmp_path: Path) -> None:
        content = tmp_path / "content"
        docs = content / "docs"
        docs.mkdir(parents=True)
        page = docs / "page.md"
        page.write_text("---\ntitle: Page\n---\n# Page\n\nHello.\n", encoding="utf-8")

        catalog = DocCatalog(content, autodoc=False, autodoc_config=None, auto_reload=True)
        page.write_text(
            "---\ntitle: Page\n---\n# Page\n\n## Section\n\nHello.\n",
            encoding="utf-8",
        )
        catalog._reindex_paths({page})

        hints = catalog.invalidation_hints("docs/page")
        assert "toc-panel" in hints
        assert "page-root" in hints

    def test_freeze_exports_ast_sidecar(self, tmp_path: Path) -> None:
        content = tmp_path / "content"
        docs = content / "docs"
        docs.mkdir(parents=True)
        page = docs / "hello.md"
        page.write_text("---\ntitle: Hello\n---\n# Hello\n\nBody.\n", encoding="utf-8")

        catalog = DocCatalog(content, autodoc=False, autodoc_config=None)
        node = catalog.get_by_slug("docs/hello")
        assert node is not None
        assert node.ast_json

        frozen = tmp_path / "frozen"
        pages = frozen / "pages"
        pages.mkdir(parents=True)
        ast_dir = frozen / "ast"
        ast_dir.mkdir(parents=True)
        graph = catalog_graph(catalog)
        (frozen / "catalog.json").write_text(json.dumps(graph), encoding="utf-8")
        (pages / "docs").mkdir(parents=True)
        (pages / "docs/hello.html").write_text("<p>Body.</p>", encoding="utf-8")
        (ast_dir / "docs").mkdir(parents=True)
        (ast_dir / "docs/hello.json").write_text(node.ast_json, encoding="utf-8")

        cold = DocCatalog.from_frozen(frozen, content_root=content, lazy_html=True)
        cold_node = cold.get_by_slug("docs/hello")
        assert cold_node is not None
        assert cold_node.ast_json == node.ast_json
        assert "docs/hello" in cold._ast_documents


def test_configured_edit_matches_clean_parse() -> None:
    renderer = DocsRenderer()
    original = "# Title\n\nPlain text.\n\nFollowing.\n"
    previous, _ = renderer.parse(original)
    for edit in ("~~old~~", "```python\nprint(1)", "A longer\nparagraph."):
        source = original.replace("Plain text.", edit)
        result = renderer.parse_incremental(source, previous, previous_source=original)
        assert result == renderer.parse(source)


def test_refresh_tracks_fence_undo_and_nested_includes(tmp_path: Path) -> None:
    target = tmp_path / "target.md"
    parent = tmp_path / "parent.md"
    outer = tmp_path / "outer.md"
    outer.write_text("# Outer\n\n:::{include} parent.md\n:::\n")
    parent.write_text("# Parent\n\n:::{include} target.md\n:::\n")
    original = "---\ntitle: Target\n---\n# Target\n\n```python\nfirst()\n```\n"
    target.write_text(original)
    catalog = DocCatalog(tmp_path, autodoc=False, autodoc_config=None, auto_reload=True)
    for label in ("other", "first", "other"):
        target.write_text(original.replace("first", label))
        assert catalog.refresh_if_stale()
        fresh = DocCatalog(tmp_path, autodoc=False, autodoc_config=None)
        for slug in ("target", "parent", "outer"):
            updated = catalog.get_by_slug(slug)
            expected = fresh.get_by_slug(slug)
            assert updated and expected
            assert label in updated.body_html
            assert updated.body_html == expected.body_html
            assert updated.ast_json == expected.ast_json
            assert updated.content_ir == expected.content_ir
            assert "page-root" in catalog.invalidation_hints(slug)
            catalog.clear_invalidation_hints(slug)


def test_retargeting_a_link_refreshes_both_backlink_readers(tmp_path: Path) -> None:
    for name in ("before", "after"):
        (tmp_path / f"{name}.md").write_text(f"# {name}\n")
    source = tmp_path / "page.md"
    source.write_text("[target](/before/)\n")
    catalog = DocCatalog(tmp_path, autodoc=False, autodoc_config=None, auto_reload=True)
    source.write_text("[target](/after/)\n")
    assert catalog.refresh_if_stale()
    for slug in ("before", "after"):
        node = catalog.get_by_slug(slug)
        assert node
        assert bool(catalog.backlinks_for(node)) == (slug == "after")
        assert "page-root" in catalog.invalidation_hints(slug)


def test_large_frozen_sidecars_are_portable_and_lazy(tmp_path: Path) -> None:
    from furatena.cli.main import main

    site = tmp_path / "site"
    main(["init", str(site), "--name", "Scale"])
    large = site / "content/docs/large.md"
    large.write_text("---\ntitle: Large\n---\n## Needle\n\n" + "Portable catalog.\n\n" * 500)
    args = ["--app-root", str(site), "build", "--catalog-only"]
    main(args)
    frozen = site / "frozen"
    slug = "docs/large"

    def record(root: Path) -> dict:
        pages = json.loads((root / "catalog.json").read_bytes())["pages"]
        return next(p for p in pages if p["slug"] == slug)

    page = record(frozen)
    mount = frozen / "mounts" / page["mount"]
    assert page["native_ast"]["path"] == record(mount)["ast_path"] == "docs/large.json.gz"
    path = mount / "ast" / page["ast_path"]
    packed = path.read_bytes()
    raw = gzip.decompress(packed).decode()
    assert len(packed) < len(raw)
    catalog = DocCatalog.from_frozen(mount, mount=page["mount"])
    node = catalog.get_by_slug(slug)
    assert node is not None and node.ast_json == raw
    assert node in catalog.search("Needle")
    assert slug not in catalog._ast_documents
    assert node.node_id in catalog.ast_documents()
    main([*args, "--full"])
    assert path.read_bytes() == packed
    large.write_text("---\ntitle: Short\n---\nA short page.")
    main(args)
    assert record(mount)["ast_path"] == "docs/large.json"
    assert path.with_suffix("").is_file() and not path.exists()


def test_sidecar_loader_rejects_invalid_and_oversized_data(tmp_path: Path, monkeypatch) -> None:
    from furatena.catalog import ast_store
    from furatena.catalog.exceptions import CatalogLoadError

    root = tmp_path / "ast"
    root.mkdir()
    outside = tmp_path / "elsewhere.json"
    outside.write_text("{}")
    (root / "link.json").symlink_to(outside)
    for relative in ("../elsewhere.json", "link.json", str(outside)):
        with pytest.raises(CatalogLoadError, match="escapes"):
            ast_store.read_sidecar(root, relative)
    path = root / "page.json.gz"
    path.write_bytes(b"invalid")
    with pytest.raises(CatalogLoadError, match="Invalid frozen AST"):
        ast_store.read_sidecar(root, path.name)
    monkeypatch.setattr(ast_store, "_MAX_AST_BYTES", 1024)
    path.write_bytes(gzip.compress(b"x" * 1025))
    with pytest.raises(CatalogLoadError, match="size limit"):
        ast_store.read_sidecar(root, path.name)
    assert ast_store.sidecar_path("large", "x" * 9000) == "large.json"
