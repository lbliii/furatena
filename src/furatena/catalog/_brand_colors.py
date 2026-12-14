"""Color checks shared by visual edits and file-based brand kits."""

from __future__ import annotations

import re
from dataclasses import dataclass

_HEX = re.compile(r"#[0-9A-Fa-f]{6}")
_BLACK = "#000000"
_WHITE = "#FFFFFF"
_MIN_TEXT_CONTRAST = 4.5


def _luminance(color: str) -> float:
    def linear(channel: int) -> float:
        value = channel / 255
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4

    red, green, blue = map(linear, bytes.fromhex(color[1:]))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def _contrast(first: float, second: float) -> float:
    return (max(first, second) + 0.05) / (min(first, second) + 0.05)


@dataclass(frozen=True, slots=True)
class Palette:
    """An opaque sRGB palette. Accent is also used for links on the page background."""

    accent: str
    background: str
    text: str
    button: str | None = None

    @classmethod
    def checked(
        cls, *, accent: object, background: object, text: object, field: str, button: object = None
    ) -> Palette:
        """Validate before any value is emitted as CSS, including values from YAML."""

        def color(name: str, value: object) -> str:
            if not isinstance(value, str) or not _HEX.fullmatch(value):
                raise ValueError(
                    f'{field}.{name} needs a quoted six-digit color such as "#14634B".'
                )
            return value.upper()

        palette = cls(
            color("accent", accent),
            color("background", background),
            color("text", text),
            None if button is None else color("button", button),
        )
        base = _luminance(palette.background)
        for name, value in (("text", palette.text), ("accent", palette.accent)):
            ratio = _contrast(_luminance(value), base)
            if ratio < _MIN_TEXT_CONTRAST:
                raise ValueError(
                    f"{field}.{name} has insufficient contrast against {field}.background. "
                    f"Choose a color with at least {_MIN_TEXT_CONTRAST}:1 contrast."
                )
        return palette

    @property
    def on_accent(self) -> str:
        """Use the more legible button label, independently of the page text color."""
        return self._foreground(self.accent)

    @property
    def on_button(self) -> str:
        return self._foreground(self.button or self.accent)

    @property
    def button_edge(self) -> str:
        """Outline low-contrast fills with the already checked page text color."""
        ratio = _contrast(_luminance(self.button or self.accent), _luminance(self.background))
        return self.text if ratio < 3 else "transparent"

    @staticmethod
    def _foreground(fill: str) -> str:
        light = _luminance(fill)
        return _BLACK if _contrast(light, 0) >= _contrast(light, 1) else _WHITE
