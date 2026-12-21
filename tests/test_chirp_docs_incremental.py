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
    parent_tree = catalog._ast_documents["parent"]
    for label in ("other", "first", "other"):
        target.write_text(original.replace("first", label))
        assert catalog.refresh_if_stale()
        fresh = DocCatalog(tmp_path, autodoc=False, autodoc_config=None)
        assert catalog._ast_documents["parent"] is parent_tree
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
    from furatena.catalog.ast_store import PackedSidecar

    assert isinstance(node._ast_payload, PackedSidecar)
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


@pytest.mark.parametrize("workers", [1, 2])
@pytest.mark.parametrize("related", [False, True])
@pytest.mark.parametrize("word", ["Inner", "After"])
def test_refresh_reuses_configured_blocks_and_matches_clean_catalog(
    tmp_path: Path, workers: int, related: bool, word: str
) -> None:
    page = tmp_path / "guide.md"
    original = "# Café\n\n:::{note}\nInner paragraph.\n:::\n\nAfter paragraph.\n\n## Next\n"
    page.write_text(original)
    (tmp_path / "other.md").write_text(":::{related}\n:::" if related else "Other.")
    catalog = DocCatalog(tmp_path, workers=workers, autodoc=False)
    before = catalog._ast_documents["guide"]
    page.write_text(original.replace(word, "Other"))
    updated = catalog.with_refreshed_sources({page})
    assert updated is not None
    fresh = DocCatalog(tmp_path, workers=1, autodoc=False)
    document = updated._ast_documents["guide"]
    assert document == fresh._ast_documents["guide"]
    assert document.children[0] is before.children[0]
    assert document.children[-1] is before.children[-1]
    assert (
        document.children[2 if word == "Inner" else 1]
        is before.children[2 if word == "Inner" else 1]
    )
    node = updated.get_by_slug("guide")
    clean = fresh.get_by_slug("guide")
    assert node and clean
    assert node.body_html == clean.body_html
    assert node.content_ir == clean.content_ir
    assert node.ast_json == clean.ast_json
    assert "Other paragraph" in node.body_html
    assert "Other paragraph" not in catalog.get_by_slug("guide").body_html


def test_shadowed_leaf_does_not_force_rescan_for_unrelated_prose(tmp_path: Path) -> None:
    from furatena.catalog.exceptions import ContentParseError

    content = tmp_path / "content"
    section = content / "setup" / "_index.md"
    section.parent.mkdir(parents=True)
    section.write_text("---\nsection_root: true\n---\nSection.")
    (content / "setup.md").write_text("Hidden leaf.")
    other = content / "guide.md"
    other.write_text("Before.")
    alias = tmp_path / "alias"
    alias.symlink_to(content, target_is_directory=True)
    catalog = DocCatalog(alias, autodoc=False, auto_reload=True)
    assert not catalog.pending_source_paths()
    other.write_text("After.")
    with patch.object(catalog, "_scan_sources", side_effect=AssertionError("full scan")):
        assert catalog.refresh_if_stale()
    assert "After." in catalog.get_by_slug("guide").body_html
    assert not catalog.pending_source_paths()
    section.write_text("---\nsection_root: false\n---\nUnowned.")
    with pytest.raises(ContentParseError, match="Conflicting sources"):
        catalog.with_refreshed_sources({section})
    section.unlink()
    assert catalog.refresh_if_stale()
    assert "Hidden leaf." in catalog.get_by_slug("setup").body_html


def test_foreign_previous_tree_reparses_and_invalidates_all_regions() -> None:
    from furatena.catalog.sources.adapters.markdown import PatitasMarkdownAdapter

    adapter = PatitasMarkdownAdapter()
    document, ir = adapter.parse_incremental("Changed.", object(), previous_body="Before.")
    assert (document, ir) == adapter.parse("Changed.")
    assert adapter.invalidation_regions(object(), document) == adapter.invalidation_regions(
        document, None
    )
    assert "graph" in adapter.invalidation_regions(document, None)
    assert "page-root" in adapter.invalidation_hints(object(), document)


