"""Interactive command reference, using the actual generated parser tables."""

import shlex

import pytest
from playwright.async_api import async_playwright, expect

from furatena.catalog.docs_app import DocsApp
from furatena.catalog.runtime import ServeConfig, ServeMode
from tests.test_kida_shell_browser import ORIGIN, REPO, _launch_chromium, _serve_docs


@pytest.mark.browser
@pytest.mark.browser_smoke
@pytest.mark.browser_responsive
@pytest.mark.browser_full
async def test_cli_reference_builds_commands_and_restores_flag_links() -> None:
    docs = DocsApp.from_paths(
        REPO / "app/docs.yaml",
        repo_root=REPO,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(viewport={"width": 1440, "height": 950})
            await page.route("**/*", _serve_docs(docs))
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            url = ORIGIN + "/docs/reference/generated-cli-config/"
            await page.goto(ORIGIN + "/docs/reference/")
            await (
                page.get_by_role("navigation", name="Generated references")
                .locator('a[href="/docs/reference/generated-cli-config/"]')
                .click()
            )
            cli = page.locator(".fura-cli")
            line = cli.locator("samp")
            await expect(line).to_contain_text("fura build ./public --full --base-path")
            await cli.get_by_label("--incremental", exact=True).check()
            await expect(cli.get_by_label("--full", exact=True)).not_to_be_checked()
            await cli.get_by_role("button", name="Domain root").click()
            await expect(line).to_have_text("fura build ./public --full --base-path /")
            search = cli.get_by_role("searchbox")
            await search.fill("--base-path")
            await search.press("Enter")
            prefix = cli.get_by_label("--base-path", exact=True)
            await expect(prefix).to_be_focused()
            await expect(page).to_have_url(url + "#fura-build-base-path")
            value = "/a friend's $(pwd); <tag>"
            await prefix.fill(value)
            await cli.get_by_label("--json", exact=True).check()
            await page.evaluate(
                "window.FuraDocsUtils.copyToClipboard = text => window.copied = text"
            )
            await cli.get_by_role("button", name="Copy command").click()
            assert shlex.split(await page.evaluate("window.copied")) == [
                "fura",
                "build",
                "./public",
                "--full",
                "--base-path",
                value,
                "--json",
            ]
            await cli.get_by_role("button", name="Incremental").click()
            await expect(line).to_contain_text("--incremental")
            await expect(line).not_to_contain_text("--full")
            await prefix.fill("custom")
            await cli.get_by_role("button", name="Reset example").click()
            await expect(line).not_to_contain_text("custom")
            await search.fill("author new")
            await search.press("Enter")
            await expect(line).to_have_text("fura author new")
            await expect(cli.get_by_role("button", name="Copy command")).to_be_disabled()
            await cli.get_by_label("slug", exact=True).fill("guide")
            await expect(line).to_have_text("fura author new guide")
            await page.go_back()
            await expect(prefix).to_be_focused()
            await page.reload()
            await expect(prefix).to_be_focused()
            await page.evaluate("window.FuraDocs.enhance.refresh()")
            await expect(cli).to_have_count(1)
            await page.set_viewport_size({"width": 375, "height": 812})
            await search.fill("--allow-lifecycle-errors")
            await search.press("Enter")
            await expect(cli.get_by_label("--allow-lifecycle-errors", exact=True)).to_be_focused()
            await expect(cli).to_be_visible()
            assert await cli.evaluate("el => el.scrollWidth <= el.clientWidth")
            await expect(page.locator("#configuration-fields")).to_be_visible()
            await expect(page.locator("#environment-controls")).to_be_visible()
            await page.evaluate(
                "window.FuraDocsUtils.copyToClipboard = text => window.copied = text"
            )
            await search.fill("fura serve")
            await search.press("Enter")
            await cli.get_by_role("button", name="Alternate port").click()
            await expect(line).to_contain_text("--port 8080")
            await cli.get_by_role("button", name="Configured", exact=True).click()
            await cli.get_by_label("--preview", exact=True).check()
            await expect(line).to_have_text("fura serve --preview")
            await cli.get_by_role("button", name="Copy command").click()
            assert await page.evaluate("window.copied") == "fura serve --preview"
            await cli.get_by_label("--json", exact=True).check()
            await expect(line).to_have_text("fura serve --preview --json")
            await cli.get_by_role("button", name="Reset example").click()
            await expect(line).to_have_text("fura serve")
            await page.goto(url + "#fura-theme")
            children = cli.get_by_role("navigation", name="fura theme subcommands")
            await expect(children).to_contain_text("Validate a site")
            await expect(line).to_have_text("fura theme --help")
            await page.goto(url + "#fura-mcp")
            flags = cli.get_by_placeholder("Filter flags")
            await flags.fill("--workers")
            await expect(cli.locator(".fura-cli-option:visible")).to_have_count(1)
            await flags.press("Enter")
            await expect(cli.get_by_label("--workers", exact=True)).to_be_focused()
            await flags.fill("no-such-option")
            await expect(cli.locator(".fura-cli-heading [role=status]")).to_contain_text("0 /")
            await page.goto(url + "#fura-mcp-workers")
            await expect(cli.get_by_label("--workers", exact=True)).to_be_focused()
            await page.emulate_media(media="print")
            await expect(cli).to_be_hidden()
            await expect(page.locator("#fura-serve")).to_be_visible()
            assert not errors
        finally:
            await browser.close()
