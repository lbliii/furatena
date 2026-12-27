"""Reader-visible callouts in catalog, semantic chunks and bounded search records."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from patitas import extract_text

from furatena.catalog.chunks import chunk_node
from furatena.catalog.export import search_json
from furatena.catalog.loader import DocCatalog
from furatena.catalog.node_text import plain_text


def _catalog(root: Path, source: str) -> DocCatalog:
    docs = root / "docs"
    docs.mkdir()
    (docs / "guide.md").write_text("---\ntitle: Guide\n---\n" + source)
    return DocCatalog(root, autodoc=False)


@pytest.mark.parametrize("kind", ["note", "tip", "warning", "danger"])
def test_callout_text_is_scoped_to_search(tmp_path: Path, kind: str) -> None:
    source = (
        f"# Guide\n\n:::{{{kind}}} **Zircon** [boundary](/internal-target/)\n"
        ":class: unrelated-option\n\nKeep the [existing pin](/install/).\n:::\n"
    )
    catalog = _catalog(tmp_path, source)
    node = catalog.get_by_slug("docs/guide")
    assert node is not None
    documents = catalog.ast_documents()
    doc = documents[node.node_id]
    assert "Zircon" not in extract_text(doc, source=node.body_md)
    assert catalog.search("Zircon") == [node]
    assert node.toc[0].anchor == "guide"
    entry = search_json(catalog)["entries"][0]
    section = entry["sections"][0]
    assert section["anchor"] == "guide"
    chunk = next(c for c in chunk_node(node, documents=documents) if c.chunk_id.endswith("#guide"))
    for text in (
        node.body_text,
        plain_text(node, doc),
        node.sections[0].text,
        chunk.text,
        entry["snippet"],
        section["body"],
    ):
        assert text.count("Zircon boundary") == text.count("Keep the existing pin.") == 1
        assert all(
            token not in text
            for token in ("unrelated-option", "internal-target", "/install/", ":::")
        )


def test_late_titles_keep_section_limits_and_fragments(tmp_path: Path) -> None:
    catalog = _catalog(
        tmp_path,
        "# Guide\n\nBefore.\n\n## Options\n\n"
        + "Reader's context. " * 150
        + "\n\n:::{note} Testing Tip\nA.\n:::\n\n:::{tip} Second title\nB.\n:::\n"
        + "\n## Options\n\nA different section.\n",
    )
    blocks = search_json(catalog)["entries"][0]["sections"]
    assert len(blocks) == 3
    assert blocks[1]["anchor"] == "options" and blocks[2]["anchor"] != "options"
    assert len(blocks[1]["body"]) <= 500
    assert blocks[1]["body"].startswith("Reader's context.")
    for title in ("Testing Tip", "Second title"):
        assert blocks[1]["body"].count(title) == 1
        assert title not in blocks[0]["body"] and title not in blocks[2]["body"]


def test_intro_and_nested_callouts_exclude_hidden_pages(tmp_path: Path) -> None:
    _catalog(
        tmp_path,
        "Intro. " * 60 + "\n\n:::{tip} Early signal\nBefore.\n:::\n\n"
        "# Details\n\n::::{dropdown} Outer\n:::{note} Inner signal\nAfter.\n:::\n::::\n",
    )
    (tmp_path / "docs/private.md").write_text(
        "---\ntitle: Secret\nvisibility: private\n---\n# Secret\n\n:::{tip} PrivateCanary\nBody.\n:::\n"
    )
    catalog = DocCatalog(tmp_path, autodoc=False, include_private=True)
    assert catalog.get_by_slug("docs/private") is not None
    index = search_json(catalog)
    assert "PrivateCanary" not in json.dumps(index)
    entry = index["entries"][0]
    assert len(entry["snippet"]) <= 240
    assert "Early signal" in entry["snippet"]
    assert "Inner signal" in entry["sections"][0]["body"]
    assert "Early signal" not in entry["sections"][0]["body"]


def test_headingless_callout_and_literal_control(tmp_path: Path) -> None:
    catalog = _catalog(
        tmp_path,
        ":::{note} Version & **compatibility**!\n:class: internal-option\n\nBody.\n:::\n\n"
        "~~~md\n:::{tip} Literal\nExample.\n:::\n~~~\n",
    )
    node = catalog.get_by_slug("docs/guide")
    assert node is not None
    section = search_json(catalog)["entries"][0]["sections"][0]
    assert section["anchor"] == ""
    assert chunk_node(node)[-1].url == node.url
    for text in (node.body_text, node.sections[0].text, section["body"]):
        assert "Version & compatibility! Body." in text
        assert "internal-option" not in text
        assert ":::{tip} Literal" in text


def test_search_preserves_non_markdown_native_documents(tmp_path: Path) -> None:
    from furatena.catalog.sources import MountSourceConfig

    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "legacy.html").write_text(
        "---\ntitle: Legacy\n---\n<h1>Legacy</h1><p>Still visible.</p>"
    )
    config = MountSourceConfig.from_mount_dict({"extensions": [".html"]})
    catalog = DocCatalog(tmp_path, autodoc=False, source_config=config)
    assert "Still visible." in search_json(catalog)["entries"][0]["snippet"]


def test_search_reaches_visible_cards_callouts_and_code_tabs(tmp_path: Path) -> None:
    catalog = _catalog(
        tmp_path,
        """## Setup

