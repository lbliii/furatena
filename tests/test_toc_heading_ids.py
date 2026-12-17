"""The reader TOC, content metadata and search must link to the same HTML IDs."""

from __future__ import annotations

import json
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace

import pytest

from furatena.catalog.autodoc import _module_doc_node
from furatena.catalog.sources.adapters.markdown import PatitasMarkdownAdapter
from furatena.catalog.sources.types import PageSource
from furatena.cli.main import run_command


class _Headings(HTMLParser):
    def __init__(self, markup: str) -> None:
        super().__init__()
        self.ids: list[str] = []
        self.links: list[str] = []
        self.feed(markup)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        anchor = values.get("id")
        if anchor and tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self.ids.append(anchor)
        if tag == "a" and "data-toc-item" in values:
            assert values.get("href") == values["data-toc-item"]
            self.links.append(str(values["href"]))


_BODY = """## `datagram_received`

One.

## datagram_received

Two.

## Configure -- *Python* {#Keep_ID}

Three.

## Configure {#Keep_ID}

Four.

```python
# Not a title
```

More -- options
---------------

Five.
"""
_IDS = ["datagram_received", "datagram_received-1", "Keep_ID", "Keep_ID-1", "more-options"]


@pytest.mark.parametrize("preparsed", [False, True])
def test_markdown_uses_rendered_fragments(tmp_path: Path, preparsed: bool) -> None:
    adapter = PatitasMarkdownAdapter()
    source = PageSource(
        path=tmp_path / "guide.md",
        content_format="patitas-markdown",
        meta={},
        body=_BODY,
        source_path="guide.md",
        url="/guide/",
        slug="guide",
    )
    document, parsed = adapter.parse(_BODY)
    adapted = adapter.adapt(
        source,
        stubs={},
        render_markdown=str,
        get_backlinks=lambda _: [],
        content_root=tmp_path,
        document=document if preparsed else None,
    )
    assert _Headings(adapted.body_html).ids == _IDS
    assert [entry.anchor for entry in adapted.toc] == _IDS
    assert adapted.content_ir and parsed
    assert adapted.content_ir.headings == parsed.headings
    assert [entry.line for entry in adapted.content_ir.headings][:4] == [1, 5, 9, 13]
    assert [section.id for section in adapted.sections] == _IDS
    assert adapted.toc[0].text == "datagram_received"


def test_autodoc_toc_uses_rendered_headings_only() -> None:
    element = SimpleNamespace(
        qualified_name="kida.__about__",
        name="__about__",
        description=_BODY,
        element_type="module",
        children=[],
        source_file=Path("__about__.py"),
    )
    node = _module_doc_node(element, output_prefix="api", display_name="Kida", weight=1, config={})
    actual = _Headings(node.body_html).ids
    assert actual == ["kida__about__", *_IDS]
    assert [entry.anchor for entry in node.toc] == actual
    assert node.content_ir
    assert [heading.anchor for heading in node.content_ir.headings] == actual
    assert node.toc[0].text == "kida.__about__"


def test_toc_survives_freeze_and_nested_export(tmp_path: Path) -> None:
    root = tmp_path / "manual"
    run_command(["init", str(root), "--name", "Manual"])
    (root / "content/docs/get-started.md").write_text("---\ntitle: Guide\n---\n\n" + _BODY)
    run_command(
        [
            "--app-root",
            str(root),
            "build",
            "--full",
            "--base-url",
            "https://example.org/teams/manual",
        ]
    )
    public = root / "public"
    page = _Headings((public / "docs/get-started/index.html").read_text())
    semantic = json.loads((public / "semantic.json").read_text())
    targets = {
        chunk["url"].split("#", 1)[1]
        for chunk in semantic["chunks"]
        if "/docs/get-started#" in chunk["url"]
    }
    assert "datagram_received" in targets
    assert targets <= set(page.ids)
    assert page.links == ["#" + anchor for anchor in _IDS]
    assert all(page.ids.count(anchor) == 1 for anchor in _IDS)
    catalog = json.loads((public / "catalog.json").read_text())
    guide = next(item for item in catalog["pages"] if item["slug"] == "docs/get-started")
    assert [h["anchor"] for h in guide["content"]["headings"]] == _IDS


