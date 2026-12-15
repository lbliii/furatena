"""The public registry, Content IR, search, stored AST and incremental edits agree."""

from __future__ import annotations

from pathlib import Path

import pytest
from patitas.directives.registry import DirectiveRegistry
from patitas.errors import DirectiveContractError

from furatena.catalog.ast_store import document_from_json, document_to_json
from furatena.catalog.content_ir import collect_content_ir_urls
from furatena.catalog.render import DocsRenderer

CARDS = """## Go further

:::{cards}
- [Install](/docs/install/) {icon=book badge=Core description="Choose a package manager"}
  Read the **guide**.
- [Next](/docs/next/) {description="Deploy the app"}
:::
"""
EXPLICIT = """## Go further

:::{cards}
:::{card} Install
:link: /docs/install/
:badge: Core
:icon: book
:description: Choose a package manager
Read the **guide**.
:::{/card}
:::{card} Next
:link: /docs/next/
:description: Deploy the app
:::{/card}
:::{/cards}
"""
STEPS = """::::{steps}
:start: 4
### Make `app.py` ###

- First
  - Nested

#### Keep this heading
:::{note}
Read this.
:::
### Run

```text
### Inside a fence
```
::::{/steps}
"""
TABS = """:::{tabs}
### One
First
### Two
Second
:::
"""


@pytest.mark.parametrize("source", [CARDS, STEPS, TABS])
def test_native_groups_or_actionable_error_on_old_parser(source: str) -> None:
    renderer = DocsRenderer()
    if not hasattr(DirectiveRegistry, "compact_groups"):
        with pytest.raises(DirectiveContractError, match="explicit child directives"):
            renderer.parse(source)
        return
    document, ir = renderer.parse(source)
    assert ir is not None
    restored = document_from_json(document_to_json(document))
    assert restored == document
    html = renderer.render_document(restored, source=source)
    if source == CARDS:
        explicit, _ = renderer.parse(EXPLICIT)
        assert html == renderer.render_document(explicit, source=EXPLICIT)
        assert collect_content_ir_urls(ir) == {"/docs/install/", "/docs/next/"}
        assert ir.directives[1].options["description"] == "Choose a package manager"
    elif source == STEPS:
        assert [d.name for d in ir.directives] == ["steps", "step", "note", "step"]
        assert [d.options["step_number"] for d in ir.directives if d.name == "step"] == [4, 5]
        assert "<code>app.py</code>" in html
        assert "Inside a fence" in html and "Keep this heading" in html
    else:
        assert html.count('class="fura-tab-panel"') == 2
        assert not ir.headings
    changed = source.replace("Install", "Upgrade").replace("Make", "Edit").replace("Two", "Other")
    assert renderer.parse_incremental(changed, restored, previous_source=source) == renderer.parse(
        changed
    )


@pytest.mark.parametrize("source", [EXPLICIT, CARDS])
def test_source_to_search_at_card_boundaries(tmp_path: Path, source: str) -> None:
    from furatena.catalog import DocCatalog

    if not hasattr(DirectiveRegistry, "compact_groups"):
        if source == CARDS:
            with pytest.raises(DirectiveContractError, match="compact group support"):
                DocsRenderer().parse(source)
        else:
            assert "Choose a package manager" in DocsRenderer().render_document(
                DocsRenderer().parse(source)[0], source=source
            )
        return
    root = tmp_path / "content"
    (root / "docs").mkdir(parents=True)
    (root / "docs/indexable.md").write_text("---\ntitle: Guide\n---\n" + source)
    catalog = DocCatalog(root, autodoc=False, autodoc_config=None)
    node = catalog.get_by_slug("docs/indexable")
    assert node is not None
    text = "Install Choose a package manager Read the guide. Next Deploy the app"
    assert text in node.body_text
    assert text in node.sections[0].text
    assert node in catalog.search("manager")

    from furatena.catalog.chunks import chunk_node
    from furatena.catalog.export import search_json

    entry = search_json(catalog)["entries"][0]
    section = entry["sections"][0]
    assert section["anchor"] == "go-further"
    chunk = next(c for c in chunk_node(node) if c.chunk_id.endswith("#go-further"))
    for value in (entry["snippet"], section["body"], chunk.text):
        assert value.count(text) == 1
        assert all(token not in value for token in ("/docs/install/", "Core", "book", ":::"))


