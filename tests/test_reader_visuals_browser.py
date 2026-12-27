"""Reviewed viewport baselines for the packaged reader. See docs/CI.md."""

from __future__ import annotations

import io
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest
from PIL import Image, ImageChops
from playwright.async_api import Page, Route, async_playwright, expect

from furatena.catalog.view_kinds import VIEW_KINDS
from furatena.cli.main import run_command
from tests.reader_visuals import difference
from tests.test_kida_shell_browser import REPO, _launch_chromium

ORIGIN = "https://atlas.test/"
CREATE = "api/rest/atlas-api/createwidget/"
VIEWS = {
    "home": "",
    "portal": "portal/",
    "page": "about/",
    "doc_list": "docs/",
    "doc": "docs/widgets/",
    "collection": "handbook/",
    "changelog": "releases/",
    "api_reference": "api/rest/",
}
STATES = {
    "operation": CREATE,
    "client": CREATE,
    "python-index": "python/",
    "python": "python/atlas/widgets/",
    "cli": "cli/",
    "sections": "docs/widgets/",
    "palette": "docs/widgets/",
    "search": "search/?q=widgets",
    "empty": "search/?q=absentwidget",
    "missing": "404.html",
}
GOLDENS = REPO / "tests/fixtures/reader" / sys.platform
RESULTS = REPO / "browser-results/reader" / sys.platform


@pytest.fixture(scope="module")
def atlas(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Generate all surfaces together so navigation and search see the same routes."""
    root = tmp_path_factory.mktemp("atlas") / "site"
    run_command(["init", str(root), "--starter", "api-portal", "--name", "Atlas"])
    config = root / "config/autodoc.yaml"
    config.write_text(
        config.read_text().replace(
            "enabled: false",
            "enabled: true\n    source_dirs: [src/atlas]\n    output_prefix: python",
        )
    )
    package = root / "src/atlas"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text('"""Atlas SDK."""')
    (package / "widgets.py").write_text(
        '"""Manage your widgets."""\n\n'
        "def find(name: str, *, limit: int = 10) -> list[str]:\n"
        '    """Find widgets by name.\n\n'
        '    Args:\n        name: Widget name.\n        limit: Maximum results.\n    """\n'
        "    return []\n\n"
        'def remove(widget_id: str) -> None:\n    """Delete a widget."""\n'
    )
    with (root / "docs.yaml").open("a") as config_file:
        config_file.write("\ncompose:\n  collection:\n    data: collections.yaml\n")
    (root / "collections.yaml").write_text(
        "handbook:\n  title: Handbook\n  nodes: [docs/get-started, docs/widgets]\n"
    )
    pages = {
        "about": ("About Atlas", "layout: page", "Tools for building widgets."),
        "handbook": ("Handbook", "layout: collection", "Start here."),
        "releases": ("Releases", "layout: changelog", "## Version 1.1\n\nAdded widget filters."),
        "docs/widgets": (
            "Working with widgets",
            "layout: doc",
            "List and filter your workspace widgets.\n\n## Filter by name\n\n"
            '~~~python\n# Return the first three matches\nnames = ["oak", "elm", "ash"]\n'
            "print(names[:3])\n~~~\n\n## Inspect a match\n\n"
            "| Field | Type |\n| --- | --- |\n| Identifier | String |\n| Name | String |",
        ),
    }
    for slug, (title, fields, body) in pages.items():
        (root / f"content/{slug}.md").write_text(f"---\ntitle: {title}\n{fields}\n---\n\n{body}\n")
    cli = REPO / "content/furatena/docs/reference/generated-cli-config.md"
    (root / "content/cli.md").write_text(cli.read_text())
    with pytest.MonkeyPatch.context() as env:
        env.delenv("FURA_PLAYGROUND_URL", raising=False)
        run_command(["--app-root", str(root), "build", "--full", "--workers", "1"])
    return root / "public"


async def _serve_desktop_cli(route: Route) -> None:
    # The deferred script mounts two sticky panels. Chromium can retain their
    # first paint's pixel rounding if the article title is still resizing.
    await route.request.frame.wait_for_function(
        """() => document.readyState !== 'loading'
            && document.querySelector('.fura-hero__title')?.getAnimations().length === 0"""
    )
    await route.fallback()


