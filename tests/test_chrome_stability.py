"""Chrome stability, rail density, and swap-target checks for the docs shell."""

from __future__ import annotations

import os
from collections.abc import Awaitable, Callable
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from chirp.testing import TestClient
from playwright.async_api import Browser, Page, Playwright, Route, async_playwright, expect
from playwright.async_api import Error as PlaywrightError

from furatena.catalog.docs_app import DocsApp
from furatena.catalog.runtime import ServeConfig, ServeMode
from tests.support import write_inline_mounts

ORIGIN = "https://shell.test"
FIRST = "/docs/first/"
NEXT = "/docs/next/"
SITE_HEADER = "header.chirp-theme-shell__header"


def _packaged_site(root: Path) -> Path:
    content = root / "content" / "docs"
    content.mkdir(parents=True)
    for slug, title, body in (
        ("first", "First article", "[Next article](/docs/next/)"),
        ("next", "Next article", "[First article](/docs/first/)"),
    ):
        (content / f"{slug}.md").write_text(f"---\ntitle: {title}\n---\n{body}\n", encoding="utf-8")
    (content.parent / "_index.md").write_text(
        "---\ntitle: Home\nlayout: home\n---\nWelcome.\n", encoding="utf-8"
    )
    write_inline_mounts(root / "docs.yaml", content.parent)
    config = root / "docs.yaml"
    with config.open("a", encoding="utf-8") as handle:
        handle.write("presentation: {layout: docs}\n")
    return config


async def _launch_chromium(playwright: Playwright) -> Browser:
    try:
        return await playwright.chromium.launch()
    except PlaywrightError as exc:
        if os.environ.get("CI"):
            raise
        pytest.skip(f"Chromium is unavailable: {exc}")


def _serve_docs(docs: DocsApp) -> Callable[[Route], Awaitable[None]]:
    client = TestClient(docs.create_app())

    async def serve(route: Route) -> None:
        request = route.request
        url = urlsplit(request.url)
        if url.netloc != "shell.test":
            await route.abort()
            return
        path = url.path + ("?" + url.query if url.query else "")
        response = await client.request(
            request.method, path, headers=await request.all_headers(), body=request.post_data_buffer
        )
        await route.fulfill(
            status=response.status,
            content_type=response.content_type,
            headers=dict(response.headers),
            body=response.body_bytes,
        )

    return serve


def _docs(root: Path) -> DocsApp:
    config = _packaged_site(root)
    return DocsApp.from_paths(
        config, repo_root=root, serve=ServeConfig(ServeMode.PREVIEW, None, False, False)
    )


async def _open(page: Page, path: str) -> None:
    await page.goto(ORIGIN + path)
    await expect(page.locator(SITE_HEADER)).to_be_visible()


async def _header_snapshot(page: Page) -> dict[str, object]:
    return await page.locator(SITE_HEADER).evaluate(
        """header => ({
            tag: header.tagName,
            classes: header.className,
            slots: header.querySelectorAll("[data-chrome]").length,
            text: header.innerText.replace(/\\s+/g, " ").trim(),
        })"""
    )


@pytest.mark.browser_chrome
@pytest.mark.browser
@pytest.mark.browser_full
async def test_header_is_stable_across_navigation(tmp_path: Path) -> None:
    docs = _docs(tmp_path)
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(viewport={"width": 1360, "height": 850})
            await page.route("**/*", _serve_docs(docs))
            await _open(page, FIRST)
            first = await _header_snapshot(page)
            await page.locator(f'#page-content a[href="{NEXT}"]').first.click()
            await expect(page).to_have_url(ORIGIN + NEXT)
            await expect(page.locator(SITE_HEADER)).to_be_visible()
            second = await _header_snapshot(page)
            assert first == second
        finally:
            await browser.close()


@pytest.mark.browser_chrome
@pytest.mark.browser
@pytest.mark.browser_full
async def test_rail_density_stays_within_bounds(tmp_path: Path) -> None:
    docs = _docs(tmp_path)
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(viewport={"width": 1360, "height": 850})
            await page.route("**/*", _serve_docs(docs))
            await _open(page, FIRST)
            labels = await page.locator("#docs-sidebar").evaluate(
                """rail => [...rail.querySelectorAll(
                    ".fura-sidebar__label, .fura-filter-rail__label, .chirp-theme-docs-nav__label"
                )].filter(label => {
                    const box = label.getBoundingClientRect();
                    const style = getComputedStyle(label);
                    return box.width > 0 && box.height > 0 && style.visibility !== "hidden";
                }).map(label => {
                    const box = label.getBoundingClientRect();
                    const style = getComputedStyle(label);
                    return {
                        text: label.textContent.trim(),
                        fontSize: parseFloat(style.fontSize),
                        lineHeight: parseFloat(style.lineHeight),
                        height: box.height,
                    };
                })"""
            )
            assert labels, "minimal fixtures must render at least one visible rail label"
            for label in labels:
                assert label["fontSize"] <= 16, label
                assert label["lineHeight"] <= 24, label
                assert label["height"] <= 40, label
        finally:
            await browser.close()


