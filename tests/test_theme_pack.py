"""Theme pack registry tests."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
APP_ROOT = REPO / "app"

sys.path.insert(0, str(REPO / "src"))

from furatena.catalog.config import load_docs_config
from furatena.catalog.theme import DocsTheme
from furatena.catalog.theme_pack import list_theme_packs, load_theme_pack
from furatena.catalog.theme_paths import resolve_theme_paths


@pytest.fixture(scope="module")
def docs_config():
    return load_docs_config(APP_ROOT / "docs.yaml")


class TestThemePackRegistry:
    def test_docs_entry_point(self) -> None:
        assert "vanilla" in list_theme_packs()
        pack = load_theme_pack("vanilla")
        assert pack.name == "vanilla"
        assert (pack.root / "tokens.css").is_file()
        assert (pack.root / "styles.css").is_file()
        assert (pack.root / "directives.css").is_file()
        assert not (pack.root / "js").exists()
        assert not (pack.root / "js" / "fura-utils.js").exists()

    def test_unknown_pack_raises(self) -> None:
        with pytest.raises(LookupError):
            load_theme_pack("does-not-exist")


class TestThemePackResolution:
    def test_app_uses_its_own_artwork(self, docs_config) -> None:
        from furatena.catalog.presentation_pack import resolve_presentation

        assert docs_config.theme.use is None
        presentation = resolve_presentation(docs_config)
        assert presentation.skin is None
        skin = resolve_theme_paths(docs_config, presentation=presentation)
        assert skin.pack is None
        assert skin.tokens == APP_ROOT / "theme/site/tokens.css"
        assert skin.styles == APP_ROOT / "theme/site/styles.css"

    @pytest.mark.parametrize("section,key", [("theme", "use"), ("presentation", "skin")])
    def test_retired_settings_warn_and_preserve_site_files(self, tmp_path, section, key):
        from furatena.catalog.presentation_pack import resolve_presentation

        path = tmp_path / "docs.yaml"
        source = f"{section}:\n  {key}: lagoon\n"
        path.write_text(source)
        with pytest.warns(UserWarning, match=f"{section}.{key} selects a retired theme"):
            config = load_docs_config(path)
        presentation = resolve_presentation(config)
        assert presentation.layout.id == "docs"
        assert presentation.skin.id == "vanilla"
        assert not presentation.skin.requires_trust
        assert path.read_text() == source

    def test_stylesheet_stack_includes_pack_assets(self, docs_config) -> None:
        theme = DocsTheme.from_docs_config(docs_config)
        assert any("tokens.css" in href for href in theme.stylesheet_hrefs)
        assert any("theme-preset.css" in href for href in theme.stylesheet_hrefs)
        assert any("/docs-theme/local/styles.css" in href for href in theme.stylesheet_hrefs)

    def test_minimal_docs_yaml_defaults_to_docs_pack(self, tmp_path: Path) -> None:
        docs_yaml = tmp_path / "docs.yaml"
        docs_yaml.write_text("mounts: mounts.yaml\n", encoding="utf-8")
        (tmp_path / "mounts.yaml").write_text("mounts: []\n", encoding="utf-8")

        config = load_docs_config(docs_yaml)
        assert config.theme.use == "vanilla"
        skin = resolve_theme_paths(config)
        assert skin.pack is not None
        assert skin.pack.name == "vanilla"


def test_asset_release_tracks_nested_dependencies_without_rekeying_siblings(
    tmp_path: Path, docs_config
) -> None:
    from dataclasses import replace

    from furatena.catalog.assets import AssetRelease
    from furatena.catalog.theme import DocsTheme, ThemeAssets

    prefix = "/docs-theme/local"
    theme = replace(
        DocsTheme.from_docs_config(docs_config),
        template_roots=(),
        static_mounts=(ThemeAssets(prefix, tmp_path),),
    )
    (tmp_path / "styles.css").write_text('@import "nested.css" screen;')
    (tmp_path / "nested.css").write_text(
        """@import url('fonts.css'); .logo{background:url(/docs-theme/local/a.svg?color=gold#icon)}
        .other{background:url("https://example.org/a.svg")}"""
    )
    (tmp_path / "fonts.css").write_text("@font-face{src:url(type.woff2)}")
    (tmp_path / "type.woff2").write_bytes(b"font one")
    (tmp_path / "a.svg").write_text("<svg/>")
    (tmp_path / "app.js").write_text("import('./feature.js')")
    (tmp_path / "feature.js").write_text("export const value = 1")
    (tmp_path / ".hidden.js").write_text("excluded")
    (tmp_path / "unused.js").symlink_to(tmp_path / "feature.js")
    old = AssetRelease(theme, "test", tmp_path)
    assert len(old.files) == 7
    assert old.identity == AssetRelease(theme, "test", tmp_path).identity
    nested = old.transformed[prefix + "/nested.css"]
    assert 'https://example.org/a.svg"' in nested
    assert "?color=gold&v=" in nested and "#icon)" in nested
    assert "type.woff2?v=" in old.transformed[prefix + "/fonts.css"]
    assert "feature.js?v=" in old.transformed[prefix + "/app.js"]
    icon = prefix + "/a.svg"
    candidates = f'<source srcset="{icon} 1x, https://example.org/a.svg 2x">'
    assert old.html(candidates) == candidates.replace(icon, old.url(icon))
    watched = AssetRelease(theme, "test", tmp_path, watch=True)
    assert not watched.changed("/docs/")
    (tmp_path / "type.woff2").write_bytes(b"font two")
    assert watched.changed("/docs/")
    new = AssetRelease(theme, "test", tmp_path)
    assert old.identity != new.identity
    for asset in ("type.woff2", "fonts.css", "nested.css", "styles.css"):
        assert old.url(prefix + "/" + asset) != new.url(prefix + "/" + asset)
    assert old.url(prefix + "/app.js") == new.url(prefix + "/app.js")
    (tmp_path / "feature.js").write_text("import './app.js'; export const value = 2")
    cyclic = AssetRelease(theme, "test", tmp_path)
    assert cyclic.versions[prefix + "/app.js"] in cyclic.transformed[prefix + "/feature.js"]
    assert cyclic.versions[prefix + "/feature.js"] in cyclic.transformed[prefix + "/app.js"]