def test_raw_html_preserves_explicit_ids_and_assigns_unique_missing_ones(tmp_path: Path) -> None:
    from furatena.catalog.sources.adapters.html import HtmlAdapter

    body = (
        '<article><h2 class="large">Cross-<em>format</em> linking</h2>'
        '<h2>Cross-format linking</h2>\n<h2 id="cross-format-linking">Later</h2>'
        '<h3 id="Keep_ID">Explicit</h3><!-- <h2>ignored</h2> --></article>'
    )
    source = PageSource(
        path=tmp_path / "page.html",
        content_format="html",
        meta={},
        body=body,
        source_path="page.html",
        url="/page/",
        slug="page",
    )
    adapter = HtmlAdapter()
    parsed, _ = adapter.parse(body)
    page = adapter.adapt(
        source,
        stubs={},
        render_markdown=str,
        get_backlinks=lambda _: [],
        content_root=tmp_path,
        document=parsed,
    )
    ids = ["cross-format-linking-1", "cross-format-linking-2", "cross-format-linking", "Keep_ID"]
    assert _Headings(page.body_html).ids == ids
    assert [item.anchor for item in page.toc] == ids
    assert page.content_ir == parsed
    assert "<!-- <h2>ignored</h2> -->" in page.body_html


def test_step_markers_cannot_shadow_heading_targets(tmp_path: Path) -> None:
    from furatena.catalog.loader import DocCatalog

    (tmp_path / "page.md").write_text(
        "::::{steps}\n:::{step} SessionMiddleware\n\nFirst.\n:::{/step}\n"
        ":::{step} SessionMiddleware\n\nSecond.\n:::{/step}\n::::{/steps}\n\n"
        "## SessionMiddleware\n\nBody.\n"
    )
    node = DocCatalog(tmp_path, autodoc=False).get("/page/")
    assert node is not None
    assert node.body_html.count('id="sessionmiddleware"') == 1
    assert '<h2 id="sessionmiddleware">' in node.body_html
    assert [entry.anchor for entry in node.toc] == ["sessionmiddleware"]
    for suffix in ("-1", "-2"):
        assert f'id="sessionmiddleware{suffix}"' in node.body_html
        assert f'href="#sessionmiddleware{suffix}"' in node.body_html


def test_shadowed_source_cannot_supply_another_api_toc(tmp_path: Path) -> None:
    from furatena.catalog.loader import DocCatalog

    (tmp_path / "api").mkdir()
    (tmp_path / "api/_index.md").write_text("# Old heading\n\nOld content.\n")
    element = SimpleNamespace(
        qualified_name="api",
        name="api",
        description="New body.",
        element_type="module",
        children=[],
        source_file=Path("api.py"),
    )
    node = _module_doc_node(element, output_prefix="", display_name="API", weight=1, config={})
    catalog = DocCatalog(
        tmp_path, autodoc_config=tmp_path / "config.yaml", cached_autodoc_nodes=[node]
    )
    assert len(catalog.nodes) == 1
    assert catalog.get("/api/") == catalog.nodes[0]
    assert [item.anchor for item in catalog.nodes[0].toc] == ["api"]
    assert catalog.nodes[0].node_id not in catalog.ast_documents()


def test_audit_checks_toc_fragments_after_parsing_the_entire_page(tmp_path: Path) -> None:
    from furatena.catalog.artifact_audit import audit_static_artifacts

    (tmp_path / "index.html").write_text(
        '<a href="#ok" data-toc-item="#ok">Valid</a>'
        '<a href="#none" data-toc-item="#none">Missing</a>'
        '<a href="#two" data-toc-item="#two">Ambiguous</a>'
        '<a href="#wrong" data-toc-item="#ok">Mismatch</a>'
        '<a href="#unrelated">Ordinary fragment</a>'
        '<h2 id="ok">OK</h2><li id="two">Step</li><h2 id="two">Heading</h2>'
    )
    result = audit_static_artifacts(tmp_path, base_path="/manual", site_url="https://example.org")
    assert {(item.target, item.code) for item in result.findings} == {
        ("#none", "toc-fragment"),
        ("#two", "toc-fragment"),
        ("#wrong", "toc-target"),
        ("#unrelated", "missing-fragment"),
    }
