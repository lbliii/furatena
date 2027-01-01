"""Search ranking, snippets, and lifecycle filters stay identical after indexing changes."""

from __future__ import annotations

from furatena.catalog.content_profiles import starters
from furatena.catalog.models import ContentHeading, ContentIR, DocNode, SectionChunk, TocEntry
from furatena.catalog.search import LifecycleFilter, search_nodes


def _node(**kwargs) -> DocNode:
    values = dict(
        url="/docs/page/",
        slug="docs/page",
        title="Page",
        description="",
        layout="doc",
        weight=10,
        section="docs",
        tags=frozenset(),
        body_md="# Page\n",
        body_html="",
        toc=(),
        source_path="docs/page.md",
        meta={},
        body_text="Page body.",
    )
    values.update(kwargs)
    return DocNode(**values)


def _corpus() -> list[DocNode]:
    return [
        _node(
            url="/docs/get-started/installation/",
            slug="docs/get-started/installation",
            title="Install Furatena",
            description="Install the package",
            body_text="python -m pip install furatena\nThen configure.",
            toc=(
                TocEntry("verify", "Verify installation", 2),
                TocEntry("config", "Configuration", 2),
            ),
            source_path="docs/install.md",
            meta={"aliases": ["setup"], "keywords": ["quick start"], "summary": "getting started"},
            weight=2,
        ),
        _node(
            url="/docs/guide/",
            slug="docs/guide",
            title="Get Started",
            description="A guide",
            body_text="Welcome to the guide. Install later.",
            toc=(TocEntry("install", "Installation", 2),),
            weight=1,
        ),
        _node(
            url="/docs/alias/",
            slug="docs/alias",
            title="Aliases",
            body_text="Nothing obvious here.",
            meta={"aliases": ["movedalias", {"nested": "deepalias"}]},
            weight=3,
        ),
        _node(
            url="/docs/tutorial/",
            slug="docs/tutorial",
            title="Build a site",
            description="Tutorial",
            body_text="Outcome first. Then prerequisites.",
            meta={"profile": "tutorial"},
            content_ir=ContentIR(
                headings=(
                    ContentHeading(2, "What you'll build", "outcome", 1),
                    ContentHeading(2, "Prerequisites", "prereq", 5),
                )
            ),
            sections=(
                SectionChunk("outcome", "What you'll build", 2, "Ship a docs site."),
                SectionChunk("prereq", "Prerequisites", 2, "Install Python first."),
            ),
            weight=4,
        ),
        _node(
            url="/docs/late/",
            slug="docs/late",
            title="Late hit",
            body_text=("prefix " * 60) + "Needle near the end.",
            weight=5,
        ),
        _node(
            url="/docs/preview/",
            slug="docs/preview",
            title="Preview install",
            edition="next",
            body_text="install preview",
            weight=6,
        ),
        _node(
            url="/docs/eol/",
            slug="docs/eol",
            title="EOL install",
            edition="0.1",
            body_text="install eol",
            weight=7,
        ),
        _node(url="/a/", slug="a", title="Same", body_text="needle", weight=1),
        _node(url="/b/", slug="b", title="Same", body_text="needle", weight=1),
    ]


def _status_for(node: DocNode) -> str:
    if node.edition == "next":
        return "preview"
    if node.edition == "0.1":
        return "eol"
    return "current"


def _hits(query: str, **kwargs):
    return [
        (hit.node.node_id, hit.score, hit.snippet, hit.anchor, hit.heading)
        for hit in search_nodes(_corpus(), query, **kwargs)
    ]


def test_search_results_match_the_recorded_ranking_snippets_and_filters() -> None:
    assert _hits("install") == [
        ("chirp:latest:docs/get-started/installation", 141.0, "Install the package", "", ""),
        ("chirp:next:docs/preview", 27.0, "install preview", "", ""),
        ("chirp:0.1:docs/eol", 27.0, "install eol", "", ""),
        ("chirp:latest:docs/guide", 8.0, "Welcome to the guide. Install later.", "", ""),
    ]
    assert _hits("verify installation") == [
        ("chirp:latest:docs/get-started/installation", 16.0, "Install the package", "", ""),
        ("chirp:latest:docs/guide", 6.0, "A guide", "", ""),
    ]
    assert _hits("pip") == [
        (
            "chirp:latest:docs/get-started/installation",
            90.0,
            "python -m pip install furatena Then configure.",
            "",
            "",
        )
    ]
    assert _hits("quick start") == [
        ("chirp:latest:docs/get-started/installation", 26.0, "Install the package", "", ""),
        ("chirp:latest:docs/guide", 8.0, "A guide", "", ""),
    ]
    assert _hits("movedalias") == [
        ("chirp:latest:docs/alias", 16.0, "Nothing obvious here.", "", "")
    ]
    assert _hits("deepalias") == [
        ("chirp:latest:docs/alias", 16.0, "Nothing obvious here.", "", "")
    ]
    assert _hits("needle") == [
        ("chirp:latest:a", 2.0, "needle", "", ""),
        ("chirp:latest:b", 2.0, "needle", "", ""),
        (
            "chirp:latest:docs/late",
            2.0,
            "…fix prefix prefix prefix prefix prefix prefix prefix prefix Needle near the end.",
            "",
            "",
        ),
    ]
    assert _hits("prerequisites", profiles=starters()) == [
        ("chirp:latest:docs/tutorial", 28.0, "Install Python first.", "prereq", "Prerequisites")
    ]
    assert _hits("install", limit=1) == [
        ("chirp:latest:docs/get-started/installation", 141.0, "Install the package", "", "")
    ]
    assert _hits("install", limit=0) == []
    assert _hits("install", status_for=_status_for) == [
        ("chirp:latest:docs/get-started/installation", 141.0, "Install the package", "", ""),
        ("chirp:latest:docs/guide", 8.0, "Welcome to the guide. Install later.", "", ""),
    ]
    assert _hits(
        "install",
        status_for=_status_for,
        lifecycle=LifecycleFilter(include_preview=True),
    ) == [
        ("chirp:latest:docs/get-started/installation", 141.0, "Install the package", "", ""),
        ("chirp:next:docs/preview", 24.0, "install preview", "", ""),
        ("chirp:latest:docs/guide", 8.0, "Welcome to the guide. Install later.", "", ""),
    ]
    assert _hits(
        "install",
        status_for=_status_for,
        lifecycle=LifecycleFilter(include_eol=True),
    ) == [
        ("chirp:latest:docs/get-started/installation", 141.0, "Install the package", "", ""),
        ("chirp:latest:docs/guide", 8.0, "Welcome to the guide. Install later.", "", ""),
        ("chirp:0.1:docs/eol", 7.5, "install eol", "", ""),
    ]
    assert _hits("configuration") == [
        ("chirp:latest:docs/get-started/installation", 6.0, "Install the package", "", "")
    ]


def test_non_positive_limit_returns_no_hits() -> None:
    nodes = _corpus()
    assert search_nodes(nodes, "install", limit=0) == []
    assert search_nodes(nodes, "install", limit=-3) == []
