"""Stable htmx navigation through the Furatena documentation shell."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Awaitable, Callable
from pathlib import Path
from urllib.parse import parse_qs, quote_plus, urlsplit

import pytest
from chirp.testing import TestClient
from playwright.async_api import Browser, Page, Playwright, Route, async_playwright, expect
from playwright.async_api import Error as PlaywrightError

from furatena.catalog.docs_app import DocsApp
from furatena.catalog.runtime import ServeConfig, ServeMode
from tests.support import write_inline_mounts

REPO = Path(__file__).resolve().parents[1]
ORIGIN = "https://shell.test"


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


@pytest.mark.browser
@pytest.mark.browser_responsive
@pytest.mark.browser_full
async def test_reader_touch_controls_keep_a_compact_face_and_a_live_edge() -> None:
    docs = DocsApp.from_paths(
        REPO / "app/docs.yaml",
        repo_root=REPO,
        workers=2,
        autodoc_config=REPO / "config/autodoc.yaml",
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(
                viewport={"width": 320, "height": 740}, has_touch=True, reduced_motion="reduce"
            )
            await page.route("**/*", _serve_docs(docs))
            await page.goto(ORIGIN + "/docs/get-started/quickstart/")
            await expect(page.locator("[data-reader-guide]")).to_have_attribute(
                "data-ready", "true"
            )
            await page.evaluate("document.fonts.ready")

            async def check_face(selector: str) -> None:
                button = page.locator(selector).filter(visible=True).first
                await button.scroll_into_view_if_needed()
                assert await button.evaluate("""el => {
                    const css = getComputedStyle(el);
                    const size = token => parseFloat(css.getPropertyValue(token));
                    const rect = el.getBoundingClientRect();
                    const face = size('--reader-face'), target = size('--reader-touch');
                    const inset = parseFloat(css.borderTopWidth);
                    const x = rect.left + rect.width / 2, y = rect.top + rect.height / 2;
                    const icon = el.querySelector('svg')?.getBoundingClientRect();
                    return face < target && rect.width === target && rect.height === target
                        && rect.width - 2 * inset === face && css.backgroundClip === 'padding-box'
                        && [rect.left + 1, rect.right - 1].every(px =>
                            el.contains(document.elementFromPoint(px, y)))
                        && (!icon || (Math.abs(icon.x + icon.width / 2 - x) < 1
                            && Math.abs(icon.y + icon.height / 2 - y) < 1));
                }"""), selector

            for selector in (
                ".docs-sidebar-toggle",
                ".docs-search",
                "[data-action=copy-url]",
                ".chirp-theme-page-actions__trigger",
                ".code-copy-button",
                "[data-expand-code]",
            ):
                await check_face(selector)
            await page.locator("[data-expand-code]").first.tap(position={"x": 1, "y": 20})
            await check_face(".fura-code-toolbar [aria-label=Edit]")
            await page.keyboard.press("Escape")
            await page.locator(".docs-search").first.tap()
            await check_face("[data-search-commands]")
            await check_face(".search-modal__close")
            picker = page.locator(".search-modal__input-wrapper .search-suggestion-filters")
            await expect(picker).to_be_visible()
            await expect(page.locator(".search-scopes button")).to_have_count(0)
            assert await picker.evaluate("el => el.offsetHeight >= 40 && el.offsetWidth >= 40")
            await picker.select_option("Docs")
            await expect(page.locator("#search-modal-input")).to_be_focused()
            await page.keyboard.press("Escape")
            await page.goto(ORIGIN + "/docs/authoring/directives/")
            field = page.locator(".fura-api-embed [data-local-fields] input").first
            await expect(field).to_be_visible()
            assert await field.evaluate("""el => {
                const css = getComputedStyle(el);
                return el.offsetHeight >= parseFloat(css.getPropertyValue('--reader-row'))
                    && css.fontSize === css.getPropertyValue('--reader-field-size').trim()
                    && el.offsetWidth === el.parentElement.clientWidth;
            }""")
            assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")

            await page.goto(ORIGIN + "/api/")
            package = page.locator(".fura-package button").first
            await expect(package).to_be_visible()
            assert await package.evaluate("""el => {
                const css = getComputedStyle(el);
                const gap = parseFloat(getComputedStyle(el.parentElement).columnGap);
                const count = el.nextElementSibling.getBoundingClientRect();
                const button = el.getBoundingClientRect();
                return css.appearance === 'none'
                    && button.height >= parseFloat(css.getPropertyValue('--reader-touch'))
                    && gap > 0
                    && count.left - button.right >= gap
                    && Math.abs((count.top + count.bottom - button.top - button.bottom) / 2) < 1;
            }""")
            prefix = await package.inner_text()
            await package.tap()
            await expect(page.locator(".fura-jump input")).to_have_value(prefix)
            await expect(page.locator(".fura-package:visible")).to_have_count(0)

            await page.goto(ORIGIN + "/http/furatena/getcatalog/")
            await expect(page.locator("#api-operation-summary.fura-request-anchor")).to_have_count(
                1
            )
            for heading in ("#description", "#api-operation-summary"):
                label = page.locator(heading)
                await expect(label).to_have_css("clip-path", "inset(50%)")
                assert await label.evaluate("el => el.offsetWidth === 1 && el.offsetHeight === 1")
                await expect(label.locator(".copy-link")).to_be_hidden()
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_responsive
@pytest.mark.browser_full
async def test_heading_copy_feedback_keeps_focus_for_retry() -> None:
    docs = DocsApp.from_paths(
        REPO / "app/docs.yaml",
        repo_root=REPO,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(viewport={"width": 390, "height": 640})
            await page.route("**/*", _serve_docs(docs))
            await page.goto(ORIGIN + "/docs/about/philosophy/")
            await page.evaluate("""() => {
                Object.defineProperty(navigator, "clipboard", {value: {
                    writeText: async () => { throw Error("denied"); }
                }});
                document.execCommand = () => false;
            }""")
            link = page.locator(".heading-anchor .copy-link").first
            feedback = page.locator('[data-reader-tooltip][role="status"]')
            await link.press("Enter")
            await expect(feedback).to_have_text("Copy failed")
            await expect(link).to_be_focused()
            await page.evaluate("navigator.clipboard.writeText = async text => {window.url = text}")
            await link.press("Enter")
            await expect(feedback).to_have_text("Link copied")
            assert await page.evaluate("window.url") == await link.evaluate("el => el.href")
            await expect(feedback).to_have_count(0)
            await expect(link).to_be_focused()
            await expect(link).to_have_accessible_name("Copy link to this section")
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_htmx4
async def test_open_reader_across_asset_releases(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:

    def build(name: str) -> DocsApp:
        site = tmp_path / name
        config = _packaged_site(site)
        brand = site / "theme/assets/branding"
        brand.mkdir(parents=True)
        (brand / "favicon.svg").write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg"><title>{name}</title></svg>'
        )
        return DocsApp.from_paths(
            config,
            repo_root=site,
            autodoc=False,
            serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
        )

    old, new = build("one"), build("two")
    assert old.asset_release.identity != new.asset_release.identity
    active = _serve_docs(old)

    async def serve(route: Route) -> None:
        await active(route)

    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            context = await browser.new_context()
            await context.route("**/*", serve)
            reader, writer, navigating = [await context.new_page() for _ in range(3)]
            for tab in (reader, writer, navigating):
                await tab.goto(ORIGIN + "/docs/first/")
                await tab.evaluate("window.initialRelease = true")
            await writer.evaluate("""() => {
                const field = document.createElement("textarea");
                field.id = "author-studio-source";
                document.body.append(field);
            }""")
            draft = writer.locator("#author-studio-source")
            await draft.fill("Private local changes")
            active = _serve_docs(new)
            marker = 'meta[name="furatena:release"]'
            await reader.evaluate(
                "window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted: true}))"
            )
            await expect(reader.locator(marker)).to_have_attribute(
                "content", new.asset_release.identity
            )
            assert not await reader.evaluate("!!window.initialRelease")
            await writer.evaluate("window.dispatchEvent(new Event('online'))")
            notice = writer.locator("#fura-release-notice")
            await expect(notice).to_be_visible()
            await notice.get_by_role("button", name="Refresh").click()
            await expect(draft).to_have_value("Private local changes")
            await expect(writer.locator(marker)).to_have_attribute(
                "content", old.asset_release.identity
            )
            await notice.get_by_role("button", name="Later").click()
            await writer.locator('#page-content a[href="/docs/next/"]').first.click()
            await expect(notice).to_be_visible()
            await expect(writer).to_have_url(ORIGIN + "/docs/first/")
            await expect(draft).to_have_value("Private local changes")
            await draft.fill("")
            await notice.get_by_role("button", name="Refresh").click()
            await expect(writer.locator(marker)).to_have_attribute(
                "content", new.asset_release.identity
            )
            await navigating.locator('#page-content a[href="/docs/next/"]').first.click()
            await expect(navigating).to_have_url(ORIGIN + "/docs/next/")
            await expect(navigating.locator(marker)).to_have_attribute(
                "content", new.asset_release.identity
            )
            assert not await navigating.evaluate("!!window.initialRelease")

            # Two servers disagree during rollout. Do not reload the reader in a loop.
            active = _serve_docs(old)
            await reader.evaluate("window.dispatchEvent(new Event('online'))")
            notice = reader.locator("#fura-release-notice")
            await expect(notice).to_be_visible()
            await notice.get_by_role("button", name="Later").click()
            await reader.evaluate("window.dispatchEvent(new Event('online'))")
            await expect(notice).to_have_count(0)
            await expect(reader.locator(marker)).to_have_attribute(
                "content", new.asset_release.identity
            )
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_smoke
@pytest.mark.browser_full
@pytest.mark.parametrize("source", ["packaged", "repository"])
async def test_stable_docs_shell_keyboard_and_navigation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: str
) -> None:
    if source == "packaged":
        docs_yaml = _packaged_site(tmp_path)
        with docs_yaml.open("a") as settings:
            settings.write("site: {navigation: {documentation: {menu_label: Reference}}}\n")
        first, next_url, title = "/docs/first/", "/docs/next/", "Next article"
        assert not (tmp_path / "templates").exists() and not (tmp_path / "theme").exists()
    else:
        docs_yaml = REPO / "app" / "docs.yaml"
        first, next_url, title = (
            "/docs/get-started/installation/",
            "/docs/get-started/quickstart/",
            "Furatena Quickstart for live Markdown preview",
        )
    docs = DocsApp.from_paths(
        docs_yaml,
        repo_root=REPO if source == "repository" else tmp_path,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )
    serve = _serve_docs(docs)

    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page()
            await page.route("**/*", serve)
            await page.goto(ORIGIN + first)
            await page.wait_for_function("() => window.htmx && window.htmx.version", timeout=5000)
            assert (await page.evaluate("window.htmx.version")).startswith("4.")
            if source == "repository":
                quick = page.get_by_role("switch", name="Dark mode")
                await quick.click()
                await expect(quick).to_be_checked()
                await expect(page.locator("html")).to_have_attribute("data-theme", "dark")
                await quick.click()
                await expect(quick).not_to_be_checked()
                await expect(page.locator("html")).to_have_attribute("data-theme", "light")
                rail = page.locator("#docs-sidebar .fura-filter-rail").first
                assert await rail.evaluate("el => el.scrollWidth <= el.clientWidth")
                # Opening the rail must not duplicate the header search entry.
                trigger = page.locator(".nav-search-trigger:visible")
                await expect(trigger).to_have_count(1)
                await trigger.click()
                await expect(page.locator("#search-modal")).to_be_visible()
                # Move focus before the browser delivers its queued dialog close event.
                await page.evaluate("""() => {
                    const modal = document.getElementById('search-modal');
                    modal.addEventListener('close', () => { window.searchClosed = true; },
                        {once: true});
                    window.addEventListener('keydown', event => {
                        if (event.key === 'Escape') {
                            document.querySelector('.docs-modes button').focus();
                        }
                    }, {once: true});
                }""")
                await page.keyboard.press("Escape")
                await page.wait_for_function("() => window.searchClosed", timeout=5000)
                await expect(quick).to_be_focused()
            else:
                await expect(page.locator("[data-reader-bar]")).to_have_count(1)
            await page.evaluate("window.initialShell = document.getElementById('main')")
            link = page.locator(f'#page-content a[href="{next_url}"]').first
            # A replacement sidebar is already interactive before its deferred
            # visual enhancements run. Exercise that interval on the real swap.
            await page.evaluate("""(() => {
                function activate(event) {
                    if (event.detail.ctx?.target?.id !== 'fura-page-stage') return;
                    document.body.removeEventListener('htmx:after:swap', activate, true);
                    document.body.removeEventListener('htmx:after:swap', activate, true);
                    const menu = document.querySelector('#docs-sidebar [data-chirp-theme-menu] [popover]');
                    menu.showPopover();
                    menu.querySelector('[data-appearance="oled"]').click();
                    window.appearanceDuringSwap = document.documentElement.dataset.theme;
                }
                document.body.addEventListener('htmx:after:swap', activate, true);
                document.body.addEventListener('htmx:after:swap', activate, true);
            })()""")
            await link.focus()
            await link.press("Enter")
            await expect(page).to_have_url(ORIGIN + next_url)
            await expect(page).to_have_title(title)
            await expect(
                page.locator(f'#docs-sidebar a[href="{next_url}"][aria-current="page"]').first
            ).to_have_attribute("href", next_url)
            await expect(
                page.locator(f'#docs-sidebar a[href="{first}"][aria-current="page"]')
            ).to_have_count(0)
            assert await page.evaluate("window.initialShell === document.getElementById('main')")
            await expect(page.locator("#main")).to_be_focused()
            assert await page.evaluate("window.appearanceDuringSwap") == "oled"

            if source == "repository":
                quick = page.get_by_role("switch", name="Dark mode")
                await expect(quick).to_be_checked()
                await quick.press("Space")
                await expect(page.locator("html")).to_have_attribute("data-theme", "light")
                await quick.press("Enter")
            else:
                appearance = page.get_by_role("button", name="Open appearance menu").first
                await appearance.focus()
                await appearance.press("Enter")
                dark = page.get_by_role("button", name="Dark", exact=True)
                await dark.focus()
                await dark.press("Enter")
            await expect(page.locator("html")).to_have_attribute("data-theme", "dark")
            assert await page.evaluate("localStorage.getItem('fura-theme')") == "dark"
            await page.reload()
            await expect(page.locator("html")).to_have_attribute("data-theme", "dark")
            notifications = page.locator("#fura-toasts")
            await expect(notifications).to_have_attribute("aria-live", "polite")
            await expect(notifications).to_have_attribute("data-fura-notifications", "")
            crumbs = page.locator(".fura-breadcrumbs__list").first
            await expect(crumbs).to_have_css("display", "flex")
            await expect(crumbs).to_have_css("list-style-type", "none")
            crumb = crumbs.locator(".fura-breadcrumbs__link").first
            await expect(crumb).to_have_css("overflow-wrap", "anywhere")
            await page.set_viewport_size({"width": 390, "height": 844})
            toggle = page.get_by_role("button", name="Toggle navigation sidebar")
            await expect(toggle).to_be_visible()
            if source == "packaged":
                assert await toggle.evaluate("""button =>
                    button.getBoundingClientRect().bottom <=
                    document.querySelector('#page-content').getBoundingClientRect().top""")
            await toggle.press("Enter")
            await expect(toggle).to_have_attribute("aria-expanded", "true")
            await expect(page.locator("#docs-sidebar")).to_be_visible()
            await page.keyboard.press("Escape")
            await expect(page.locator("#docs-sidebar")).to_be_hidden()
            await expect(toggle).to_be_focused()
            await page.set_viewport_size({"width": 1280, "height": 900})
            assert await notifications.get_attribute("x-data") is None
            await expect(notifications).to_have_css("position", "fixed")
            await notifications.evaluate("""stack => {
                for (let i = 0; i < 6; i++) {
                    const note = document.createElement('div');
                    note.className = 'fura-toast';
                    note.textContent = 'Update ' + i;
                    const dismiss = document.createElement('button');
                    dismiss.type = 'button';
                    dismiss.className = 'fura-toast__close';
                    dismiss.textContent = 'Dismiss';
                    note.append(dismiss);
                    stack.append(note);
                }
            }""")
            await expect(notifications.locator(".fura-toast")).to_have_count(5)
            await expect(notifications.locator(".fura-toast").first).to_have_css(
                "border-top-width", "1px"
            )
            await expect(notifications).not_to_contain_text("Update 0")
            await notifications.get_by_role("button", name="Dismiss").first.press("Enter")
            await expect(notifications.locator(".fura-toast")).to_have_count(4)

            native = await browser.new_page(java_script_enabled=False)
            await native.route("**/*", serve)
            await native.goto(ORIGIN + first)
            await native.set_viewport_size({"width": 390, "height": 844})
            await native.get_by_role("link", name="Browse documentation").press("Enter")
            await expect(native.locator("#docs-sidebar")).to_be_visible()
            await native.get_by_role("link", name="Return to document").press("Enter")
            await expect(native.locator("#docs-sidebar")).to_be_hidden()

            await native.locator(f'#page-content a[href="{next_url}"]').first.press("Enter")
            await expect(native).to_have_url(ORIGIN + next_url)
            await expect(native).to_have_title(title)
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_responsive
@pytest.mark.browser_full
async def test_packaged_directives_keep_layout_without_legacy_ui(tmp_path: Path) -> None:
    config = _packaged_site(tmp_path)
    article = tmp_path / "content/docs/first.md"
    tones = {
        "info": ("note", "info", "important", "seealso"),
        "success": ("tip", "success"),
        "warning": ("warning", "caution"),
        "error": ("danger", "error"),
        "neutral": ("example",),
    }
    with article.open("a", encoding="utf-8") as source:
        for cols, gap in (
            (1, "small"),
            (2, "medium"),
            (3, "large"),
            (4, "medium"),
            (5, "medium"),
            (None, None),
        ):
            options = f":columns: {cols}\n:gap: {gap}\n" if cols else ""
            source.write(
                f"\n:::{{cards}}\n{options}\n:::{{card}} Card\nBody\n:::{{/card}}\n:::{{/cards}}\n"
            )
        source.write("""
