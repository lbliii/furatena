"""Exercise the public Docs reader contract through real site resolution."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from furatena.catalog.brand import brand_from_data, initial_brand
from furatena.catalog.config import load_docs_config
from furatena.catalog.presentation_pack import PresentationPackError, resolve_presentation
from furatena.catalog.reader_contract import reader_contract, variant_schema
from furatena.catalog.seo_theme import social_theme
from furatena.catalog.theme import DocsTheme
from furatena.cli.main import run_command


def _site(root: Path) -> Path:
    root.mkdir(exist_ok=True)
    (root / "docs.yaml").write_text(
        "presentation:\n  layout: docs\n  skin: vanilla\n  variant: orchard\n"
    )
    path = root / "presentation/variants/orchard.json"
    path.parent.mkdir(parents=True)
    path.write_text(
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
    return path


def test_registry_matches_installed_snapshot_and_styles() -> None:
    root = Path(__file__).parents[1] / "src/furatena"
    for filename, expected in [
        ("reader-contract.json", reader_contract()),
        ("reader-variant-v1.schema.json", variant_schema()),
    ]:
        assert json.loads((root / "catalog/schemas" / filename).read_text()) == expected
    css = (root / "catalog/browser_assets/css/reader-scale.css").read_text()
    css += (root / "themes/furatena/assets/css/components/docs-reader.css").read_text()
    for name, role in reader_contract()["roles"].items():
        assert name in css
        assert role["default"] in css
        for alias in role["aliases"]:
            assert alias in css
    assert set(reader_contract()["parts"]) == {"article-header", "page-actions", "backlinks"}


def test_variant_is_data_only_and_invalidates_warm_builds(tmp_path: Path) -> None:
    path = _site(tmp_path)
    config = load_docs_config(tmp_path / "docs.yaml")
    control = DocsTheme.from_docs_config(
        replace(config, presentation=replace(config.presentation, variant=None))
    )
    selected = DocsTheme.from_docs_config(config)
    assert selected.stylesheet_hrefs == control.stylesheet_hrefs
    assert selected.template_roots == control.template_roots
    assert selected.presentation.capabilities == control.presentation.capabilities
    assert selected.presentation.content_digest != control.presentation.content_digest
    assert social_theme(config, selected).accent == (56, 85, 0)
    assert str(tmp_path) not in json.dumps(selected.presentation.to_dict())
    path.write_text(path.read_text().replace("#385500", "#125566"))
    warm = DocsTheme.from_docs_config(config)
    fresh = DocsTheme.from_docs_config(config, state_root=tmp_path / "fresh")
    assert (
        warm.presentation.content_digest
        == fresh.presentation.content_digest
        != selected.presentation.content_digest
    )

    def css(theme: DocsTheme) -> str:
        mount = next(m for m in theme.static_mounts if m.url_prefix == "/docs-theme/generated")
        return (mount.directory / "theme-preset.css").read_text()

    assert css(warm) == css(fresh)
    assert "#125566" in css(warm) and "#125566" not in css(selected)
    assert "#385500" in css(selected) and "#385500" not in css(control)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('"schema_version": 1', '"schema_version": 2'),
        ('"skin": "vanilla"', '"skin": "ocean"'),
        ('"skin": "vanilla"', '"skin": "vanilla", "skin": "vanilla"'),
        ('"light":', '"day":'),
        ('"ink":', '"width":"110%", "ink":'),
        ("#385500", "red; background:url(file:///private)"),
        ("#385500", "#ffffff"),
        ("#ccff38", "#222222"),
    ],
)
def test_invalid_variant_blocks_render(tmp_path: Path, old: str, new: str) -> None:
    path = _site(tmp_path)
    path.write_text(path.read_text().replace(old, new))
    with pytest.raises(PresentationPackError, match=r"orchard\.json"):
        DocsTheme.from_docs_config(load_docs_config(tmp_path / "docs.yaml"))


def test_variant_stays_bound_to_skin_and_site(tmp_path: Path) -> None:
    path = _site(tmp_path)
    config = load_docs_config(tmp_path / "docs.yaml")
    for choice in (
        {"variant": "../outside"},
        {"variant": "missing"},
        {"layout": "vanilla"},
        {"skin": None},
    ):
        with pytest.raises(PresentationPackError):
            resolve_presentation(
                replace(config, presentation=replace(config.presentation, **choice))
            )
    path.rename(tmp_path / "outside.json")
    path.symlink_to(tmp_path / "outside.json")
    with pytest.raises(PresentationPackError, match="symbolic"):
        resolve_presentation(config)


def test_brand_kit_priority_and_governance(tmp_path: Path) -> None:
    _site(tmp_path)
    config = load_docs_config(tmp_path / "docs.yaml")
    brand = brand_from_data(
        tmp_path / "brand.yaml", initial_brand("Brand"), site="team", team="docs"
    )
    resolved = resolve_presentation(config.with_brand(brand)).record.variant
    assert resolved and resolved.source == "brand" and resolved.light == brand.light
    assert not resolved.css()
    inherited = resolve_presentation(
        config.with_brand(replace(brand, inherit_theme=True))
    ).record.variant
    assert inherited and inherited.source == "site" and inherited.light.accent == "#385500"
    with pytest.raises(PresentationPackError, match="locked Brand Kit"):
        resolve_presentation(config.with_brand(replace(brand, accent_locked=True)))


def test_site_check_and_inspect(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = _site(tmp_path)
    command = ["--app-root", str(tmp_path), "theme"]
    result = run_command([*command, "check"])
    assert result and result.ok
    assert result.data["presentation"]["variant"]["id"] == "orchard"
    capsys.readouterr()
    run_command([*command, "inspect", "--json"])
    inspected = json.loads(capsys.readouterr().out)["data"]
    assert inspected["reader_contract"] == reader_contract()
    assert inspected["variant"] == result.data["presentation"]["variant"]
    path.write_text("{}")
    result = run_command([*command, "check"])
    assert result and not result.ok and "orchard.json" in result.diagnostics[0].message


def test_review_tolerates_only_sparse_raster_rounding() -> None:
    import base64
    import io

    from PIL import Image

    from furatena.catalog.reader_review import same_review

    def evidence(count: int, change: int) -> str:
        frame = Image.new("RGB", (10, 10))
        for index in range(count):
            frame.putpixel((index % 10, index // 10), (change, 0, 0))
        png = io.BytesIO()
        frame.save(png, "PNG")
        return "data:image/png;base64," + base64.b64encode(png.getvalue()).decode("ascii")

    original = evidence(0, 0)
    assert same_review(original, evidence(64, 48))
    assert not same_review(original, evidence(65, 1))
    assert not same_review(original, evidence(1, 49))
    assert not same_review(original, "different report" + original)
