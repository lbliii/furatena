"""Wave 10 tests for Patitas content IR and docs check."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
APP_ROOT = REPO / "app"
CONTENT_ROOT = REPO / "content" / "chirp"

sys.path.insert(0, str(REPO / "src"))

from furatena.catalog.check import check_broken_internal_links, check_catalog
from furatena.catalog.content_ir import (
    content_ir_from_record,
    content_ir_record,
    extract_content_ir,
)
from furatena.catalog.export import catalog_graph
from furatena.catalog.graph import extract_page_links
from furatena.catalog.loader import DocCatalog
from furatena.catalog.render import DocsRenderer
from furatena.catalog.rewrites import normalize_internal_url


@pytest.fixture(scope="module")
def catalog() -> DocCatalog:
    return DocCatalog(CONTENT_ROOT, autodoc=False, autodoc_config=None)


class TestContentIRExtraction:
    def test_extracts_headings_links_and_directives(self) -> None:
        renderer = DocsRenderer()
        document, _ = renderer.parse(
            "# Hello {#custom-id}\n\nSee [Install](/docs/get-started/installation/).\n\n:::{note}\nBody\n:::\n"
        )
        content_ir = extract_content_ir(document)
        assert len(content_ir.headings) == 1
        assert content_ir.headings[0].anchor == "custom-id"
        assert content_ir.headings[0].level == 1
        assert len(content_ir.links) == 1
        assert content_ir.links[0].href == "/docs/get-started/installation/"
        assert content_ir.directives[0].name == "note"

    def test_normalize_internal_url_strips_fragments(self) -> None:
        assert normalize_internal_url("/docs/foo/#bar") == "/docs/foo/"
        assert normalize_internal_url("https://example.com") is None


class TestCatalogContentIR:
    def test_indexed_pages_have_content_ir(self, catalog: DocCatalog) -> None:
        node = catalog.get("/docs/get-started/installation/")
        assert node is not None
        assert node.content_ir is not None
        assert node.content_ir.headings
        assert node.toc

    def test_catalog_export_includes_content_block(self, catalog: DocCatalog) -> None:
        graph = catalog_graph(catalog)
        page = next(
            item for item in graph["pages"] if item["slug"] == "docs/get-started/installation"
        )
        assert "content" in page
        assert page["content"]["headings"]

    def test_content_ir_round_trip_record(self, catalog: DocCatalog) -> None:
        node = catalog.get("/docs/get-started/installation/")
        assert node is not None
        raw = content_ir_record(node.content_ir)
        assert raw is not None
        restored = content_ir_from_record(raw)
        assert restored == node.content_ir


class TestContentIRLinks:
    def test_extract_page_links_prefers_content_ir(self, tmp_path: Path) -> None:
        content = tmp_path / "content"
        docs = content / "docs"
        docs.mkdir(parents=True)
        target = docs / "target.md"
        target.write_text("---\ntitle: Target\n---\n# Target\n", encoding="utf-8")
        source = docs / "source.md"
        source.write_text(
            "---\ntitle: Source\n---\n# Source\n\nGo to [Target](/docs/target/).\n",
            encoding="utf-8",
        )

        catalog = DocCatalog(content, autodoc=False, autodoc_config=None)
        source_node = catalog.get_by_slug("docs/source")
        target_node = catalog.get_by_slug("docs/target")
        assert source_node is not None
        assert target_node is not None
        assert target_node.url in extract_page_links(source_node)

    def test_check_reports_broken_internal_links(self, tmp_path: Path) -> None:
        content = tmp_path / "content"
        docs = content / "docs"
        docs.mkdir(parents=True)
        page = docs / "broken.md"
        page.write_text(
            "---\ntitle: Broken\n---\n# Broken\n\nSee [Missing](/docs/does-not-exist/).\n",
            encoding="utf-8",
        )

        catalog = DocCatalog(content, autodoc=False, autodoc_config=None)
        errors = check_broken_internal_links(catalog)
        assert any("does-not-exist" in error for error in errors)

    def test_check_passes_for_valid_catalog(self, tmp_path: Path) -> None:
        content = tmp_path / "content"
        docs = content / "docs"
        docs.mkdir(parents=True)
        target = docs / "target.md"
        target.write_text("---\ntitle: Target\n---\n# Target\n", encoding="utf-8")
        source = docs / "source.md"
        source.write_text(
            "---\ntitle: Source\n---\n# Source\n\nSee [Target](/docs/target/).\n",
            encoding="utf-8",
        )

        catalog = DocCatalog(content, autodoc=False, autodoc_config=None)
        errors, warnings = check_catalog(catalog)
        assert not errors
        assert isinstance(warnings, list)

    def test_check_resolves_index_alias_urls(self, tmp_path: Path) -> None:
        content = tmp_path / "content"
        section = content / "docs" / "get-started"
        section.mkdir(parents=True)
        index = section / "_index.md"
        index.write_text("---\ntitle: Get Started\n---\n# Get Started\n", encoding="utf-8")
        linker = content / "docs" / "linker.md"
        linker.write_text(
            "---\ntitle: Linker\n---\n# Linker\n\nSee [Get Started](/docs/get-started/_index/).\n",
            encoding="utf-8",
        )

        catalog = DocCatalog(content, autodoc=False, autodoc_config=None)
        errors = check_broken_internal_links(catalog)
        assert not errors

    def test_check_ignores_non_catalog_app_routes(self, tmp_path: Path) -> None:
        content = tmp_path / "content"
        docs = content / "docs"
        docs.mkdir(parents=True)
        page = docs / "home.md"
        page.write_text(
            "---\ntitle: Home\n---\n# Home\n\nSee [Search](/search/) and [LLMs](/llms.txt).\n",
            encoding="utf-8",
        )

        catalog = DocCatalog(content, autodoc=False, autodoc_config=None)
        errors = check_broken_internal_links(catalog)
        assert not errors


def test_markdown_anchor_parity_across_html_toc_and_sections():
    from furatena.catalog.content_ir import content_ir_to_toc
    from furatena.catalog.text import section_texts

    source = (
        "## `auth_spec` & **roles**\n\nFirst.\n\n"
        "> ### Repeat\n\n"
        "## Repeat\n\nSecond.\n\n"
        "## Override {#auth_spec-roles}\n\nThird.\n\n"
        "## `auth_spec` & **roles**\n\nFourth.\n"
    )
    renderer = DocsRenderer()
    document, ir = renderer.parse(source)
    html = renderer.render_document(document, source=source)
    expected = ["auth_spec-roles", "repeat", "repeat-1", "auth_spec-roles-1", "auth_spec-roles-2"]
    assert ir.headings[0].text == "auth_spec & roles"
    assert [entry.anchor for entry in content_ir_to_toc(ir)] == expected
    for heading in ir.headings:
        assert f'<h{heading.level} id="{heading.anchor}">' in html
    assert [row[0] for row in section_texts(document, source=source)] == expected[:1] + expected[2:]
    assert renderer.parse(source)[1].headings == ir.headings


def test_heading_ids_match_across_html_ir_search_and_chunks(tmp_path: Path) -> None:
    import re

    from furatena.catalog.chunks import chunk_node

    source = (
        "# Step\n\nOne.\n\n## Reserved {#step-1}\n\nTwo.\n\n"
        "## *Step*\n\nThree.\n\n## Step {#step-2}\n\nFour.\n\n"
        "## Café `x_y`\n\nFive.\n\n## Step\n\nSix.\n"
    )
    (tmp_path / "guide.md").write_text(source)
    catalog = DocCatalog(tmp_path, autodoc=False, autodoc_config=None)
    node = catalog.get_by_slug("guide")
    assert node and node.content_ir
    ids = re.findall(r'<h[1-6] id="([^"]+)"', node.body_html)
    assert ids == ["step", "step-1", "step-2", "step-2-1", "café-x_y", "step-3"]
    assert [entry.anchor for entry in node.content_ir.headings] == ids
    assert [entry.anchor for entry in node.toc] == ids
    assert [section.id for section in node.sections] == ids
    assert [chunk.url.split("#")[1] for chunk in chunk_node(node) if "#" in chunk.url] == ids
    page = catalog_graph(catalog)["pages"][0]
    assert [entry["anchor"] for entry in page["content"]["headings"]] == ids
    assert [entry["anchor"] for entry in page["toc"]] == ids


def test_content_walk_matches_patitas_preorder(monkeypatch: pytest.MonkeyPatch) -> None:
    from patitas.visitor import BaseVisitor

    from furatena.catalog.content_ir import _ContentIRVisitor

    source = """# Same

