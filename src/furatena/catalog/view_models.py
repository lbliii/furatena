"""Scale-bounded view models for reader widgets.

Templates render these views instead of raw catalog lists, so caps and
overflow behaviour live in one tested place.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Literal

BACKLINKS_FEATURED = 5
BACKLINKS_INLINE_MAX = 50

OverflowMode = Literal["none", "inline", "lazy"]


@dataclass(frozen=True, slots=True)
class BacklinkItem:
    title: str
    href: str
    section_key: str
    section_title: str


@dataclass(frozen=True, slots=True)
class BacklinkGroup:
    title: str
    items: tuple[BacklinkItem, ...]


@dataclass(frozen=True, slots=True)
class BacklinksView:
    """Same-locale "Linked from" list capped at the approved limits.

    Up to ``BACKLINKS_FEATURED`` links show directly. The rest expand inline,
    grouped by section, while the total is at most ``BACKLINKS_INLINE_MAX``.
    Above that the rest load on demand from ``overflow_href``.
    """

    featured: tuple[BacklinkItem, ...]
    overflow: tuple[BacklinkItem, ...]
    groups: tuple[BacklinkGroup, ...]
    total: int
    mode: OverflowMode
    overflow_href: str | None = None
    target_href: str = ""
    # Imported template macros do not see the page locale, so the view carries
    # its already-translated labels.
    heading: str = "Linked from"
    more_label: str = ""
    show_all_label: str = ""

    @property
    def overflow_count(self) -> int:
        return self.total - len(self.featured)

    @property
    def section_count(self) -> int:
        return len({item.section_key for item in (*self.featured, *self.overflow)})


def _parent(url: str) -> str:
    parts = [part for part in url.strip("/").split("/") if part]
    return "/".join(parts[:-1])


def _distance(a: str, b: str) -> int:
    left = [part for part in a.strip("/").split("/") if part]
    right = [part for part in b.strip("/").split("/") if part]
    shared = 0
    for x, y in zip(left, right, strict=False):
        if x != y:
            break
        shared += 1
    return len(left) + len(right) - 2 * shared


def build_backlinks_view(
    target: Any,
    backlinks: Iterable[Mapping[str, str]],
    lookup: Callable[[str], Any],
    *,
    page_lang: str,
    localize: Callable[[str, str], str] | None = None,
    overflow_href: Callable[[str], str] | None = None,
    section_title: Callable[[Any], str] | None = None,
    translate: Callable[..., str] | None = None,
) -> BacklinksView:
    """Rank and cap the backlinks shown on ``target`` for readers of ``page_lang``."""

    ranked: list[tuple[tuple[Any, ...], BacklinkItem]] = []
    seen: set[str] = set()
    target_url = str(target.url)
    for ref in backlinks:
        href = str(ref.get("href") or "")
        if not href or href in seen:
            continue
        seen.add(href)
        source = lookup(href)
        if source is not None and getattr(source, "lang", page_lang) not in (
            page_lang,
            target.lang,
        ):
            continue
        shown_href = localize(href, page_lang) if localize is not None else href
        title = str(ref.get("title") or href)
        if shown_href != href:
            localized = lookup(shown_href)
            if localized is not None:
                title = str(localized.title)
        section_key = str(getattr(source, "section", "") or "") if source is not None else ""
        label = section_key
        if source is not None and section_title is not None:
            label = section_title(source) or section_key
        same_parent = _parent(href) == _parent(target_url)
        same_section = source is not None and getattr(source, "section", None) == target.section
        score = (4 if same_parent else 0) + (2 if same_section else 0)
        score -= min(_distance(href, target_url), 4)
        weight = getattr(source, "weight", 0) if source is not None else 0
        key = (-score, weight, title.casefold(), href)
        ranked.append((key, BacklinkItem(title, shown_href, section_key, label)))

    ranked.sort(key=lambda entry: entry[0])
    ordered = tuple(entry[1] for entry in ranked)
    total = len(ordered)
    featured = ordered[:BACKLINKS_FEATURED]
    overflow = ordered[BACKLINKS_FEATURED:]
    mode: OverflowMode
    if not overflow:
        mode = "none"
    elif total <= BACKLINKS_INLINE_MAX:
        mode = "inline"
    else:
        mode = "lazy"

    groups = group_backlinks(overflow) if mode == "inline" else ()
    href_out = overflow_href(target_url) if mode == "lazy" and overflow_href is not None else None
    tr = translate or (lambda key, **kwargs: key.format(**kwargs) if kwargs else key)
    overflow_count = total - len(featured)
    return BacklinksView(
        featured,
        overflow,
        groups,
        total,
        mode,
        href_out,
        target_url,
        heading=tr("Linked from"),
        more_label=tr("+{count} more", count=overflow_count) if overflow_count else "",
        show_all_label=tr("Show all {count} pages", count=total),
    )


def _strip_lang(path: str, lang: str) -> str:
    if path == lang:
        return ""
    if path.startswith(f"{lang}/"):
        return path[len(lang) + 1 :]
    return path


def backlinks_fragment_href(page_url: str, lang: str) -> str:
    """Static path of the lazy full "Linked from" list for one page."""
    path = _strip_lang(page_url.strip("/"), lang)
    return f"/_backlinks/{lang}/{path + '/' if path else ''}index.html"


def page_url_from_backlinks_fragment(lang: str, rest: str) -> str:
    rest = rest.strip("/")
    if rest.endswith("index.html"):
        rest = rest[: -len("index.html")].strip("/")
    path = f"/{rest}/" if rest else "/"
    return path


def group_backlinks(items: Iterable[BacklinkItem]) -> tuple[BacklinkGroup, ...]:
    """Group backlinks by section, largest group first."""
    grouped: dict[str, list[BacklinkItem]] = {}
    titles: dict[str, str] = {}
    for item in items:
        grouped.setdefault(item.section_key, []).append(item)
        titles.setdefault(item.section_key, item.section_title)
    return tuple(
        BacklinkGroup(titles[key], tuple(sorted(values, key=lambda i: i.title.casefold())))
        for key, values in sorted(
            grouped.items(), key=lambda kv: (-len(kv[1]), titles[kv[0]].casefold())
        )
    )
