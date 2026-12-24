"""Capped, same-locale "Linked from" view model."""

from __future__ import annotations

from dataclasses import dataclass

from furatena.catalog.view_models import (
    BACKLINKS_FEATURED,
    BACKLINKS_INLINE_MAX,
    backlinks_fragment_href,
    build_backlinks_view,
    page_url_from_backlinks_fragment,
)


@dataclass
class Node:
    url: str
    title: str
    lang: str = "en"
    section: str = "docs"
    weight: int = 0


def _graph(
    count: int, *, lang: str = "en", prefix: str = ""
) -> tuple[Node, list[dict[str, str]], dict[str, Node]]:
    target = Node(f"{prefix}/docs/target/", "Target", lang)
    nodes = {target.url: target}
    refs = []
    for i in range(count):
        section = "guides" if i % 2 else "docs"
        node = Node(f"{prefix}/{section}/page-{i:02d}/", f"Page {i:02d}", lang, section)
        nodes[node.url] = node
        refs.append({"href": node.url, "title": node.title})
    return target, refs, nodes


def test_small_list_shows_everything() -> None:
    target, refs, nodes = _graph(3)
    view = build_backlinks_view(target, refs, nodes.get, page_lang="en")
    assert view.total == 3
    assert len(view.featured) == 3
    assert view.mode == "none"
    assert view.overflow_count == 0


def test_medium_list_expands_inline_grouped_by_section() -> None:
    target, refs, nodes = _graph(12)
    view = build_backlinks_view(target, refs, nodes.get, page_lang="en")
    assert len(view.featured) == BACKLINKS_FEATURED
    assert view.mode == "inline"
    assert view.overflow_count == 7
    assert sum(len(group.items) for group in view.groups) == 7
    assert {group.title for group in view.groups} <= {"docs", "guides"}


def test_large_list_is_lazy_and_links_to_fragment() -> None:
    target, refs, nodes = _graph(BACKLINKS_INLINE_MAX + 5)
    view = build_backlinks_view(
        target,
        refs,
        nodes.get,
        page_lang="en",
        overflow_href=lambda url: backlinks_fragment_href(url, "en"),
    )
    assert view.mode == "lazy"
    assert view.groups == ()
    assert view.overflow_href == "/_backlinks/en/docs/target/index.html"


def test_other_locales_are_left_out() -> None:
    target, refs, nodes = _graph(3)
    foreign = Node("/ja/docs/target/", "Foreign", "ja")
    nodes[foreign.url] = foreign
    refs.append({"href": foreign.url, "title": foreign.title})
    view = build_backlinks_view(target, refs, nodes.get, page_lang="en")
    assert view.total == 3
    assert all(item.href != foreign.url for item in view.featured)


def test_fallback_page_links_stay_in_the_requested_locale() -> None:
    target, refs, nodes = _graph(2)
    localized = Node("/ja/docs/page-00/", "ページ", "ja")
    nodes[localized.url] = localized
    view = build_backlinks_view(
        target,
        refs,
        nodes.get,
        page_lang="ja",
        localize=lambda href, lang: f"/{lang}{href}",
    )
    hrefs = {item.href for item in view.featured}
    assert hrefs == {"/ja/docs/page-00/", "/ja/guides/page-01/"}
    assert "ページ" in {item.title for item in view.featured}


def test_duplicate_refs_count_once() -> None:
    target, refs, nodes = _graph(2)
    view = build_backlinks_view(target, refs + refs, nodes.get, page_lang="en")
    assert view.total == 2


def test_fragment_paths_round_trip_per_locale() -> None:
    assert backlinks_fragment_href("/ja/docs/x/", "ja") == "/_backlinks/ja/docs/x/index.html"
    assert backlinks_fragment_href("/docs/x/", "en") == "/_backlinks/en/docs/x/index.html"
    assert backlinks_fragment_href("/ja/", "ja") == "/_backlinks/ja/index.html"
    assert page_url_from_backlinks_fragment("ja", "docs/x/index.html") == "/docs/x/"


def test_labels_are_translated_by_the_view() -> None:
    target, refs, nodes = _graph(8)
    view = build_backlinks_view(
        target,
        refs,
        nodes.get,
        page_lang="ja",
        translate=lambda key, **kw: ("他 {count} 件" if key == "+{count} more" else key).format(
            **kw
        ),
    )
    assert view.more_label == "他 3 件"