def test_lazy_sidecar_owns_validated_bytes_and_preserves_old_generation(tmp_path: Path) -> None:
    from furatena.catalog import ast_store
    from furatena.catalog.exceptions import CatalogLoadError

    raw = '{"example":"' + "text" * 3000 + '"}\n'
    path = tmp_path / "page.json.gz"
    ast_store.write_sidecar(path, raw)
    payload = ast_store.read_sidecar(tmp_path, path.name, keep_compressed=True)
    assert isinstance(payload, ast_store.PackedSidecar)
    assert payload.data == path.read_bytes()
    path.write_bytes(gzip.compress(b"bad\xff"))
    with pytest.raises(CatalogLoadError, match="Invalid frozen AST"):
        ast_store.read_sidecar(tmp_path, path.name, keep_compressed=True)
    assert payload.text() == raw


def test_incremental_validation_does_not_reserialize_unchanged_trees(tmp_path: Path) -> None:
    from furatena.catalog import ast_store
    from furatena.catalog.incremental_check import _node_fingerprint

    (tmp_path / "page.md").write_text("# Title\n\nA paragraph.\n")
    catalog = DocCatalog(tmp_path, autodoc=False)
    node = catalog.nodes[0]
    first = _node_fingerprint(node)
    with patch.object(ast_store, "document_to_json", side_effect=AssertionError):
        assert _node_fingerprint(node) == first


def test_large_graph_decodes_complete_batches_and_checks_syntax(monkeypatch) -> None:
    from furatena.catalog import loader

    monkeypatch.setattr(loader, "_GRAPH_BATCH_BYTES", 32)
    pages = [{"node_id": str(i), "body": '👀 },{"node_id":' * 10} for i in range(10)]
    graph = {"page_count": len(pages), "pages": pages, "edges": [{"label": "café"}]}

    def compact() -> bytes:
        return json.dumps(graph, ensure_ascii=False, separators=(",", ":")).encode()

    data = compact()
    assert loader._compact_graph(data) == graph
    assert loader._decode_frozen_graph(data) == graph
    assert loader._decode_frozen_graph(json.dumps(graph, indent=2).encode()) == graph
    for malformed in (data[:-1], data.replace(b'},{"node_id"', b'},,{"node_id"', 1)):
        with pytest.raises(json.JSONDecodeError):
            loader._decode_frozen_graph(malformed)

    # The same-looking comma within a nested array is never a page boundary.
    pages[0]["children"] = [{"node_id": "a"}, {"node_id": "b"}]
    assert loader._compact_graph(compact()) is None
    assert loader._decode_frozen_graph(compact()) == graph


@pytest.mark.parametrize("workers", [1, 4])
def test_freeze_prepares_sidecars_once_with_bounded_fallback(tmp_path: Path, workers: int) -> None:
    from furatena.catalog import ast_store, freeze
    from furatena.catalog.mounts import MountConfig
    from furatena.catalog.registry import CatalogRegistry

    content = tmp_path / "content"
    content.mkdir()
    (content / "large.md").write_text("# Large\n\n" + "A line. 👀\n\n" * 200)
    (content / "small.md").write_text("# Small\n")
    (content / "hidden.md").write_text("---\ndraft: true\n---\n# Secret\n")
    mount = MountConfig("docs", "Docs", content, default=True)

    def run(budget: int) -> dict[str, bytes]:
        handoff = ast_store.FreezeSidecars(budget)
        with ast_store.freeze_sidecars.set(handoff):
            registry = CatalogRegistry((mount,), repo_root=tmp_path, workers=workers, autodoc=False)
        target = tmp_path / str(budget)
        with patch.object(ast_store, "document_to_json", wraps=document_to_json) as encode:
            freeze._freeze_shard(
                registry.snapshot(), "docs", target, workers=workers, sidecars=handoff
            )
            assert encode.call_count == (0 if budget else 2)
        return {
            p.relative_to(target).as_posix(): p.read_bytes()
            for p in target.rglob("*")
            if p.is_file()
        }

    files = run(1024 * 1024)
    assert "mounts/docs/ast/large.json.gz" in files
    assert "mounts/docs/ast/small.json" in files
    assert all("hidden" not in name for name in files)
    assert files == run(0)


def test_prepared_sidecar_matches_only_its_original_document() -> None:
    from furatena.catalog.ast_store import FreezeSidecars

    renderer = DocsRenderer()
    page, _ = renderer.parse("# Hello")
    duplicate, _ = renderer.parse("# Hello")
    handoff = FreezeSidecars()
    handoff.prepare(page)
    assert handoff.take(duplicate) is None
    assert handoff.take(page) == (".json", (document_to_json(page) + "\n").encode())
    assert handoff.take(page) is None