async def _prepare(page: Page, name: str) -> None:
    if name == "collection":
        await page.locator("#collection-section-2").wait_for()
        assert await page.locator("main h1").count() == 1
        assert await page.locator("h2#get-started").count() == 1
    elif name == "operation":
        path = page.locator(".fura-operation-path")
        await path.wait_for()
        await page.locator("[data-response-example]").first.wait_for()
        await page.evaluate("document.fonts.ready")
        assert await path.evaluate(
            "el => el.offsetHeight <= parseFloat(getComputedStyle(el).lineHeight) + 1"
        ), "Short paths must fit on a single line"
    elif name == "client":
        await page.get_by_role("button", name="Open client").click()
        dialog = page.get_by_role("dialog", name="API client")
        await dialog.locator("[data-body] textarea").fill('{\n  "name": "Oak"\n}')
        await dialog.locator(".fura-http summary").click()
        await dialog.get_by_role("button", name="+ Header").click()
        await dialog.get_by_label("Header name", exact=True).fill("Prefer")
        await dialog.get_by_label("Header value", exact=True).fill("return=minimal")
    elif name == "cli":
        await page.locator(".fura-cli-title").wait_for()
        await expect(page.locator('.fura-cli-nav [aria-current="true"]')).to_have_attribute(
            "aria-label", "fura build"
        )
        await expect(page.locator(".fura-cli-line")).to_have_text(
            "fura build ./public --full --base-path /manual"
        )
    elif name == "palette":
        await page.keyboard.press("Control+k")
        await page.locator("#search-modal-input").fill("widgets")
        await page.locator("#search-modal .search-modal__result-link").first.wait_for()
    elif name == "sections":
        if await page.locator("[data-reader-guide][data-compact]").count():
            await page.get_by_role("button", name="Toggle navigation sidebar").click()
            await page.locator('#docs-sidebar button[popovertarget="reader-sections"]').click()
        else:
            await page.get_by_role("button", name="All sections", exact=True).click()
        await page.locator("#reader-sections").wait_for()
    else:
        selector = {
            "python": ".fura-py-member.is-current",
            "api_reference": ".fura-inspector",
            "search": ".search-page__result-link",
            "empty": ".search-results-empty__title",
        }.get(name, "main")
        await page.locator(selector).first.wait_for()
    await page.mouse.move(0, 0)
    await page.evaluate("document.fonts.ready")
    await page.evaluate("new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
    assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), name


def test_visual_comparison_detects_a_shifted_control() -> None:
    before = Image.new("RGB", (1400, 960), "white")
    before.paste("navy", (200, 100, 360, 132))
    assert difference(before, before.copy()) is None
    assert difference(before, ImageChops.offset(before, 0, 4)) is not None


@pytest.mark.browser
@pytest.mark.browser_smoke
@pytest.mark.browser_responsive
@pytest.mark.browser_full
@pytest.mark.parametrize(("theme", "width", "height"), [("light", 1400, 960), ("dark", 390, 844)])
async def test_reader_views(atlas: Path, theme: str, width: int, height: int) -> None:
    assert set(VIEWS) == {view.kind for view in VIEW_KINDS}

    async def serve(route: Route) -> None:
        url = route.request.url
        path = (atlas / unquote(urlsplit(url).path).lstrip("/")).resolve()
        if path.is_dir():
            path = path / "index.html"
        if url.startswith(ORIGIN) and path.is_relative_to(atlas) and path.is_file():
            await route.fulfill(path=path)
        else:
            await route.abort()

    mismatches = []
    async with async_playwright() as pw:
        browser = await _launch_chromium(pw)
        try:
            for name, slug in {**VIEWS, **STATES}.items():
                page = await browser.new_page(
                    viewport={"width": width, "height": height},
                    color_scheme=theme,
                    locale="en-US",
                    timezone_id="UTC",
                    reduced_motion="reduce",
                    service_workers="block",
                )
                page.set_default_timeout(6000)
                await page.route("**/*", serve)
                if name == "cli" and width == 1400:
                    await page.route("**/reference-cli.js*", _serve_desktop_cli)
                errors = []
                page.on("pageerror", lambda error, sink=errors: sink.append(str(error)))
                response = await page.goto(ORIGIN + slug)
                assert response and response.ok, slug
                await _prepare(page, name)
                png = await page.screenshot(animations="disabled", caret="hide")
                assert not errors, (name, errors)
                await page.close()
                file = f"{name}-{theme}-{width}.png"
                baseline = GOLDENS / file
                if baseline.is_file():
                    with Image.open(baseline) as expected, Image.open(io.BytesIO(png)) as actual:
                        diff = difference(expected, actual)
                    if diff is None:
                        continue
                    (RESULTS / "diff").mkdir(parents=True, exist_ok=True)
                    diff.save(RESULTS / "diff" / file)
                (RESULTS / "actual").mkdir(parents=True, exist_ok=True)
                (RESULTS / "actual" / file).write_bytes(png)
                mismatches.append(file)
        finally:
            await browser.close()
    assert not mismatches, f"Review {RESULTS} for new or changed views: {mismatches}"
