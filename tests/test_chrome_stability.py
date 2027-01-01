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
            outside = await page.evaluate(
                """() => {
                    const header = document.querySelector("header.chirp-theme-shell__header");
                    const main = document.querySelector("#main");
                    // Boosted links target #main and select #page-root. The article
                    // body that changes between documents is #page-content.
                    const swapTarget =
                        document.querySelector("#page-content") ||
                        document.querySelector(main?.getAttribute("hx-select:inherited") || "#page-root");
                    return Boolean(header && swapTarget && !swapTarget.contains(header));
                }"""
            )
            assert outside, "the site header must stay outside the article swap target"
        finally:
            await browser.close()


def _contrast_ratio(foreground: str, background: str) -> float:
    def channel(value: float) -> float:
        value /= 255
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4

    def luminance(color: str) -> float:
        parts = [
            float(part) for part in color[color.find("(") + 1 : color.find(")")].split(",")[:3]
        ]
        red, green, blue = (channel(part) for part in parts)
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue

    lighter, darker = sorted((luminance(foreground), luminance(background)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


@pytest.mark.browser_chrome
@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("width", [1280, 320])
async def test_deprecated_edition_notice_meets_contrast(
    tmp_path: Path, theme: str, width: int
) -> None:
    """Opening a deprecated edition shows a readable shared callout.

    User action: open an older edition page. The notice appears automatically.
    Reference: directive callouts use the reader card and ink tokens.
    """
    from tests.test_edition_routing import _docs as edition_docs

    docs = edition_docs(tmp_path, historical_status="deprecated")
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(viewport={"width": width, "height": 800})
            await page.add_init_script(f"localStorage.setItem('fura-theme', '{theme}')")
            await page.route("**/*", _serve_docs(docs))
            await page.goto(ORIGIN + "/v1.0.0/guide/")
            notice = page.locator("[data-edition-status='deprecated']")
            await expect(notice).to_be_visible()
            await expect(notice).to_contain_text("Deprecated edition")
            colors = await notice.evaluate(
                """notice => {
                    const parse = (value) => {
                      const parts = value.match(/[\\d.]+/g).map(Number);
                      return {r: parts[0], g: parts[1], b: parts[2], a: parts.length > 3 ? parts[3] : 1};
                    };
                    const over = (fg, bg) => ({
                      r: fg.r * fg.a + bg.r * (1 - fg.a),
                      g: fg.g * fg.a + bg.g * (1 - fg.a),
                      b: fg.b * fg.a + bg.b * (1 - fg.a),
                      a: 1,
                    });
                    const css = (c) => `rgb(${Math.round(c.r)}, ${Math.round(c.g)}, ${Math.round(c.b)})`;
                    const page = parse(getComputedStyle(document.body).backgroundColor);
                    const fill = over(parse(getComputedStyle(notice).backgroundColor), page);
                    const link = notice.querySelector("a");
                    return {
                      color: css(parse(getComputedStyle(notice).color)),
                      background: css(fill),
                      link: link ? css(parse(getComputedStyle(link).color)) : "",
                    };
                }"""
            )
            assert _contrast_ratio(colors["color"], colors["background"]) >= 4.5
            link = notice.get_by_role("link", name="View the current documentation")
            await expect(link).to_be_visible()
            assert colors["link"]
            assert _contrast_ratio(colors["link"], colors["background"]) >= 4.5
            box = await notice.bounding_box()
            assert box is not None and box["width"] <= width
        finally:
            await browser.close()
