"""Theme loading for Furatena — tokens, styles, packaged skin assets."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from furatena.catalog.application_roots import ApplicationRoots
from furatena.catalog.assets import ThemeAssets, bundle_css, load_assets_manifest
from furatena.catalog.brand import PREFIX
from furatena.catalog.config import DocsConfig, ThemeConfig
from furatena.catalog.example_runtime import validate_bundle
from furatena.catalog.paths import BROWSER_ASSETS
from furatena.catalog.presentation_pack import (
    PresentationPack,
    PresentationRecord,
    resolve_presentation,
)
from furatena.catalog.theme_assets import packaged_theme_assets_from_root
from furatena.catalog.theme_paths import resolve_theme_paths
from furatena.catalog.theme_preset import write_reader_css, write_theme_preset
from furatena.catalog.vendor_paths import MERMAID_FILE, VENDOR_FILES, vendor_dir


@dataclass(frozen=True, slots=True)
class DocsTheme:
    """Resolved theme: template search roots + static asset mounts."""

    config: ThemeConfig
    template_roots: tuple[Path, ...]
    stylesheet_hrefs: tuple[str, ...]
    static_mounts: tuple[ThemeAssets, ...]
    browser_reload_dirs: tuple[Path, ...]
    presentation: PresentationRecord
    view_templates: tuple[tuple[str, str], ...]

    @classmethod
    def from_docs_config(
        cls,
        docs: DocsConfig,
        *,
        frozen_dir: Path | None = None,
        platform_root: Path | None = None,
        state_root: Path | None = None,
        author: bool = False,
    ) -> DocsTheme:
        theme_cfg = docs.theme
        theme_dir = docs.theme_dir
        cache_dir = state_root or docs.root / ".docs-cache"
        roots = ApplicationRoots(
            site=docs.root.resolve(),
            platform=(platform_root or docs.root).resolve(),
            state=cache_dir.resolve(),
            output=docs.root.resolve(),
            managed=platform_root is not None and platform_root.resolve() != docs.root.resolve(),
        )
        presentation = resolve_presentation(docs, roots=roots)
        skin = resolve_theme_paths(docs, presentation=presentation)
        minimal_vanilla = presentation.layout.id == "vanilla" and presentation.skin is None
        packaged = (
            None
            if minimal_vanilla
            else packaged_theme_assets_from_root(theme_cfg.id, skin.app_assets_root)
        )

        stylesheet_hrefs: list[str] = []
        static_mounts: list[ThemeAssets] = []
        browser_reload_dirs: list[Path] = [theme_dir]
        if skin.pack is not None:
            browser_reload_dirs.append(skin.pack.root)
        if skin.docs_core is not None:
            browser_reload_dirs.append(skin.docs_core.root)

        manifest = load_assets_manifest(frozen_dir) if frozen_dir is not None else None
        if manifest and manifest.get("theme_css"):
            assert frozen_dir is not None
            assets_dir = frozen_dir / "assets"
            static_mounts.append(ThemeAssets(url_prefix="/docs-assets", directory=assets_dir))
            stylesheet_hrefs.append(f"/docs-assets/{manifest['theme_css']}")
            fonts_prefix = manifest.get("fonts_prefix")
            if fonts_prefix:
                fonts_dir = assets_dir / "fonts"
                if fonts_dir.is_dir():
                    static_mounts.append(
                        ThemeAssets(url_prefix=f"/docs-assets/{fonts_prefix}", directory=fonts_dir)
                    )
            branding_prefix = manifest.get("branding_prefix")
            if branding_prefix:
                branding_dir = assets_dir / branding_prefix
                if branding_dir.is_dir():
                    static_mounts.append(
                        ThemeAssets(url_prefix="/docs-theme/branding", directory=branding_dir)
                    )
        elif packaged is not None:
            css_dir, fonts_dir, branding_dir = packaged
            entry = css_dir / "style.css"
            bundle_path, digest = bundle_css(entry, cache_dir=cache_dir, author=author)
            static_mounts.append(
                ThemeAssets(
                    url_prefix="/docs-assets", directory=cache_dir, export_file=bundle_path.name
                )
            )
            stylesheet_hrefs.append(f"/docs-assets/theme.{digest}.css")
            if (cache_dir / "surfaces").is_dir():
                static_mounts.append(
                    ThemeAssets(
                        url_prefix="/docs-assets/surfaces", directory=cache_dir / "surfaces"
                    )
                )
            if fonts_dir is not None and skin.fonts_dir is None:
                static_mounts.append(
                    ThemeAssets(url_prefix="/docs-theme/fonts", directory=fonts_dir)
                )
            if branding_dir is not None:
                static_mounts.append(
                    ThemeAssets(url_prefix="/docs-theme/branding", directory=branding_dir)
                )

        if not minimal_vanilla and not any(
            mount.url_prefix == "/docs-theme/branding" for mount in static_mounts
        ):
            fallback = packaged_theme_assets_from_root(theme_cfg.id, skin.app_assets_root)
            if fallback is not None:
                _css, _fonts, branding_dir = fallback
                if branding_dir is not None:
                    static_mounts.append(
                        ThemeAssets(url_prefix="/docs-theme/branding", directory=branding_dir)
                    )

        _append_presentation_assets(
            (presentation.layout,),
            vanilla_cache=cache_dir / "vanilla" if minimal_vanilla else None,
            stylesheet_hrefs=stylesheet_hrefs,
            static_mounts=static_mounts,
            browser_reload_dirs=browser_reload_dirs,
        )

        if not minimal_vanilla:
            variant = presentation.record.variant
            preset_dir = cache_dir
            if variant:
                preset_dir = cache_dir / "variants" / variant.digest
                browser_reload_dirs.append(docs.root / "presentation" / "variants")
            preset_path = write_theme_preset(
                theme_cfg, cache_dir=preset_dir, variant_css=variant.css() if variant else ""
            )
            if preset_path.is_file():
                static_mounts.append(
                    ThemeAssets(
                        url_prefix="/docs-theme/generated",
                        directory=preset_dir,
                        export_file=preset_path.name,
                    )
                )
                stylesheet_hrefs.append("/docs-theme/generated/theme-preset.css")

        if skin.tokens is not None:
            static_mounts.append(
                ThemeAssets(url_prefix="/docs-theme/tokens", directory=skin.tokens.parent)
            )
            stylesheet_hrefs.append(f"/docs-theme/tokens/{skin.tokens.name}")
            browser_reload_dirs.append(skin.tokens.parent)

        if skin.styles is not None:
            static_mounts.append(
                ThemeAssets(url_prefix="/docs-theme/local", directory=skin.styles.parent)
            )
            stylesheet_hrefs.append(f"/docs-theme/local/{skin.styles.name}")
            if skin.directives is not None:
                stylesheet_hrefs.append(f"/docs-theme/local/{skin.directives.name}")
            browser_reload_dirs.append(skin.styles.parent)

        for kind, extensions in (
            ("images", {".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif", ".svg"}),
            ("videos", {".mp4", ".webm"}),
        ):
            media = docs.root / f"theme/assets/imported-{kind}"
            if media.is_dir() and not media.is_symlink():
                if any(
                    path.is_symlink() or not path.is_file() or path.suffix not in extensions
                    for path in media.iterdir()
                ):
                    raise ValueError(
                        f"Keep only public article {kind} in the imported-{kind} directory."
                    )
                static_mounts.append(
                    ThemeAssets(url_prefix=f"/docs-theme/imported-{kind}", directory=media)
                )
                browser_reload_dirs.append(media)

        # This optional asset directory contains only public, generated references.
        reference = docs.root / "reference-data"
        if reference.is_dir() and not reference.is_symlink():
            allowed = {"openapi.json", "cli-reference.json", "python-reference.json"}
            if any(
                p.name not in allowed or p.is_symlink() or not p.is_file()
                for p in reference.iterdir()
            ):
                raise ValueError("Keep only public reference JSON files in reference-data.")
            static_mounts.append(ThemeAssets(url_prefix="/reference-data", directory=reference))
            browser_reload_dirs.append(reference)

        if skin.fonts_dir is not None:
            static_mounts.append(
                ThemeAssets(url_prefix="/docs-theme/fonts", directory=skin.fonts_dir)
            )
            browser_reload_dirs.append(skin.fonts_dir)

        _append_presentation_assets(
            presentation.overrides,
            stylesheet_hrefs=stylesheet_hrefs,
            static_mounts=static_mounts,
            browser_reload_dirs=browser_reload_dirs,
        )

        if docs.brand:
            if not docs.brand.inherit_theme:
                static_mounts = [m for m in static_mounts if m.url_prefix != "/docs-theme/branding"]
            static_mounts.append(
                ThemeAssets(url_prefix=PREFIX, directory=docs.brand.materialize(cache_dir))
            )
            if not docs.brand.inherit_theme:
                stylesheet_hrefs.append(PREFIX + "/brand.css")

        template_roots: list[Path] = list(presentation.override_template_roots)
        if skin.templates is not None:
            template_roots.append(skin.templates)
            browser_reload_dirs.append(skin.templates)
        template_roots.append(theme_dir)
        if presentation.layout_template_roots:
            template_roots.extend(presentation.layout_template_roots)
            browser_reload_dirs.extend(presentation.layout_template_roots)
        platform_theme = (platform_root or docs.root) / "theme"
        if platform_theme != theme_dir:
            template_roots.append(platform_theme)

        # The unmodified Vanilla shell needs only the static search client.
        # Project, platform and override templates can use any core partial.
        search_only = (
            minimal_vanilla
            and not skin.js_dir
            and not skin.templates
            and not presentation.overrides
            and not docs.templates_dir.is_dir()
            and not any(next(root.rglob("*.html"), None) for root in {theme_dir, platform_theme})
        )
        # Mount before skin and project overrides so sparse replacements still win.
        static_mounts.append(
            ThemeAssets(
                url_prefix="/docs-theme/local/js",
                directory=BROWSER_ASSETS / "js",
                export_file="fura-static-search.js" if search_only else None,
            )
        )
        browser_reload_dirs.append(BROWSER_ASSETS)
        if not search_only:
            project = docs.root / "example-python"
            if project.exists() or project.is_symlink():
                validate_bundle(project)
                static_mounts.append(
                    ThemeAssets(url_prefix="/docs-theme/local/python", directory=project)
                )
                browser_reload_dirs.append(project)
            static_mounts.append(
                ThemeAssets(
                    url_prefix="/docs-theme/local/examples", directory=BROWSER_ASSETS / "examples"
                )
            )
            static_mounts.append(
                ThemeAssets(url_prefix="/docs-assets/components", directory=BROWSER_ASSETS / "css")
            )

        if skin.js_dir is not None:
            static_mounts.append(
                ThemeAssets(url_prefix="/docs-theme/local/js", directory=skin.js_dir)
            )
            browser_reload_dirs.append(skin.js_dir)

        vendor_root = Path(vendor_dir())
        if (
            not search_only
            and vendor_root.is_dir()
            and all((vendor_root / name).is_file() for name in VENDOR_FILES)
        ):
            static_mounts.append(
                ThemeAssets(
                    url_prefix="/docs-vendor",
                    directory=vendor_root,
                    export_file=MERMAID_FILE if minimal_vanilla else None,
                )
            )

        return cls(
            config=theme_cfg,
            template_roots=tuple(template_roots),
            stylesheet_hrefs=tuple(stylesheet_hrefs),
            static_mounts=tuple(static_mounts),
            browser_reload_dirs=tuple(dict.fromkeys(browser_reload_dirs)),
            presentation=presentation.record,
            view_templates=presentation.layout.templates,
        )


def _append_presentation_assets(
    packs: tuple[PresentationPack, ...],
    *,
    stylesheet_hrefs: list[str],
    static_mounts: list[ThemeAssets],
    browser_reload_dirs: list[Path],
    vanilla_cache: Path | None = None,
) -> None:
    for pack in packs:
        for asset in pack.assets:
            path = pack.asset_path(asset.role)
            if path is None:
                continue
            url_prefix = f"/docs-presentation/{pack.id}/{asset.role}"
            directory = path if path.is_dir() else path.parent
            browser_reload_dirs.append(directory)
            if vanilla_cache is not None and asset.role == "styles" and path.is_file():
                # Vanilla has no theme preset and ships a single CSS file without JavaScript.
                write_reader_css(vanilla_cache / path.name, path.read_text(encoding="utf-8"))
                static_mounts.append(
                    ThemeAssets(
                        url_prefix=url_prefix, directory=vanilla_cache, export_file=path.name
                    )
                )
            else:
                static_mounts.append(ThemeAssets(url_prefix=url_prefix, directory=directory))
            if asset.role in {"tokens", "styles", "directives"} and path.is_file():
                stylesheet_hrefs.append(f"{url_prefix}/{path.name}")


# Re-export for freeze/tests that import the legacy private helpers.
def _packaged_theme_assets(
    theme_id: str, docs_root: Path | None = None
) -> tuple[Path, Path | None, Path | None] | None:
    if docs_root is None:
        return None
    return packaged_theme_assets_from_root(theme_id, docs_root / "theme" / "assets")


def _packaged_theme_js(theme_id: str, docs_root: Path | None = None) -> Path | None:
    if docs_root is None:
        return None
    js_dir = (docs_root / "theme" / "js").resolve()
    return js_dir if js_dir.is_dir() else None
