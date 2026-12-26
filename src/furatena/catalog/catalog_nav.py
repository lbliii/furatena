"""Unified content-derived navigation for sidebar and header, with optional docs.yaml overrides."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from furatena.catalog.models import DocNode


@dataclass(frozen=True, slots=True)
class SiteNavLinkConfig:
    href: str
    label: str
    blurb: str
    icon: str = "file-text"


@dataclass(frozen=True, slots=True)
class SiteNavSectionConfig:
    menu_label: str
    dropdown_href: str
    overview_href: str
    overview_kicker: str
    overview_title: str
    overview_blurb: str
    links: tuple[SiteNavLinkConfig, ...]


@dataclass(frozen=True, slots=True)
class SiteNavigationConfig:
    documentation: SiteNavSectionConfig
    develop: SiteNavSectionConfig


@dataclass(frozen=True, slots=True)
class CatalogSectionConfig:
    """One physical section, logical journey, or override in catalog navigation."""

    id: str
    label: str | None = None
    icon: str | None = None
    mark: str | None = None
    sections: tuple[str, ...] = ()
    pages: tuple[str, ...] = ()
    href: str | None = None
    hidden: bool = False
    order: float | None = None


@dataclass(frozen=True, slots=True)
class CatalogNavConfig:
    """Optional catalog navigation overrides from docs.yaml."""

    sections: tuple[CatalogSectionConfig, ...] = ()
    append_unlisted: bool = True


@dataclass(frozen=True, slots=True)
class ResolvedCatalogSection:
    """Fully resolved section entry for nav_tree, catalog_rail_items, and header navigation."""

    id: str
    label: str
    icon: str | None = None
    mark: str | None = None
    sort_weight: float = 0.0
    section_ids: tuple[str, ...] = ()
    page_slugs: tuple[str, ...] = ()
    href: str | None = None


def _catalog_page_slug(slug_prefix: str, page_slug: str) -> str:
    """Resolve a configured journey page to its catalog slug."""
    slug = page_slug.strip("/")
    if not slug.startswith("docs/"):
        slug = f"docs/{slug}"
    prefix = slug_prefix.strip("/")
    if prefix and not slug.startswith(f"{prefix}/"):
        slug = f"{prefix}/{slug}"
    return slug


def journey_pages(catalog: Any, slugs: tuple[str, ...], prefix: str = "") -> list[DocNode]:
    """Retain explicit membership across page moves. Unranked pages keep YAML order."""
    entries = []
    seen = set()
    for index, path in enumerate(slugs, 1):
        slug = _catalog_page_slug(prefix, path)
        node = catalog.get_by_slug(slug) or catalog.get(f"/{slug}/")
        if node is None or node.slug in seen:
            continue
        seen.add(node.slug)
        order = node.meta.get("journey_order")
        entries.append((order if type(order) is int else index, index, node))
    return [node for _, _, node in sorted(entries)]


_DEFAULT_SECTION_ICONS: dict[str, str] = {
    "get-started": "book-open",
    "guides": "pencil",
    "concepts": "layers",
    "authoring": "pencil",
    "theming": "palette",
    "operations": "rocket",
    "about": "info",
    "build-apps": "hammer",
    "tutorials": "graduation-cap",
    "examples": "stack",
    "quality": "check-circle",
    "reference": "layers",
    "api": "code",
    "releases": "rocket",
}

_DEFAULT_SECTION_MARKS: dict[str, str] = {
    "get-started": "01",
    "about": "02",
    "build-apps": "03",
    "tutorials": "04",
    "examples": "05",
    "quality": "06",
    "reference": "07",
    "api": "08",
    "releases": "09",
}


def _is_external_href(href: str | None) -> bool:
    return bool(href and href.startswith(("http://", "https://")))


def parse_catalog_nav(raw: object) -> CatalogNavConfig:
    """Parse catalog: block from docs.yaml."""
    if not isinstance(raw, dict):
        return CatalogNavConfig()
    sections_raw = raw.get("sections")
    if not isinstance(sections_raw, list):
        return CatalogNavConfig()
    sections: list[CatalogSectionConfig] = []
    for item in sections_raw:
        if isinstance(item, str):
            section_id = item.strip()
            if section_id:
                sections.append(CatalogSectionConfig(id=section_id))
            continue
        if not isinstance(item, dict):
            continue
        section_id = str(item.get("id") or "").strip()
        if not section_id:
            continue
        label_raw = item.get("label")
        icon_raw = item.get("icon")
        mark_raw = item.get("mark")
        member_sections_raw = item.get("sections")
        pages_raw = item.get("pages")
        href_raw = item.get("href")
        order_raw = item.get("order")
        order_val = (
            float(order_raw)
            if isinstance(order_raw, int | float) and not isinstance(order_raw, bool)
            else None
        )
        sections.append(
            CatalogSectionConfig(
                id=section_id,
                label=str(label_raw).strip() if label_raw else None,
                icon=str(icon_raw).strip() if icon_raw else None,
                mark=str(mark_raw).strip() if mark_raw else None,
                sections=_string_tuple(member_sections_raw),
                pages=_string_tuple(pages_raw),
                href=str(href_raw).strip() if href_raw else None,
                hidden=bool(item.get("hidden", False)),
                order=order_val,
            )
        )
    return CatalogNavConfig(
        sections=tuple(sections),
        append_unlisted=raw.get("append_unlisted", True) is not False,
    )


def section_label(section_id: str) -> str:
    """Format identifier words for display without changing a section's routing key."""
    words = section_id.replace("-", " ").replace("_", " ").split()
    return " ".join(
        word.upper()
        if word.lower() in {"ai", "api", "apm", "aws", "ci", "cli", "sdk", "ui", "url"}
        else word.title()
        if word.islower()
        else word
        for word in words
    )


