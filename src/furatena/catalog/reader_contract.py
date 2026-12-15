"""Public Docs reader roles, component hooks and data-only color variants."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from jsonschema import Draft202012Validator

from furatena.catalog._brand_colors import Palette
from furatena.catalog.brand import Brand

_ID = r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$"
_MODES = ("light", "dark", "oled")


@dataclass(frozen=True, slots=True)
class Role:
    name: str
    kind: Literal["color", "font", "weight", "length"]
    default: str
    alias: str = ""
    field: str = ""


ROLES = (
    Role("bg", "color", "light-dark(#ffffff, #161616)", "fura-bg", "canvas"),
    Role("ink", "color", "light-dark(#181818, #f5f5f5)", "fura-text", "ink"),
    Role("accent", "color", "light-dark(#000000, #ffffff)", "fura-accent", "accent"),
    Role("paper", "color", "var(--bg)"),
    Role("card", "color", "color-mix(in srgb, var(--bg), var(--ink) 3%)"),
    Role("hair", "color", "color-mix(in srgb, var(--bg), var(--ink) 22%)"),
    Role("quiet", "color", "color-mix(in srgb, var(--ink) 76%, var(--bg))"),
    Role("selection", "color", "color-mix(in srgb, var(--accent) 12%, var(--bg))"),
    Role("interface", "font", "var(--font-family-sans, system-ui, sans-serif)"),
    Role("book", "font", "var(--interface)"),
    Role("head", "font", "var(--interface)"),
    Role("mono", "font", "ui-monospace, monospace"),
    Role("heading-weight", "weight", "600"),
    Role("reader-width", "length", "min(1160px,86%)"),
    Role("reader-gap", "length", "clamp(22px,3vw,52px)"),
    Role("reader-sidebar", "length", "208px"),
    Role("reader-outline", "length", "176px"),
)


def reader_contract() -> dict[str, Any]:
    """Path-free snapshot. Dimensions describe the three-column desktop grid."""
    return {
        "schema_version": 1,
        "profile": "docs",
        "modes": list(_MODES),
        "hook": "data-fura-part",
        "contrast": {"ink/canvas": 4.5, "accent/canvas": 4.5},
        "scope": "Docs reader",
        "dimensions": "desktop",
        "parts": {
            "article-header": {
                "status": "stable",
                "children": ["article-title"],
                "roles": ["ink", "head"],
            },
            "page-actions": {
                "status": "stable",
                "children": ["page-actions-trigger", "page-actions-menu"],
                "roles": ["paper", "ink", "accent"],
                "states": ["closed", "open"],
            },
            "backlinks": {"status": "stable", "children": [], "roles": ["accent"]},
        },
        "roles": {
            "--" + role.name: {
                "type": role.kind,
                "field": role.field or None,
                "default": role.default,
                "owner": "variant" if role.field else "reader" if role.kind == "color" else "skin",
                "aliases": ["--" + role.alias] if role.alias else [],
                "status": "stable",
            }
            for role in ROLES
        },
    }


def variant_schema() -> dict[str, Any]:
    def closed(properties: dict[str, Any]) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        }

    colors = closed(
        {
            role.field: {"type": "string", "pattern": "^#[0-9a-fA-F]{6}$"}
            for role in ROLES
            if role.field
        }
    )
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        **closed(
            {
                "schema_version": {"type": "integer", "const": 1},
                "skin": {"type": "string", "pattern": _ID},
                "colors": closed({mode: colors for mode in ("light", "dark")}),
            }
        ),
    }


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Remove duplicate field {key!r}.")
        result[key] = value
    return result


@dataclass(frozen=True, slots=True)
class ReaderVariant:
    name: str
    source: str
    light: Palette
    dark: Palette
    oled: Palette

    def describe(self) -> dict[str, Any]:
        return {
            "id": self.name,
            "source": self.source,
            "colors": {
                mode: {"canvas": p.background, "ink": p.text, "accent": p.accent}
                for mode, p in zip(_MODES, (self.light, self.dark, self.oled), strict=True)
            },
        }

    @property
    def digest(self) -> str:
        data = [reader_contract(), self.describe(), self.css()]
        return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()

    def css(self) -> str:
        """Only checked colors enter the existing preset. Brand Kit loads last."""
        if self.source == "brand":
            return ""

        def rules(selector: str, p: Palette) -> str:
            return (
                selector + "{"
                f"--bg:{p.background};--ink:{p.text};--accent:{p.accent};"
                f"--strong:{p.on_accent};--fura-on-accent:{p.on_accent};"
                "--fura-bg:var(--bg);--fura-text:var(--ink);--fura-accent:var(--accent);"
                "--paper:var(--bg);--jade:var(--accent);"
                "}"
            )

        return "\n".join(
            (
                rules(":root,body.fura-root", self.light),
                rules(
                    ':root[data-theme="dark"],:root[data-theme="dark"] body.fura-root', self.dark
                ),
                rules(
                    ':root[data-theme="oled"],:root[data-theme="oled"] body.fura-root', self.oled
                ),
                "@media(prefers-color-scheme:dark){"
                + rules(
                    ':root:is([data-theme="system"],:not([data-theme])),:root:is([data-theme="system"],:not([data-theme])) body.fura-root',
                    self.dark,
                )
                + "}",
            )
        )


def load_variant(
    name: str, site: Path, skin: str, pack: Path, brand: Brand | None
) -> ReaderVariant:
    """Resolve a site or skin variant without searching unrelated directories."""
    if not re.fullmatch(_ID, name) or len(name) > 96:
        raise ValueError("Use a lowercase presentation.variant ID such as orchard.")
    filename = name + ".json"
    candidates = []
    for source, folder in (
        ("site", site / "presentation" / "variants"),
        ("skin", pack / "variants"),
    ):
        path = folder / filename
        if (
            path.is_symlink()
            or folder.is_symlink()
            or (source == "site" and folder.parent.is_symlink())
        ):
            raise ValueError(f"Remove the symbolic link from variants/{filename}.")
        if path.is_file():
            candidates.append((source, path))
    if not candidates:
        raise ValueError(
            f"Create the variant file presentation/variants/{filename} for the selected skin {skin!r}."
        )
    if len(candidates) != 1:
        raise ValueError(f"Duplicate variants/{filename}. Choose a unique site or skin variant ID.")
    source, path = candidates[0]
    if path.stat().st_size > 16384:
        raise ValueError(f"Keep the color variant file {filename} under 16 KiB.")
    try:
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique)
    except (ValueError, RecursionError) as exc:
        raise ValueError(
            f"Correct the JSON in the variant file {filename}. {str(exc).rstrip('.')}."
        ) from exc
    error = next(Draft202012Validator(variant_schema()).iter_errors(data), None)
    if error:
        raise ValueError(
            f"Correct the variant field {error.json_path} in {filename}. {error.message.rstrip('.')}."
        )
    if data["skin"] != skin:
        raise ValueError(f"Set {filename} skin to {skin!r} to match presentation.skin.")

    def palette(mode: str) -> Palette:
        colors = data["colors"][mode]
        return Palette.checked(
            background=colors["canvas"],
            text=colors["ink"],
            accent=colors["accent"],
            field=f"{filename} colors.{mode}",
        )

    light, dark = palette("light"), palette("dark")
    oled = Palette.checked(
        background="#000000",
        text=dark.text,
        accent=dark.accent,
        field=f"{filename} colors.dark (OLED)",
    )
    if brand and not brand.inherit_theme:
        if brand.accent_locked and (light.accent, dark.accent) != (
            brand.light.accent,
            brand.dark.accent,
        ):
            raise ValueError(
                f"{filename} conflicts with the locked Brand Kit accent. Use the approved pair."
            )
        return ReaderVariant(name, "brand", brand.light, brand.dark, brand.dark)
    return ReaderVariant(name, source, light, dark, oled)