::::{cards}
:::{card} Installation
:link: ./installation/
:description: Use Quicksilver to install
:icon: privateicon
Set up the environment.
:::{/card}
:::{card} Scaffold
Create a workspace.
:::{/card}
::::{/cards}

:::{tip} Zircon boundary
Testing tip.
:::

::::{tabs}
:::{tab-item} Tungsten
~~~bash
run frobnicate
~~~
:::{/tab-item}
:::{tab-item} Unreleased
:disabled: true
PrivateCanary
:::{/tab-item}
::::{/tabs}
""",
    )
    node = catalog.get_by_slug("docs/guide")
    assert node is not None
    entry = search_json(catalog)["entries"][0]
    section = entry["sections"][0]
    assert section["anchor"] == "setup"
    for term in ("Installation", "Quicksilver", "Zircon", "Tungsten", "frobnicate"):
        assert catalog.search(term) == [node]
        assert term in section["body"]
    for text in (node.body_text, section["body"], entry["snippet"]):
        assert "environment.Scaffold" not in text
        assert not any(
            part in text for part in ("privateicon", "./installation/", ":::", "PrivateCanary")
        )


async def test_live_section_results_include_card_and_example_labels(tmp_path: Path) -> None:
    from chirp.testing import TestClient

    from furatena.catalog.docs_app import DocsApp
    from tests.support import write_inline_mounts

    content = tmp_path / "content"
    content.mkdir()
    _catalog(
        content,
        """## Examples

::::{cards}
:::{card} Tourmaline
:description: Quicksilver loader
:link: /docs/guide/
Setup instructions.
:::{/card}
::::{/cards}

:::{tip} Zircon boundary
Keep the pin.
:::

::::{tabs}
:::{tab-item} Tungsten
~~~bash
run frobnicate
~~~
:::{/tab-item}
::::{/tabs}
""",
    )
    config = tmp_path / "docs.yaml"
    write_inline_mounts(config, content)
    app = DocsApp.from_paths(config, repo_root=tmp_path, autodoc=False)
    client = TestClient(app.create_app())
    for term in ("Tourmaline", "Quicksilver", "Zircon", "Tungsten", "frobnicate"):
        for path in ("/search", "/search/suggest"):
            response = await client.get(f"{path}?q={term}", headers={"HX-Request": "true"})
            assert response.status == 200
            assert 'href="/docs/guide#examples"' in response.text, (term, path)