def resolve_doc_sections(
    *,
    sections_map: dict[str, list[DocNode]],
    slug_prefix: str,
    nav_config: CatalogNavConfig | None,
    get_index_node,
) -> tuple[ResolvedCatalogSection, ...]:
    """Discover docs sections from the graph, with optional YAML order, rename, hide, and external links."""
    discovered: dict[str, ResolvedCatalogSection] = {}
    for section_id, pages in sections_map.items():
        if not section_id or section_id in {"docs", "root"}:
            continue
        index_slug = _section_index_slug(slug_prefix, section_id)
        index_node = get_index_node(index_slug)
        label = index_node.nav_title if index_node is not None else section_label(section_id)
        sort_weight = (
            float(index_node.weight)
            if index_node is not None
            else min(float(page.weight) for page in pages)
        )
        icon = _node_icon(index_node) or _DEFAULT_SECTION_ICONS.get(section_id)
        discovered[section_id] = ResolvedCatalogSection(
            id=section_id,
            label=label,
            icon=icon,
            mark=_DEFAULT_SECTION_MARKS.get(section_id),
            sort_weight=sort_weight,
        )

    config_by_id: dict[str, CatalogSectionConfig] = {}
    if nav_config is not None:
        for item in nav_config.sections:
            config_by_id[item.id] = item

    has_external = any(
        not item.hidden and _is_external_href(item.href) for item in config_by_id.values()
    )
    if not discovered and not has_external:
        return ()

    hidden_ids: set[str] = set()
    for item in config_by_id.values():
        if item.hidden:
            hidden_ids.add(item.id)
            hidden_ids.update(item.sections)

    ordered_ids: list[str] = []
    seen: set[str] = set(hidden_ids)

    if config_by_id:
        for item in config_by_id.values():
            if item.hidden:
                continue
            member_ids = item.sections or (item.id,)
            available_ids = tuple(
                sid for sid in member_ids if sid in discovered and sid not in hidden_ids
            )
            if not available_ids and not item.pages and not _is_external_href(item.href):
                continue
            ordered_ids.append(item.id)
            seen.update(available_ids)

    if nav_config is None or nav_config.append_unlisted:
        remaining = sorted(
            (section_id for section_id in discovered if section_id not in seen),
            key=lambda sid: (discovered[sid].sort_weight, discovered[sid].label.lower()),
        )
        ordered_ids.extend(remaining)

    # If any active override specifies an explicit numeric order, sort the full list by
    # (override.order if set else discovered sort_weight, original index) so reordering
    # a single entry moves it cleanly relative to derived entries.
    if any(
        config_by_id.get(sid) is not None and config_by_id[sid].order is not None
        for sid in ordered_ids
    ):
        indexed = list(enumerate(ordered_ids))

        def _order_key(pair: tuple[int, str]) -> tuple[float, int]:
            pos, sid = pair
            ov = config_by_id.get(sid)
            if ov is not None and ov.order is not None:
                return (ov.order, pos)
            if sid in discovered:
                return (discovered[sid].sort_weight, pos)
            return (100.0 + pos, pos)

        ordered_ids = [sid for _, sid in sorted(indexed, key=_order_key)]

    resolved: list[ResolvedCatalogSection] = []
    for index, section_id in enumerate(ordered_ids, start=1):
        override = config_by_id.get(section_id)
        member_ids = (
            tuple(sid for sid in override.sections if sid in discovered and sid not in hidden_ids)
            if override and override.sections
            else (
                (section_id,) if section_id in discovered and section_id not in hidden_ids else ()
            )
        )
        base = discovered[member_ids[0]] if member_ids else None
        label = (
            override.label
            if override and override.label
            else base.label
            if base is not None
            else section_label(section_id)
        )
        icon = (
            override.icon
            if override and override.icon
            else base.icon
            if base is not None
            else _DEFAULT_SECTION_ICONS.get(section_id)
        )
        mark = (
            override.mark
            if override and override.mark
            else (base.mark if base is not None else None) or f"{index:02d}"
        )
        resolved.append(
            ResolvedCatalogSection(
                id=section_id,
                label=label,
                icon=icon,
                mark=mark,
                sort_weight=(
                    override.order
                    if override and override.order is not None
                    else base.sort_weight
                    if base is not None
                    else float(index)
                ),
                section_ids=member_ids,
                page_slugs=override.pages if override else (),
                href=override.href if override else None,
            )
        )
    return tuple(resolved)


