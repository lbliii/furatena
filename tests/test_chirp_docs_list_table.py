"""List-table inline markdown rendering."""

from __future__ import annotations

import sys
from pathlib import Path

from kida import Environment, FileSystemLoader

REPO = Path(__file__).resolve().parents[1]
APP_ROOT = REPO / "app"

sys.path.insert(0, str(REPO / "src"))

from furatena.catalog.directives.html import render_inline_cell
from furatena.catalog.directives.kida_render import render_directive


def test_render_inline_cell_preserves_markers_inside_code() -> None:
    html = render_inline_cell("`Template.inline(source, **ctx)` / `InlineTemplate(source, **ctx)`")
    assert html == (
        "<code>Template.inline(source, **ctx)</code> / <code>InlineTemplate(source, **ctx)</code>"
    )


def test_list_table_cells_are_not_double_escaped() -> None:
    cell = render_inline_cell("`App`")
    html = render_directive(
        "table",
        headers=["Name", "Job"],
        body_rows=[[cell, "The application."]],
        widths=None,
        extra_class="",
    )
    assert "<code>App</code>" in html
    assert "&lt;code&gt;" not in html


def test_owned_table_and_callout_render_with_only_furatena_templates() -> None:
    templates = REPO / "src" / "furatena" / "catalog" / "_templates"
    env = Environment(loader=FileSystemLoader(str(templates)), autoescape=True)
    table = env.get_template("directives/table.html").render(
        caption="Terms & definitions",
        headers=["Example"],
        body_rows=[["<plain text>"], [render_inline_cell("`Name`")]],
        widths=["100%"],
        extra_class="local-table",
    )
    assert (
        '<caption class="chirp-theme-directive-table__caption">Terms &amp; definitions</caption>'
        in table
    )
    assert 'scope="col">Example</th>' in table
    assert '<col style="width: 100%">' in table
    assert "chirp-theme-directive-table local-table" in table
    assert "&lt;plain text&gt;" in table
    assert "<code>Name</code>" in table

    callout = env.get_template("directives/callout.html").render(
        title="Tea & sugar",
        variant="warning",
        admonition_name="warning",
        extra_class="local-callout",
        body="<em>Already rendered</em>",
    )
    assert "<aside " in callout and "</aside>" in callout
    assert "chirp-theme-directive-admonition--warning local-callout" in callout
    assert "Tea &amp; sugar" in callout
    assert "<em>Already rendered</em>" in callout
