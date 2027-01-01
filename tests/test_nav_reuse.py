"""Navigation trees and rails are built once per language and reused by every page."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import pytest

from furatena.catalog import loader
from furatena.catalog.i18n import load_i18n_config
from furatena.catalog.loader import DocCatalog

LANGS = ("en", "es", "fr")


def _write(root: Path, name: str, text: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _site(tmp_path: Path, *, auto_reload: bool = False) -> DocCatalog:
    content = tmp_path / "content"
    pages = {
        "docs/_index.md": "Documentation",
        "docs/guides/_index.md": "Guides",
        "docs/guides/install.md": "Install",
        "docs/guides/advanced/_index.md": "Advanced",
        "docs/guides/advanced/tuning.md": "Tuning",
        "docs/guides/advanced/scaling.md": "Scaling",
        "docs/reference/_index.md": "Reference",
        "docs/reference/cli.md": "CLI",
        "docs/reference/api/options.md": "Options",
        "releases.md": "Releases",
    }
    for name, title in pages.items():
        _write(content, name, f"---\ntitle: {title}\n---\n{title} body.\n")
    for lang in ("es", "fr"):
        for name, title in pages.items():
            if lang == "fr" and name == "docs/reference/_index.md":
                continue  # untranslated section index falls back to English
            _write(content, f"_locale/{lang}/{name}", f"---\ntitle: {title} {lang}\n---\nBody.\n")
    config = load_i18n_config(
        {
            "default_language": "en",
            "strategy": "subdir",
            "locale_content_dir": "_locale",
            "fallback_to_default": True,
            "languages": [{"code": code, "name": code} for code in LANGS],
        }
    )
    return DocCatalog(content, i18n_config=config, auto_reload=auto_reload)


def _urls(catalog: DocCatalog, lang: str) -> list[str | None]:
    urls: list[str | None] = [node.url for node in catalog.doc_nodes(lang=lang)]
    prefix = "" if lang == "en" else f"/{lang}"
    urls += [None, "/", "/search", f"{prefix}/docs/", f"{prefix}/releases/", "/nowhere/"]
    return urls


def _walk(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in items:
        out.append(item)
        out.extend(_walk(item.get("children", [])))
    return out


def test_reused_navigation_matches_a_fresh_build_for_every_page(tmp_path: Path) -> None:
    catalog = _site(tmp_path)
    for lang in LANGS:
        for url in _urls(catalog, lang):
            fresh = _site(tmp_path)
            expected = (
                fresh.nav_tree(active_url=url, lang=lang),
                fresh.docs_section_nav(active_url=url, lang=lang),
                fresh.catalog_rail_items(active_url=url, lang=lang),
            )
            # Ask for other pages first so this page reuses structures built for them.
            for other in _urls(catalog, lang):
                catalog.nav_tree(active_url=other, lang=lang)
                catalog.catalog_rail_items(active_url=other, lang=lang)
            actual = (
                catalog.nav_tree(active_url=url, lang=lang),
                catalog.docs_section_nav(active_url=url, lang=lang),
                catalog.catalog_rail_items(active_url=url, lang=lang),
            )
            assert actual == expected, (lang, url)


def test_editing_a_returned_tree_does_not_change_later_pages(tmp_path: Path) -> None:
    catalog = _site(tmp_path)
    url = "/docs/guides/advanced/tuning/"
    before = catalog.nav_tree(active_url=url, lang="en")
    edited = catalog.nav_tree(active_url="/docs/reference/cli/", lang="en")
    for item in _walk(edited):
        item["title"] = "edited"
        item["active"] = True
    catalog.nav_tree(active_url="/docs/guides/install/", lang="en")
    assert catalog.nav_tree(active_url=url, lang="en") == before
    rail = catalog.catalog_rail_items(active_url=url, lang="en")
    catalog.catalog_rail_items(active_url="/docs/reference/cli/", lang="en")[1]["active"] = "x"
    assert catalog.catalog_rail_items(active_url=url, lang="en") == rail


def test_navigation_is_built_once_per_language(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalog = _site(tmp_path)
    builds = {"nav": 0, "rail": 0}
    build_nav = catalog._build_nav_structure
    build_rail = catalog._build_rail_structure

    def counted_nav(lang: str | None) -> Any:
        builds["nav"] += 1
        return build_nav(lang)

    def counted_rail(lang: str | None, home_mark: str) -> Any:
        builds["rail"] += 1
        return build_rail(lang, home_mark)

    monkeypatch.setattr(catalog, "_build_nav_structure", counted_nav)
    monkeypatch.setattr(catalog, "_build_rail_structure", counted_rail)
    pages = 0
    for lang in LANGS:
        for url in _urls(catalog, lang):
            pages += 1
            catalog.docs_section_nav(active_url=url, lang=lang)
            catalog.nav_tree(active_url=url, lang=lang)
            catalog.catalog_rail_items(active_url=url, lang=lang)
    assert pages > 10 * len(LANGS)
    assert builds == {"nav": len(LANGS), "rail": len(LANGS)}


def test_navigation_cache_stays_bounded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    catalog = _site(tmp_path)
    monkeypatch.setattr(loader, "_NAV_CACHE_LIMIT", 3)
    for index in range(12):
        catalog.nav_tree(active_url="/docs/guides/install/", lang="en")
        catalog.catalog_rail_items(active_url="/", lang="en", home_mark=f"m{index}")
        assert len(catalog._nav_cache) <= 3
    for lang in LANGS:
        catalog.nav_tree(lang=lang)
    assert len(catalog._nav_cache) <= 3


def test_content_refresh_rebuilds_shared_navigation(tmp_path: Path) -> None:
    catalog = _site(tmp_path, auto_reload=True)
    before = catalog.nav_tree(active_url="/docs/guides/install/", lang="en")
    assert "New page" not in str(before)
    _write(tmp_path / "content", "docs/guides/new-page.md", "---\ntitle: New page\n---\nNew.\n")
    catalog.refresh_if_stale()
    after = catalog.nav_tree(active_url="/docs/guides/install/", lang="en")
    fresh = DocCatalog(tmp_path / "content", i18n_config=catalog.i18n_config)
    assert "New page" in str(after)
    assert after == fresh.nav_tree(active_url="/docs/guides/install/", lang="en")


def test_concurrent_pages_share_one_navigation_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalog = _site(tmp_path)
    expected = {
        (lang, url): (
            catalog.nav_tree(active_url=url, lang=lang),
            catalog.docs_section_nav(active_url=url, lang=lang),
            catalog.catalog_rail_items(active_url=url, lang=lang),
        )
        for lang in LANGS
        for url in _urls(catalog, lang)
    }
    catalog._nav_cache = loader.OrderedDict()
    builds = 0
    build_nav = catalog._build_nav_structure
    guard = threading.Lock()

    def counted_nav(lang: str | None) -> Any:
        nonlocal builds
        with guard:
            builds += 1
        return build_nav(lang)

    monkeypatch.setattr(catalog, "_build_nav_structure", counted_nav)
    workers = 24
    barrier = threading.Barrier(workers)
    errors: list[BaseException] = []

    def run(worker: int) -> None:
        try:
            barrier.wait()
            for _ in range(3):
                for (lang, url), want in expected.items():
                    got = (
                        catalog.nav_tree(active_url=url, lang=lang),
                        catalog.docs_section_nav(active_url=url, lang=lang),
                        catalog.catalog_rail_items(active_url=url, lang=lang),
                    )
                    assert got == want, (worker, lang, url)
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=run, args=(i,)) for i in range(workers)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert not errors
    # Threads racing on a cold cache may each build a language once; never per page.
    assert len(LANGS) <= builds <= len(LANGS) * workers
    assert len(catalog._nav_cache) <= 2 * len(LANGS)
