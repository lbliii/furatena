"""Portable homepage presets. Resolve only links already visible to the reader."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Preset:
    name: str
    components: tuple[str, ...]
    fallback: str | None = None


PRESETS = (
    Preset("search", ("search", "shortcuts")),
    Preset("library", ("search", "directory"), "search"),
    Preset("product", ("hero", "actions", "comparison", "directory"), "library"),
    Preset("platform", ("hero", "actions", "comparison", "directory", "search"), "product"),
)


@dataclass(frozen=True, slots=True)
class Sample:
    label: str
    code: str


@dataclass(frozen=True, slots=True)
class HomeHero:
    title: str = ""
    emphasis: str = ""
    description: str = ""


def layout_name(value: object, field: str) -> str:
    names = tuple(p.name for p in PRESETS)
    if not isinstance(value, str) or value not in names:
        raise ValueError(
            f"{field} must name a supported homepage preset. Choose from {', '.join(names)}."
        )
    return value


def _text(entry: dict, key: str, field: str) -> str:
    raw = entry.get(key, "")
    if not isinstance(raw, str):
        raise ValueError(f"{field}.{key} must be text. Quote the value in YAML.")
    return raw.strip()


def parse_options(
    home: Mapping[str, object],
) -> tuple[str | None, HomeHero, tuple[Sample, ...], bool]:
    # Configured sites retain their original view until they opt into a preset.
    if home and not (home.keys() & {"layout", "hero", "example", "search"}):
        return None, HomeHero(), (), True
    default = "product" if "hero" in home or "example" in home else "search"
    layout = layout_name(home.get("layout", default), "site.home.layout")
    hero = home.get("hero", {})
    if not isinstance(hero, dict):
        raise ValueError("site.home.hero must be a mapping with title, emphasis or description.")
    search = home.get("search", True)
    if not isinstance(search, bool):
        raise ValueError("Set site.home.search to true or false to control the search form.")
    samples: list[Sample] = []
    if "example" in home:
        example = home["example"]
        if not isinstance(example, list) or len(example) != 2:
            raise ValueError("site.home.example requires two samples with label and code.")
        for index, item in enumerate(example):
            field = f"site.home.example[{index}]"
            if not isinstance(item, dict):
                raise ValueError(f"{field} requires a mapping with label and code fields.")
            sample = Sample(_text(item, "label", field), _text(item, "code", field))
            if not sample.label or not sample.code:
                raise ValueError(f"{field} requires a non-empty label and a code sample.")
            samples.append(sample)
        if samples[0].label == samples[1].label:
            raise ValueError("Use distinct labels for the two site.home.example samples.")
    return (
        layout,
        HomeHero(
            _text(hero, "title", "site.home.hero"),
            _text(hero, "emphasis", "site.home.hero"),
            _text(hero, "description", "site.home.hero"),
        ),
        tuple(samples),
        search,
    )
