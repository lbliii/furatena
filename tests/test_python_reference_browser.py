"""Python reference navigation uses installed autodoc, with no first-party symbol feed."""

from pathlib import Path

import pytest
from playwright.async_api import async_playwright, expect

from furatena.catalog.docs_app import DocsApp
from furatena.catalog.runtime import ServeConfig, ServeMode
from tests.test_kida_shell_browser import (
    ORIGIN,
    REPO,
    _launch_chromium,
    _packaged_site,
    _serve_docs,
)


@pytest.mark.browser
@pytest.mark.browser_smoke
@pytest.mark.browser_responsive
@pytest.mark.browser_full
async def test_find_python_symbol_and_follow_its_types(tmp_path: Path) -> None:
    site = _packaged_site(tmp_path)
    module = tmp_path / "src/furatena/catalog/freeze.py"
    module.parent.mkdir(parents=True)
    module.write_text(
        (REPO / "src/furatena/catalog/freeze.py")
        .read_text()
        .replace('on-disk IR."""', 'on-disk IR.\n\nFirst note.\n\nSecond note."""')
    )
    module.with_name("empty.py").write_text('"""Package utilities."""')
    config = tmp_path / "autodoc.yaml"
    config.write_text(
        "autodoc:\n  github_repo: org/project\n  github_branch: trunk\n  python:\n"
        "    output_prefix: library\n    source_dirs: [src/furatena]\n"
    )
    docs = DocsApp.from_paths(
        site,
        repo_root=tmp_path,
        autodoc_config=config,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )
    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(viewport={"width": 1440, "height": 940})
            await page.route("**/*", _serve_docs(docs))
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            await page.goto(ORIGIN + "/library/furatena/catalog/empty/")
            await expect(
                page.get_by_text("Package utilities.", exact=True).filter(visible=True)
            ).to_have_count(1)
            await page.goto(ORIGIN + "/library/")
            await expect(page.locator('[data-reference-layout="python"]')).to_be_visible()
            search = page.locator(".fura-jump input")
            await search.fill("freeze_catalog")
            await search.press("Enter")
            await expect(page).to_have_url(
                ORIGIN + "/library/furatena/catalog/freeze/#furatenacatalogfreezefreeze_catalog"
            )
            # The symbol browser replaces the catalog after the page tools mount.
            # Keep its section switcher reachable without a viewport change.
            await expect(page.locator(".fura-py-browser")).to_be_visible()
            await expect(page.locator("#docs-sidebar")).to_be_hidden()
            await page.get_by_role("button", name="Open page actions").press("Enter")
            sections = page.get_by_role("button", name="All sections", exact=True)
            await sections.press("Enter", timeout=3000)
            await expect(page.locator("#reader-sections")).to_be_visible()
            await page.keyboard.press("Escape")
            await expect(sections).to_be_focused()
            await page.keyboard.press("Escape")
            intro = page.locator(".fura-module-info")
            await intro.locator("summary").click()
            gap = await intro.evaluate(
                """el => {
                    const notes = [...el.querySelectorAll('p')].slice(-2);
                    return notes[1].getBoundingClientRect().top - notes[0].getBoundingClientRect().bottom;
                }"""
            )
            assert 0 < gap < 32
            active = page.locator(".fura-py-member.is-current")
            await expect(
                active.locator(".fura-py-meta + :is(h2,h3,h4) + .fura-py-signature")
            ).to_contain_text("def freeze_catalog(")
            await expect(active.locator(".fura-py-usage pre")).to_contain_text(
                "result = freeze_catalog(options)"
            )
            await expect(active.locator(".fura-py-usage pre")).to_have_attribute("tabindex", "0")
            await expect(active.locator(".fura-py-usage pre code")).to_have_css(
                "white-space", "pre"
            )
            await expect(active.locator(".fura-py-inspect")).to_contain_text("output_dir")
            source = await active.get_by_text("View source", exact=False).get_attribute("href")
            assert source and source.startswith(
                "https://github.com/org/project/blob/trunk/src/furatena/catalog/freeze.py#L"
            )
            await active.locator(".fura-py-fields a").click()
            await expect(active).to_contain_text("Inputs for a catalog freeze")
            await expect(active.locator("tr").filter(has_text="output_dir")).to_contain_text(
                "required"
            )
            await expect(active.locator("tr").filter(has_text="workers")).to_contain_text("None")
            await page.go_back()
            await active.locator(".fura-py-return a").click()
            await expect(active).to_contain_text("page_count")
            await page.reload()
            await expect(active).to_contain_text("page_count")
            await page.set_viewport_size({"width": 375, "height": 812})
            await search.fill("freeze_catalog")
            await search.press("Enter")
            await expect(active).to_contain_text("result = freeze_catalog(options)")
            assert await page.evaluate("document.body.scrollWidth") <= 375
            await page.emulate_media(media="print")
            await expect(page.locator(".fura-py-member:visible")).to_have_count(3)
            assert not errors
        finally:
            await browser.close()