def _local_get(catalog: Any, url: str) -> Any:
    """Look up a URL in local shards only so header derivation never fetches remote shards."""
    local_shards_fn = getattr(catalog, "_local_active_shards", None)
    if callable(local_shards_fn):
        for shard in local_shards_fn().values():
            node = shard.get(url)
            if node is not None:
                return node
        return None
    return catalog.get(url)


def derive_site_navigation(
    catalog: Any, config: Any, *, lang: str | None = None, labels: dict[str, str] | None = None
) -> SiteNavigationConfig:
    """Derive header navigation from the same catalog nav_tree used by the sidebar."""

    site = config.site
    local_nav = getattr(catalog, "_local_nav_tree", None)
    nav_tree = local_nav if callable(local_nav) else catalog.nav_tree
    tree = nav_tree(lang=lang) if lang else nav_tree()
    labels = labels or {}

    def label(key: str) -> str:
        return labels.get(key, key)

    links: list[SiteNavLinkConfig] = []

    for item in tree:
        href = str(item.get("href") or "").strip()
        title = str(item.get("title") or "").strip()
        if not href or not title or href == "/portal/":
            continue
        node = None if _is_external_href(href) else _local_get(catalog, href)
        if node is None and not _is_external_href(href):
            children = item.get("children") or ()
            for child in children:
                child_href = str(child.get("href") or "").strip()
                if child_href and (child_node := _local_get(catalog, child_href)) is not None:
                    href = child_href
                    node = child_node
                    break
        if node is not None and node.meta.get("main_menu") is False:
            continue
        blurb = str(getattr(node, "description", "") or "").strip()
        if not blurb and not lang:
            blurb = f"Explore {title}."
        section_id = ""
        if node is not None:
            section_id = str(getattr(node, "section", "") or "")
        else:
            parts = [p for p in href.strip("/").split("/") if p]
            section_id = parts[-1] if parts else ""
        icon = (
            _node_icon(node)
            or _DEFAULT_SECTION_ICONS.get(section_id)
            or ("external-link" if _is_external_href(href) else "file-text")
        )
        links.append(SiteNavLinkConfig(href=href, label=title, blurb=blurb, icon=icon))

    prefix = f"/{lang}" if lang and lang != config.i18n.default_language else ""
    docs_href = f"{prefix}/docs/"
    docs_index = _local_get(catalog, docs_href)
    if docs_index is None:
        docs_href = links[0].href if links else "/portal/"
    home = _local_get(catalog, f"{prefix}/") if lang else None
    overview_blurb = (
        (docs_index.description if docs_index is not None and docs_index.description else "")
        or (home.description if home else "")
        or (site.description if site.description != site.name else "")
        or (site.name if lang else f"Guides and reference for {site.name}.")
    )

    documentation = SiteNavSectionConfig(
        menu_label=label("Documentation"),
        dropdown_href=docs_href,
        overview_href=docs_href,
        overview_kicker=label("Explore"),
        overview_title=label("Documentation"),
        overview_blurb=overview_blurb,
        links=tuple(
            replace(link, blurb="") if link.blurb == overview_blurb else link
            for link in links
            if link.href != docs_href or docs_index is None
        ),
    )
    return SiteNavigationConfig(
        documentation=documentation,
        develop=replace(
            site.navigation.develop,
            menu_label=label(site.navigation.develop.menu_label),
            overview_kicker=label(site.navigation.develop.overview_kicker),
            overview_title=label(site.navigation.develop.overview_title),
            overview_blurb=label(site.navigation.develop.overview_blurb),
        )
        if labels
        else site.navigation.develop,
    )


def section_index_slug(slug_prefix: str, section_id: str) -> str:
    """Catalog slug for a docs section _index.md."""
    return _section_index_slug(slug_prefix, section_id)


def _section_index_slug(slug_prefix: str, section_id: str) -> str:
    prefix = slug_prefix.strip("/")
    slug = f"docs/{section_id}"
    if prefix:
        slug = f"{prefix}/{slug}"
    return slug.strip("/")


def _node_icon(node: DocNode | None) -> str | None:
    if node is None:
        return None
    meta = node.meta or {}
    icon = meta.get("icon")
    if icon:
        return str(icon).strip() or None
    return None


def _string_tuple(value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(text for item in value if (text := str(item).strip()))