:::{cards}
:columns: 2
:class: mixed
:::{card} Guide
:icon: book
:badge: Core
:description: Read the guide
:::{/card}
:::{card} Example
:icon: book
:description: Follow the example
:::{/card}
:::{/cards}
""")
        for names in tones.values():
            for name in names:
                source.write(f"\n:::{{{name}}}\nRead this {name}.\n:::\n")
    docs = DocsApp.from_paths(
        config,
        repo_root=tmp_path,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(
                viewport={"width": 1280, "height": 900}, java_script_enabled=False
            )
            await page.route("**/*", _serve_docs(docs))
            await page.goto(ORIGIN + "/docs/first/")
            await expect(page.locator('link[href$="/static/chirpui.css"]')).to_have_count(0)
            grids = page.locator("#page-content .chirp-theme-directive-cards")
            await expect(grids.first).to_have_css("display", "grid")
            track_counts = "grids => grids.map(grid => getComputedStyle(grid).gridTemplateColumns.split(' ').length)"
            assert await grids.evaluate_all(track_counts) == [1, 2, 3, 4, 5, 2, 2]
            gaps = await grids.evaluate_all(
                "grids => grids.map(grid => parseFloat(getComputedStyle(grid).gap))"
            )
            assert 0 < gaps[0] < gaps[1] < gaps[2] and gaps[-1] == gaps[1]
            assert await grids.last.evaluate("""grid => {
                const [a,b] = grid.querySelectorAll('.fura-card__title');
                const badge = getComputedStyle(grid.querySelector('.fura-badge'));
                const desc = getComputedStyle(grid.querySelector('.fura-card__description'));
                const title = getComputedStyle(a);
                const header = getComputedStyle(a.closest('.fura-card__header'));
                return Math.abs(a.getBoundingClientRect().top - b.getBoundingClientRect().top) < 2
                    && header.borderBottomWidth === '0px' && header.flexWrap === 'nowrap'
                    && header.backgroundColor === 'rgba(0, 0, 0, 0)'
                    && parseFloat(badge.paddingLeft) > 0 && parseFloat(badge.borderTopWidth) > 0
                    && parseFloat(desc.fontSize) < parseFloat(title.fontSize)
                    && desc.color !== title.color && desc.marginBottom === '0px';
            }""")
            callouts = page.locator("#page-content aside.chirp-theme-directive-admonition")
            colors = await callouts.evaluate_all("""items => items.map(item => {
                const style = getComputedStyle(item);
                return [item.dataset.furaTone, style.borderInlineStartColor, parseFloat(style.borderInlineStartWidth)];
            })""")
            await expect(callouts.first).not_to_have_css("background-color", "rgba(0, 0, 0, 0)")
            assert [tone for tone, _, _ in colors] == [
                tone for tone, names in tones.items() for _ in names
            ]
            assert len({color for _, color, _ in colors}) == len(tones)
            assert all(width > 0 for _, _, width in colors)
            await page.set_viewport_size({"width": 390, "height": 844})
            browse = page.get_by_role("link", name="Browse documentation")
            await expect(browse).to_be_visible()
            assert await browse.evaluate("""button =>
                button.getBoundingClientRect().bottom <=
                document.querySelector('#page-content').getBoundingClientRect().top""")
            await grids.last.scroll_into_view_if_needed()
            assert await browse.evaluate("button => button.getBoundingClientRect().bottom <= 0")
            assert await grids.evaluate_all(track_counts) == [1] * 7
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_smoke
@pytest.mark.browser_full
async def test_packaged_shell_chrome_paints_with_own_css(tmp_path: Path) -> None:
    """Navbar, hero, card, page fill, and list stay painted with chirpui.css absent."""
    config = _packaged_site(tmp_path)
    with (tmp_path / "content/docs/first.md").open("a", encoding="utf-8") as article:
        article.write("\n:::{cards}\n:::{card} Read more\nBody\n:::{/card}\n:::{/cards}\n")
    docs = DocsApp.from_paths(
        config,
        repo_root=tmp_path,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(viewport={"width": 1280, "height": 900})
            await page.route("**/*", _serve_docs(docs))
            await page.goto(ORIGIN + "/")
            await expect(page.locator('link[href$="/static/chirpui.css"]')).to_have_count(0)
            await expect(page.locator(".fura-shell-nav")).to_have_css("display", "flex")
            await expect(page.locator("#page-root.fura-page-fill")).to_have_css("display", "flex")
            await expect(page.get_by_role("searchbox", name="Search documentation")).to_be_visible()
            await expect(page.locator(".fura-navbar-dropdown__trigger")).not_to_have_count(0)

            await expect(page.locator("#main")).to_have_css("padding-block-start", "0px")
            await expect(page.locator("#main")).to_have_css("padding-block-end", "0px")
            await page.locator('[popovertarget="theme-menu-desktop"]').click()
            await expect(page.locator("#theme-menu-desktop")).to_be_visible()
            await page.keyboard.press("Escape")
            await page.goto(ORIGIN + "/portal/")
            workspace = page.locator("[data-reader-workspace]")
            await expect(workspace).to_contain_text("pages")
            await expect(workspace).not_to_contain_text("across 1 spaces")
            await page.goto(ORIGIN + "/develop/")
            await expect(page.locator("h1")).to_have_text("Developer exports")

            # Exercise the full shell with a site that supplies menu definitions.
            with config.open("a") as settings:
                settings.write("site: {navigation: {documentation: {menu_label: Reference}}}\n")
            configured = DocsApp.from_paths(config, repo_root=tmp_path, autodoc=False)
            await page.unroute("**/*")
            await page.route("**/*", _serve_docs(configured))
            await page.goto(ORIGIN + "/portal/")
            await expect(page.locator('link[href$="/static/chirpui.css"]')).to_have_count(0)
            html = await page.content()
            assert "fura-shell-runtime.js" in html
            shell_runtime = (
                REPO / "src/furatena/catalog/browser_assets/js/fura-shell-runtime.js"
            ).read_text(encoding="utf-8")
            assert 'querySelector(".fura-navbar-dropdown__trigger")' in shell_runtime
            await expect(page.locator(".fura-navbar")).to_have_css("display", "flex")
            trigger = page.locator(".fura-navbar-dropdown__trigger").first
            menu = page.locator(
                "[data-fura-shell-mega] .chirp-theme-shell__nav-dropdown-menu"
            ).first
            await trigger.focus()
            await expect(menu).to_be_visible()
            await page.evaluate("""() => {
                const dropdown = document.querySelector("[data-fura-shell-mega]");
                dropdown.setAttribute("data-open", "");
                document.activeElement?.blur();
            }""")
            await page.mouse.move(0, 0)
            await expect(menu).to_be_visible()
            await expect(trigger).to_have_attribute("aria-haspopup", "true")

            portal_grid = page.locator("[data-reader-workspace] > div")
            await expect(portal_grid).to_have_css("display", "grid")
            gap = await portal_grid.evaluate("node => parseFloat(getComputedStyle(node).gap)")
            assert gap > 0
            await expect(portal_grid.locator("a").first).to_be_visible()
            await page.goto(ORIGIN + "/docs/first/")
            card = page.locator(".fura-card").first
            await expect(card).to_be_visible()
            await expect(card).to_have_css("border-top-width", "1px")
            await expect(card.locator(".fura-card__header")).to_have_css("display", "flex")
            surface = await page.evaluate("""() => {
                const probe = document.createElement("span");
                probe.style.background = "var(--fura-surface)";
                document.body.append(probe);
                const value = getComputedStyle(probe).backgroundColor;
                probe.remove();
                return value;
            }""")
            await expect(card).to_have_css("background-color", surface)
            await page.goto(ORIGIN + "/portal/")

            toggle = page.locator(".chirp-theme-shell__mobile-toggle")
            await expect(toggle).to_be_hidden()
            await page.set_viewport_size({"width": 390, "height": 844})
            await toggle.click()
            drawer = page.get_by_role("dialog", name="Site menu")
            await expect(drawer).to_be_visible()
            await expect(drawer).to_have_css("position", "absolute")
            await expect(drawer.get_by_role("button", name="Close site menu")).to_be_focused()
            await page.keyboard.press("Escape")
            await expect(drawer).to_be_hidden()
            await expect(toggle).to_be_focused()
            await page.set_viewport_size({"width": 1280, "height": 900})

            await page.goto(ORIGIN + "/docs/next/")
            hero_title = page.locator(".fura-hero__title").first
            await expect(hero_title).to_be_visible()
            text = await page.evaluate("""() => {
                const probe = document.createElement("span");
                probe.style.color = "var(--fura-text)";
                document.body.append(probe);
                const value = getComputedStyle(probe).color;
                probe.remove();
                return value;
            }""")
            await expect(hero_title).to_have_css("color", text)
            listing = page.locator(".fura-list")
            await expect(listing).to_have_count(1)
            await expect(listing).to_have_css("display", "flex")
            await expect(listing).to_have_css("list-style-type", "none")
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_smoke
@pytest.mark.browser_responsive
@pytest.mark.browser_full
async def test_layout_audit_distinguishes_broken_and_intentional_geometry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.syspath_prepend(str(REPO))
    from scripts.ci_layout import check_page

    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page()
            await page.set_content("""
                <style>
                    body { margin: 0 }
                    #page-root { overflow-x: clip }
                    .wrap { max-width: 40rem; margin-inline: auto }
                    .fura-shell-nav { display: flex }
                </style>
                <main id="main"><div id="page-root">
                    <header class="gilded-header fura-shell-nav">
                        <span id="brand">Brand</span><span id="tools">Menu</span>
                    </header>
                    <div id="page-content" class="gilded">
                        <header class="story-hero">Heading</header>
                        <section class="wrap">
                            <p>Readable text</p>
                            <h1 style="position:absolute; width:1px; height:1px; overflow:hidden">
                                Screen reader title
                            </h1>
                            <div style="overflow:auto"><p style="width:2000px">Wide example</p></div>
                        </section>
                    </div>
                    <footer class="valley-footer">Footer</footer>
                </div></main>
            """)
            assert await check_page(page, "/new/") == []
            await page.locator(".wrap").evaluate(
                """el => el.insertAdjacentHTML('beforeend',
                '<h1 class="cover">Markdown,<br><em>unfolded.</em></h1>')"""
            )
            await page.add_style_tag(
                content="""
                .cover { font: 24px/1 monospace; overflow-wrap: anywhere }
                @media (min-width: 2048px) { .cover { width: 8.5ch } }
            """
            )
            assert await check_page(page, "/new/") == []
            assert '/ at 2048px: h1.cover stranded punctuation ","' in await check_page(page, "/")
            await page.locator(".cover").evaluate("el => el.remove()")
            await page.add_style_tag(
                content="""
                @media (min-width: 1500px) {
                    .story-hero { width: 1344px }
                    .wrap { transform: translateX(-20px) }
                }
                @media (max-width: 400px) {
                    .wrap > p { width: 500px }
                    #tools { transform: translateX(-15px) }
                    .valley-footer { display: none }
                }
            """
            )
            problems = "\n".join(await check_page(page, "/new/"))
            assert "/new/ at 1680px: header.story-hero left/right gaps 0.0/336.0px" in problems
            assert "section.wrap left/right gaps" in problems
            assert "/new/ at 390px: p outside viewport" in problems
            assert "#brand overlaps #tools" in problems
            assert ".valley-footer missing or collapsed" in problems
            assert "document overflows" not in problems
            assert "768px:" not in problems

            await page.add_style_tag(content="body { width: 2000px }")
            assert "document overflows" in "\n".join(await check_page(page, "/new/"))
        finally:
            await browser.close()


async def _assert_full_width_hero(page: Page, selector: str) -> None:
    hero = page.locator(selector)
    await expect(hero).to_be_visible()
    edges = await hero.evaluate("""hero => {
        const root = document.documentElement;
        const rect = hero.getBoundingClientRect();
        return {leftGap: rect.left, rightGap: root.clientWidth - rect.right,
                overflow: root.scrollWidth - root.clientWidth};
    }""")
    assert edges == pytest.approx({"leftGap": 0, "rightGap": 0, "overflow": 0}, abs=1), (
        page.url,
        page.viewport_size,
        edges,
    )


@pytest.mark.browser
@pytest.mark.browser_smoke
@pytest.mark.browser_responsive
@pytest.mark.browser_full
async def test_marketing_heroes_fill_the_viewport() -> None:
    """A narrow hero can leave a blank strip even when nothing overflows."""
    docs = DocsApp.from_paths(
        REPO / "app" / "docs.yaml",
        repo_root=REPO,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(reduced_motion="reduce")
            await page.route("**/*", _serve_docs(docs))
            for path, selector in (("/", ".gilded-hero"), ("/platform/", ".story-hero")):
                await page.goto(ORIGIN + path)
                for width in (390, 768, 1280, 1680):
                    await page.set_viewport_size({"width": width, "height": 844})
                    await _assert_full_width_hero(page, selector)
                    if path == "/":
                        offset = await page.locator("#report").evaluate("""report => {
                            const rect = report.getBoundingClientRect();
                            return (rect.left + rect.right - document.documentElement.clientWidth) / 2;
                        }""")
                        assert abs(offset) <= 1, (width, offset)
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_responsive
@pytest.mark.browser_full
async def test_gilded_home_report_and_navigation() -> None:
    docs = DocsApp.from_paths(
        REPO / "app" / "docs.yaml",
        repo_root=REPO,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(viewport={"width": 390, "height": 844})
            await page.route("**/*", _serve_docs(docs))
            await page.goto(ORIGIN + "/")
            intro = page.locator("header.valley-intro .art")
            await expect(
                page.locator('#design, [data-look], [data-gilded-dialog], a[href="/#design"]')
            ).to_have_count(0)
            await expect(intro).to_be_visible()
            await expect(page.locator(".fura-shell-nav .brand-mark")).to_have_css(
                "background-image", re.compile(r"ridge(-light)?[.]svg")
            )
            for theme, scene in (("light", "day"), ("dark", "night")):
                await page.emulate_media(color_scheme=theme)
                await expect(intro).to_have_css(
                    "background-image", re.compile(rf"gilded-{scene}\.svg.*valley-{scene}\.svg")
                )
                await intro.evaluate("el => el.dataset.docsFinish = 'engraved'")
                await expect(intro).to_have_css(
                    "background-image", re.compile(rf"engraved-{scene}\.svg")
                )
                await intro.evaluate("el => delete el.dataset.docsFinish")
            # Use the same destinations as the shipped reader regression tests.
            cases = json.loads((REPO / "tests/fixtures/reader-questions.json").read_text())
            cases.pop("furatena")
            await (
                page.locator(".valley-links")
                .get_by_role("link", name="Get started", exact=True)
                .click()
            )
            assert urlsplit(page.url).path == "/docs/get-started/"
            await page.goto(ORIGIN + "/#reader-questions")
            proof = page.locator("#reader-questions")
            await expect(proof.get_by_role("radio")).to_have_count(len(cases))
            await expect(proof.locator("#case-kida")).to_be_checked()
            await proof.locator("#case-kida").press("ArrowRight")
            await expect(proof.locator("#answer-chirp")).to_be_visible()
            for site, case in cases.items():
                await proof.locator(f'label[for="case-{site}"]').click()
                answer = proof.locator(".reader-case section:visible")
                await expect(answer).to_have_count(1)
                await expect(answer.get_by_role("heading")).to_have_text(case["question"])
                result = answer.locator(".rank-pair a").last
                await expect(result).to_have_attribute(
                    "href", "https://lbliii.github.io" + case["destination"]
                )
                replay = urlsplit(await answer.locator(".case-note a").get_attribute("href") or "")
                assert replay.netloc == "lbliii.github.io" and replay.path == f"/{site}/search/"
                assert parse_qs(replay.query) == {"q": [case["question"]]}
                assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            await proof.locator("summary").click()
            await expect(proof.get_by_role("link", name="See the test cases")).to_be_visible()
            await page.locator('a[href="#report"]').click()
            report = page.locator('[data-plume-timeline="retrieval"]')
            await page.emulate_media(reduced_motion="no-preference")
            # Inspect the same task as the click, before a slow runner can finish the clip.
            assert await report.evaluate("""root => {
                const clock = PlumeMotion.getTimeline(root);
                root.querySelector('label[for="history"]').click();
                return clock.playing && clock.progress === 0;
            }""")
            await expect(page.locator(".result-history .before").first).to_be_visible()
            await page.emulate_media(reduced_motion="reduce")
            await page.get_by_role("radio", name="Baseline").press("ArrowRight")
            await expect(page.locator(".result-history .after").first).to_be_visible()
            await expect(page.locator(".result-history .before").first).to_be_hidden()
            await expect(page.get_by_role("radio", name="Recheck")).to_be_focused()
            assert await report.evaluate("""root => {
                const clock = PlumeMotion.getTimeline(root);
                return !clock.playing && clock.progress === 1;
            }""")
            await page.emulate_media(reduced_motion="no-preference")
            await page.locator('label[for="unsupported"]').click()
            await expect(page.locator(".result-unsupported .after").first).to_be_visible()
            await page.locator('.tiles a[href="/platform/"]').click()
            await expect(page).to_have_url(ORIGIN + "/platform/")
            await page.get_by_role("tab", name="Markdown").click()
            await expect(page.locator(".fura-tab-panel:visible")).to_contain_text(
                "uv run fura serve"
            )
            await page.get_by_role("tab", name="Catalog").click()
            await expect(page.locator(".fura-tab-panel:visible")).to_contain_text("quickstart")
            await page.goto(ORIGIN + "/")
            await page.set_viewport_size({"width": 960, "height": 900})
            # An old preview preference must not change the public artwork.
            await page.evaluate("localStorage.setItem('gilded-finish', 'Engraved')")
            await page.reload()
            await expect(intro).to_have_css("background-image", re.compile("gilded-night"))
            for label in ("Product", "Use cases"):
                await page.get_by_role("button", name=label, exact=True).hover()
                menu = page.locator("#gilded-links details[open] .drop")
                await expect(menu).to_be_visible()
                bounds = await menu.bounding_box()
                assert bounds and 0 <= bounds["x"] <= 960 - bounds["width"], label
                await page.mouse.move(0, 400)
            await page.get_by_role("button", name="Use cases").click()
            # WebKit can focus the main landmark before dispatching the link click.
            await page.locator("#main").focus()
            await expect(page.locator("#gilded-links .drop:visible")).to_be_visible()
            await page.locator('#gilded-links a[href="/use-cases/api-changes/"]').click()
            await expect(page.locator(".story-case h1")).to_contain_text("Catch a breaking change")
            await page.get_by_role("tab", name="After").click()
            await expect(page.locator(".fura-tab-panel:visible")).to_contain_text("destination")
            await page.set_viewport_size({"width": 390, "height": 844})
            await page.get_by_role("button", name="Open site menu").click()
            await expect(page.locator("#gilded-links > a").first).to_be_visible()
            assert await page.locator("#gilded-links > a").evaluate_all(
                "links => links.every(link => link.offsetHeight >= 44)"
            )
            await page.locator('#gilded-links a[href="/enterprise/"]').click()
            await page.get_by_role("tab", name="Compute").click()
            await expect(page.locator(".fura-tab-panel:visible")).to_contain_text("Networking 3.1")
            await page.get_by_role("button", name="Open site menu").click()
            await expect(page.locator("#gilded-links > a").first).to_be_visible()
            await page.get_by_role("button", name="Open site menu").click()
            await expect(page.locator("#gilded-links > a").first).to_be_hidden()
            for query, path in (
                ("Test your docs with real questions", "/product/testing/"),
                ("Catch a search regression before release", "/use-cases/release-checks/"),
            ):
                await page.goto(ORIGIN + "/search?q=" + quote_plus(query))
                first = page.locator("#search-results-panel article h3 a").first
                await expect(first).to_be_visible()
                assert urlsplit(await first.get_attribute("href") or "").path == path
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_responsive
@pytest.mark.browser_full
async def test_search_filters_follow_the_query_across_layouts() -> None:
    docs = DocsApp.from_paths(
        REPO / "app/docs.yaml",
        repo_root=REPO,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(viewport={"width": 1440, "height": 900})
            await page.route("**/*", _serve_docs(docs))
            await page.goto(ORIGIN + "/search/")
            await expect(page.locator(".docs-bar .nav-search-trigger")).to_be_hidden()
            await page.keyboard.press("Control+k")
            await expect(page.locator("#search-page-input")).to_be_focused()
            rail = page.locator(".search-shell-scope-rail")
            section = page.locator("#search-page-section")
            await expect(rail).to_be_visible()
            await expect(section).to_be_hidden()
            await expect(page.locator(".search-discovery__nav")).to_be_hidden()
            await expect(page.locator("#search-page-global")).to_be_hidden()
            await page.locator('.search-shell-mount-rail a[href*="mount=furatena"]').click()
            await expect(page).to_have_url(re.compile("mount=furatena"))
            await rail.locator('a[href*="section=about"]').click()
            await expect(section).to_have_value("about")
            await page.locator("#search-page-input").fill("documentation")
            await expect(page).to_have_url(re.compile("q=documentation"))
            params = parse_qs(urlsplit(page.url).query)
            assert params["mount"] == ["furatena"]
            assert params["section"] == ["about"]
            await expect(rail.locator('[aria-current="true"]')).to_contain_text("About")
            await page.set_viewport_size({"width": 320, "height": 720})
            await expect(section).to_be_visible()
            await expect(section).to_have_value("about")
            await expect(rail).to_be_hidden()
            # The appearance of Ignore filters used to squeeze the input
            # down to zero beside the submit button on narrow screens.
            query = page.locator("#search-page-input")
            await expect(query).to_be_visible()
            assert await query.evaluate("""el => {
                const box = el.getBoundingClientRect();
                const section = document.querySelector('#search-page-section');
                const scope = section.closest('.search-workspace__scope');
                const caption = scope.querySelector(':scope > span');
                const scopeBox = scope.getBoundingClientRect();
                return box.width >= 120 && box.bottom <= scopeBox.top && scopeBox.right <= innerWidth
                    && caption.scrollWidth <= caption.clientWidth + 1;
            }""")
            await query.click()
            await query.fill("install")
            await expect(page).to_have_url(re.compile("q=install"))
            await expect(section).to_have_value("about")
            await page.locator("#search-page-global").check()
            await expect(page).to_have_url(re.compile("global=1"))
            await section.select_option("operations")
            await expect(page).to_have_url(re.compile("section=operations"))
            assert await page.locator(".search-workspace__scope > span").evaluate(
                "caption => caption.scrollWidth <= caption.clientWidth + 1 && caption.innerText.trim() === 'Operations'"
            )
            assert "global" not in parse_qs(urlsplit(page.url).query)
            assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            count = page.locator(".search-workspace__intro #search-page-count")
            await expect(count).to_have_text(re.compile(r"^\d+ results?$"))
            await expect(page.locator(".search-workspace-panel__topics")).to_have_count(0)
            await page.get_by_role("link", name="Clear search and filters").click()
            await expect(count).to_be_empty()
            await expect(query).to_be_focused()
            await expect(page.locator(".search-workspace__clear")).to_be_hidden()
            await expect(section).to_have_value("")
            await expect(page.locator("#search-page-input")).to_have_value("")
            await expect(
                page.locator("form.search-workspace__command input[name=mount]")
            ).to_have_count(0)

            plain = await browser.new_page(
                viewport={"width": 320, "height": 720}, java_script_enabled=False
            )
            await plain.route("**/*", _serve_docs(docs))
            await plain.goto(ORIGIN + "/search/")
            await plain.locator("#search-page-input").fill("documentation")
            await plain.locator("#search-page-section").select_option("about")
            await plain.locator(".search-workspace__submit").click()
            await expect(plain).to_have_url(re.compile("section=about"))
            assert parse_qs(urlsplit(plain.url).query)["q"] == ["documentation"]
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_responsive
@pytest.mark.browser_full
async def test_docs_breadcrumbs_and_search_entry() -> None:
    docs = DocsApp.from_paths(
        REPO / "app/docs.yaml",
        repo_root=REPO,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(reduced_motion="no-preference")
            await page.route("**/*", _serve_docs(docs))
            await page.goto(ORIGIN + "/docs/get-started/installation/")
            crumbs = page.get_by_role("navigation", name="Breadcrumb", exact=True)
            await expect(crumbs).to_be_visible()
            for width, scheme in ((1280, "light"), (1920, "dark"), (390, "light")):
                await page.set_viewport_size({"width": width, "height": 844})
                await page.emulate_media(color_scheme=scheme)
                assert await crumbs.evaluate("""nav =>
                    [nav, ...nav.querySelectorAll('*')].every(el =>
                        getComputedStyle(el).textShadow === 'none')""")
                trigger = page.locator(".docs-bar .nav-search-trigger")
                await expect(trigger).to_be_visible()
                await expect(page.locator(".nav-search-trigger:visible")).to_have_count(1)
                await expect(trigger).to_have_css("height", "40px" if width < 1024 else "32px")
                if width >= 1280:
                    await expect(trigger).to_have_css("width", "350px")
                    assert await trigger.evaluate(
                        "el => Math.abs(el.getBoundingClientRect().left + 175 - innerWidth / 2) < 1"
                    )
                    await expect(page.locator(".fura-hero__metadata")).to_be_hidden()
                    await expect(page.locator(".docs-bar .docs-spaces")).to_be_visible()
                toggle = page.get_by_role("button", name="Open site menu")
                await toggle.press("Enter")
                await expect(page.locator("#gilded-links summary").first).to_be_focused()
                await expect(page.locator("#gilded-links .smallStart")).to_be_visible()
                await page.keyboard.press("Escape")
                await expect(toggle).to_be_focused()
                # Read layout on the opening frame. Waiting for the dialog to settle
                # would miss an animation that translates the panel to the left.
                centers = await page.locator(".nav-search-trigger:visible").evaluate("""async trigger => {
                    trigger.click();
                    const panel = document.querySelector('#search-modal .search-modal__container');
                    const center = () => {
                        const rect = panel.getBoundingClientRect();
                        return rect.left + rect.width / 2;
                    };
                    const start = center();
                    await Promise.all(panel.getAnimations().map(a => a.finished));
                    return [start, center()];
                }""")
                assert centers == pytest.approx([width / 2, width / 2], abs=1)
                await page.keyboard.press("Escape")
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_responsive
@pytest.mark.browser_full
async def test_gilded_mobile_partial_styles() -> None:
    docs = DocsApp.from_paths(
        REPO / "app/docs.yaml",
        repo_root=REPO,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(viewport={"width": 393, "height": 850}, has_touch=True)
            await page.route("**/*", _serve_docs(docs))
            # A client with unusable old cache entries must get fresh assets.
            await page.route(
                re.compile(r"/docs-theme/local/(?:styles|skin/product|skin/stories)\.css$"),
                lambda route: route.abort(),
            )
            await page.goto(ORIGIN + "/")
            bar = page.locator(".gilded-header .bar")
            assert 44 <= await bar.evaluate("el => el.offsetHeight") <= 80
            await expect(page.locator("#design")).to_be_hidden()
            await page.get_by_role("button", name="Open site menu").tap()
            await expect(page.locator("#gilded-links summary").first).to_be_visible()

            # A transient download failure recovers in place, including the base path.
            await page.route(
                re.compile(r"/skin/product\.css\?v=[a-f0-9]+$"), lambda route: route.abort()
            )
            await page.reload()
            await expect(page.locator('link[href*="product.css?"][href$="retry=1"]')).to_have_count(
                1
            )
            await expect(bar).to_have_css("height", "59px")

            # The menu and homepage remain usable even with both screen sheets missing.
            await page.route(
                re.compile(r"/skin/(?:product|stories)\.css\?"), lambda route: route.abort()
            )
            await page.reload()
            await expect(page.locator("#design")).to_be_hidden()
            await page.get_by_role("button", name="Open site menu").tap()
            chevron = page.locator("#gilded-links summary svg").first
            await expect(chevron).to_be_visible()
            await expect(chevron).to_have_css("height", "18px")
            await page.goto(ORIGIN + "/#design")
            await expect(page.locator("#design")).to_have_count(0)
            await expect(page.locator(".docs-home")).to_be_visible()
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_responsive
@pytest.mark.browser_full
@pytest.mark.browser_htmx4
async def test_gilded_reader_history_restores_theme(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = DocsApp.from_paths(
        REPO / "app/docs.yaml",
        repo_root=REPO,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(
                viewport={"width": 393, "height": 852}, has_touch=True, color_scheme="dark"
            )
            await page.route("**/*", _serve_docs(docs))
            await page.goto(ORIGIN + "/docs/")
            await page.evaluate("""() => {
                window.originalDocument = document;
                window.themeChanges = [];
                window.addEventListener("themechange", e => window.themeChanges.push(e.detail.theme));
            }""")
            quick = page.get_by_role("switch", name="Dark mode")
            await expect(quick).to_be_checked()
            panel = page.locator("#reader-sections")
            trigger = page.locator('#docs-sidebar button[popovertarget="reader-sections"]')
            drawer = page.get_by_role("button", name="Toggle navigation sidebar")
            field = panel.get_by_role("searchbox")

            async def check_sections(background: str) -> None:
                await expect(page.locator("#page-root")).to_have_attribute(
                    "data-fura-surface", "catalog"
                )
                await expect(page.locator("[data-reader-guide]")).to_have_attribute(
                    "data-ready", "true"
                )
                await drawer.tap()
                await expect(page.locator(".nav-search-trigger:visible")).to_have_count(1)
                await expect(trigger).to_be_visible()
                await trigger.tap()
                await expect(panel).to_be_visible()
                await expect(panel).to_have_css("background-color", background)
                await expect(field).to_have_count(1)
                await field.fill("Adopt")
                await expect(panel.get_by_text("Adopt", exact=True)).to_be_visible()
                await expect(panel.get_by_text("Operate", exact=True)).to_be_hidden()
                await panel.get_by_role("button", name="Close").tap()
                await expect(panel).to_be_hidden()
                await page.keyboard.press("Escape")
                await expect(trigger).to_be_hidden()

            await check_sections("rgb(12, 36, 36)")
            # Click the incoming header before deferred enhancements can update its ARIA state.
            await page.evaluate("""() => {
                document.addEventListener('htmx:after:swap', () => {
                    document.querySelector('[data-fura-theme-switch]').click();
                }, {once: true, capture: true});
            }""")
            await page.locator('#page-content a[href="/platform/"]').first.tap()
            await expect(page.locator("html")).to_have_attribute("data-theme", "light")
            for _ in range(2):
                await expect(page.locator("#page-root")).to_have_attribute(
                    "data-fura-surface", "app"
                )
                await expect(page.locator("body")).to_have_class(re.compile(r"\bfura-root\b"))
                await page.go_back(wait_until="domcontentloaded")
                await check_sections("rgb(255, 255, 250)")
                assert await page.evaluate("window.originalDocument === document")
                await expect(quick).not_to_be_checked()
                await quick.tap()
                await expect(page.locator("html")).to_have_attribute("data-theme", "dark")
                await page.go_forward(wait_until="domcontentloaded")
                await expect(page.locator("#page-root")).to_have_attribute(
                    "data-fura-surface", "app"
                )
                await expect(quick).to_be_checked()
                await quick.tap()
                await expect(page.locator("html")).to_have_attribute("data-theme", "light")
            assert await page.evaluate("window.themeChanges") == [
                "light",
                "dark",
                "light",
                "dark",
                "light",
            ]
            await expect(page.locator("#page-root")).to_have_attribute("data-fura-surface", "app")
            await expect(page.locator("body")).to_have_class(re.compile(r"\bfura-root\b"))
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_responsive
@pytest.mark.browser_full
async def test_docs_route_layouts_and_mobile_navigation(tmp_path: Path) -> None:
    from furatena.catalog.freeze import FreezeCatalogOptions, freeze_catalog

    frozen = tmp_path / "frozen"
    freeze_catalog(
        FreezeCatalogOptions(
            docs_config=REPO / "app/docs.yaml",
            app_root=REPO / "app",
            repo_root=REPO,
            output_dir=frozen,
            workers=2,
            autodoc=False,
        )
    )
    docs = DocsApp.from_paths(
        REPO / "app" / "docs.yaml",
        repo_root=REPO,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, frozen, True, False),
    )
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(reduced_motion="reduce")
            await page.route("**/*", _serve_docs(docs))
            for asset in ("styles.css", "skin/site.css", "js/fura-theme.js"):
                response = await page.goto(ORIGIN + "/docs-theme/local/" + asset)
                assert response and response.ok
                assert response.headers["cache-control"] == "public, no-cache"
                assert response.headers["etag"]
            for path, selector in (
                ("/", ".docs-home"),
                ("/agents/", ".story-hero"),
                ("/platform/", ".story-hero"),
                ("/proof/", ".reader-proof"),
                ("/product/testing/", ".valley-study"),
                ("/use-cases/release-checks/", ".valley-study"),
                ("/migration/", ".story-hero"),
                ("/product/editions/", ".valley-study"),
                ("/product/studio/", ".valley-study"),
                ("/use-cases/developer-onboarding/", ".valley-study"),
                ("/use-cases/api-changes/", ".valley-study"),
                ("/use-cases/technical-support/", ".valley-study"),
                ("/enterprise/", ".valley-study"),
                ("/start/", ".valley-study"),
                ("/docs/operations/", ".chirp-theme-docs-layout__hero"),
                ("/shared/", ".docs-content"),
                ("/shared/formats/html-bridge/", ".docs-content"),
                ("/docs/reference/glossary/", ".chirp-theme-directive-glossary"),
                ("/develop/", ".chirp-theme-develop__grid"),
                ("/develop/catalog/", ".chirp-theme-develop__sample"),
                ("/portal/", "#portal-title"),
                ("/search?q=quickstart", "#search-results-panel"),
                ("/docs/operations/check-and-lint/", ".code-header-inline"),
            ):
                response = await page.goto(ORIGIN + path)
                assert response and response.ok, path
                await expect(page.locator(selector).first).to_be_visible()
                await expect(page.locator(".docs-modes")).to_have_count(1)
                await expect(page.locator("#gilded-links")).to_have_count(1)
                if path == "/proof/":
                    assert await page.locator(".story-hero .lead").evaluate(
                        """lead => lead.getBoundingClientRect().bottom <=
                            document.querySelector('.reader-heading').getBoundingClientRect().top"""
                    )
                    await page.locator('label[for="case-pounce"]').click()
                    await expect(page.locator("#answer-pounce")).to_be_visible()
                if path in ("/product/testing/", "/use-cases/release-checks/", "/proof/"):
                    for menu in ("#gilded-links", ".valley-footer"):
                        await expect(page.locator(f'{menu} a[href="{path}"]')).to_have_count(1)
                await expect(page.locator(".valley-footer")).to_have_count(1)
                for width, theme in ((1440, "dark"), (768, "light"), (390, "dark"), (320, "light")):
                    await page.set_viewport_size({"width": width, "height": 844})
                    quick = page.get_by_role("switch", name="Dark mode")
                    if await quick.is_checked() != (theme == "dark"):
                        await quick.click()
                    await expect(page.locator("html")).to_have_attribute("data-theme", theme)
                    if path == "/":
                        await _assert_full_width_hero(page, ".gilded-hero")
                    elif await page.locator(".story-hero").count():
                        await _assert_full_width_hero(page, ".story-hero")
                    if path == "/docs/operations/check-and-lint/":
                        switcher = page.locator(".docs-field-guide > .docs-section-card")
                        await expect(switcher).to_have_css("background-image", "none")
                        if width == 1440:
                            assert await switcher.evaluate(
                                "el => 24 <= el.offsetHeight && el.offsetHeight <= 34"
                            )
                    assert await page.evaluate("""() => {
                        const root = document.querySelector('.fura-root');
                        return Boolean(getComputedStyle(root).getPropertyValue('--paper'))
                            && document.documentElement.scrollWidth <= innerWidth
                            && Array.from(document.querySelectorAll('.code-header-inline')).every(el => {
                                const pre = el.parentElement.querySelector('pre');
                                if (!el.offsetWidth) return true;
                                const box = el.getBoundingClientRect();
                                const code = pre?.getBoundingClientRect();
                                return code && (box.bottom <= code.top + 1 ||
                                    box.left >= code.right - parseFloat(getComputedStyle(pre).paddingRight));
                            });
                    }"""), (path, width, theme)
            await page.set_viewport_size({"width": 390, "height": 844})
            await page.locator(".docs-search").click()
            dialog = page.locator("#search-modal")
            search = dialog.get_by_role("combobox", name="Search", exact=True)
            await expect(search).to_be_focused()
            await expect(dialog.locator(".docs-shortcuts")).to_be_visible()
            scope = dialog.get_by_role("combobox", name="Search scope")
            await scope.select_option("Product")
            await search.fill("Publishing")
            await expect(dialog.get_by_role("listbox").get_by_role("option")).to_contain_text(
                "Publishing"
            )
            await scope.select_option("All")
            await search.fill("quickstart")
            active = dialog.locator('[role="option"][aria-selected="true"]')
            await expect(active).to_contain_text("Quickstart")
            await expect(search).to_have_attribute("aria-activedescendant", "search-option-0")
            await search.press("ArrowDown")
            await expect(search).to_have_attribute("aria-activedescendant", "search-option-1")
            await search.fill("")
            await expect(active).to_have_count(0)
            await expect(dialog.locator(".docs-shortcuts")).to_be_visible()
            await search.press("Escape")
            await expect(page.locator(".docs-search")).to_be_focused()

            for width in (320, 390, 768, 1023, 1024, 1080, 1279):
                await page.set_viewport_size({"width": width, "height": 844})
                await page.evaluate("document.fonts.ready")
                assert await page.evaluate("""() => {
                    const box = selector => document.querySelector(selector).getBoundingClientRect();
                    const aligned = els => {
                        const centers = els.filter(el => el.width).map(el => el.top + el.height / 2);
                        return centers.length >= 2 && Math.max(...centers) - Math.min(...centers) < 2;
                    };
                    const crumbs = [...document.querySelectorAll('.fura-breadcrumbs a')]
                        .map(a => a.getBoundingClientRect());
                    const drawer = box('.docs-sidebar-toggle');
                    const bar = box('.docs-bar .bar'), grid = box('.chirp-theme-docs-layout');
                    return aligned(crumbs)
                        && (drawer.width || (Math.abs(bar.left - grid.left) < 1
                            && Math.abs(bar.right - grid.right) < 1))
                        && (!drawer.width || (drawer.width === 40 && drawer.height === 40))
                        && Math.abs(crumbs[0].left - box('.fura-hero__title').left) < 1
                        && aligned([box('.docs-search'), box('.docs-brand'),
                            box('.docs-sidebar-toggle'), box('.docs-modes')])
                        && aligned([box('[data-reader-outline] summary'), box('.chirp-theme-page-actions__trigger')]);
                }"""), width
            await page.set_viewport_size({"width": 390, "height": 844})
            await page.locator("[data-reader-outline] summary").click()
            assert await page.locator("[data-reader-outline] nav").evaluate("""nav => {
                const rect = nav.getBoundingClientRect();
                for (let y = rect.top + 10; y < rect.bottom - 10; y += 10) {
                    if (!nav.contains(document.elementFromPoint(rect.left + 20, y))) return false;
                }
                return true;
            }""")
            await page.locator('[data-reader-outline] a[href="#content-lint"]').click()
            await expect(page).to_have_url(ORIGIN + "/docs/operations/check-and-lint/#content-lint")
            await page.get_by_role("button", name="Toggle navigation sidebar").click()
            link = page.locator(
                '#docs-sidebar a.fura-sidebar__link[href="/docs/operations/serve-and-author/"]'
            )
            await expect(link).to_be_visible()
            await link.click()
            await expect(page).to_have_url(ORIGIN + "/docs/operations/serve-and-author/")
            await expect(page.locator("#docs-sidebar")).to_be_hidden()
            await expect(page.locator(".docs-modes")).to_have_count(1)
            await expect(page.locator("html")).to_have_attribute("data-theme", "light")
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_responsive
async def test_section_card_and_mobile_journey_labels() -> None:
    docs = DocsApp.from_paths(
        REPO / "app/docs.yaml",
        repo_root=REPO,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(reduced_motion="reduce")
            await page.route("**/*", _serve_docs(docs))
            await page.goto(ORIGIN + "/docs/")
            for width in (400, 320):
                await page.set_viewport_size({"width": width, "height": 871})
                await page.evaluate("document.fonts.ready")
                await page.evaluate(
                    "new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))"
                )
                labels = (
                    page.get_by_role("table")
                    .filter(has=page.get_by_role("columnheader", name="Task", exact=True))
                    .locator("tr > :first-child")
                )
                await expect(labels).to_have_count(6)
                assert await labels.evaluate_all("""cells => cells.every(cell => {
                    const range = document.createRange();
                    range.selectNodeContents(cell.querySelector("a") || cell);
                    return range.getClientRects().length === 1;
                })""")
                assert await page.evaluate("document.documentElement.scrollWidth") <= width

            card = page.locator(".docs-section-card button")
            await page.set_viewport_size({"width": 1280, "height": 720})
            await page.goto(ORIGIN + "/docs/get-started/quickstart/")
            await page.evaluate("document.fonts.ready")
            await expect(page.locator(".docs-guide")).to_have_attribute("data-ready", "true")
            rail = page.locator("#docs-sidebar .chirp-theme-docs-nav")
            active = rail.locator("a[aria-current=page]")
            await expect(active).to_have_text("Quickstart")
            await expect(rail.get_by_role("link", name="Choose a stack")).to_be_in_viewport(ratio=1)
            await expect(rail.get_by_role("link", name="Publish", exact=True)).to_have_count(0)
            await card.click()
            await expect(
                page.locator("#reader-sections").get_by_role("link", name="Publish", exact=True)
            ).to_be_visible()
            await page.keyboard.press("Escape")
            assert await card.evaluate("el => 24 <= el.offsetHeight && el.offsetHeight <= 32")
            assert await active.evaluate("el => 24 <= el.offsetHeight && el.offsetHeight <= 32")
            # On a short screen the catalog scrolls independently of the article.
            await page.set_viewport_size({"width": 1280, "height": 300})
            catalog = page.locator("#docs-sidebar .chirp-theme-doc-catalog")
            # Viewport resize can resolve before the catalog's height updates.
            await page.wait_for_function(
                """() => {
                    const rail = document.querySelector('#docs-sidebar .chirp-theme-doc-catalog');
                    return rail.scrollHeight - rail.clientHeight >= 96;
                }""",
                timeout=4000,
            )
            await catalog.evaluate("el => el.scrollTop = 96")
            assert await catalog.evaluate("el => el.scrollTop") == 96
            await rail.get_by_role("link", name="Installation", exact=True).click()
            await expect(active).to_have_text("Installation")
            await expect(active).to_be_in_viewport(ratio=1)
            await page.wait_for_function(
                """() => Math.abs(document.querySelector(
                    '#docs-sidebar .chirp-theme-doc-catalog').scrollTop - 96) < 2""",
                timeout=4000,
            )
            sheet = page.locator("#reader-sections")
            drawer = page.get_by_role("button", name="Toggle navigation sidebar")
            for width in (1024, 400):
                await page.set_viewport_size({"width": width, "height": 871})
                await page.goto(ORIGIN + "/docs/get-started/")
                if width == 400:
                    await drawer.click()
                    assert await card.evaluate("el => el.offsetHeight >= 40")
                await expect(card).to_have_accessible_name("Switch section, Adopt")
                await expect(
                    page.locator("#docs-sidebar .chirp-theme-doc-catalog__primary")
                ).to_be_hidden()
                current = page.locator('#docs-sidebar .chirp-theme-docs-nav [aria-current="page"]')
                await expect(current).to_have_count(1)
                await expect(current).to_have_text("Get Started")
                await card.press("Enter")
                await expect(sheet.locator("a[aria-current]")).to_have_text("Adopt")
                await page.keyboard.press("Escape")
                await expect(card).to_be_focused()
                await card.click()
                await sheet.get_by_role("searchbox").fill("Author")
                await page.keyboard.press("ArrowDown")
                await expect(sheet.get_by_role("link", name="Author", exact=True)).to_be_focused()
                await page.keyboard.press("Enter")
                await expect(page).to_have_url(ORIGIN + "/docs/authoring/")
                await expect(sheet).to_be_hidden()
                if width == 400:
                    await expect(card).to_be_hidden()
                    await drawer.click()
                await expect(card).to_have_accessible_name("Switch section, Author")
                await expect(card.locator("strong")).to_have_text("Author")
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_responsive
@pytest.mark.browser_full
async def test_reader_keeps_branch_and_passage_across_history_and_focus() -> None:
    docs = DocsApp.from_paths(
        REPO / "app/docs.yaml",
        repo_root=REPO,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(
                viewport={"width": 1366, "height": 770}, reduced_motion="reduce"
            )
            await page.route("**/*", _serve_docs(docs))
            await page.goto(ORIGIN + "/docs/get-started/quickstart/")
            rail = page.locator("#docs-sidebar .chirp-theme-docs-nav")
            branch = rail.get_by_role("button", name="Toggle About section")
            guide = page.locator("[data-reader-guide]")
            focus = page.locator("[data-reader-focus]")
            await expect(guide).to_have_attribute("data-ready", "true")
            await expect(branch).to_have_attribute("aria-expanded", "false")
            await branch.click()
            await page.evaluate("document.fonts.ready")
            await page.evaluate("scrollTo({top:560,behavior:'instant'})")
            await rail.get_by_role("link", name="Installation", exact=True).click()
            await expect(page).to_have_url(ORIGIN + "/docs/get-started/installation/")
            await expect(branch).to_have_attribute("aria-expanded", "true")
            await expect(rail.locator("a[aria-current=page]")).to_have_text("Installation")
            await page.go_back()
            await expect(page.locator("#start-the-server")).to_be_visible()
            await expect(guide).to_have_attribute("data-ready", "true")
            await expect(branch).to_have_attribute("aria-expanded", "true")
            await page.wait_for_function("() => Math.abs(scrollY - 560) < 2")
            # Keyboard commands can change reading mode well below the title.
            await focus.evaluate("button => button.click()")
            await expect(focus).to_have_accessible_name("Show navigation")
            await expect(rail).to_be_hidden()
            await page.reload()
            await expect(guide).to_have_attribute("data-ready", "true")
            await expect(focus).to_have_attribute("aria-pressed", "true")
            await expect(focus).to_have_accessible_name("Show navigation")
            await expect(page.locator("#start-the-server")).to_be_in_viewport()
            await focus.click()
            await expect(focus).to_have_accessible_name("Focus mode")
            await expect(branch).to_have_attribute("aria-expanded", "true")
            await branch.click()
            await page.reload()
            await expect(guide).to_have_attribute("data-ready", "true")
            await expect(branch).to_have_attribute("aria-expanded", "false")
            await expect(focus).to_have_attribute("aria-pressed", "false")
            assert "get-started" not in await page.evaluate("sessionStorage.getItem('fura-rail')")
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_full
async def test_docs_tablet_navigation_leaves_room_for_the_article() -> None:
    docs = DocsApp.from_paths(
        REPO / "app" / "docs.yaml",
        repo_root=REPO,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(color_scheme="dark", reduced_motion="reduce")
            await page.route("**/*", _serve_docs(docs))
            for path in ("/docs/get-started/", "/docs/reference/glossary/", "/search/"):
                await page.goto(ORIGIN + path)
                sidebar = page.locator("#docs-sidebar")
                tree = sidebar.locator(".chirp-theme-doc-catalog__secondary")
                toggle = page.get_by_role("button", name="Toggle navigation sidebar")
                for width in (768, 769, 865, 1023, 1024, 1025, 1200, 1201, 1279, 1280):
                    await page.set_viewport_size({"width": width, "height": 865})
                    if width < 1024:
                        await expect(sidebar).to_be_hidden()
                        await expect(toggle).to_be_visible()
                    else:
                        await expect(tree).to_be_visible()
                        await expect(toggle).to_be_hidden()
                    await page.wait_for_function(
                        """() => {
                            const main = document.querySelector('#page-content').getBoundingClientRect();
                            const bar = document.querySelector('.docs-bar').getBoundingClientRect();
                            return main.top >= bar.bottom - 1 && main.top < bar.bottom + 96
                                && main.width > innerWidth / 2
                                && document.documentElement.scrollWidth <= innerWidth;
                        }""",
                        timeout=3000,
                    )
                    if path.startswith("/docs/") and width < 1280:
                        await expect(page.locator("#toc-panel")).to_be_hidden()
                        await expect(page.locator("[data-reader-outline]")).to_be_visible()
                    if width == 865:
                        await toggle.click()
                        await expect(tree).to_be_visible()
                        await expect(sidebar).to_have_css("position", "fixed")
                        await page.keyboard.press("Escape")
                        await expect(sidebar).to_be_hidden()
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_full
async def test_docs_reader_keeps_nested_sections_and_wide_layout_together() -> None:
    docs = DocsApp.from_paths(
        REPO / "app" / "docs.yaml",
        repo_root=REPO,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(reduced_motion="reduce")
            await page.route("**/*", _serve_docs(docs))
            for path in ("/docs/operations/", "/docs/reference/glossary/"):
                await page.goto(ORIGIN + path)
                await expect(page.locator(".docs-guide")).to_have_attribute("data-ready", "true")
                for width, height in ((1280, 720), (3440, 1440), (3840, 2160), (5120, 1440)):
                    await page.set_viewport_size({"width": width, "height": height})
                    await page.wait_for_function(
                        """() => {
                        const box = s => document.querySelector(s).getBoundingClientRect();
                        const bar = box('.docs-bar .bar');
                        const left = box('#docs-sidebar');
                        const right = box('.docs-guide');
                        const hero = box('.chirp-theme-docs-layout__hero');
                        const body = box('article .docs-content');
                        const root = document.documentElement;
                        return root.scrollWidth <= innerWidth && bar.width <= 1600
                            && Math.abs(bar.left + bar.right - document.body.clientWidth) < 2
                            && Math.abs(left.left - bar.left) < 2
                            && Math.abs(right.right - bar.right) < 2
                            && hero.left > left.right && hero.right < right.left
                            && body.width > 480 && body.width < 850
                            && Math.abs(hero.left + hero.right - body.left - body.right) < 3;
                    }""",
                        timeout=3000,
                    )
            current = page.locator('#docs-sidebar .chirp-theme-docs-nav [aria-current="page"]')
            await expect(current).to_have_text("Glossary")
            await expect(page.get_by_role("button", name="All sections")).to_have_count(0)
            await page.locator('#docs-sidebar button[popovertarget="reader-sections"]').click()
            await page.get_by_role("searchbox", name="Filter sections and current tree").fill(
                "Catalog graph"
            )
            await expect(page.locator("#reader-sections a:visible")).to_contain_text("Concepts")
            await page.keyboard.press("Escape")
            await page.get_by_role("button", name="Focus mode").click()
            await expect(page.locator("#docs-sidebar")).to_be_hidden()
            await expect(page.locator("#toc-panel")).to_be_hidden()
            await page.get_by_role("button", name="Show navigation").click()
            await expect(current).to_be_visible()
            spaces = page.get_by_role("link", name="Your spaces", exact=True)
            muted = await spaces.evaluate("el => getComputedStyle(el).color")
            await spaces.hover()
            accent = await spaces.evaluate("""async el => {
                await Promise.all(el.getAnimations().map(animation => animation.finished));
                return getComputedStyle(el).color;
            }""")
            assert accent != muted
            await page.mouse.move(0, 0)
            more = page.get_by_role("button", name="Open page actions")
            await more.press("Enter")
            for name in ("Page formats", "Backlinks", "Agent view"):
                tool = page.get_by_role("button", name=name, exact=True)
                assert await tool.get_attribute("title") is None
                await expect(tool.locator("svg")).to_be_visible()
                await expect(tool.locator("span")).to_be_visible()
                await tool.hover()
                await expect(page.locator("[data-reader-tooltip]")).to_have_count(0)
                await tool.click()
                await expect(page.locator("[data-reader-sheet]:popover-open")).to_be_visible()
                await page.keyboard.press("Escape")
                await expect(tool).to_be_focused()
            await page.get_by_role("button", name="Page formats").click()
            await expect(page.locator("[data-reader-markdown]")).to_contain_text(
                "# Furatena documentation glossary"
            )
            await page.keyboard.press("Escape")
            await page.get_by_role("button", name="Backlinks").click()
            await expect(page.locator("#reader-links a").first).to_be_visible()
            await page.keyboard.press("Escape")
            await page.get_by_role("button", name="Agent view").click()
            await expect(page.locator("#reader-agent a").last).to_have_attribute(
                "href", "/llms.txt"
            )
            await page.keyboard.press("Escape")
            await page.keyboard.press("Escape")
            await expect(more).to_be_focused()
            await page.get_by_role("link", name="Your spaces").click()
            await expect(page.locator("#portal-title")).to_have_text("Your spaces")
            await expect(page.locator("#portal-title")).to_have_css("color", "rgb(255, 253, 247)")
            await expect(page.locator("[data-reader-resume]")).to_have_attribute(
                "href", "/docs/reference/glossary/"
            )
            # The incoming page must paint and accept input after a full navigation.
            await page.get_by_role("link", name="Continue reading").click(timeout=5000)
            await expect(page.locator(".docs-guide")).to_have_attribute("data-ready", "true")
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.parametrize("static", [True, False])
async def test_docs_code_copy_without_skin(static: bool) -> None:
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page()
            await page.set_content("""
                <body data-fura-static="true">
                  <div id="page-root">
                    <article class="docs-content">
                      <pre><code class="language-bash">fura check &amp;&amp; echo ok</code></pre>
                      <pre><code>Plain text</code></pre>
                      <pre><code class="language-mermaid">graph TD</code></pre>
                      <div class="code-block-wrapper"><pre><code>Wrapped</code></pre></div>
                    </article>
                  </div>
                </body>""")
            if not static:
                await page.evaluate("document.body.removeAttribute('data-fura-static')")
            await page.evaluate("""() => {
                window.FuraDocsUtils = {copyToClipboard: async text => { window.copied = text; }};
            }""")
            await page.add_script_tag(
                path=REPO / "src/furatena/catalog/browser_assets/js/docs-enhance.js"
            )
            controls = page.locator("[data-fura-copy-code]")
            await expect(controls).to_have_count(2)
            await page.evaluate("FuraDocs.enhance.enhance(document.getElementById('page-root'))")
            await expect(controls).to_have_count(2)
            await expect(page.locator(".code-language")).to_have_text("BASH")
            await expect(page.locator(".code-block-wrapper .language-mermaid")).to_have_count(0)
            await expect(page.locator(".code-block-wrapper .code-block-wrapper")).to_have_count(0)
            await controls.first.click()
            await expect(controls.first).to_have_accessible_name("Code copied!")
            assert await page.evaluate("window.copied") == "fura check && echo ok"
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_smoke
@pytest.mark.browser_full
async def test_quick_search_keeps_focus_and_only_opens_the_latest_query() -> None:
    docs = DocsApp.from_paths(
        REPO / "app/docs.yaml",
        repo_root=REPO,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(viewport={"width": 320, "height": 700}, has_touch=True)
            await page.route("**/*", _serve_docs(docs))
            await page.goto(ORIGIN + "/docs/get-started/quickstart/")
            trigger = page.locator(".docs-search:visible")
            await trigger.tap()
            dialog = page.locator("#search-modal")
            field = dialog.get_by_role("combobox", name="Search", exact=True)
            await expect(field).to_be_focused()
            top = await field.evaluate("el => el.getBoundingClientRect().top")
            commands = dialog.get_by_role("button", name="Commands")
            await commands.tap()
            await expect(commands).to_have_attribute("aria-pressed", "true")
            await expect(field).to_be_focused()
            options = dialog.get_by_role("listbox").get_by_role("option")
            await expect(options.filter(has_text="Edit page")).to_have_count(0)
            await expect(options.filter(has_text="Pages")).to_have_count(0)
            await expect(options.filter(has_text="Copy page link")).to_be_visible()
            await expect(dialog.locator("[data-search-all]")).to_be_hidden()
            await field.press("ArrowDown")
            await expect(options.nth(1)).to_have_attribute("aria-selected", "true")
            assert await options.evaluate_all(
                "rows => rows.every(row => row.offsetHeight >= 40 && row.scrollWidth <= row.clientWidth)"
            )
            await commands.tap()
            await expect(field).to_have_value("")
            await expect(dialog.locator("[data-search-all]")).to_be_visible()
            await field.fill("> jump")
            await field.press("Enter")
            await expect(field).to_have_value("# ")
            await expect(options.first).to_be_visible()
            await field.fill("> theme")
            await field.press("Enter")
            await expect(dialog).to_be_hidden()
            await expect(page.locator("html")).to_have_attribute("data-theme", "dark")
            await trigger.tap()
            await field.fill("guide")
            options = dialog.get_by_role("listbox").get_by_role("option")
            await expect(options.nth(1)).to_be_visible()
            await expect(options.first.locator(".search-modal__result-badge")).to_be_visible()
            assert await field.evaluate("el => el.getBoundingClientRect().top") == top
            await field.press("ArrowDown")
            await expect(options.nth(1)).to_have_attribute("aria-selected", "true")
            await field.press("ArrowUp")
            await expect(options.first).to_have_attribute("aria-selected", "true")
            await field.press("Escape")
            await expect(trigger).to_be_focused()

            await page.evaluate("""() => {
                const editor = document.createElement("div");
                editor.id = "writing";
                editor.contentEditable = "plaintext-only";
                document.body.prepend(editor);
                editor.focus({preventScroll:true});
            }""")
            await page.keyboard.press("Control+k")
            await page.keyboard.press("/")
            await expect(page.locator("#writing")).to_have_text("/")
            await expect(dialog).to_be_hidden()
            await page.evaluate("""() => {
                document.querySelector("#writing").remove();
                window.scrollTo({top: 300, behavior: "instant"});
            }""")
            before = await page.evaluate("window.scrollY")
            assert before > 0
            await page.keyboard.press("/")
            await field.fill("# serve modes")
            await expect(options).to_have_count(1)
            await field.press("Escape")
            await expect(dialog).to_be_hidden()
            assert await page.evaluate("window.scrollY") == before

            # The old response has already arrived on the wire when the reader
            # edits the query, so cancelling fetch alone cannot prevent this race.
            await page.evaluate("""() => {
                const fetch = window.fetch;
                window.fetch = async (url, init) => {
                    const response = await fetch(url, init);
                    if (String(url).endsWith("/search/suggest?q=guide")) {
                        const html = await response.text();
                        await new Promise(resolve => {
                            window.releaseOld = resolve;
                            document.body.dataset.responseReady = "";
                        });
                        return new Response(html);
                    }
                    return response;
                };
            }""")
            await page.keyboard.press("Control+k")
            await field.fill("guide")
            await field.press("Enter")
            await expect(page.locator("body")).to_have_attribute("data-response-ready", "")
            await field.fill("zzzzzunknown9812")
            await expect(dialog.get_by_role("status")).to_contain_text("No matches")
            await page.evaluate("window.releaseOld()")
            await expect(options).to_have_count(0)
            await expect(field).to_be_focused()
            await field.fill("# serve modes")
            await field.press("Enter")
            await expect(page).to_have_url(ORIGIN + "/docs/get-started/quickstart/#serve-modes")
            await expect(dialog).to_be_hidden()
            await page.keyboard.press("Control+k")
            await field.fill("Installation")
            await field.press("Enter")
            await expect(page).to_have_url(re.compile(r"/docs/get-started/installation/?(#.*)?$"))
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_responsive
@pytest.mark.browser_full
async def test_preview_search_passages_and_revisit_current_navigation() -> None:
    docs = DocsApp.from_paths(
        REPO / "app/docs.yaml",
        repo_root=REPO,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(viewport={"width": 320, "height": 700}, has_touch=True)
            await page.route("**/*", _serve_docs(docs))
            installation = "/docs/get-started/installation/"
            await page.goto(ORIGIN + installation + "?private=value")
            await page.goto(ORIGIN + "/docs/get-started/quickstart/")
            await page.keyboard.press("Control+k")
            dialog = page.locator("#search-modal")
            recent = dialog.locator("[data-recent]")
            await expect(recent).to_have_count(1)
            await expect(recent).to_have_attribute("href", ORIGIN + installation)
            await expect(dialog.locator(f'a[href$="{installation}"]:visible')).to_have_count(1)
            await expect(recent).to_contain_text("Installation")

            field = dialog.get_by_role("combobox", name="Search", exact=True)
            await field.fill("serve modes")
            first = dialog.get_by_role("listbox").get_by_role("option").first
            await expect(first).to_have_attribute("href", re.compile("#serve-modes$"))
            target = await first.get_attribute("href")
            assert target
            preview = dialog.locator("[data-search-preview]").first
            await preview.tap()
            passage = dialog.locator("#search-passage")
            await expect(passage.locator("a")).to_have_text("Serve modes")
            await expect(passage.locator("p")).to_contain_text("fura serve")
            await expect(preview).to_have_attribute("aria-expanded", "true")
            assert await preview.evaluate("el => el.offsetWidth >= 40 && el.offsetHeight >= 40")
            assert await dialog.evaluate("el => el.scrollWidth <= el.clientWidth")
            await page.keyboard.press("Escape")
            await expect(passage).to_have_count(0)
            await expect(dialog).to_be_visible()
            await expect(field).to_be_focused()
            await page.keyboard.press("Alt+p")
            await expect(passage.locator("a")).to_be_visible()
            await page.keyboard.press("Enter")
            await expect(page).to_have_url(ORIGIN + target)
            await expect(page.locator("#serve-modes")).to_be_in_viewport()
            for outline in (
                '[data-toc-item="#serve-modes"]',
                '[data-reader-outline] a[href="#serve-modes"]',
            ):
                await expect(page.locator(outline)).to_have_attribute("aria-current", "location")
            await page.set_viewport_size({"width": 320, "height": 740})
            comparison = page.locator("#serve-modes ~ table").first
            await expect(comparison).to_be_visible()
            assert await comparison.evaluate("""table => {
                const summary = table.rows[1].cells[2];
                const style = getComputedStyle(summary);
                const space = summary.clientWidth - parseFloat(style.paddingLeft)
                    - parseFloat(style.paddingRight);
                return space >= 80 && table.scrollWidth <= table.clientWidth + 1;
            }""")

            await page.set_viewport_size({"width": 1400, "height": 900})
            await page.goto(ORIGIN + "/search?q=serve+modes")
            result = page.locator(".search-product-card").first
            direct = result.locator(".search-direct-match")
            await expect(direct).to_have_attribute("href", re.compile("#serve-modes$"))
            await direct.press("Alt+p")
            await expect(result.locator("#search-passage p")).to_contain_text("fura serve")
            await page.locator("#search-page-input").fill("installation")
            await expect(page.locator("#search-passage")).to_have_count(0)
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_full
async def test_static_search_keeps_the_prefix_and_filters_without_live_requests(
    tmp_path: Path,
) -> None:
    from furatena.catalog.static_export import _finalize_static_html

    docs = DocsApp.from_paths(
        _packaged_site(tmp_path),
        repo_root=tmp_path,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )
    client = TestClient(docs.create_app())
    requests = []

    async def serve(route: Route) -> None:
        url = urlsplit(route.request.url)
        if url.netloc != "shell.test" or not url.path.startswith("/docs-site/"):
            await route.abort()
            return
        path = url.path.removeprefix("/docs-site")
        requests.append(path)
        response = await client.get(path)
        if path in {"/search", "/docs/first/", "/docs/next/"}:
            await route.fulfill(
                content_type="text/html", body=_finalize_static_html(response.text, "/docs-site")
            )
        else:
            await route.fulfill(content_type=response.content_type, body=response.body_bytes)

    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(viewport={"width": 390, "height": 844})
            await page.route("**/*", serve)
            await page.goto(ORIGIN + "/docs-site/docs/first/")
            await page.keyboard.press("Control+k")
            search = page.locator("#search-modal-input")
            await search.fill("> copy")
            await expect(page.locator("#search-modal .is-active")).to_have_text("Copy page link")
            await search.fill("> theme")
            await search.press("Enter")
            await expect(page.locator("html")).to_have_attribute("data-theme", "dark")
            await expect(page.locator("#search-modal")).to_be_hidden()
            await page.keyboard.press("Control+k")
            await expect(search).to_be_focused()
            await search.fill("> Edit page")
            await expect(page.locator("#search-modal .search-modal__status")).to_have_text(
                "No matching commands"
            )
            assert "/search/suggest" not in requests
            await search.fill("First")
            await expect(page.locator("#search-modal .is-active")).to_contain_text("First article")
            await expect(page.locator(".docs-all-results")).to_have_attribute(
                "href", "/docs-site/search/?q=First"
            )
            await search.fill("Next article")
            await expect(page.locator("#search-modal .is-active")).to_contain_text("Next article")
            await expect(page.locator("#search-modal .is-active")).to_have_attribute(
                "href", "/docs-site/docs/next/"
            )
            await search.press("Alt+p")
            await expect(page.locator("#search-passage p")).to_contain_text("First article")
            await expect(page).to_have_url(ORIGIN + "/docs-site/docs/first/")
            await search.press("Escape")
            await expect(search).to_be_focused()
            await page.goto(ORIGIN + "/docs-site/search?q=First")
            results = page.locator("#search-results-panel")
            await expect(results.locator(".search-page__result-link").first).to_contain_text(
                "First article"
            )
            query = page.locator("#search-page-input")
            await query.fill("Next")
            await expect(results.locator(".search-page__result-link").first).to_contain_text(
                "Next article"
            )
            counts = page.locator(".search-shell-scope-rail__count")
            await expect(page.locator("#search-page-count")).to_have_text("2 results")
            # The first article links to Next and is itself a search hit.
            await expect(counts.first).to_have_text("2")
            await query.fill("<b>unused</b>")
            await expect(results).to_contain_text("<b>unused</b>")
            await expect(counts.first).to_have_attribute("hidden", "")
            await expect(results.locator("b")).to_have_count(0)
            await expect(page.locator("#search-page-count")).to_have_text("0 results")
            await expect(page.locator(".search-workspace-panel__summary")).to_have_count(0)
            await expect(page.get_by_role("link", name="Clear search and filters")).to_be_visible()
            assert requests.count("/search") == 1
            assert "/search/suggest" not in requests
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_full
async def test_docs_catalog_explorer_follows_published_records() -> None:
    docs = DocsApp.from_paths(
        REPO / "app" / "docs.yaml",
        repo_root=REPO,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(viewport={"width": 865, "height": 865})
            await page.route("**/*", _serve_docs(docs))
            requests: list[str] = []
            page.on("request", lambda req: requests.append(urlsplit(req.url).path))
            await page.goto(ORIGIN + "/docs/get-started/quickstart/")
            await expect(page.locator(".docs-guide")).to_have_attribute("data-ready", "true")
            assert "/catalog.json" not in requests
            backlinks = page.get_by_role("button", name="Backlinks", exact=True)
            await page.get_by_role("button", name="Open page actions").click()
            await backlinks.click()
            await page.locator("#reader-links [data-catalog-explorer]").click()
            explorer = page.get_by_role("dialog", name="Catalog explorer")
            title = explorer.locator("h2")
            await expect(title).to_have_text("Furatena Quickstart for live Markdown preview")
            await expect(explorer.locator(".ce-graph path").first).to_be_visible()
            await explorer.locator(".ce-row").filter(has_text="Project layout").first.click()
            await expect(title).to_have_text("Project layout")
            await explorer.get_by_text("Back", exact=True).click()
            await explorer.get_by_text("Node", exact=True).click()
            await expect(explorer.locator("dl")).to_contain_text("docs/get-started/quickstart.md")
            await expect(explorer.locator(".ce-row").first).to_be_visible()
            await explorer.get_by_text("JSON", exact=True).click()
            await expect(explorer.locator("pre")).to_contain_text('"node_id"')
            assert "/semantic.json" not in requests
            await explorer.get_by_text("AI passages", exact=True).click()
            await explorer.locator(".ce-row").filter(has_text="Start the server").first.click()
            await expect(explorer.locator("pre")).to_contain_text("fura serve")
            await expect(explorer.locator('a[href$="semantic.json"]')).to_be_visible()
            await page.keyboard.press("Escape")
            await expect(page.get_by_role("button", name="Open page actions")).to_be_focused()
            await page.goto(ORIGIN + "/portal/")
            await page.locator('[data-catalog-explorer="map"]').click()
            await expect(title).to_have_text("Catalog map")
            close = explorer.get_by_role("button", name="Close explorer")
            await expect(close).to_be_visible()
            assert await close.evaluate("""button => getComputedStyle(button).color !==
                getComputedStyle(button.closest('dialog')).backgroundColor""")
            await explorer.locator(".ce-row").filter(has_text="Get Started").first.click()
            await expect(title).to_have_text("Get Started")
            await explorer.locator("input").fill("quickstart")
            await explorer.locator(".ce-row").first.click()
            await expect(title).to_have_text("Furatena Quickstart for live Markdown preview")
            for width in (320, 680, 681, 865, 1440, 5120):
                await page.set_viewport_size({"width": width, "height": 780})
                assert await explorer.evaluate("""dialog => [dialog,
                    dialog.querySelector('.ce-body'), dialog.querySelector('.ce-footer')
                ].every(el => el.scrollWidth <= el.clientWidth + 1)""")
            await explorer.get_by_text("Read page").click()
            await expect(page).to_have_url(ORIGIN + "/docs/get-started/quickstart/")
            # Read page loads a new document. Until the guide is ready, the
            # native fallback link goes straight to catalog.json.
            await expect(page.locator(".docs-guide")).to_have_attribute("data-ready", "true")
            await page.route("**/catalog.json", lambda route: route.fulfill(status=503))
            await page.get_by_role("button", name="Open page actions").click()
            await page.get_by_role("button", name="Agent view", exact=True).click()
            await page.locator("#reader-agent [data-catalog-explorer]").click()
            await expect(explorer.get_by_role("alert")).to_contain_text("catalog.json")
            await page.unroute("**/catalog.json")
            await page.route("**/semantic.json", lambda route: route.fulfill(json={"chunks": []}))
            await explorer.get_by_text("Try again").click()
            await expect(title).to_have_text("Furatena Quickstart for live Markdown preview")
            await expect(explorer).to_contain_text("No indexed passages")
            await page.keyboard.press("Escape")
            # The native dialog's close event restores focus asynchronously.
            await expect(page.get_by_role("button", name="Open page actions")).to_be_focused()
            await page.unroute("**/semantic.json")
            # A closing popover can still paint during its exit transition.
            menu = page.locator('[data-fura-part="page-actions-menu"]')
            if not await menu.evaluate("el => el.matches(':popover-open')"):
                await page.get_by_role("button", name="Open page actions").click()
            await page.get_by_role("button", name="Agent view", exact=True).click()
            await page.locator("#reader-agent [data-catalog-explorer]").click()
            await expect(explorer.locator("pre")).to_contain_text(
                "save a heading in a Markdown guide"
            )
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_responsive
@pytest.mark.browser_full
@pytest.mark.parametrize("skin", ["", "linen", "vanilla"])
async def test_docs_code_controls_clear_first_line_in_tabs_and_steps(
    tmp_path: Path, skin: str
) -> None:
    from furatena.catalog.theme_init import init_theme_pack

    config = _packaged_site(tmp_path)
    if skin == "linen":
        init_theme_pack(tmp_path / "presentation" / skin)
    if skin:
        config.write_text(
            f"presentation:\n  layout: docs\n  skin: {skin}\n  trusted_capabilities: [scripts]\n"
        )
    command = "git clone https://example.org/some-long-organization/some-long-repository.git"
    with (tmp_path / "content/docs/first.md").open("a", encoding="utf-8") as source:
        for group, child in (("tabs", "tab"), ("steps", "step")):
            source.write(
                f"\n:::{{{group}}}\n:::{{{child}}} Install\n\n```bash\n{command}\n```\n"
                f":::{{/{child}}}\n:::{{/{group}}}\n"
            )
    docs = DocsApp.from_paths(
        config,
        repo_root=tmp_path,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(viewport={"width": 390, "height": 844})
            await page.route("**/*", _serve_docs(docs))
            await page.goto(ORIGIN + "/docs/first/")
            await page.wait_for_function("window.FuraDocs?.enhance && window.FuraDocsTheme")
            await expect(page.locator('script[src*="/js/lagoon.js"]')).to_have_count(0)
            blocks = page.locator(".docs-content .code-block-wrapper")
            await expect(blocks).to_have_count(2)
            for block in await blocks.all():
                await expect(block.locator("[data-fura-copy-code]")).to_be_visible()
                assert await block.evaluate("""block => {
                    const pre = block.querySelector('pre');
                    const range = document.createRange();
                    range.selectNodeContents(pre.querySelector('code'));
                    const first = range.getClientRects()[0];
                    const controls = block.querySelector('.code-header-inline').getBoundingClientRect();
                    pre.scrollLeft = pre.scrollWidth;
                    return controls.bottom <= first.top && pre.scrollLeft > 0;
                }""")
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_authoring
async def test_studio_browser_remote_review_and_status(tmp_path, monkeypatch):
    from furatena.catalog import _studio_publication
    from tests.test_author_github import PAGE, PUBLIC, SECRET, Repository

    repo = Repository(tmp_path / "repository")
    repo.repo["private"] = False
    repo.env["FURA_STUDIO_REVIEW_PUBLIC_PATH"] = PAGE
    repo.env["FURA_STUDIO_REVIEW_LIVE_ORIGIN"] = "https://docs.example.com"
    docs = DocsApp.from_paths(
        repo.path / "app/docs.yaml",
        repo_root=repo.path,
        autodoc=False,
        serve=ServeConfig(ServeMode.AUTHOR, None, False, False),
        studio_review=repo.service(),
    )
    async with async_playwright() as driver:
        browser = await _launch_chromium(driver)
        try:
            context = await browser.new_context(viewport={"width": 1280, "height": 850})
            await context.route("**/*", _serve_docs(docs))
            page = await context.new_page()
            await page.goto(ORIGIN + "/docs/_author/studio?slug=docs/start")
            assert "/__chirp__/dev-reload" not in await page.content()
            await expect(page.locator("#author-studio-review")).to_contain_text(
                "source public on GitHub"
            )
            editor = page.locator("#author-studio-source")
            await editor.fill(PUBLIC + "Reviewed from Studio.\n")
            await page.locator(".fura-review summary").click()
            submit = page.get_by_role("button", name="Submit for review", exact=True)
            await expect(submit).to_be_hidden()
            await expect(page.get_by_title("Update file and submit for review")).to_be_visible()
            await page.get_by_role("button", name="Update file", exact=True).click()
            await expect(page.locator("[data-author-studio-saved]")).to_be_visible()
            await page.locator(".fura-review summary").click()
            await expect(submit).to_be_enabled()
            async with page.expect_response(
                lambda response: response.url.endswith("/studio/review")
            ) as result:
                await submit.click()
            response = await result.value
            assert "no-store" in response.headers.get("cache-control", "")
            receipt = page.locator('[data-review-remote="true"]')
            await expect(receipt.get_by_role("link", name="Open on GitHub")).to_have_attribute(
                "href", "https://github.com/example/docs/pull/9"
            )
            await expect(receipt).to_contain_text("Draft sent to GitHub")
            await receipt.get_by_text("Share preview access").click()
            password = await receipt.get_by_label("Password").input_value()
            url = await receipt.get_by_role("link", name="Protected preview").get_attribute("href")
            assert password and url and password not in url
            assert SECRET not in await page.content()
            assert repo.git("show", repo.pull["head"]["sha"] + ":" + PAGE) == (
                PUBLIC + "Reviewed from Studio."
            )
            repo.pull["draft"] = False
            repo.reviews = [
                {
                    "commit_id": repo.pull["head"]["sha"],
                    "state": "CHANGES_REQUESTED",
                    "user": {"id": 2, "type": "User"},
                    "body": "Private reviewer feedback",
                }
            ]
            repo.calls.clear()
            await editor.fill("Unsaved local note")
            await page.locator(".fura-review summary").click()
            async with context.expect_page() as opened:
                await page.get_by_role("button", name="Check review status").click()
            status = await opened.value
            report = status.locator('[data-review-ok="true"]')
            await expect(report).to_contain_text("Changes requested")
            await expect(report).to_contain_text("original Studio tab")
            await expect(report).to_have_attribute("data-review-status", "changes_requested")
            assert "Private reviewer feedback" not in await status.content()
            await status.set_viewport_size({"width": 390, "height": 844})
            assert await report.evaluate("el => el.scrollWidth <= el.clientWidth")
            await expect(editor).to_have_value("Unsaved local note")
            assert repo.calls and all(method == "GET" for method, _ in repo.calls)
            await page.set_viewport_size({"width": 390, "height": 844})
            assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")

            head = repo.pull["head"]["sha"]
            repo.pull.update(
                state="closed", merged=True, merge_commit_sha=head, merged_at="2026-10-04T01:00:00Z"
            )
            repo.reviews[0].update(state="APPROVED", submitted_at="2026-10-04T00:00:00Z")
            build = {
                "content": {"status": "embedded", "resolved_ref": head},
                "railway": {"build_commit": head, "deployment_commit": head},
            }
            live = {
                ("/meta.json", "application/json"): json.dumps({"build": build}),
                ("/readyz", "application/json"): json.dumps({"ok": True}),
            }
            reader = TestClient(docs.create_app())
            for media in ("text/html", "text/markdown"):
                rendered = await reader.get("/docs/start/", headers={"Accept": media})
                live[("/docs/start/", media)] = rendered.text

            def read(origin, path, media, deadline):
                assert origin == "https://docs.example.com"
                return live[path, media]

            monkeypatch.setattr(_studio_publication, "_read", read)
            await page.bring_to_front()
            await page.locator(".fura-review summary").click()
            async with context.expect_page() as opened:
                await page.get_by_role("button", name="Check review status").click()
            published = await opened.value
            verified = published.locator('[data-deployment-status="verified"]')
            await expect(verified).to_contain_text("Your changes are live")
            await expect(verified.locator("code")).to_be_hidden()
            await expect(verified.get_by_role("link", name="Getting started")).to_have_attribute(
                "href", "https://docs.example.com/docs/start/"
            )
            await expect(verified.get_by_text("Protected preview")).to_have_count(0)
            await expect(editor).to_have_value("Unsaved local note")
            await published.set_viewport_size({"width": 390, "height": 844})
            assert await verified.evaluate("el => el.scrollWidth <= el.clientWidth")
            assert repo.calls and all(method == "GET" for method, _ in repo.calls)
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_full
async def test_protected_preview_banner_wraps_without_overflow(tmp_path, monkeypatch):
    from tests.test_preview_security import _basic, _docs

    docs = _docs(tmp_path, monkeypatch)
    async with async_playwright() as driver:
        browser = await _launch_chromium(driver)
        try:
            context = await browser.new_context(extra_http_headers=_basic())
            await context.route("**/*", _serve_docs(docs))
            page = await context.new_page()
            await page.goto(ORIGIN + "/")
            banner = page.locator("[data-fura-pr-preview]")
            await expect(banner).to_be_visible()
            for width in (320, 390, 1440):
                await page.set_viewport_size({"width": width, "height": 844})
                assert await banner.evaluate("el => el.scrollWidth <= el.clientWidth")
                assert await banner.locator("code").evaluate(
                    "el => el.offsetHeight <= 2 * parseFloat(getComputedStyle(el).lineHeight)"
                )
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_responsive
async def test_docs_static_missing_page_keeps_brand_and_nested_recovery(tmp_path: Path) -> None:
    import asyncio

    from furatena.catalog.static_export import StaticExportOptions, export_static_site

    config = _packaged_site(tmp_path / "app")
    config.write_text("site: {name: Elm}\npresentation: {layout: docs, skin: vanilla}\n")
    with (config.parent / "content/docs/first.md").open("a") as stream:
        stream.write("\n## Special settings\n\nChoose an option.\n")
    docs = DocsApp.from_paths(config, repo_root=tmp_path, autodoc=False)
    output = tmp_path / "public"
    await asyncio.to_thread(
        export_static_site, docs, StaticExportOptions(output_dir=output, base_path="/elm")
    )

    async def serve(route: Route) -> None:
        url = urlsplit(route.request.url)
        if url.netloc != "shell.test" or not url.path.startswith("/elm/"):
            await route.abort()
            return
        target = (output / url.path.removeprefix("/elm/")).resolve()
        if not target.is_relative_to(output):
            await route.abort()
            return
        if target.is_dir():
            target /= "index.html"
        if target.is_file():
            await route.fulfill(path=target)
        else:
            await route.fulfill(status=404, path=output / "404.html")

    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(viewport={"width": 360, "height": 780})
            await page.route("**/*", serve)
            response = await page.goto(
                ORIGIN + "/elm/docs/lost/first-article/?token=private#anchor"
            )
            await expect(page.locator("#recovery-search")).to_have_value("first article")
            await expect(page.locator("#recovery-results .recovery-title").first).to_have_attribute(
                "href", "/elm/docs/first/"
            )
            assert response and response.status == 404
            await expect(page.locator(".recovery-graph a").first).to_have_attribute(
                "href", "/elm/docs/next/"
            )
            await expect(page.locator(".recovery-matches")).to_contain_text("result")
            await page.goto(ORIGIN + "/elm/old/first/?q=secret#special-settings")
            await expect(page.locator("#recovery-search")).to_have_value("special settings")
            await expect(page.locator(".recovery-title").first).to_have_attribute(
                "href", "/elm/docs/first/#special-settings"
            )
            await page.set_viewport_size({"width": 320, "height": 740})
            await page.emulate_media(color_scheme="dark")
            await expect(page.locator("body")).to_have_css("background-image", "none")
            # Product presentations can supply their own skin. The control geometry
            # and result structure must still work with only the shared stylesheet.
            skin = page.locator('link[href*="/docs-theme/local/styles.css"]')
            await skin.evaluate("link => link.disabled = true")
            controls = page.get_by_role("search", name="Find a replacement page")
            button = controls.get_by_role("button")
            assert await button.evaluate("""button => {
                const style = getComputedStyle(button);
                return style.color !== style.backgroundColor;
            }""")
            search = controls.get_by_role("searchbox")
            await search.focus()
            assert await controls.evaluate("""form => {
                const input = form.querySelector("input").getBoundingClientRect();
                const button = form.querySelector("button").getBoundingClientRect();
                return input.right < button.left && input.top < button.bottom
                    && button.top < input.bottom;
            }""")
            match = page.locator(".recovery-match").first
            await expect(match.locator(".recovery-section")).to_have_text("Special settings")
            assert await match.evaluate("""row => {
                const bounds = name => row.querySelector(".recovery-" + name).getBoundingClientRect();
                return bounds("trail").bottom <= bounds("title").top
                    && bounds("title").bottom <= bounds("section").top;
            }""")
            section = match.locator(".recovery-section")
            await section.evaluate("label => label.textContent = 'section'.repeat(30)")
            assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            await skin.evaluate("link => link.disabled = false")
            await page.locator("#recovery-search").fill("next article")
            await expect(page.locator(".recovery-title").first).to_have_text("Next article")
            await expect(page.locator(".recovery-graph a").first).to_have_attribute(
                "href", "/elm/docs/first/"
            )
            await page.locator("#recovery-search").fill("zzzzunfindable")
            await expect(page.locator(".recovery-matches")).to_contain_text("No results")
            await expect(page.locator(".recovery-graph")).to_have_count(0)
            await expect(page.get_by_role("heading", name="Page not found")).to_be_visible()
            await page.add_style_tag(
                content="body.fura-root { --accent: #862038; --kit-button: #ffe31a; --kit-label: #000; }"
            )
            await expect(page.locator(".fura-error__status")).to_have_css(
                "color", "rgb(134, 32, 56)"
            )
            home = page.locator(".fura-error__recovery a").first
            await home.hover()
            await expect(home).to_have_css("background-color", "rgb(255, 227, 26)")
            await expect(home).to_have_css("color", "rgb(0, 0, 0)")
            assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            await home.click()
            await expect(page).to_have_url(ORIGIN + "/elm/")
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_responsive
@pytest.mark.browser_full
async def test_search_home_keeps_the_first_example_in_view(tmp_path: Path) -> None:
    config = _packaged_site(tmp_path)
    config.write_text(
        "presentation: {layout: docs, skin: vanilla}\n"
        "site:\n  name: Elm\n  description: A short guide to growing your first tree.\n"
    )
    (tmp_path / "content/_index.md").write_text(
        "---\ntitle: Elm\nlayout: home\n---\n**Install**\n\n```bash\npip install elm\n```\n"
    )
    docs = DocsApp.from_paths(config, repo_root=tmp_path, autodoc=False)
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page()
            await page.route("**/*", _serve_docs(docs))
            for width, height in ((1440, 768), (390, 740)):
                await page.set_viewport_size({"width": width, "height": height})
                await page.goto(ORIGIN + "/")
                await page.evaluate("document.fonts.ready")
                await expect(page.locator("body")).to_have_css("background-image", "none")
                home = page.locator('.fura-landing[data-home-layout="search"]')
                await expect(home.get_by_role("searchbox")).to_be_visible()
                await expect(home.locator(".landing-copy pre")).to_be_in_viewport(ratio=1)
                assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_responsive
@pytest.mark.browser_full
async def test_outline_line_follows_visible_headings(tmp_path: Path) -> None:
    config = _packaged_site(tmp_path)
    with (tmp_path / "content/docs/first.md").open("a") as stream:
        stream.write(
            "\n# Guide\n\n## Introduction\n\n### A nested heading that wraps in the outline"
            "\n\nText.\n\n## Finish\n\nText.\n"
        )
    docs = DocsApp.from_paths(config, repo_root=tmp_path, autodoc=False)
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(
                viewport={"width": 1440, "height": 850}, reduced_motion="reduce"
            )
            await page.route("**/*", _serve_docs(docs))
            await page.goto(ORIGIN + "/docs/first/")
            await page.evaluate("document.fonts.ready")
            panel = page.locator("#toc-panel")
            line = panel.locator(".fura-outline-line")
            await expect(line).to_have_attribute("aria-hidden", "true")
            await expect(line).to_have_css("pointer-events", "none")
            await panel.locator("details").evaluate_all(
                "groups => groups.forEach(g => g.open = true)"
            )
            path = line.locator("path")
            await expect(path).to_have_attribute("d", re.compile("C.*C"))
            group = panel.locator("details").last
            await group.evaluate("group => group.open = false")
            await expect(path).not_to_have_attribute("d", re.compile("C.*C"))
            await group.evaluate("group => group.open = true")
            await expect(path).to_have_attribute("d", re.compile("C.*C"))

            await page.set_viewport_size({"width": 320, "height": 740})
            outline = page.locator("[data-reader-outline]")
            await outline.locator("summary").click()
            await expect(outline.locator(".fura-outline-line path")).to_have_attribute(
                "d", re.compile("C.*C")
            )
            # A title without a bookmark must never put the next link in the button column.
            assert await outline.locator("nav").evaluate("""nav => {
                const svg = nav.querySelector('.fura-outline-line');
                const origin = svg.getBoundingClientRect();
                const stroke = svg.querySelector('path');
                return [...nav.querySelectorAll('a')].every(a => {
                    const box = a.getBoundingClientRect();
                    return box.width > nav.clientWidth / 2 && stroke.isPointInStroke(new DOMPoint(
                        box.left - origin.left + origin.width / 2,
                        box.top - origin.top + box.height / 2
                    ));
                });
            }""")
            await outline.locator('a[href="#finish"]').click()
            await expect(page).to_have_url(ORIGIN + "/docs/first/#finish")
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_responsive
@pytest.mark.browser_full
@pytest.mark.parametrize("custom_navigation", [True, False])
async def test_docs_outline_uses_the_available_width(
    tmp_path: Path, custom_navigation: bool
) -> None:
    config = _packaged_site(tmp_path)
    config.write_text(
        ""
        "presentation: {layout: docs, skin: vanilla}\n"
        "site:\n  name: Field guide\n"
        + (
            "  navigation:\n    documentation:\n      menu_label: Reference\n"
            if custom_navigation
            else ""
        )
    )
    with (tmp_path / "content/docs/first.md").open("a") as stream:
        stream.write("\n## What runs\n\nDetails.\n")
    docs = DocsApp.from_paths(config, repo_root=tmp_path, autodoc=False)
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(viewport={"width": 1360, "height": 850})
            await page.route("**/*", _serve_docs(docs))
            await page.goto(ORIGIN + "/docs/first/")
            # Derived header navigation uses the shell theme menu, as explicit menus do.
            await expect(page.locator(".docs-bar .docs-modes")).to_have_count(0)
            await expect(page.locator("#theme-menu-desktop")).to_have_count(1)
            await expect(page.locator("#theme-menu-rail")).to_have_count(1)
            await page.locator('.docs-bar [popovertarget="theme-menu-desktop"]').click()
            await expect(page.locator("#theme-menu-desktop")).to_be_visible()
            await page.keyboard.press("Escape")
            for selector in (".chirp-theme-doc-toc__eyebrow", ".chirp-theme-doc-toc__label"):
                label = page.locator("#toc-panel " + selector)
                await expect(label).to_be_visible()
                assert await label.evaluate("""el => {
                    const range = document.createRange();
                    range.selectNodeContents(el);
                    return range.getClientRects().length === 1 && el.scrollWidth <= el.clientWidth;
                }""")
            await page.locator('#toc-panel a[href="#what-runs"]').click()
            await expect(page).to_have_url(ORIGIN + "/docs/first/#what-runs")
            await page.set_viewport_size({"width": 390, "height": 844})
            current = page.locator('.fura-breadcrumbs__current[aria-current="page"]')
            await expect(current).to_be_visible()
            await expect(current).to_have_text("First article")
            assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            await page.goto(ORIGIN + "/search?q=article")
            await expect(page.locator("#theme-menu-desktop")).to_have_count(1)
            await expect(page.locator("#theme-menu-rail")).to_have_count(1)
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_responsive
@pytest.mark.browser_full
async def test_vanilla_reader_without_scripts(tmp_path: Path) -> None:
    config = _packaged_site(tmp_path)
    config.write_text("presentation: {layout: vanilla}\n")
    (tmp_path / "content/docs/first.md").write_text(
        "---\ntitle: First article\ndescription: Read this first.\n---\n"
        "# First article\n\n## Getting started\n\n"
        + "~~~text\n"
        + "x" * 180
        + "\n~~~\n\n"
        + "| Input | Output |\n| --- | --- |\n| Token | "
        + "y" * 180
        + " |\n"
    )
    docs = DocsApp.from_paths(config, repo_root=tmp_path, autodoc=False)
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(java_script_enabled=False, reduced_motion="reduce")
            await page.route("**/*", _serve_docs(docs))
            await page.goto(ORIGIN + "/docs/first/")
            await expect(page.locator("h1")).to_have_count(1)
            await expect(page.locator("h1#first-article")).to_be_visible()
            await expect(page.get_by_role("button", name="Copy")).to_have_count(0)
            await expect(page.locator('.vanilla-sidebar a[href="/docs/next/"]')).to_be_visible()
            for width in (1360, 820, 390, 320):
                await page.set_viewport_size({"width": width, "height": 844})
                # Reference controls share reader defaults even without the Docs skin.
                row, ring = await page.locator("#page-root").evaluate(
                    """el => ['--reader-row', '--reader-focus-ring'].map(
                        name => getComputedStyle(el).getPropertyValue(name).trim())"""
                )
                assert row == ("40px" if width < 1024 else "32px")
                assert "solid" in ring
                assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                await expect(page.get_by_role("heading", level=1)).to_be_in_viewport()
                assert await page.locator("pre").evaluate("el => el.scrollWidth > el.clientWidth")
            await page.keyboard.press("Tab")
            await expect(page.get_by_text("Skip to content")).to_be_focused()
            await page.keyboard.press("Enter")
            await expect(page.locator("#vanilla-content")).to_be_focused()
            await page.get_by_role("link", name="Browse documentation").click()
            await expect(page.locator('.vanilla-sidebar a[href="/docs/next/"]')).to_be_visible()
            await page.get_by_role("link", name="Back to content").click()
            await page.get_by_role("link", name="On this page").click()
            await page.locator('.vanilla-toc a[href="#getting-started"]').click()
            await expect(page).to_have_url(ORIGIN + "/docs/first/#getting-started")
            await page.locator(".vanilla-header input").fill("Next")
            await page.locator(".vanilla-header button").click()
            await expect(page.get_by_role("searchbox")).to_have_count(1)
            await expect(page.locator('.vanilla-sidebar a[href="/docs/next/"]')).to_have_count(1)
            await page.locator('#search-results-panel a[href="/docs/next/"]').first.click()
            await expect(page.locator("h1")).to_have_text("Next article")
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_full
async def test_vanilla_guide_can_opt_into_reader_and_search(tmp_path: Path) -> None:
    config = _packaged_site(tmp_path)
    config.write_text("presentation: {layout: vanilla}\n")
    templates = tmp_path / "templates/views"
    templates.mkdir(parents=True)
    partials = templates.parent / "partials"
    partials.mkdir()
    (partials / "search_scopes.html").write_text(
        '<div class="search-scopes" data-search-all-scope="Everything" '
        'data-search-catalog-scope="Guides">'
        '<button data-search-scope="Guides">Guides</button></div>'
    )
    (templates / "doc.html").write_text(
        '{% extends "layouts/base.html" %}{% block content %}'
        "<button data-fura-search>Find pages</button>"
        '{% include "partials/search_modal.html" %}'
        "<article data-reader-article>{{ node | doc_body }}</article>"
        '{% include "partials/reader_tools.html" %}{% end %}'
        '{% block body_after %}{% include "runtime/reader.html" %}{% end %}'
    )
    docs = DocsApp.from_paths(config, repo_root=tmp_path, autodoc=False)
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            await page.route("**/*", _serve_docs(docs))
            await page.goto(ORIGIN + "/")
            await expect(page.locator('script[src*="docs-enhance.js"]')).to_have_count(0)
            await page.goto(ORIGIN + "/docs/first/")
            await expect(page.locator("[data-reader-guide]")).to_have_attribute(
                "data-ready", "true"
            )
            await page.locator("[data-reader-focus]").click()
            await expect(page.locator("[data-reader-focus]")).to_have_attribute(
                "aria-pressed", "true"
            )
            await expect(page.locator("[data-reader-nav]")).to_be_hidden()
            await page.locator("[data-reader-focus]").click()
            await expect(page.locator("[data-reader-nav]")).to_be_visible()
            await page.locator('[popovertarget="reader-links"]').first.click()
            await expect(page.locator("[data-reader-outgoing] a")).to_have_text("Next article")
            await page.keyboard.press("Escape")
            await page.locator("[data-fura-search]").click()
            await page.locator('[data-search-scope="Guides"]').click()
            await page.locator("#search-modal-input").fill("Next")
            await expect(page.locator("#search-modal-results-list a").first).to_be_visible()
            await page.keyboard.press("Escape")
            await expect(page.locator("[data-fura-search]")).to_be_focused()
            assert not errors
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_htmx4
async def test_http_reference_swap_respects_document_csp(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = DocsApp.from_paths(
        REPO / "app/docs.yaml",
        repo_root=REPO,
        autodoc_config=REPO / "config/autodoc.yaml",
        autodoc=True,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page()
            await page.route("**/*", _serve_docs(docs))
            response = await page.goto(ORIGIN + "/docs/reference/")
            hub = page.get_by_role("navigation", name="Generated references")
            for href in ("/api/", "/http/", "/docs/reference/generated-cli-config/"):
                await expect(hub.locator(f'a[href="{href}"]')).to_be_visible()
            assert response and "style-src" in response.headers["content-security-policy"]
            await page.evaluate("""() => {
                window.originalDocument = document;
                window.violations = [];
                document.addEventListener("securitypolicyviolation", event => {
                    window.violations.push(event.effectiveDirective);
                });
            }""")
            await hub.locator('a[href="/http/"]').click()
            await page.locator('.fura-endpoints a[href="/http/furatena/searchdocuments/"]').click()
            await expect(page.locator(".fura-request")).to_be_visible()
            assert await page.evaluate("window.originalDocument === document")
            assert await page.evaluate("window.violations") == []
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_full
async def test_large_section_filters_links_and_preserves_no_script_navigation(
    tmp_path: Path,
) -> None:
    config = _packaged_site(tmp_path)
    section = tmp_path / "content/docs/topics"
    section.mkdir()
    (section / "_index.md").write_text(
        "---\ntitle: Topics\nsection_root: true\n---\nBrowse topics.\n"
    )
    for i in range(35):
        (section / f"item-{i:02d}.md").write_text(
            f"---\ntitle: Topic {i:02d}\n---\n[Topics](/docs/topics/)\n"
        )
    docs = DocsApp.from_paths(
        config,
        repo_root=tmp_path,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            for enabled in (True, False):
                page = await browser.new_page(
                    viewport={"width": 360, "height": 780}, java_script_enabled=enabled
                )
                await page.route("**/*", _serve_docs(docs))
                await page.goto(ORIGIN + "/docs/topics/")
                links = page.locator(".docs-section-children li:visible a")
                backlinks = page.locator("[data-fura-part=backlinks]")
                referrers = backlinks.locator("details.fura-backlinks__more")
                await expect(backlinks.locator(".fura-backlinks__featured li")).to_have_count(5)
                await expect(referrers.locator("summary")).to_have_text("+30 more")
                if not enabled:
                    await expect(links).to_have_count(35)
                    await referrers.locator("summary").click()
                    await expect(backlinks.locator("li:visible")).to_have_count(35)
                    continue
                await expect(links).to_have_count(12)
                await links.first.scroll_into_view_if_needed()
                await expect(links.first).to_be_in_viewport()
                await page.locator(".docs-section-children [data-directory-more]").press("Enter")
                await expect(links.nth(12)).to_be_focused()
                field = page.get_by_role("searchbox", name="Filter this section")
                await field.fill("Topic 34")
                await expect(links).to_have_count(1)
                await expect(links).to_have_text("Topic 34")
                await referrers.locator("summary").click()
                await expect(backlinks.locator("li:visible")).to_have_count(35)
                assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                await links.first.click()
                await expect(page).to_have_url(ORIGIN + "/docs/topics/item-34/")
                await page.go_back()
                await expect(
                    page.locator(".docs-section-children [data-directory-controls]")
                ).to_have_count(1)
                await field.fill("Topic 00")
                await expect(links).to_have_text("Topic 00")
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_full
async def test_large_reference_table_on_phone(tmp_path: Path) -> None:
    config = _packaged_site(tmp_path)
    (tmp_path / "content/docs/versions.md").write_text(
        "---\ntitle: Versions\n---\n\n"
        "| Feature | Default | Stage | Since | Until |\n| --- | --- | --- | --- | --- |\n"
        + "".join(
            f"| [`ExampleFeature{i}`](#details) | false | Alpha | 1.0 | 1.3 |\n" for i in range(40)
        )
        + "\n## Details\n\nMore information.\n"
    )
    (tmp_path / "content/docs/commands.md").write_text(
        "---\ntitle: Commands\n---\n\n"
        "Command | Usage | Description\n--- | --- | ---\n"
        + "".join(
            f'<a name="delete{i}"></a>`delete{i}` | `tool delete{i} -f FILENAME` | Remove a document by its filename or by its title.\n'
            for i in range(40)
        )
    )
    docs = DocsApp.from_paths(
        config,
        repo_root=tmp_path,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(viewport={"width": 360, "height": 780})
            await page.route("**/*", _serve_docs(docs))
            await page.goto(ORIGIN + "/docs/versions/")
            field = page.get_by_role("searchbox", name="Filter table")
            await field.fill("Feature39")
            rows = page.locator(".docs-content tbody tr:visible")
            await expect(rows).to_have_count(1)
            assert await rows.locator("code").evaluate("el => el.getClientRects().length === 1")
            assert await page.locator(".docs-content table").evaluate(
                "el => el.scrollWidth <= el.clientWidth"
            )
            await field.fill("missing")
            await expect(page.locator("[data-directory-controls] [role=status]")).to_have_text(
                "No matching rows"
            )
            await field.fill("")
            await expect(rows).to_have_count(40)
            await rows.first.locator("a").click()
            await expect(page).to_have_url(ORIGIN + "/docs/versions/#details")
            await page.goto(ORIGIN + "/docs/commands/#delete39")
            label = page.locator('a[name="delete39"] + code')
            await expect(label).to_be_in_viewport()
            assert await label.evaluate("el => el.getClientRects().length === 1")
            assert await label.evaluate(
                "el => getComputedStyle(el.parentElement).display === 'block'"
            )
            await page.set_viewport_size({"width": 1280, "height": 840})
            assert await label.evaluate("el => el.getClientRects().length === 1")
            assert await page.locator(".docs-content table").evaluate(
                "el => el.scrollWidth <= el.clientWidth"
            )
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_responsive
@pytest.mark.browser_full
async def test_question_sharing_is_explicit_and_actionable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FURA_RUNTIME_STATE_ROOT", str(tmp_path))
    docs = DocsApp.from_paths(
        REPO / "app/docs.yaml",
        repo_root=REPO,
        autodoc=False,
        serve=ServeConfig(ServeMode.AUTHOR, None, False, False),
    )
    question = "How do I install an underwater banjo?"
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(viewport={"width": 320, "height": 740}, has_touch=True)
            await page.route("**/*", _serve_docs(docs))
            posts = []
            page.on(
                "request",
                lambda r: posts.append(r) if r.url.endswith("/search/questions") else None,
            )
            await page.goto(ORIGIN + "/docs/get-started/quickstart/")
            await page.keyboard.press("Control+k")
            field = page.locator("#search-modal-input")
            await field.fill(question)
            send = page.locator("#search-modal [data-search-gap]")
            await expect(send).to_be_visible()
            await send.press("Enter")
            await expect(send).to_have_accessible_name("Send question")
            await page.keyboard.press("Escape")
            await expect(field).to_be_focused()
            assert not posts
            await send.tap()
            await send.tap()
            await expect(page.locator("#search-modal .search-answer-gap")).to_have_text(
                "Shared with authors"
            )
            assert len(posts) == 1
            await page.goto(ORIGIN + "/docs/_author/dashboard")
            inbox = page.locator("[data-reader-questions]")
            await inbox.locator("summary").click()
            await expect(inbox.locator("li a")).to_have_text(question)
            await inbox.get_by_role("button", name="Assign to me").click()
            await expect(inbox.get_by_role("button", name="Unassign me")).to_be_visible()
            await inbox.get_by_role("button", name="Check answer").click()
            await expect(inbox.locator("[data-answer-result]")).to_have_text(
                "No public answer in this edition."
            )
            assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            await inbox.locator("[data-answer-question]").click()
            await expect(page.locator('.fura-new-page [name="title"]')).to_have_value(question)
            await expect(page.locator('.fura-new-page [name="slug"]')).to_have_value(
                "docs/how-do-i-install-an-underwater-banjo"
            )
            await inbox.locator("[data-resolve-question]").click()
            await expect(inbox).to_have_count(0)
            await page.reload()
            await expect(inbox).to_have_count(0)
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_responsive
@pytest.mark.browser_smoke
async def test_reading_shortcuts_resolve_only_in_the_current_outline() -> None:
    docs = DocsApp.from_paths(
        REPO / "app/docs.yaml",
        repo_root=REPO,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )
    quickstart = ORIGIN + "/docs/get-started/quickstart/"
    other = ORIGIN + "/docs/get-started/installation/"
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(
                viewport={"width": 320, "height": 740}, has_touch=True, reduced_motion="reduce"
            )
            await page.route("**/*", _serve_docs(docs))
            await page.goto(quickstart + "?private=sensitive")
            outline = page.locator("[data-reader-outline]")
            await outline.locator("summary").tap()
            mark = outline.get_by_role("button", name="Bookmark · Serve modes")
            await mark.tap()
            await expect(
                outline.get_by_role("button", name="Remove bookmark · Serve modes")
            ).to_have_attribute("aria-pressed", "true")
            assert await outline.evaluate(
                "e=>e.querySelector('nav').scrollWidth <= e.querySelector('nav').clientWidth"
            )
            await page.goto(other)
            await page.keyboard.press("Control+k")
            saved = page.locator("[data-reading=saved]")
            await expect(saved).to_have_attribute("href", quickstart)
            await expect(page.locator("[data-reading=next]")).to_have_count(1)
            await saved.tap()
            await expect(page).to_have_url(quickstart + "#serve-modes")
            await expect(page.locator("#serve-modes")).to_be_in_viewport()

            await page.set_viewport_size({"width": 1440, "height": 820})
            toggle = page.locator('#toc-panel a[href="#serve-modes"] + [data-bookmark]')
            await expect(toggle).to_have_attribute("aria-pressed", "true")
            await toggle.press("Enter")
            await expect(toggle).to_have_attribute("aria-pressed", "false")
            await expect(page.locator("#serve-modes")).to_be_in_viewport()
            await page.goto(other)
            await page.keyboard.press("Control+k")
            await expect(saved).to_have_count(0)
            resume = page.locator("[data-reading=continue]")
            await expect(resume).to_have_attribute("href", quickstart)
            state = await page.evaluate("""() => [
                sessionStorage.getItem('fura:reading:v1'), localStorage.getItem('fura:bookmarks:v1')
            ].join(' ')""")
            assert not any(term in state for term in ("serve-modes", "sensitive", "quickstart"))
            await resume.click()
            await expect(page).to_have_url(quickstart + "#serve-modes")
            await expect(page.locator("#serve-modes")).to_be_in_viewport()

            await page.keyboard.press("Control+k")
            field = page.locator("#search-modal-input")
            await field.fill("> bookmark")
            await field.press("Enter")
            await expect(toggle).to_have_attribute("aria-pressed", "true")
            buttons = page.locator('#toc-panel [data-bookmark][aria-pressed="false"]')
            for _ in range(3):
                await buttons.first.click()
            await page.keyboard.press("Control+k")
            await expect(page.locator("[data-reading=saved]:visible")).to_have_count(2)
            await page.locator("[data-reading=more] summary").click()
            await expect(page.locator("[data-reading=saved]:visible")).to_have_count(4)

            await page.goto(other)
            await page.evaluate("""() => {
                document.querySelectorAll('a[href*="/quickstart/"]').forEach(link => link.remove());
                localStorage.setItem('fura:bookmarks:v1', '["https://outside.test/"]');
            }""")
            await page.keyboard.press("Control+k")
            await expect(saved).to_have_count(0)
            await expect(resume).to_have_count(0)

            # Saving a nested section leaves its disclosure and line breaks alone.
            await page.goto(ORIGIN + "/docs/authoring/directives/")
            # The first scroll update closes inactive groups after the page loads.
            await page.locator(
                "#toc-panel .toc-sidebar[data-toc-bound=true] a[aria-current=location]"
            ).first.wait_for()
            group = page.locator("#toc-panel summary:visible > [data-bookmark]").first
            await group.wait_for()
            expanded = "button => button.closest('details').open"
            was_open = await group.evaluate(expanded)
            await group.click()
            await expect(group).to_have_attribute("aria-pressed", "true")
            assert await group.evaluate(expanded) == was_open
            links = page.locator("#toc-panel a")
            bounds = "links => links.map(link => [link.offsetWidth, link.offsetHeight])"
            with_actions = await links.evaluate_all(bounds)
            await page.locator("#toc-panel [data-bookmark]").evaluate_all(
                "buttons => buttons.forEach(button => button.remove())"
            )
            assert await links.evaluate_all(bounds) == with_actions
        finally:
            await browser.close()
