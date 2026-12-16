"""Exercise the packaged reader without the source tree or optional UI assets."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, Route, sync_playwright

pytestmark = [
    pytest.mark.browser,
    pytest.mark.browser_full,
    pytest.mark.browser_responsive,
    pytest.mark.browser_smoke,
]

_BODY = """
:::{cards}
:columns: 2

:::{card} Build Typed Components
:link: /docs/get-started/
:icon: layers
:badge: Core
:description: Defs, slots, scoped state and static call-site validation
:::{/card}

:::{card} Get Started
:link: /docs/get-started/
:icon: book
:description: Install and render your first component
:::{/card}

:::{card} Learn
Plain body text.
:::{/card}

:::{card} More resources
:link: /docs/
:badge: More
:::{/card}
:::{/cards}

:::{cards}
- [Book](/docs/get-started/) {icon=book}
  A compact card.
- [Unknown](/docs/) {icon=missing-reader-icon}
  An unknown icon.
:::{/cards}

::::{tabs}
### From Source

~~~bash
git clone https://example.org/organization/example-manual.git project
~~~
::::{/tabs}

::::{steps}
### Build

~~~bash
make build EXTRA_ARGUMENTS=keep-this-entire-command-readable-on-mobile
~~~
::::{/steps}
"""


@pytest.fixture(scope="module")
def starter(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    work = tmp_path_factory.mktemp("installed-reader")
    repo = Path(__file__).resolve().parents[1]
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in {"PYTHONPATH", "VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT"}
    }

    def run(*cmd: str) -> None:
        subprocess.run(cmd, check=True, cwd=work, env=env)

    # Match the release build, including rebuilding the wheel from the sdist.
    run("uv", "build", str(repo), "--out-dir", str(work))
    (wheel,) = work.glob("furatena-*.whl")
    cli = (
        "uv",
        "run",
        "--isolated",
        "--no-project",
        "--python",
        sys.executable,
        "--with",
        str(wheel),
        "fura",
    )
    run(*cli, "init", "manual", "--name", "Example manual")
    manual = work / "manual"
    (manual / "content/docs/reader.md").write_text(
        "---\ntitle: Reader\n---\n" + _BODY + "\nMore details.\n" * 90
    )
    run(*cli, "--app-root", "manual", "export", "--fresh")
    custom = work / "custom"
    run(*cli, "init", "custom", "--name", "Independent manual")
    for kind in ("skin", "override"):
        run(
            *cli,
            "--app-root",
            "custom",
            "theme",
            "init",
            f"presentation/site-{kind}",
            "--type",
            kind,
        )
    run(*cli, "--app-root", "custom", "theme", "check", "presentation/site-override")
    settings = custom / "docs.yaml"
    default = settings.read_text()
    independent = default.replace(
        "skin: vanilla",
        "skin: site-skin\n  overrides: [site-override]\n  trusted_capabilities: [scripts]",
    )
    guide = custom / "public/docs/get-started/index.html"
    for index, config in enumerate((independent, default, independent)):
        settings.write_text(config)
        run(*cli, "--app-root", "custom", "export", *(["--fresh"] if index == 0 else []))
        html = guide.read_text()
        assert "data-reader-guide" in html
        assert "stories.css" not in html and "/lagoon.js" not in html
        if config == independent:
            assert 'class="docs-guide"' in html
            assert "/docs-presentation/site-override/" in html
            assert 'data-fura-theme-use="site-skin"' in html
        else:
            assert 'class="docs-guide"' in html
            assert "/docs-presentation/site-override/" not in html
    return manual / "public", custom / "public"


@pytest.fixture
def page(starter: tuple[Path, Path], request: pytest.FixtureRequest) -> Iterator[Page]:
    custom = getattr(request, "param", "default") == "custom"
    public = starter[1] if custom else starter[0]

    def serve(route: Route) -> None:
        url = urlsplit(route.request.url)
        path = (public / unquote(url.path).lstrip("/")).resolve()
        if url.netloc != "manual.test" or not path.is_relative_to(public):
            route.abort()
            return
        if path.is_dir():
            path /= "index.html"
        if path.is_file():
            route.fulfill(path=path)
        else:
            route.fulfill(status=404, body="")

    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except PlaywrightError as exc:
            if os.environ.get("CI"):
                raise
            pytest.skip(f"Chromium is unavailable: {exc}")
        tab = browser.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
        tab.route("**/*", serve)
        try:
            tab.goto(
                "https://manual.test/docs/get-started/"
                if custom
                else "https://manual.test/docs/reader/"
            )
            tab.evaluate("document.fonts.ready")
            yield tab
        finally:
            browser.close()


def test_browse_reserves_space_and_returns_focus(page: Page) -> None:
    toggle = page.get_by_role("button", name="Toggle navigation sidebar")
    assert toggle.is_visible()
    assert toggle.evaluate("""el => el.getBoundingClientRect().bottom <=
        document.querySelector('#page-content').getBoundingClientRect().top""")
    toggle.press("Enter")
    assert toggle.get_attribute("aria-expanded") == "true"
    assert page.locator("#docs-sidebar").is_visible()
    page.keyboard.press("Escape")
    assert toggle.evaluate("el => el === document.activeElement")
    assert toggle.get_attribute("aria-expanded") == "false"
    page.evaluate("window.scrollBy(0, 460)")
    assert toggle.evaluate("el => el.getBoundingClientRect().bottom <= 0")


@pytest.mark.parametrize("width", [390, 1280])
def test_card_header_and_description(page: Page, width: int) -> None:
    page.set_viewport_size({"width": width, "height": 900})
    grids = page.locator(".chirp-theme-directive-cards")
    assert grids.count() == 2
    assert grids.nth(1).locator(".icon-book").count() == 1
    assert grids.nth(1).locator(".fura-card__icon").count() == 1
    cards = grids.first.locator(".chirp-theme-directive-card")
    assert cards.count() == 4
    assert cards.locator(".fura-card__icon svg").count() == 2
    assert cards.nth(0).locator(".fura-card__body").count() == 0
    assert cards.nth(2).locator(".fura-card__body").inner_text().strip() == "Plain body text."
    offsets = cards.evaluate_all("""cards => cards.map(card =>
        card.querySelector('.fura-card__title').getBoundingClientRect().top - card.getBoundingClientRect().top)""")
    assert max(offsets) - min(offsets) < 2
    assert cards.first.evaluate("""card => {
        const style = sel => getComputedStyle(card.querySelector(sel));
        const title = style('.fura-card__title'), badge = style('.fura-badge');
        const subtitle = style('.fura-card__description');
        return parseFloat(badge.paddingLeft)>0 && parseFloat(badge.borderLeftWidth)>0 &&
               parseFloat(badge.fontSize)<parseFloat(title.fontSize) &&
               parseFloat(subtitle.fontSize)<parseFloat(title.fontSize) &&
               subtitle.color!==title.color && parseFloat(subtitle.marginBottom)===0;
    }""")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_nested_code_controls_leave_first_line_clear(page: Page) -> None:
    page.evaluate("document.fonts.ready")
    blocks = page.locator(".docs-content .code-block-wrapper:visible")
    assert blocks.count() == 2
    for block in blocks.all():
        layout = block.evaluate("""wrapper => {
            const pre = wrapper.querySelector('pre');
            const code = pre.querySelector('code') || pre;
            const range = document.createRange();
            range.selectNodeContents(code);
            const first = [...range.getClientRects()].find(rect => rect.width > 1);
            const controls = wrapper.querySelector('.code-header-inline');
            const bottom = Math.max(...[...controls.children].map(el => el.getBoundingClientRect().bottom));
            return [first.top, bottom, pre.clientWidth, pre.scrollWidth, getComputedStyle(pre).overflowX];
        }""")
        top, bottom, width, content_width, overflow = layout
        assert top >= bottom, layout
        assert width < content_width and overflow in {"auto", "scroll"}, layout
        button = block.get_by_role("button", name="Copy")
        assert button.is_visible()
        page.evaluate("""() => Object.defineProperty(navigator, 'clipboard', {
            configurable:true, value:{writeText: async text => {window.copied = text}}
        })""")
        button.click()
        page.wait_for_function("window.copied !== undefined", timeout=3000)
        assert page.evaluate("window.copied.trim()") == block.locator("pre").inner_text().strip()
        page.evaluate("delete window.copied")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


@pytest.mark.parametrize("page", ["default", "custom"], indirect=True)
def test_docs_reader_survives_skin_changes(page: Page) -> None:
    page.locator("[data-reader-focus]").wait_for(state="visible", timeout=5000)
    page.locator(".docs-sidebar-toggle").click()
    assert page.locator("#docs-sidebar").evaluate("""el => el.getBoundingClientRect().top >=
        document.querySelector('[data-reader-bar]').getBoundingClientRect().bottom - 1""")
    card = page.locator(".docs-section-card button")
    sheet = page.locator("#reader-sections")
    for width in (390, 1024, 1280):
        page.set_viewport_size({"width": width, "height": 780})
        assert card.is_visible()
        assert not page.locator("#docs-sidebar .chirp-theme-doc-catalog__primary").is_visible()
        assert page.locator("#docs-sidebar .chirp-theme-docs-nav").is_visible()
        assert page.locator("[data-reader-bar] a[href='/']").first.is_visible()
        assert (
            page.locator("[data-reader-bar]")
            .get_by_role("button", name="Open appearance menu")
            .is_visible()
        )
        card.click()
        assert sheet.is_visible()
        assert sheet.locator("a[aria-current]").is_visible()
        assert sheet.locator("a:visible").count() > 1
        page.keyboard.press("Escape")
        assert not sheet.is_visible()
        assert card.evaluate("el => el === document.activeElement")
        if width == 390:
            page.keyboard.press("Escape")
            assert not card.is_visible()


@pytest.mark.parametrize("page", ["default", "custom"], indirect=True)
def test_all_tool_labels_stay_outside_the_scrolling_outline(page: Page) -> None:
    hint = page.locator("[data-reader-tooltip]")
    guide = page.locator("[data-reader-guide]")
    tools = guide.locator("[data-reader-tools] :is(a,button):visible")
    for width, height in ((1440, 900), (1280, 430), (1024, 780), (390, 844)):
        page.set_viewport_size({"width": width, "height": height})
        assert tools.count() == 6
        for tool in tools.all():
            tool.scroll_into_view_if_needed()
            metrics = "g => [g.clientWidth,g.scrollWidth,g.clientHeight,g.scrollHeight]"
            before = guide.evaluate(metrics)
            tool.hover()
            assert hint.inner_text() == tool.get_attribute("aria-label")
            assert hint.evaluate("""el => {
                const r = el.getBoundingClientRect();
                return !el.closest('[data-reader-guide]') && r.left >= 0 && r.top >= 0 &&
                    r.right <= document.documentElement.clientWidth && r.bottom <= innerHeight;
            }""")
            assert guide.evaluate(metrics) == before
            page.keyboard.press("Escape")
            assert not hint.count()
            page.mouse.move(0, 0)
    focus = guide.locator("[data-reader-focus]")
    focus.click()
    page.mouse.move(0, 0)
    focus.hover()
    assert hint.inner_text() == "Show navigation"
    focus.click()
    assert not hint.count()


def test_copy_reports_denial_and_recovery_without_moving_the_code(page: Page) -> None:
    block = page.locator(".docs-content .code-block-wrapper:visible").first
    button = block.locator("[data-fura-copy-code]")
    button.scroll_into_view_if_needed()
    page.evaluate("""() => {
        Object.defineProperty(navigator, 'clipboard', {
            configurable:true, value:{writeText: async () => { throw Error('denied') }}
        });
        document.execCommand = () => false;
    }""")
    geometry = """el => [el.querySelector('button'),el.querySelector('pre')].map(node => {
        const r = node.getBoundingClientRect();
        return [r.x, r.y, r.width, r.height];
    })"""
    button.focus()
    initial = block.evaluate(geometry)
    page.keyboard.press("Enter")
    page.wait_for_selector(".code-copy-button.copy-failed")
    assert button.evaluate("el => el === document.activeElement")
    assert button.inner_text() == "Retry"
    assert "Copy failed" in block.get_by_role("status").inner_text()
    assert block.evaluate(geometry) == initial
    page.evaluate("navigator.clipboard.writeText = async text => { window.copied = text }")
    page.keyboard.press("Enter")
    page.wait_for_selector(".code-copy-button.copied")
    assert button.evaluate("el => el === document.activeElement")
    assert button.inner_text() == "Copied"
    assert block.get_by_role("status").inner_text() == "Code copied"
    assert block.evaluate(geometry) == initial
    assert page.evaluate("window.copied") == block.locator("pre code").text_content()
    page.wait_for_function("() => !document.querySelector('.code-copy-button.copied')")
    assert button.inner_text() == "Copy"
    assert block.evaluate(geometry) == initial
