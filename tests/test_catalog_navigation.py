"""Reader navigation from authored directives and generated API pages."""

from __future__ import annotations

from pathlib import Path

import pytest

from furatena.catalog.autodoc import generate_autodoc_nodes
from furatena.catalog.check import check_content_lint
from furatena.catalog.graph import extract_page_links
from furatena.catalog.loader import DocCatalog


def _write(root: Path, name: str, text: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.mark.parametrize("workers", [1, 2])
@pytest.mark.parametrize("cached", [True, False])
def test_authored_index_sees_generated_package_children(
    tmp_path: Path, workers: int, cached: bool
) -> None:
    content = tmp_path / "content"
    _write(
        content,
        "api/_index.md",
        "---\ntitle: Our library\n---\nOur copy.\n\n:::{child-cards}\n:include: sections\n:::\n",
    )
    _write(content, "api/other.md", "Separate page.")
    _write(tmp_path, "src/demo/__init__.py", '"""Public package."""')
    _write(tmp_path, "src/demo/example.py", '"""Example."""')
    config = tmp_path / "config/autodoc.yaml"
    _write(tmp_path, "config/autodoc.yaml", "autodoc:\n  python:\n    source_dirs: [src/demo]\n")
    nodes = generate_autodoc_nodes(config, repo_root=tmp_path) if cached else None
    catalog = DocCatalog(
        content,
        repo_root=tmp_path,
        autodoc_config=config,
        workers=workers,
        cached_autodoc_nodes=nodes,
    )
    index = catalog.get("/api/")
    assert index and index.title == "Our library"
    assert [node for node in catalog.nodes if node.slug == "api"] == [index]
    assert "Our copy." in index.body_html
    assert 'href="/api/demo/"' in index.body_html
    assert "api/other" not in index.body_html
    assert extract_page_links(index, catalog) == {"/api/demo/"}
    assert catalog.get("/api/demo/example/")
    section = catalog.docs_section_nav("/api/demo/example/")[0]
    assert section["href"] == "/api/"
    package = next(item for item in section["children"] if item["href"] == "/api/demo/")
    assert package["open"]
    assert any(
        child["href"] == "/api/demo/example/" and child["active"] for child in package["children"]
    )
    assert any(
        link["href"] == "/api/" and link["active"]
        for link in catalog.catalog_rail_items("/api/demo/example/")
    )


@pytest.mark.parametrize(
    ("include", "names"),
    [("pages", ["zulu", "alpha"]), ("sections", ["group"]), ("all", ["zulu", "alpha", "group"])],
)
def test_child_selection_and_fields(tmp_path: Path, include: str, names: list[str]) -> None:
    _write(
        tmp_path,
        "about/_index.md",
        f":::{{child-cards}}\n:include: {include}\n:fields: title\n:::\n",
    )
    for name, weight in (("alpha", 2), ("zulu", 1), ("group/_index", 2), ("group/inner", 3)):
        _write(
            tmp_path,
            f"about/{name}.md",
            f"---\ntitle: {name.split('/')[0].title()}\nweight: {weight}\ndescription: Details\nicon: info\n---\nBody.",
        )
    _write(tmp_path, "about/hidden.md", "---\ntitle: Hidden\nvisibility: private\n---\nHidden.")
    catalog = DocCatalog(tmp_path, include_private=True)
    page = catalog.get("/about/")
    assert page
    urls = [f"/about/{name}/" for name in names]
    assert extract_page_links(page, catalog) == set(urls)
    assert page.body_html.count("<a ") == len(urls)
    offsets = [page.body_html.index(url) for url in urls]
    assert offsets == sorted(offsets)
    assert "Details" not in page.body_html and "icon-info" not in page.body_html


def test_selector_diagnostics_and_icon(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "about/_index.md",
        ":::{child-cards}\n:include: unexpected\n:fields: title, icon, bad\n:::\n",
    )
    _write(tmp_path, "about/intro.md", "---\ntitle: Start\nicon: info\n---\nBody.")
    catalog = DocCatalog(tmp_path)
    _, warnings = check_content_lint(catalog)
    assert any("unexpected" in w and "sections" in w and "_index.md:1" in w for w in warnings)
    assert any("bad" in w and "fields" in w for w in warnings)
    page = catalog.get("/about/")
    assert page and "icon-info" in page.body_html


@pytest.mark.parametrize(
    "cards",
    [
        ":::{card} Install\n:link: ./install\n:icon: book\nGo.\n:::{/card}",
        "- [Install](./install) {icon=book}\n  Go.",
    ],
)
def test_related_uses_only_authored_links(tmp_path: Path, cards: str) -> None:
    from furatena.catalog.directives.icons import render_icon_html

    assert not render_icon_html("../book")
    assert not render_icon_html("does-not-exist")
    assert "icon-book" in render_icon_html("book")
    _write(
        tmp_path,
        "guide/_index.md",
        f"---\ntitle: Guide\n---\n:::{{cards}}\n{cards}\n:::{{/cards}}\n\n[Same](./install#start)\n",
    )
    _write(
        tmp_path, "guide/install.md", ":::{related}\n:limit: 3\n:section_title: Next steps\n:::\n"
    )
    _write(tmp_path, "guide/hidden.md", "---\nvisibility: private\n---\n[Jump](/guide/install/)")
    _write(
        tmp_path,
        "guide/literal.md",
        "`[Jump](/guide/install/)`\n\n```md\n[Jump](/guide/install/)\n```",
    )
    _write(tmp_path, "guide/orphan.md", ":::{related}\n:::\n")
    catalog = DocCatalog(tmp_path, include_private=True)
    page = catalog.get("/guide/install/")
    parent = catalog.get("/guide/")
    assert page and parent
    assert "icon-book" in parent.body_html
    assert 'href="/guide/install/"' in parent.body_html
    assert page.body_html.count('href="/guide/"') == 1
    assert "Next steps" in page.body_html
    assert "Hidden" not in page.body_html and "Literal" not in page.body_html
    assert catalog.backlinks_for(page) == [{"href": "/guide/", "title": "Guide"}]
    assert not catalog.backlinks_for(parent)
    orphan = catalog.get("/guide/orphan/")
    assert orphan and "directive-related" not in orphan.body_html
    _, warnings = check_content_lint(catalog)
    assert any("orphan.md:1" in w and "related" in w for w in warnings)
    assert not any("install.md:" in w and "related" in w for w in warnings)


def test_card_alone_builds_backlinks_and_refreshes(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "guide/_index.md",
        ":::{cards}\n:::{card} Install\n:link: ./install\nGo.\n:::{/card}\n:::{/cards}",
    )
    _write(tmp_path, "guide/install.md", ":::{related}\n:::\n")
    catalog = DocCatalog(tmp_path, auto_reload=True)
    page = catalog.get("/guide/install/")
    assert page and 'href="/guide/"' in page.body_html and catalog.backlinks_for(page)
    _write(tmp_path, "guide/_index.md", "No link.")
    catalog.refresh_if_stale()
    page = catalog.get("/guide/install/")
    assert page and "directive-related" not in page.body_html and not catalog.backlinks_for(page)


def test_portable_card_selection_after_freeze(tmp_path: Path) -> None:
    from furatena.cli.main import run_command

    site = tmp_path / "site"
    run_command(["init", str(site), "--name", "Reader"])
    root = site / "content"
    _write(
        root,
        "docs/example/_index.md",
        "---\ntitle: Example\n---\n\n:::{child-cards}\n:include: pages\n:fields: title\n:::\n\n```md\n:::{child-cards}\n:::\n```\n",
    )
    _write(root, "docs/example/topic/_index.md", "---\ntitle: Topic\n---\nSection.")
    _write(root, "docs/example/intro.md", "---\ntitle: Intro\ndescription: Details\n---\nPage.")
    run_command(["--app-root", str(site), "build", "--full", "--base-path", "/reader"])
    folder = site / "public/docs/example"
    for ext in ("md", "txt"):
        text = (folder / f"index.{ext}").read_text()
        assert "[Intro](/reader/docs/example/intro/)" in text
        assert "Details" not in text and "[Topic]" not in text
        assert text.count(":::{child-cards}") == 1


def test_snapshot_exporter_uses_the_same_authored_backlinks() -> None:
    from furatena.catalog.loader import _build_md_backlinks

    cards = ":::{cards}\n:::{card} Install\n:link: ./install\n:::{/card}\n:::{/cards}"
    pages = [("/guide/", "guide", "Guide", cards + "\n\n[Install](./install#details)")]
    assert _build_md_backlinks(pages, {"/guide/", "/guide/install/"}) == {
        "/guide/install/": [{"href": "/guide/", "title": "Guide"}]
    }


@pytest.mark.parametrize("workers", [1, 2])
def test_related_reuses_markdown_without_stale_backlinks(
    tmp_path: Path, workers: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    from patitas import Markdown

    calls = []
    parse = Markdown.parse

    def record(renderer, source, **kwargs):
        calls.append(source)
        return parse(renderer, source, **kwargs)

    monkeypatch.setattr(Markdown, "parse", record)
    linked = "[Install](/guide/install/)"
    related = ":::{related}\n:::"
    _write(tmp_path, "guide/_index.md", linked)
    _write(tmp_path, "guide/install.md", related)
    _write(tmp_path, "other.md", "Other.")
    catalog = DocCatalog(tmp_path, auto_reload=True, autodoc=False, workers=workers)
    assert len(calls) == 3
    target = catalog.get("/guide/install/")
    assert target and 'href="/guide/"' in target.body_html
    calls.clear()
    _write(tmp_path, "guide/_index.md", "Removed.")
    assert catalog.refresh_if_stale()
    assert len(calls) == 1
    updated = catalog.get("/guide/install/")
    assert updated and "directive-related" not in updated.body_html
    fresh = DocCatalog(tmp_path, autodoc=False)
    assert updated.body_html == fresh.get("/guide/install/").body_html


def test_moved_pages_keep_journey_membership_and_position(tmp_path: Path) -> None:
    from furatena.catalog.catalog_nav import parse_catalog_nav

    _write(tmp_path, "docs/start/_index.md", "---\ntitle: Start\n---\n")
    _write(tmp_path, "docs/start/one.md", "---\ntitle: One\njourney_order: 2\n---\n")
    _write(
        tmp_path,
        "docs/start/two.md",
        "---\ntitle: Two\njourney_order: 1\nredirect_from: [/docs/old/]\n---\n",
    )
    catalog = DocCatalog(
        tmp_path,
        repo_root=tmp_path,
        autodoc=False,
        catalog_nav=parse_catalog_nav(
            {"sections": [{"id": "read", "pages": ["start/one", "old"]}]}
        ),
    )
    group = next(item for item in catalog.nav_tree() if item["title"] == "Read")
    assert [child["title"] for child in group["children"]] == ["Two", "One"]
    assert group["href"] == "/docs/start/two/"
    assert catalog.get("/docs/old/") is catalog.get("/docs/start/two/")


def test_ambiguous_redirects_are_not_served(tmp_path: Path) -> None:
    for leaf in ("a", "b"):
        _write(
            tmp_path,
            f"docs/{leaf}.md",
            f"---\ntitle: {leaf}\nredirect_from: [/docs/old/, /docs/_author/dashboard/]\n---\n",
        )
    catalog = DocCatalog(tmp_path, repo_root=tmp_path, autodoc=False)
    assert catalog.get("/docs/old/") is None
    assert catalog.get("/docs/_author/dashboard/") is None