def test_freeze_shares_only_equivalent_public_pages(tmp_path: Path) -> None:
    from furatena.catalog import export, freeze, graph_schema
    from furatena.catalog.mounts import MountConfig
    from furatena.catalog.registry import CatalogRegistry

    content = tmp_path / "content"
    content.mkdir()
    (content / "large.md").write_text("# Large\n\n" + "Long line. 👀\n\n" * 200)
    (content / "small.md").write_text("# Small\n")
    (content / "hidden.md").write_text("---\ndraft: true\n---\n# Secret\n")
    mount = MountConfig("docs", "Docs", content, default=True)
    registry = CatalogRegistry((mount,), repo_root=tmp_path, workers=1, autodoc=False)
    snap = registry.snapshot()
    shard = snap.shards["docs"]
    graphs = freeze._FreezeGraphs()
    with (
        patch.object(export, "content_ir_record", wraps=export.content_ir_record) as project,
        patch.object(
            graph_schema, "build_graph_edges", wraps=graph_schema.build_graph_edges
        ) as local,
        patch("furatena.catalog.registry.build_graph_edges", side_effect=AssertionError),
    ):
        freeze._freeze_shard(snap, "docs", tmp_path, workers=1, graphs=graphs)
        merged = graphs.project_registry(registry)
        assert project.call_count == 2
        local.assert_called_once_with(shard)
    assert graphs.shard is not None
    assert all(a is b for a, b in zip(graphs.shard["pages"], merged["pages"], strict=True))
    freeze._record_sidecar_paths(merged, tmp_path)
    freeze._write_bulk_json(tmp_path / "catalog.json", merged, shard=graphs.shard)
    expected = catalog_graph(shard)
    expected["mount"] = "docs"
    for path, graph in (
        ("mounts/docs/catalog.json", expected),
        ("catalog.json", catalog_graph(registry)),
    ):
        freeze._record_sidecar_paths(graph, tmp_path)
        assert (tmp_path / path).read_bytes() == export.compact_json(graph).encode()
        assert {p["slug"] for p in graph["pages"]} == {"large", "small"}
        assert any(p["ast_path"].endswith(".gz") for p in graph["pages"])

    # Same node identities do not imply the same registry projection.
    graphs = freeze._FreezeGraphs()
    local = graphs.project_shard(shard)
    local["mount"] = "docs"
    extra = [{"href": "/small/", "title": "Small"}, {"href": "/hidden/", "title": "Secret"}]
    with patch.object(registry, "backlinks_for", return_value=extra):
        changed = graphs.project_registry(registry)
        assert changed == catalog_graph(registry)
        assert changed["pages"][0]["backlinks"] == extra[:1]
    assert local["pages"][0]["backlinks"] == []
    editions = freeze._FreezeGraphs()
    editions.project_shard(shard)
    with patch.object(registry, "edition_status_for", return_value="legacy"):
        legacy = editions.project_registry(registry)
        assert legacy == catalog_graph(registry)
        assert legacy["pages"][0]["provenance"]["edition_status"] == "legacy"
    freeze._write_bulk_json(tmp_path / "catalog.json", changed, shard=local)
    assert (tmp_path / "catalog.json").read_bytes() == export.compact_json(changed).encode()
    assert (tmp_path / "mounts/docs/catalog.json").read_bytes() == export.compact_json(
        local
    ).encode()


def test_paired_graph_writes_preserve_independent_edges_and_key_order(tmp_path: Path) -> None:
    from furatena.catalog import export, freeze

    (tmp_path / "mounts/docs").mkdir(parents=True)
    pages = [{"node_id": "guide", "title": 'A "quote" 🐾'}]
    shard = {"mount": "docs", "pages": pages, "edges": [], "namespaces": [{"label": "Docs"}]}
    graph = {
        "edges": [{"target": f"tag:{i}"} for i in range(257)],
        "pages": list(pages),
        "namespaces": [{"label": "Registry"}],
        "graph_nodes": [{"id": "tag:café"}] * 128,
    }
    original = json.JSONEncoder.encode
    with patch.object(json.JSONEncoder, "encode", autospec=True, side_effect=original) as encode:
        freeze._write_bulk_json(tmp_path / "catalog.json", graph, shard=shard)
        assert sum(call.args[1] is pages[0] for call in encode.call_args_list) == 1
    assert (tmp_path / "catalog.json").read_bytes() == export.compact_json(graph).encode()
    assert (tmp_path / "mounts/docs/catalog.json").read_bytes() == export.compact_json(
        shard
    ).encode()
