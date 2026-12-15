"""Portable homepage presets. Resolve only links already visible to the reader."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from contextvars import ContextVar
from dataclasses import dataclass
from typing import TYPE_CHECKING

# Export renders the same route as live requests. Scope the search switch
# to that render instead of mutating the shared application configuration.
search_available = ContextVar("home_search_available", default=True)

if TYPE_CHECKING:
    from furatena.catalog.config import SiteConfig
    from furatena.catalog.models import DocNode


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


@dataclass(frozen=True, slots=True)
class Destination:
    href: str
    label: str
    description: str


@dataclass(frozen=True, slots=True)
class Landing:
    layout: str
    title: str
    emphasis: str
    description: str
    links: tuple[Destination, ...]
    actions: tuple[Destination, ...]
    example: tuple[Sample, ...]
    search: bool


def resolve_home(
    site: SiteConfig,
    node: DocNode,
    pages: Iterable[DocNode],
    members: tuple[str, ...] | None,
) -> Landing | None:
    home = site.home
    requested = node.meta.get("home_layout")
    if requested is not None:
        layout = layout_name(requested, f"{node.slug or '/'}.home_layout")
    elif home.layout is not None:
        layout = home.layout
    else:
        return None
    local = members is not None or node.url != "/"
    hero = HomeHero() if local else home.hero
    example = () if local else home.example

    # Preserve the order of a named collection. A missing/empty collection must
    # never silently expand into a directory of the whole catalog.
    candidates = {
        p.slug: p
        for p in pages
        if p.mount == node.mount
        and p.url != node.url
        and p.url.startswith("/")
        and not p.url.startswith("//")
    }
    ordered = (
        candidates.values()
        if members is None
        else (candidates[s] for s in members if s in candidates)
    )
    links = {p.url: Destination(p.url, p.title, p.description) for p in ordered}
    if not local and members is None:
        # Prefer curated links and section roots over a row of articles
        # from whichever part of the catalog sorts first.
        selected: dict[str, Destination] = {}
        if site.home.explore:
            for item in site.home.explore.links:
                if item.href in links:
                    selected[item.href] = Destination(
                        item.href, item.label, links[item.href].description
                    )
        for item in site.navigation.documentation.links if site.navigation else ():
            if item.href in links:
                selected.setdefault(item.href, links[item.href])
        for page in candidates.values():
            if page.section_root and page.slug.count("/") <= 1:
                selected.setdefault(page.url, links[page.url])
        if selected:
            links = {**selected, **links} if layout != "library" or len(selected) < 2 else selected
    actions: list[Destination] = []
    if not local:
        for cta in (site.home.cta_primary, site.home.cta_secondary):
            if cta.href in links:
                actions.append(Destination(cta.href, cta.label, ""))
    if not actions and links:
        actions.append(next(iter(links.values())))
    description = hero.description or node.description
    if layout == "platform" and len(links) < 2:
        layout = "product"
    if layout == "product" and not (hero.title or description or example):
        layout = "library"
    if layout == "library" and not links:
        layout = "search"
    rich = layout in ("product", "platform")
    title = node.title if local else site.name
    limit = 4 if layout == "search" else 6 if rich else len(links)
    return Landing(
        layout,
        (hero.title or title) if rich else title,
        hero.emphasis if rich else "",
        description,
        tuple(links.values())[:limit],
        tuple(actions) if rich else (),
        example if rich else (),
        home.search and search_available.get() and layout != "product",
    )