@pytest.mark.browser_chrome
@pytest.mark.browser
@pytest.mark.browser_full
async def test_chrome_slots_are_present_and_header_is_outside_swap_target(tmp_path: Path) -> None:
    docs = _docs(tmp_path)
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(viewport={"width": 1360, "height": 850})
            await page.route("**/*", _serve_docs(docs))
            await _open(page, FIRST)
            await expect(page.locator('[data-chrome="primary-nav"]')).to_have_count(1)
            await expect(page.locator('[data-chrome="search"]')).to_have_count(1)
            placement = await page.evaluate(
                """() => {
                    const header = document.querySelector("header.chirp-theme-shell__header");
                    const main = document.querySelector("#main");
                    // Resolve the element boosted links actually replace: their own
                    // hx-target, else the target inherited from #main.
                    const link = document.querySelector('#page-content a[hx-target]');
                    const selector =
                        link?.getAttribute("hx-target") ||
                        main?.getAttribute("hx-target:inherited");
                    const swapTarget = selector ? document.querySelector(selector) : null;
                    return {
                        selector,
                        found: Boolean(swapTarget),
                        headerInsideTarget: Boolean(header && swapTarget?.contains(header)),
                    };
                }"""
            )
            assert placement["found"], placement
            assert placement["selector"] != "#page-content", placement
            assert not placement["headerInsideTarget"], (
                "the site header must stay outside the element boosted navigation swaps",
                placement,
            )
        finally:
            await browser.close()


ACTIVE_NAV = """() => ({
    current: [...document.querySelectorAll("header.chirp-theme-shell__header [aria-current]")]
        .map(item => item.textContent.trim()),
    active: [...document.querySelectorAll(
        "header.chirp-theme-shell__header .fura-navbar__link--active"
    )].map(item => item.textContent.trim()),
})"""


async def _fresh_nav(docs: DocsApp, browser: Browser, path: str) -> dict[str, object]:
    page = await browser.new_page(viewport={"width": 1360, "height": 850})
    try:
        await page.route("**/*", _serve_docs(docs))
        await _open(page, path)
        return await page.evaluate(ACTIVE_NAV)
    finally:
        await page.close()


async def _boosted_click(page: Page, href: str) -> None:
    await page.locator(f'#page-content a[href="{href}"]').first.click()
    await expect(page).to_have_url(ORIGIN + href)
    await expect(page.locator("#page-content")).to_contain_text(
        "Next article" if href == NEXT else "First article"
    )


async def _mark_chrome(page: Page) -> None:
    await page.evaluate(
        """() => {
            window.__furaHeader = document.querySelector("header.chirp-theme-shell__header");
            window.__furaRoot = document.querySelector("#page-root");
            window.__furaUnloaded = false;
            window.addEventListener("beforeunload", () => { window.__furaUnloaded = true; });
        }"""
    )


async def _expect_header_kept(page: Page) -> None:
    # History restore rebuilds the body, so only the header node is kept.
    assert await page.evaluate(
        """() => window.__furaHeader === document.querySelector(
            "header.chirp-theme-shell__header"
        ) && window.__furaHeader.isConnected && !window.__furaUnloaded"""
    )


async def _expect_persisted(page: Page) -> None:
    state = await page.evaluate(
        """() => ({
            sameHeader: window.__furaHeader === document.querySelector(
                "header.chirp-theme-shell__header"
            ) && window.__furaHeader.isConnected,
            sameRoot: window.__furaRoot === document.querySelector("#page-root"),
            noReload: !window.__furaUnloaded,
        })"""
    )
    assert state == {"sameHeader": True, "sameRoot": True, "noReload": True}, state


@pytest.mark.browser_chrome
@pytest.mark.browser
@pytest.mark.browser_full
async def test_header_node_persists_and_active_nav_follows_boosted_navigation(
    tmp_path: Path,
) -> None:
    docs = _docs(tmp_path)
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            fresh_first = await _fresh_nav(docs, browser, FIRST)
            fresh_next = await _fresh_nav(docs, browser, NEXT)
            assert fresh_first != fresh_next, "fixture pages must differ in active nav state"

            page = await browser.new_page(viewport={"width": 1360, "height": 850})
            await page.route("**/*", _serve_docs(docs))
            await _open(page, FIRST)
            assert await page.evaluate(ACTIVE_NAV) == fresh_first
            await _mark_chrome(page)

            await _boosted_click(page, NEXT)
            await _expect_persisted(page)
            await expect(page.locator(SITE_HEADER)).to_be_visible()
            assert await page.evaluate(ACTIVE_NAV) == fresh_next

            await _boosted_click(page, FIRST)
            await _expect_persisted(page)
            assert await page.evaluate(ACTIVE_NAV) == fresh_first

            await page.go_back()
            await expect(page).to_have_url(ORIGIN + NEXT)
            await expect(page.locator("#page-content .fura-hero__title")).to_have_text(
                "Next article"
            )
            await expect(page.locator(f"{SITE_HEADER} [aria-current]")).to_have_text(
                fresh_next["current"]
            )
            assert await page.evaluate(ACTIVE_NAV) == fresh_next
            await _expect_header_kept(page)
            await page.evaluate("window.__furaRoot = document.querySelector('#page-root')")

            # Home renders the header without the reader bar, so the wrapper changes.
            await page.locator(f"{SITE_HEADER} a.fura-navbar__brand").click()
            await expect(page).to_have_url(ORIGIN + "/")
            await expect(page.locator("[data-reader-bar]")).to_have_count(0)
            await _expect_persisted(page)

            await page.go_back()
            await expect(page).to_have_url(ORIGIN + NEXT)
            await expect(page.locator("[data-reader-bar]")).to_have_count(1)
            await _expect_header_kept(page)
            assert await page.evaluate(ACTIVE_NAV) == fresh_next
        finally:
            await browser.close()
