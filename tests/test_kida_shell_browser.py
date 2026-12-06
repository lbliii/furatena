"""Stable htmx navigation through the Furatena documentation shell."""

from __future__ import annotations

import os
from importlib.util import find_spec
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from chirp.testing import TestClient
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Route, async_playwright, expect

from furatena.catalog.docs_app import DocsApp
from furatena.catalog.runtime import ServeConfig, ServeMode
from tests.support import write_mounts_yaml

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
    write_mounts_yaml(root / "mounts.yaml", content.parent)
    config = root / "docs.yaml"
    config.write_text("mounts: mounts.yaml\npresentation: {layout: docs}\n", encoding="utf-8")
    return config


@pytest.mark.browser
@pytest.mark.browser_smoke
@pytest.mark.browser_full
@pytest.mark.parametrize("source", ["packaged", "repository"])
async def test_stable_docs_shell_keyboard_and_navigation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: str
) -> None:
    monkeypatch.delenv("FURA_HTMX_PREVIEW", raising=False)
    if source == "packaged":
        docs_yaml = _packaged_site(tmp_path)
        first, next_url, title = "/docs/first/", "/docs/next/", "Next article"
        assert not (tmp_path / "templates").exists() and not (tmp_path / "theme").exists()
    else:
        docs_yaml = REPO / "app" / "docs.yaml"
        first, next_url, title = (
            "/docs/get-started/installation/",
            "/docs/get-started/quickstart/",
            "Quickstart",
        )
    docs = DocsApp.from_paths(
        docs_yaml,
        repo_root=REPO if source == "repository" else tmp_path,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )
    client = TestClient(docs.create_app())

    async def serve(route: Route) -> None:
        request = route.request
        url = urlsplit(request.url)
        if url.netloc != "shell.test":
            await route.abort()
            return
        path = url.path + ("?" + url.query if url.query else "")
        response = await client.request(request.method, path, headers=await request.all_headers())
        await route.fulfill(
            status=response.status,
            content_type=response.content_type,
            headers=dict(response.headers),
            body=response.body_bytes,
        )

    async with async_playwright() as playwright:
        try:
            browser = await playwright.chromium.launch()
        except PlaywrightError as exc:
            if os.environ.get("CI"):
                raise
            pytest.skip(f"Chromium is unavailable: {exc}")
        try:
            page = await browser.new_page()
            await page.route("**/*", serve)
            await page.goto(ORIGIN + first)
            await page.wait_for_function("window.htmx && window.htmx.version", timeout=5000)
            assert (await page.evaluate("window.htmx.version")).startswith("2.")
            await page.evaluate("window.initialShell = document.getElementById('main')")
            link = page.locator(f'#page-content a[href="{next_url}"]').first
            # A replacement sidebar is already interactive before its deferred
            # visual enhancements run. Exercise that interval on the real swap.
            await page.evaluate("""document.body.addEventListener('htmx:afterSwap', function activate(event) {
                if (event.detail.target?.id !== 'main') return;
                document.body.removeEventListener('htmx:afterSwap', activate, true);
                const menu = document.querySelector('#docs-sidebar [data-chirp-theme-menu] [popover]');
                menu.showPopover();
                menu.querySelector('[data-appearance="oled"]').click();
                window.appearanceDuringSwap = document.documentElement.dataset.theme;
            }, true)""")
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

            appearance = page.get_by_role("button", name="Open appearance menu").first
            await appearance.focus()
            await appearance.press("Enter")
            dark = page.get_by_role("button", name="Dark", exact=True)
            await dark.focus()
            await dark.press("Enter")
            await expect(page.locator("html")).to_have_attribute("data-theme", "dark")
            assert await page.evaluate("localStorage.getItem('chirpui-theme')") == "dark"
            await page.reload()
            await expect(page.locator("html")).to_have_attribute("data-theme", "dark")
            notifications = page.locator("#chirpui-toasts")
            await expect(notifications).to_have_attribute("aria-live", "polite")
            await expect(notifications).to_have_attribute("data-fura-notifications", "")
            crumbs = page.locator(".chirpui-breadcrumbs__list").first
            await expect(crumbs).to_have_css("display", "flex")
            await expect(crumbs).to_have_css("list-style-type", "none")
            await page.set_viewport_size({"width": 390, "height": 844})
            toggle = page.get_by_role("button", name="Toggle navigation sidebar")
            await expect(toggle).to_be_visible()
            await toggle.press("Enter")
            await expect(toggle).to_have_attribute("aria-expanded", "true")
            await expect(page.locator("#docs-sidebar")).to_be_visible()
            await page.keyboard.press("Escape")
            await expect(page.locator("#docs-sidebar")).to_be_hidden()
            await expect(toggle).to_be_focused()
            await page.set_viewport_size({"width": 1280, "height": 900})
            factory = await notifications.get_attribute("x-data")
            if source == "repository" and find_spec("chirp_ui") is not None:
                assert factory == "chirpuiToastStack({ limit: 5 })"
            else:
                assert factory is None
            await notifications.evaluate("""stack => {
                for (let i = 0; i < 6; i++) {
                    const note = document.createElement('div');
                    note.className = 'chirpui-toast';
                    note.textContent = 'Update ' + i;
                    const dismiss = document.createElement('button');
                    dismiss.type = 'button';
                    dismiss.className = 'chirpui-toast__close';
                    dismiss.textContent = 'Dismiss';
                    note.append(dismiss);
                    stack.append(note);
                }
            }""")
            await expect(notifications.locator(".chirpui-toast")).to_have_count(5)
            await expect(notifications).not_to_contain_text("Update 0")
            await notifications.get_by_role("button", name="Dismiss").first.press("Enter")
            await expect(notifications.locator(".chirpui-toast")).to_have_count(4)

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
