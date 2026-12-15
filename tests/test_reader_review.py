"""Site-aware theme tools must catch real regressions in the installed Docs shell."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from furatena.catalog.presentation_tooling import review_presentation_site
from furatena.cli.main import run_command

pytestmark = [pytest.mark.browser, pytest.mark.browser_full, pytest.mark.browser_smoke]


def test_official_reader_matches_installed_docs(tmp_path: Path) -> None:
    root = Path(__file__).parents[1] / "app"
    result = review_presentation_site(root, tmp_path)
    assert result.ok, result.report["findings"]
    assert len(result.report["captures"]) == 9
    for pair in result.report["captures"]:
        assert pair["candidate"]["width"] == pytest.approx(
            {390: 351, 1024: 661, 1440: 690}[pair["width"]], abs=1
        )
        assert pair["candidate"]["titleSize"] == pair["reference"]["titleSize"]


def test_site_preview_and_detected_regressions(tmp_path: Path) -> None:
    root = tmp_path / "site"
    folder = root / "presentation/variants"
    folder.mkdir(parents=True)
    config = root / "docs.yaml"
    config.write_text("presentation:\n  layout: docs\n  skin: vanilla\n  variant: orchard\n")
    (folder / "orchard.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "skin": "vanilla",
                "colors": {
                    "light": {"canvas": "#ffffff", "ink": "#181818", "accent": "#385500"},
                    "dark": {"canvas": "#161616", "ink": "#f5f5f5", "accent": "#ccff38"},
                },
            }
        )
    )
    args = ["--app-root", str(root), "theme"]
    result = run_command([*args, "preview"])
    assert result and result.ok, result
    output = root / ".fura-preview"
    report = json.loads((output / "conformance.json").read_text())
    assert report["ok"] and report["presentation"]["variant"]["source"] == "site"
    assert report["captures"][0]["candidate"]["link"] == "rgb(56, 85, 0)"
    assert report["captures"][1]["candidate"]["menu"] == "rgb(22, 22, 22)"
    assert report["captures"][2]["candidate"]["menu"] == "rgb(0, 0, 0)"
    assert "data:image/png;base64," in (output / "index.html").read_text()
    assert str(root) not in (output / "conformance.json").read_text()
    checked = run_command([*args, "preview", "--check"])
    assert checked and checked.ok, checked
    config.write_text(config.read_text() + "theme:\n  overrides:\n    styles: theme/broken.css\n")
    (root / "theme").mkdir()
    (root / "theme/broken.css").write_text("""
      @media(min-width:1300px){.chirp-theme-docs-layout{width:1330px!important}}
      @media(prefers-color-scheme:dark){
          [data-fura-part=page-actions-menu]{background:#fffdf8!important}
      }
      [data-fura-part=backlinks] a{color:blue!important}
    """)
    failed = run_command([*args, "conformance"])
    assert failed and not failed.ok
    findings = failed.data["report"]["findings"]
    assert {f["field"] for f in findings} == {"menu", "link", "width"}
    assert all(f["mode"] == "dark" for f in findings if f["field"] == "menu")
    assert all(f["width"] == 1440 for f in findings if f["field"] == "width")


def test_structural_skin_can_change_dimensions_and_ship_variants(tmp_path: Path) -> None:
    from furatena.catalog.theme_init import init_theme_pack

    root = tmp_path / "site"
    folder = root / "presentation/wide"
    init_theme_pack(folder, kind="skin", identity="wide")
    (folder / "styles.css").write_text("body.fura-root {--reader-width:96%}")
    (folder / "variants").mkdir()
    (folder / "variants/print.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "skin": "wide",
                "colors": {
                    "light": {"canvas": "#ffffff", "ink": "#181818", "accent": "#404040"},
                    "dark": {"canvas": "#161616", "ink": "#f5f5f5", "accent": "#eeeeee"},
                },
            }
        )
    )
    (root / "docs.yaml").write_text(
        "presentation:\n  layout: docs\n  skin: wide\n  variant: print\n  trusted_capabilities: [scripts]\n"
    )
    result = review_presentation_site(root, tmp_path / "review")
    assert result.ok, result.report["findings"]
    assert result.report["presentation"]["variant"]["source"] == "skin"
    desktop = next(item for item in result.report["captures"] if item["width"] == 1440)
    assert desktop["candidate"]["width"] == pytest.approx(912, abs=1)
    assert desktop["reference"]["width"] == pytest.approx(690, abs=1)
