"""Regression cases for MyST literal boundaries and Markdown migration warnings."""

from __future__ import annotations

from pathlib import Path

import pytest
from patitas.nodes import Document, FencedCode

from furatena.catalog.check import check_content_lint, check_unresolved_references
from furatena.catalog.directives.registry import create_directive_registry
from furatena.catalog.format_compat import myst_compatibility_findings
from furatena.catalog.loader import DocCatalog
from furatena.catalog.sources import MountSourceConfig
from furatena.catalog.sources.adapters.myst import MystMarkdownAdapter, myst_to_markdown


def test_only_real_directives_and_roles_are_lowered_and_reported() -> None:
    literal = "````markdown\n```{unknown-panel}\n{term}`Demo` and {doc}`Example`\n```\n````\n"
    source = (
        f"{literal}\n"
        "```{note} More\n"
        "{ref}`Intro <intro>` and `` {term}`Code` ``\n"
        "```\n\n"
        "\\{term}`Example` and {doc}`Install <install>`\n"
    )
    expected = (
        f"{literal}\n"
        ":::{note} More\n"
        "[Intro](#intro) and `` {term}`Code` ``\n"
        ":::\n\n"
        "\\{term}`Example` and [Install](/install/)\n"
    )
    assert myst_to_markdown(source) == expected
    findings = myst_compatibility_findings(
        source, source_path="guide.myst", known_directives=create_directive_registry().names
    )
    assert [(f.line, f.construct) for f in findings] == [
        (7, "MyST directive '{note}'"),
        (8, "MyST role '{ref}'"),
        (11, "MyST role '{doc}'"),
    ]


@pytest.mark.parametrize(
    "literal",
    [
        "> ```python\n> {ref}`inside`\n> ```",
        "`` several\n{ref}`inside` lines ``",
        "\t{doc}`inside`",
        "~~~python\r\n{ref}`inside`\r\n~~~~",
    ],
)
def test_links_resume_after_literal(literal: str) -> None:
    assert myst_to_markdown(f"{literal}\n\n{{doc}}`after`") == f"{literal}\n\n[after](/after/)"


def test_open_fence_protects_examples_until_eof() -> None:
    source = "````md\n```{note}\n{ref}`example`\n```\n"
    assert myst_to_markdown(source) == source


def test_escaped_opener_and_literal_backslash_are_distinct() -> None:
    assert (
        myst_to_markdown(r"\{ref}`text` and \\{ref}`link`") == r"\{ref}`text` and \\[link](#link)"
    )


@pytest.mark.parametrize("old, new", [("Intro", "Start"), ("See", "Copy"), ("Read", "Open")])
def test_edited_role_examples_match_clean_parse(old: str, new: str) -> None:
    source = (
        "{ref}`Intro <intro>`\n\n"
        "```markdown\nSee {ref}`Intro <intro>`.\n```\n\n"
        "Read {doc}`Install <install>`.\n"
    )
    adapter = MystMarkdownAdapter()
    previous, _ = adapter.parse(source)
    edited = source.replace(old, new)
    document, ir = adapter.parse_incremental(edited, previous, previous_body=source)
    clean, expected_ir = adapter.parse(edited)
    assert ir == expected_ir
    assert isinstance(document, Document)
    code = document.children[1]
    assert isinstance(code, FencedCode)
    assert code.get_code(myst_to_markdown(edited)) == edited.splitlines(keepends=True)[3]
    assert document == clean


@pytest.mark.parametrize("name", ["note", "tip"])
def test_check_locates_only_the_real_legacy_opener(tmp_path: Path, name: str) -> None:
    opener = f":::{name}[Migration]"
    (tmp_path / "guide.md").write_text(
        f"```md\n{opener}\n:::\n```\n\n"
        f"    {opener}\n\n"
        f"{opener}\nFirst body.\n:::\n\n"
        f":::{{{name}}} Migration\nSecond body.\n:::\n",
        encoding="utf-8",
    )
    errors, warnings = check_content_lint(DocCatalog(tmp_path, autodoc=False))
    assert not errors
    assert len(warnings) == 1
    assert warnings[0].startswith("guide.md:8:")
    assert f":::{{{name}}} Migration" in warnings[0]


def test_checklist_fallback_does_not_promise_progress_tracking(tmp_path: Path) -> None:
    (tmp_path / "guide.md").write_text(
        ":::{checklist} Prerequisites\n:show-progress:\n"
        "- [ ] Install Python 3.14\n:::{/checklist}\n",
        encoding="utf-8",
    )
    assert create_directive_registry().get("checklist") is None
    catalog = DocCatalog(tmp_path, autodoc=False)
    page = catalog.get_by_slug("guide")
    assert page is not None
    assert "Prerequisites" in page.body_html
    assert "Install Python 3.14" in page.body_html
    assert 'type="checkbox" disabled' in page.body_html
    errors, warnings = check_content_lint(catalog)
    assert not errors
    assert len(warnings) == 1
    assert "guide.md:1: unknown directive: checklist" in warnings[0]
    assert "progress" in warnings[0]
    assert "task list" in warnings[0]


@pytest.mark.parametrize("extension", ["myst", "md"])
def test_check_resolves_prose_without_checking_literal_targets(
    tmp_path: Path, extension: str
) -> None:
    target = "Guide <guide>" if extension == "myst" else "guide"
    (tmp_path / f"guide.{extension}").write_text("# Guide\n", encoding="utf-8")
    (tmp_path / f"start.{extension}").write_text(
        f"See {{doc}}`{target}`.\n\n"
        "```python\n{doc}`not-a-link`\n```\n\n"
        "`` {xref}`sample` `` and \\{py}`example`\n\n"
        "Read {doc}`missing`.\n",
        encoding="utf-8",
    )
    config = MountSourceConfig.from_mount_dict({"extensions": [f".{extension}"]})
    catalog = DocCatalog(tmp_path, autodoc=False, source_config=config)
    assert check_unresolved_references(catalog) == [
        f"start.{extension}:9: unresolved reference {{doc}}`missing`"
    ]