def test_headingless_cards_use_readable_labels_after_an_edit() -> None:
    from furatena.catalog.patitas_bridge import search_text
    from furatena.catalog.text import derive_sections

    source = (
        EXPLICIT.split("\n\n", 1)[1]
        .replace("Install", "**Install**")
        .replace("Choose a package manager", "Use [Pine](/internal-target/) & `uv`")
    )
    renderer = DocsRenderer()
    document, _ = renderer.parse(source)
    restored = document_from_json(document_to_json(document))
    updated = source.replace("Pine", "Birch")
    changed, ir = renderer.parse_incremental(updated, restored, previous_source=source)
    assert changed is not None
    expected = "Install Use Birch & uv Read the guide. Next Deploy the app"
    assert search_text(changed, updated) == expected
    assert derive_sections(ir, changed, source=updated)[0].text == expected


@pytest.mark.parametrize(
    "source",
    [
        ':::{cards}\n- [A](/a/) {badge="broken}\n:::',
        ":::{cards}\n- [A](javascript:alert)\n:::",
        ":::{steps}\n### A\n## B\n:::",
        ":::{tabs}\n### A\n:::{tab} B\nWrong\n:::\n:::",
    ],
)
def test_invalid_compact_groups_cannot_render_as_valid_grids(source: str) -> None:
    with pytest.raises(DirectiveContractError, match=r"cards|tabs|steps"):
        DocsRenderer().parse(source)


def test_unrelated_markdown_is_untouched() -> None:
    src = "- [Link](/go/) {icon=book}\n\n### Title\n\n```markdown\n" + TABS + "```\n"
    renderer = DocsRenderer()
    document, ir = renderer.parse(src)
    assert not ir.directives
    assert len(ir.headings) == 1
    assert "{icon=book}" in renderer.render_document(document, source=src)


def test_failed_group_reaches_check_and_cannot_replace_a_frozen_catalog(tmp_path: Path) -> None:
    from furatena.catalog.check import check_catalog_content
    from furatena.catalog.exceptions import ContentParseError
    from furatena.catalog.freeze import FreezeCatalogOptions, freeze_catalog
    from furatena.catalog.registry import CatalogRegistry

    root = tmp_path / "site"
    source = root / "content/docs"
    source.mkdir(parents=True)
    config = root / "docs.yaml"
    config.write_text("mounts: mounts.yaml\nsite:\n  name: Handbook\n")
    mounts = root / "mounts.yaml"
    mounts.write_text(
        "mounts:\n  - id: guide\n    label: Guide\n    default: true\n    content_root: content\n"
    )
    (source / "demo.md").write_text(
        '---\ntitle: Demo\n---\n:::{cards}\n- [Home](/) {badge="broken}\n:::\n'
    )
    catalog = CatalogRegistry.from_config(mounts, repo_root=root, app_root=root, autodoc=False)
    errors, _ = check_catalog_content(catalog)
    assert any("docs/demo.md" in message and "cards" in message for message in errors)
    out = tmp_path / "frozen"
    out.mkdir()
    saved = out / "catalog.json"
    saved.write_text("last good catalog")
    with pytest.raises(ContentParseError, match=r"docs/demo\.md.*cards"):
        freeze_catalog(FreezeCatalogOptions(config, root, root, out, autodoc=False))
    assert saved.read_text() == "last good catalog"


@pytest.mark.parametrize("source", [EXPLICIT, CARDS])
def test_cards_use_only_known_bundled_icons(source: str) -> None:
    if source == CARDS and not hasattr(DirectiveRegistry, "compact_groups"):
        pytest.skip("Compact groups require Patitas 0.5")
    renderer = DocsRenderer()
    html = renderer.render_document(renderer.parse(source)[0], source=source)
    assert html.count('class="fura-icon icon-book" aria-hidden="true"') == 1
    unknown = source.replace("book", "not-a-bundled-icon")
    html = renderer.render_document(renderer.parse(unknown)[0], source=unknown)
    assert "fura-card__icon" not in html
