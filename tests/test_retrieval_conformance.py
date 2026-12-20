"""Cross-surface retrieval identity, metadata, and safety contracts."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest
from chirp.testing import TestClient

from furatena.catalog.docs_app import DocsApp
from furatena.catalog.embeddings import EmbeddingIndex
from furatena.catalog.export import catalog_graph, search_json
from furatena.catalog.freeze import FreezeCatalogOptions, freeze_catalog
from furatena.catalog.loader import DocCatalog
from furatena.catalog.mcp import FuraMCPServer
from furatena.catalog.query import query_catalog_graph
from furatena.catalog.registry import CatalogRegistry, MountConfig
from furatena.catalog.retrieval_dataset import load_known_answer_dataset
from furatena.catalog.semantic import hybrid_search, semantic_index_json
from tests.support import write_inline_mounts

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def docs() -> DocsApp:
    return DocsApp.from_paths(
        REPO / "app" / "docs.yaml",
        repo_root=REPO,
        autodoc_config=REPO / "config" / "autodoc.yaml",
        autodoc=True,
    )


def test_browser_dcp_sidecars_and_mcp_share_retrieval_contract(docs: DocsApp) -> None:
    dataset = load_known_answer_dataset()
    case = next(item for item in dataset.cases if item.id == "compare-installation-across-surfaces")
    target = case.targets[0]
    expected_filters = {
        "mount": "furatena",
        "edition": "latest",
        "tag": None,
        "url_prefix": "/docs/",
        "include_private": False,
        "status": None,
        "include_preview": False,
        "include_eol": False,
    }

    browser = hybrid_search(
        docs.catalog,
        docs.embedding_index,
        case.query,
        mount="furatena",
        edition="latest",
        url_prefix="/docs/",
        include_private=False,
    )
    mcp_result = FuraMCPServer(docs).call_tool(
        "semantic_search",
        {
            "query": case.query,
            "mount": "furatena",
            "edition": "latest",
            "url_prefix": "/docs/",
        },
    )
    mcp = mcp_result["structuredContent"]
    dcp = catalog_graph(docs.catalog)
    dcp_query = query_catalog_graph(docs.catalog, mount="furatena")
    search_sidecar = search_json(docs.catalog)
    semantic_sidecar = semantic_index_json(docs.catalog, docs.embedding_index)

    browser_ids = [hit.node.node_id for hit in browser.hits]
    mcp_ids = [str(item["node_id"]) for item in mcp["results"]]
    assert browser_ids == mcp_ids
    assert target.node_id in browser_ids[:3]
    assert browser.ranking == mcp["ranking"] == "keyword_guarded"
    assert mcp["filters"] == expected_filters
    assert dcp_query["query"]["mount"] == "furatena"

    dcp_by_id = {str(page["node_id"]): page for page in dcp["pages"]}
    search_by_id = {str(entry["node_id"]): entry for entry in search_sidecar["entries"]}
    semantic_chunks = {str(chunk["chunk_id"]): chunk for chunk in semantic_sidecar["chunks"]}
    mcp_by_id = {str(item["node_id"]): item for item in mcp["results"]}
    observed_chunks = 0
    for hit in browser.hits:
        node_id = hit.node.node_id
        dcp_page = dcp_by_id[node_id]
        search_entry = search_by_id[node_id]
        mcp_hit = mcp_by_id[node_id]
        assert hit.node.url == dcp_page["url"] == search_entry["url"] == mcp_hit["url"]
        assert hit.score == mcp_hit["score"]
        assert hit.node.mount == dcp_page["mount"] == search_entry["mount"] == mcp_hit["mount"]
        assert (
            hit.node.edition == dcp_page["edition"] == search_entry["edition"] == mcp_hit["edition"]
        )
        assert sorted(hit.node.tags) == dcp_page["tags"] == search_entry["tags"] == mcp_hit["tags"]
        assert dcp_page["provenance"] == search_entry["provenance"] == mcp_hit["provenance"]
        if hit.chunk_id is not None:
            observed_chunks += 1
            assert semantic_chunks[hit.chunk_id]["node_id"] == node_id
            assert mcp_hit["chunk_id"] == hit.chunk_id
    assert observed_chunks > 0

    client = TestClient(docs.create_app())

    async def _browser_and_json() -> tuple[str, dict[str, object]]:
        browser_response = await client.get(f"/search?{urlencode({'q': case.query})}")
        semantic_response = await client.get(
            f"/search/semantic?{urlencode({'q': case.query, 'mount': 'furatena', 'edition': 'latest', 'url_prefix': '/docs/'})}"
        )
        return browser_response.text, json.loads(semantic_response.text.split("<script", 1)[0])

    browser_html, semantic_json = asyncio.run(_browser_and_json())
    assert f'href="{target.url}"' in browser_html
    assert [item["node_id"] for item in semantic_json["results"]] == browser_ids
    assert semantic_json["filters"] == expected_filters


def test_private_and_archived_nodes_are_consistent_across_all_surfaces(tmp_path: Path) -> None:
    content = tmp_path / "content"
    content.mkdir()
    (content / "public.md").write_text(
        "---\ntitle: Public recovery guide\n---\n\npublic recovery overview\n",
        encoding="utf-8",
    )
    (content / "private.md").write_text(
        "---\ntitle: Private recovery guide\nvisibility: private\n---\n\nquartz-violet private sequence\n",
        encoding="utf-8",
    )
    (content / "archived.md").write_text(
        "---\ntitle: Archived recovery guide\narchived_at: 2025-01-01T00:00:00Z\n---\n\nember-slate retired sequence\n",
        encoding="utf-8",
    )
    catalog = CatalogRegistry(
        (MountConfig(id="docs", label="Docs", content_root=content, default=True),),
        repo_root=tmp_path,
        app_root=tmp_path,
        include_private=True,
        autodoc=False,
    )
    index = EmbeddingIndex.from_nodes(list(catalog.nodes))
    app = SimpleNamespace(catalog=catalog, embedding_index=index)

    for query, slug in (
        ("quartz-violet private sequence", "private"),
        ("ember-slate retired sequence", "archived"),
    ):
        target = catalog.get_by_slug(slug)
        assert target is not None
        public = _surface_node_ids(app, query, include_private=False)
        trusted = _surface_node_ids(app, query, include_private=True)
        assert all(target.node_id not in node_ids for node_ids in public.values())
        assert all(target.node_id in node_ids for node_ids in trusted.values())


def _surface_node_ids(
    app: SimpleNamespace,
    query: str,
    *,
    include_private: bool,
) -> dict[str, set[str]]:
    catalog = app.catalog
    index = app.embedding_index
    browser = hybrid_search(
        catalog,
        index,
        query,
        include_private=include_private,
    )
    dcp = catalog_graph(catalog, include_private=include_private)
    search_sidecar = search_json(catalog, include_private=include_private)
    semantic_sidecar = semantic_index_json(
        catalog,
        index,
        include_private=include_private,
    )
    mcp = FuraMCPServer(app, include_private=include_private).call_tool(
        "semantic_search",
        {"query": query},
    )["structuredContent"]
    return {
        "browser": {hit.node.node_id for hit in browser.hits},
        "dcp": {str(page["node_id"]) for page in dcp["pages"]},
        "search_sidecar": {str(entry["node_id"]) for entry in search_sidecar["entries"]},
        "semantic_sidecar": {str(chunk["node_id"]) for chunk in semantic_sidecar["chunks"]},
        "mcp": {str(item["node_id"]) for item in mcp["results"]},
    }


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("Where can I find the release notes?", "/releases/"),
        ("Show the release history", "/releases/"),
        ("How do I install Furatena?", "/docs/get-started/installation/"),
        (
            "What does furatena.catalog.operation_lease do?",
            "/api/furatena/catalog/operation_lease/",
        ),
        ("How can I enable the hosted billing dashboard?", None),
    ],
)
def test_questions_reach_the_same_evidence_through_mcp_and_search(
    docs: DocsApp, query: str, expected: str | None
) -> None:
    search = hybrid_search(
        docs.catalog, docs.embedding_index, query, include_private=False, limit=3
    )
    result = FuraMCPServer(docs).call_tool("semantic_search", {"query": query, "limit": 3})
    urls = [hit["url"] for hit in result["structuredContent"]["results"]]
    assert urls == [hit.node.url for hit in search.hits]
    if expected is None:
        assert urls == []
        assert not search.semantic_hits
    else:
        assert urls[0] == expected


def test_explicit_documents_outside_docs_keep_access_and_task_scope(tmp_path: Path) -> None:
    content = tmp_path / "content"
    (content / "docs").mkdir(parents=True)
    (content / "docs" / "base.md").write_text(
        "---\ntitle: Hosted dashboard\n---\nHosted dashboard overview."
    )
    for name, fields in (
        ("handbook", "type: doc"),
        ("ordinary", "type: page"),
        ("implicit", ""),
        ("private", "type: doc\nvisibility: private"),
        ("retired", "type: doc\narchived_at: 2025-01-01T00:00:00Z"),
    ):
        (content / f"{name}.md").write_text(
            f"---\ntitle: {name}\n{fields}\n---\nConfigure a hosted billing dashboard."
        )
    catalog = CatalogRegistry(
        (MountConfig(id="guide", label="Guide", content_root=content, default=True),),
        repo_root=tmp_path,
        app_root=tmp_path,
        include_private=True,
        autodoc=False,
    )
    app = SimpleNamespace(
        catalog=catalog, embedding_index=EmbeddingIndex.from_nodes(list(catalog.nodes))
    )
    query = "How can I enable the hosted billing dashboard?"
    results = _surface_node_ids(app, query, include_private=False)
    for surface, ids in results.items():
        assert "guide:latest:handbook" in ids, surface
        assert not {"guide:latest:retired", "guide:latest:private"} & ids, surface
    for surface in ("mcp", "browser"):
        assert results[surface] == {"guide:latest:handbook"}
    for surface in ("search_sidecar", "semantic_sidecar"):
        assert results[surface] == {"guide:latest:handbook", "guide:latest:docs/base"}
    assert not hybrid_search(
        catalog, app.embedding_index, query, include_private=False, url_prefix="/docs/"
    ).hits
    assert hybrid_search(
        catalog, app.embedding_index, "hosted dashboard", include_private=False, url_prefix="/docs/"
    ).hits


def test_frozen_scope_preserves_explicit_documents_and_excludes_site_pages(tmp_path: Path) -> None:
    app_root = tmp_path / "app"
    app_root.mkdir()
    content = tmp_path / "content"
    (content / "docs").mkdir(parents=True)
    (content / "docs/start.md").write_text("---\ntitle: Getting started\n---\nStart here.")
    (content / "news.md").write_text("---\ntitle: Announcements\ntype: doc\n---\nRelease notes.")
    (content / "library.md").write_text(
        "---\ntitle: Library\nlayout: home\nhome_layout: library\nmain_menu: false\n---\n"
    )
    (content / "promo.md").write_text("---\ntitle: Marketing\ntype: page\n---\nHome.")
    (content / "staff.md").write_text(
        "---\ntitle: Staff\ntype: doc\nvisibility: private\n---\nStaff."
    )
    config = app_root / "docs.yaml"
    config.write_text("site:\n  name: Test\ntheme:\n  id: furatena\n")
    write_inline_mounts(config, content, mount_id="guide")
    frozen = app_root / "frozen"
    options = FreezeCatalogOptions(
        docs_config=config, app_root=app_root, repo_root=tmp_path, output_dir=frozen, autodoc=False
    )
    freeze_catalog(options)
    shard = frozen / "mounts/guide"
    scope = shard / "document-scope.json"
    original = scope.read_bytes()
    assert json.loads(original) == {
        "docs_tree": True,
        "documents": ["guide:latest:news"],
        "views": {
            "guide:latest:library": {"kind": "home", "home_layout": "library", "menu": "hidden"},
            "guide:latest:promo": {"kind": "page"},
        },
    }
    assert not freeze_catalog(options).frozen_mounts
    assert scope.read_bytes() == original
    for root in (None, content):
        restored = DocCatalog.from_frozen(shard, mount="guide", content_root=root)
        assert {node.slug for node in restored.doc_nodes()} == {"docs/start", "news"}
        library = restored.get_by_slug("library")
        assert library is not None and library.layout == "home"
        assert library.meta["home_layout"] == "library"
        assert library.meta["main_menu"] is False
        assert restored.get_by_slug("promo") is not None
        assert restored.get_by_slug("staff") is None
    invalid = json.loads(original)
    invalid["views"]["guide:latest:library"]["kind"] = "custom.html"
    scope.write_text(json.dumps(invalid))
    with pytest.raises(ValueError, match="Rebuild"):
        DocCatalog.from_frozen(shard, mount="guide")
    scope.write_text('{"docs_tree": "false", "documents": []}')
    with pytest.raises(ValueError, match="Rebuild"):
        DocCatalog.from_frozen(shard, mount="guide")
    scope.rename(tmp_path / "scope-backup.json")
    legacy = DocCatalog.from_frozen(shard, mount="guide", content_root=content)
    assert {node.slug for node in legacy.doc_nodes()} == {"docs/start"}
