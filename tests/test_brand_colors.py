"""File and visual brand colors use the same contrast and input checks."""

import pytest

from furatena.catalog._brand_colors import Palette


@pytest.mark.parametrize(
    ("accent", "background", "text", "ink"),
    [
        ("#14634b", "#ffffff", "#182e26", "#FFFFFF"),
        ("#87dcb4", "#10251f", "#ebf5ef", "#000000"),
        ("#767676", "#ffffff", "#000000", "#000000"),
    ],
)
def test_palette_derives_legible_label_independently_of_text(accent, background, text, ink) -> None:
    palette = Palette.checked(accent=accent, background=background, text=text, field="colors.light")
    assert palette.accent == accent.upper()
    assert palette.on_accent == ink


@pytest.mark.parametrize(
    "color",
    [
        None,
        123,
        True,
        "#fff",
        "red",
        "#12345678",
        "#123456\n",
        "#123456; color: red",
        "var(--user)",
    ],
)
def test_unsafe_or_ambiguous_values_name_the_field(color: object) -> None:
    with pytest.raises(ValueError, match=r"colors\.dark\.accent"):
        Palette.checked(accent=color, background="#000000", text="#FFFFFF", field="colors.dark")


@pytest.mark.parametrize("key", ["accent", "text"])
def test_contrast_rejection_identifies_the_failing_pair(key: str) -> None:
    colors = {"accent": "#000000", "background": "#FFFFFF", "text": "#000000"}
    colors[key] = "#777777"
    with pytest.raises(ValueError, match=rf"light\.{key} .*light\.background.*4\.5"):
        Palette.checked(**colors, field="light")
