"""Resolve a page's homepage landing. Only link to pages the reader can already see."""

from __future__ import annotations

from collections.abc import Iterable
from contextvars import ContextVar
from dataclasses import dataclass

from furatena.catalog.config import SiteConfig
from furatena.catalog.homepage import HomeHero, Sample, layout_name
from furatena.catalog.models import DocNode

# Export renders the same route as live requests. Scope the search switch
# to that render instead of mutating the shared application configuration.
search_available = ContextVar("home_search_available", default=True)
static_nav_externalized = ContextVar("fura_static_nav_externalized", default=False)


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
    language = node.lang
    locale_root = node.url == f"/{language}/" and node.translation_key == "index"
    local = members is not None or (node.url != "/" and not locale_root)
    hero = HomeHero() if local else home.hero
    example = () if local else home.example

    # Preserve the order of a named collection. A missing/empty collection must
    # never silently expand into a directory of the whole catalog.
    candidates = {
        p.slug: p
        for p in pages
        if p.mount == node.mount
        and (members is not None or p.meta.get("main_menu") is not False)
        and p.url != node.url
        and p.url.startswith("/")
        and not p.url.startswith("//")
    }
    ordered = (
        candidates.values()
        if members is None
        else (candidates[s] for s in members if s in candidates)
    )
    links = {
        p.url: Destination(p.url, p.nav_title if layout == "search" else p.title, p.description)
        for p in ordered
    }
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

        def relative_slug(page: DocNode) -> str:
            return page.slug.removeprefix(f"{language}/") if locale_root else page.slug

        section_roots = [
            page
            for page in candidates.values()
            if page.section_root and relative_slug(page).count("/") <= 1
        ]
        has_docs_children = any(relative_slug(page).startswith("docs/") for page in section_roots)

        # With four search shortcuts, surface distinct top-level sections
        # before equally weighted subtopics. Curated links retain precedence.
        def root_order(page: DocNode) -> tuple[int, int]:
            depth = relative_slug(page).count("/") if layout == "search" else 0
            return page.weight, depth

        for page in sorted(section_roots, key=root_order):
            slug = relative_slug(page)
            if (
                has_docs_children
                and not (page.body_md or "").strip()
                and (
                    slug == "docs" or (slug == "docs/home" and page.description == node.description)
                )
            ):
                links.pop(page.url, None)
                continue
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
    title = node.title if local or locale_root else site.name
    if (
        layout == "search"
        and title.casefold() in {"docs", "documentation"}
        and node.title.casefold().endswith(" " + title.casefold())
    ):
        title = node.title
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