> ## Same
>
> - **[first](/one/)**

| [second](/two/) |
| --- |
| [third](/three/) |

:::{note} Nested
[inside](/four/)
:::

```mermaid
graph LR
```
"""
    doc, ir = DocsRenderer().parse(source)
    assert [link.href for link in ir.links] == ["/one/", "/two/", "/three/", "/four/"]
    monkeypatch.setattr(_ContentIRVisitor, "visit", BaseVisitor.visit)
    assert ir == extract_content_ir(doc)


def test_search_extracts_each_paragraph_once(monkeypatch: pytest.MonkeyPatch) -> None:
    from patitas.nodes import Paragraph

    from furatena.catalog import text

    source = "Intro\n\n## One\n\nFirst\n\n## One\n\nSecond\n\n##### Deep\n\nLast\n"
    doc, ir = DocsRenderer().parse(source)
    expected = text.derive_body_text(ir, doc, source=source)
    visited = []
    original = text.search_text

    def record(node, source, titles=None):
        if isinstance(node, Paragraph):
            visited.append(node)
        return original(node, source, titles)

    monkeypatch.setattr(text, "search_text", record)
    body, chunks = text.derive_search_content(ir, doc, source=source)
    assert body == expected
    assert [(chunk.id, chunk.text) for chunk in chunks] == [("one", "First"), ("one-1", "Second")]
    assert visited == [block for block in doc.children if isinstance(block, Paragraph)]


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (
            ":::{note}\nFirst paragraph.\n\nSecond paragraph.\n:::\n",
            "First paragraph. Second paragraph.",
        ),
        (
            ":::{warning} Careful\nFirst paragraph.\n\nSecond paragraph.\n:::\n",
            "First paragraph. Second paragraph.",
        ),
        (
            "Text[^1]\n\n[^1]: First paragraph.\n\n    Second paragraph.\n",
            "First paragraph. Second paragraph.",
        ),
    ],
)
def test_directive_search_text_separates_adjacent_blocks(source: str, expected: str) -> None:
    from patitas import parse

    from furatena.catalog.text import search_text

    text = search_text(parse(source), source)
    assert expected in text
    assert "paragraph.Second" not in text
