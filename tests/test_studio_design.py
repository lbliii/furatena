"""Failures the Studio design checks must catch before launching a browser."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest


@pytest.fixture
def design(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from scripts import check_studio_design

    return check_studio_design


def test_new_page_label_is_checked_after_rendering(design) -> None:
    header = """
      {% let action = "Review & save" if author_studio.mode == "create" else "Review" %}
      <summary aria-label="{{ action }}"><span>{{ action }}</span></summary>
      <button>{{ 'Create file' if author_studio.mode == 'create' else 'Update file' }}</button>
      <span role="status">Private draft saved</span>
      <button hidden title="Retry autosave">Retry autosave</button>
    """
    assert not design.check_header(header, "edit")
    assert "Remove the Save action" in str(design.check_header(header, "create"))


@pytest.mark.parametrize(
    ("control", "message"),
    [
        ('<button aria-label="Create draft file">Create file</button>', "accessible name"),
        ('<button title="Apply changes">Create file</button>', "tooltip"),
        ('<button aria-label="Save"></button>', "Remove the Save action"),
        ('<input type="submit" value="Save draft">', "Remove the Save action"),
    ],
)
def test_toolbar_names(design, control: str, message: str) -> None:
    errors = design.check_header(f"<summary>Review</summary>{control}", "create")
    assert message in str(errors)


def test_sizing_checks_follow_nested_css_and_reader_tokens(design) -> None:
    reader = ":root { --reader-target: 30px; }"
    css = """
    :root { --studio-tool: var(--reader-target, 30px); }
    @container studio (width < 40rem) {
        .fura-writing-bar {
            padding: 0;
            & button { min-height: var(--studio-tool); }
            & button::after { width: 4px; }
        }
    }
    """
    assert not design.check_css(css, reader)
    assert "undefined token --studio-typo" in str(
        design.check_css(css.replace("var(--studio-tool)", "var(--studio-typo)"), reader)
    )
    assert "must use var(--reader-target)" in str(
        design.check_css(css.replace("var(--reader-target, 30px)", "30px"), reader)
    )
    for bad in ("28px", "1.25rem", "calc(var(--studio-tool) - 4px)"):
        errors = design.check_css(css.replace("var(--studio-tool)", bad), reader)
        assert len(errors) == 1 and "min-height" in errors[0] and bad in errors[0]


def test_stale_generated_header_names_the_copy(design, tmp_path: Path) -> None:
    for path in design.FILES:
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(design.ROOT / path, tmp_path / path)
    assert not design.check(tmp_path)
    view = design.VIEWS[1]
    (tmp_path / view).write_text("<header>stale</header>")
    errors = design.check(tmp_path)
    assert len(errors) == 1 and str(view) in errors[0] and "render.sh" in errors[0]
