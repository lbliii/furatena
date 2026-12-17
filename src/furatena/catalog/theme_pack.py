"""Theme pack type and entry-point discovery."""

from __future__ import annotations

from dataclasses import dataclass
from importlib.metadata import entry_points
from pathlib import Path

from furatena.catalog.paths import PACKAGED_THEMES

__all__ = ["ThemePack"]

_ENTRY_GROUP = "furatena.themes"


@dataclass(frozen=True, slots=True)
class ThemePack:
    """Reusable skin shipped as a Python package (entry point → pack root directory)."""

    name: str
    root: Path
    packaged_id: str = "furatena"
    tokens: str = "tokens.css"
    styles: str = "styles.css"
    directives: str = "directives.css"
    js_dir: str = "js"
    fonts_dir: str = "assets/fonts"

    def file(self, rel: str) -> Path:
        path = (self.root / rel).resolve()
        return path


# The built-in Vanilla palette. The catalog owns it so that packaged themes stay
# plain data and nothing in the catalog imports a theme package.
VANILLA = ThemePack(name="vanilla", root=PACKAGED_THEMES / "vanilla" / "skin")
VANILLA_ENTRY_POINT = f"{__name__}:VANILLA"


def load_theme_pack(name: str) -> ThemePack:
    """Load a registered theme pack by entry-point name."""
    key = name.strip()
    if not key:
        raise ValueError("theme.use must not be empty")
    for entry in _theme_entry_points():
        if entry.name == key:
            pack = entry.load()
            if isinstance(pack, ThemePack):
                return pack
            raise TypeError(f"furatena.themes.{key} must return a ThemePack, got {type(pack)!r}")
    available = ", ".join(sorted(ep.name for ep in _theme_entry_points())) or "(none)"
    raise LookupError(f"unknown theme pack {key!r}; available: {available}")


def list_theme_packs() -> tuple[str, ...]:
    """Return registered theme pack names."""
    return tuple(sorted(ep.name for ep in _theme_entry_points()))


def _theme_entry_points():
    try:
        group = entry_points(group=_ENTRY_GROUP)
    except TypeError:
        group = entry_points().get(_ENTRY_GROUP, ())
    return group
