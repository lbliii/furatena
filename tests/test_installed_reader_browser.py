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
def public(tmp_path_factory: pytest.TempPathFactory) -> Path:
    work = tmp_path_factory.mktemp("installed-reader")
    repo = Path(__file__).resolve().parents[1]
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in {"PYTHONPATH", "VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT"}
    }

    def run(*cmd: str) -> None:
        subprocess.run(cmd, check=True, cwd=work, env=env)

    run("uv", "build", str(repo), "--wheel", "--out-dir", str(work))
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
    return manual / "public"


@pytest.fixture
def page(public: Path) -> Iterator[Page]:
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
            tab.goto("https://manual.test/docs/reader/")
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
    assert grids.nth(1).locator(".chirpui-card__icon").count() == 1
    cards = grids.first.locator(".chirp-theme-directive-card")
    assert cards.count() == 4
    assert cards.locator(".chirpui-card__icon svg").count() == 2
    assert cards.nth(0).locator(".chirpui-card__body").count() == 0
    assert cards.nth(2).locator(".chirpui-card__body").inner_text().strip() == "Plain body text."
    offsets = cards.evaluate_all("""cards => cards.map(card =>
        card.querySelector('.chirpui-card__title').getBoundingClientRect().top - card.getBoundingClientRect().top)""")
    assert max(offsets) - min(offsets) < 2
    assert cards.first.evaluate("""card => {
        const style = sel => getComputedStyle(card.querySelector(sel));
        const title = style('.chirpui-card__title'), badge = style('.chirpui-badge');
        const subtitle = style('.chirpui-text-muted');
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
