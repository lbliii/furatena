"""Exercise the packaged reader without the source tree or optional UI assets."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import unquote, urlencode, urlsplit

import pytest
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, Route, expect, sync_playwright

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
    # Follow the starter's own first edit before checking where search lands.
    lesson = (manual / "content/docs/get-started.md").read_text()
    section = lesson.split("```markdown\n", 1)[1].split("```", 1)[0]
    guide = manual / "content/docs/guides/write-a-guide.md"
    guide.write_text(guide.read_text() + "\n" + section)
    run(*cli, "--app-root", "manual", "build", "--full")
    run(*cli, "evals", "--questions", "manual/questions.json", "--public-dir", "manual/public")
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
        run(*cli, "--app-root", "custom", "build", *(["--full"] if index == 0 else []))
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
    page.locator('[data-reader-guide][data-ready="true"]').wait_for(state="attached", timeout=5000)
    page.locator(".docs-sidebar-toggle").click()
    assert page.locator("#docs-sidebar").evaluate("""el => el.getBoundingClientRect().top >=
        document.querySelector('[data-reader-bar]').getBoundingClientRect().bottom - 1""")
    card = page.locator(".docs-section-card button")
    sheet = page.locator("#reader-sections")
    for width in (390, 1024, 1280):
        page.set_viewport_size({"width": width, "height": 780})
        assert card.is_visible()
        page.wait_for_function(
            """() => [...document.querySelectorAll(".nav-search-trigger")]
                .filter(button => button.getClientRects().length).length === 1""",
            timeout=3000,
        )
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
    page.locator('[data-reader-guide][data-ready="true"]').wait_for(state="attached", timeout=5000)
    tools = page.locator("[data-reader-tools] :is(a,button):visible, [data-reader-focus]:visible")
    for width, height in ((640, 844), (1440, 900), (1280, 430), (1024, 780)):
        page.set_viewport_size({"width": width, "height": height})
        page.wait_for_function(
            "compact => document.querySelector('[data-reader-guide]').hasAttribute('data-compact') === compact",
            arg=width < 1280,
        )
        assert tools.count() == (1 if width >= 1024 else 0)
        more = page.get_by_role("button", name="Open page actions")
        more.press("Enter")
        for name in ("Page formats", "Backlinks", "Agent view"):
            assert page.get_by_role("button", name=name, exact=True).is_visible()
        page.keyboard.press("Escape")
        page.locator('[data-fura-part="page-actions-menu"]').wait_for(state="hidden", timeout=2000)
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
    focus = page.locator("[data-reader-focus]")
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
    assert button.get_attribute("title") == "Retry copying code"
    assert "Copy failed" in block.get_by_role("status").inner_text()
    assert block.evaluate(geometry) == initial
    page.evaluate("navigator.clipboard.writeText = async text => { window.copied = text }")
    page.keyboard.press("Enter")
    page.wait_for_selector(".code-copy-button.copied")
    assert button.evaluate("el => el === document.activeElement")
    assert button.inner_text() == "Copied"
    assert button.get_attribute("title") == "Code copied!"
    assert block.get_by_role("status").inner_text() == "Code copied"
    assert block.evaluate(geometry) == initial
    assert page.evaluate("window.copied") == block.locator("pre code").text_content()
    page.wait_for_function("() => !document.querySelector('.code-copy-button.copied')")
    assert button.inner_text() == "Copy"
    assert button.get_attribute("title") == "Copy code"
    assert block.evaluate(geometry) == initial


@pytest.mark.parametrize("width", [360, 1280])
def test_starter_journey_uses_local_navigation_and_downloads(page: Page, width: int) -> None:
    page.set_viewport_size({"width": width, "height": 780})
    requests: list[str] = []
    page.on("request", lambda request: requests.append(request.url))
    page.goto("https://manual.test/")
    if width < 768:
        page.get_by_role("button", name="Open site menu").click()
        close = page.get_by_role("dialog", name="Site menu").get_by_role(
            "button", name="Close site menu"
        )
        assert close.locator("svg").is_visible()
        close.click()
    page.locator('.docs-home-directory a[href="/docs/guides/"]').click()
    page.locator('h1:text-is("Guides")').wait_for()
    page.locator(".docs-content").get_by_role("link", name="Write a guide").click()
    page.locator('h1:text-is("Write a guide")').wait_for()
    assert page.locator(".page-navigation a[rel=prev]").get_attribute("href") == "/docs/guides/"
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    if width < 1024:
        page.get_by_role("button", name="Toggle navigation sidebar").click()
        page.wait_for_function(
            "document.querySelector('#docs-sidebar').contains(document.activeElement)"
        )
    assert not page.locator(
        '#docs-sidebar .chirp-theme-docs-nav a[href="/docs/reference/"]'
    ).count()
    page.locator("#docs-sidebar .docs-section-card button").click()
    page.locator('#reader-sections > a[href="/docs/reference/"]').click()
    page.locator('h1:text-is("Reference")').wait_for()
    assert not any("/_nav/" in url for url in requests)
    assert page.locator("#docs-sidebar .docs-section-card").count() == 1
    page.evaluate("""() => {
        window.writes = [];
        Object.defineProperty(navigator, "clipboard", {
            configurable: true, value: {writeText: async text => window.writes.push(text)}
        });
    }""")
    copy = page.get_by_role("button", name="Copy URL")
    copy.click()
    page.wait_for_function("window.writes.length === 1")
    assert copy.get_attribute("data-copy-state") == "copied"
    page.get_by_role("button", name="Open page actions").click()
    menu = page.get_by_role("dialog", name="Page actions")
    url = "https://manual.test/docs/reference/"
    assert (
        menu.get_by_role("link", name="Open LLM text").evaluate("el => el.href")
        == url + "index.txt"
    )
    share = menu.get_by_role("link", name="ChatGPT").evaluate("el => el.href")
    assert url + "index.txt" in unquote(share)
    assert not menu.get_by_role("button", name="Copy URL").count()
    menu.get_by_role("button", name="Copy LLM text").click()
    page.wait_for_function("window.writes.length >= 2")
    copied_url, copied_text = page.evaluate("window.writes")
    assert copied_url == url
    assert "# Reference" in copied_text
    assert requests.count(url + "index.txt") == 1


@pytest.mark.parametrize("width", [320, 1280])
def test_starter_lessons_and_edited_heading(page: Page, width: int) -> None:
    page.set_viewport_size({"width": width, "height": 780})
    page.goto("https://manual.test/")
    page.get_by_role("link", name="Explore examples", exact=True).click()
    page.locator("h1:text-is('Examples you can copy')").wait_for()
    live = page.get_by_role("tab", name="Live preview")
    live.press("ArrowRight")
    static = page.get_by_role("tab", name="Static site")
    assert static.evaluate("tab => tab === document.activeElement")
    assert static.get_attribute("aria-selected") == "true"
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    snippets = page.locator('.rosettes[data-language="markdown"] pre')
    assert any(
        "```sh" in snippet and "::::{/tabs}" in snippet for snippet in snippets.all_text_contents()
    )

    page.goto("https://manual.test/")
    page.get_by_role("link", name="Edit a guide", exact=True).click()
    page.locator("h1:text-is('Get started')").wait_for()
    page.locator(".docs-content").get_by_role("link", name="Check a guide").click()
    page.locator("h1:text-is('Check a guide')").wait_for()
    page.locator(".docs-content").get_by_role("link", name="make this site yours").click()
    page.locator("h1:text-is('Make it yours')").wait_for()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    for query, anchor in [
        ("Add a checkpoint", "add-a-checkpoint"),
        ("checkpoint", "add-a-checkpoint"),
        ("Count the steps", "count-the-steps"),
    ]:
        page.goto("https://manual.test/search/?" + urlencode({"q": query}))
        page.locator("#search-results-panel .search-page__result-link").first.click()
        page.locator(f"h2#{anchor}").wait_for(state="visible", timeout=5000)
        assert page.url == f"https://manual.test/docs/guides/write-a-guide/#{anchor}"


def test_starter_search_uses_a_description_for_title_matches(page: Page) -> None:
    page.goto("https://manual.test/")
    page.get_by_role("button", name="Search documentation").click()
    page.locator("#search-modal input[type=search]").fill("Guides")
    result = page.locator('#search-modal .search-modal__result-link[href^="/docs/guides/"]').first
    result.wait_for()
    title = result.locator(".search-modal__result-title").inner_text()
    assert title == "Guides"
    assert result.locator(".search-modal__result-snippet").inner_text() != title
    result.click()
    page.locator('h1:text-is("Guides")').wait_for()
    assert not page.locator("#search-modal").is_visible()


def test_large_static_search_keeps_all_matches_reachable_by_keyboard(page: Page) -> None:
    entries = [{"title": f"Example {n:02d}", "url": f"/docs/example-{n}/"} for n in range(65)]
    page.route("**/search.json*", lambda route: route.fulfill(json={"entries": entries}))
    page.goto("https://manual.test/search/?q=example")
    rows = page.locator("#search-results-panel .search-page__result-link")
    more = page.get_by_role("button", name="Show more results")
    more.wait_for(timeout=5000)
    assert rows.count() == 30
    assert len(page.workers) == 1
    assert "/docs-theme/local/js/fura-static-search.js?v=" in page.workers[0].url
    assert page.evaluate(
        "performance.getEntriesByType('resource').every(r => !r.name.includes('/search.json'))"
    )
    for start in (30, 60):
        more.press("Enter")
        page.wait_for_function(
            "i => document.querySelectorAll('.search-page__result-link')[i] === document.activeElement",
            arg=start,
        )
    assert not more.count()
    assert rows.all_text_contents() == [entry["title"] for entry in entries]
    page.locator("#search-page-input").fill("example 64")
    panel = page.locator("#search-results-panel")
    assert panel.evaluate("el => el.inert")
    page.wait_for_function(
        """document.querySelector('.search-page__result-link').textContent === 'Example 64'"""
    )
    assert not panel.evaluate("el => el.inert")
    assert rows.count() == 30


def test_phone_tools_keep_labeled_actions_with_keyboard_recovery(page: Page) -> None:
    page.set_viewport_size({"width": 320, "height": 780})
    more = page.get_by_role("button", name="Open page actions", exact=True)
    page.locator("[data-reader-guide][data-compact]").wait_for(state="attached", timeout=4000)
    assert not page.locator("[data-reader-toggle]").is_visible()
    assert not page.locator(".docs-tools").is_visible()
    assert not page.locator("[data-reader-studio]").count()
    assert not page.locator("[data-fura-author-open-workflow-link]").count()
    assert page.locator("[data-action='copy-url']").is_visible()
    formats = page.get_by_role("button", name="Page formats")
    assert not formats.is_visible()
    more.press("Enter")
    assert formats.is_visible()
    assert page.get_by_role("link", name="Your spaces").is_visible()
    assert not page.get_by_role("button", name="All sections").count()
    assert not page.locator("[data-reader-tooltip]").count()
    for name in ("Page formats", "Backlinks", "Agent view"):
        button = page.get_by_role("button", name=name, exact=True)
        assert button.locator("span").is_visible()
        button.click()
        assert page.locator("[data-reader-sheet]:popover-open").count() == 1
        page.keyboard.press("Escape")
        assert button.evaluate("el => el === document.activeElement")
    page.keyboard.press("Escape")
    formats.wait_for(state="hidden", timeout=2000)
    assert more.evaluate("el => el === document.activeElement")
    assert page.locator("[data-reader-focus]").is_hidden()
    assert more.is_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_static_search_suggestions_use_the_current_catalog(page: Page) -> None:
    page.set_viewport_size({"width": 1400, "height": 820})
    page.goto("https://manual.test/search/")
    examples = page.locator(".search-discovery__pill")
    assert "Get started" in examples.all_text_contents()
    assert "streaming" not in examples.all_text_contents()
    examples.filter(has_text="Get started").first.click()
    page.locator(".search-page__result-link").first.wait_for(timeout=5000)
    assert page.locator("#search-page-input").input_value() == "Get started"


@pytest.mark.parametrize("workers", [True, False])
def test_reader_questions_reach_the_answer(page: Page, workers: bool) -> None:
    """Replay the public questions against competing passages or full exported indexes."""
    fixtures = Path(__file__).parent / "fixtures"
    cases = json.loads((fixtures / "reader-questions.json").read_text())
    inventory = fixtures.parents[1] / "config/pilots/active-stack/sites.json"
    assert set(cases) == set(json.loads(inventory.read_text())["sites"]) | {"furatena"}
    if not workers:
        page.add_init_script("window.Worker = undefined")

    # Each navigation gets its own worker/index, just like a new library site.
    def serve(route: Route) -> None:
        route.fulfill(body=payload, content_type="application/json")

    page.route("**/search.json*", serve)
    root = os.environ.get("FURA_READER_INDEX_ROOT")
    for site, case in cases.items():
        if root:
            payload = (Path(root) / site / "search.json").read_bytes()
        else:
            payload = json.dumps({"entries": case["entries"]}).encode()

        question = case["question"]
        page.goto("https://manual.test/search/?" + urlencode({"q": question}))
        first = page.locator("#search-results-panel .search-page__result-link").first
        assert first.get_attribute("href") == case["destination"], site
        for query in (question, case["rephrased"]):
            suggested = page.evaluate(
                """async q => (await FuraStaticSearch.suggest(q)).querySelector('a')?.getAttribute('href')""",
                query,
            )
            assert suggested == case["destination"], (site, query)


@pytest.mark.parametrize("workers", [True, False])
def test_page_navigation_beats_incidental_headings(page: Page, workers: bool) -> None:
    """The first suggestion and full result must agree, including the fragment."""
    entries = [
        {
            "title": "Package an app for the desktop",
            "url": "/pkg/docs/desktop/",
            "sections": [{"heading": "Install", "anchor": "install", "body": "Install the app."}],
        },
        {"title": "Pipeline", "url": "/pkg/docs/pipeline/"},
        {"title": "pkg.cli", "url": "/pkg/api/pkg/cli/"},
        {"title": "Package CLI commands", "url": "/pkg/docs/reference/cli/"},
        {
            "title": "Build an install wizard",
            "url": "/pkg/docs/tutorial/wizard/",
            "sections": [{"heading": "Build the wizard", "anchor": "build", "body": ""}],
        },
        {"title": "Create a page", "url": "/pkg/docs/get-started/"},
        {"title": "Run a small example", "url": "/pkg/docs/get-started/quickstart/"},
        {
            "title": "Install bengal-pkg with Python",
            "url": "https://production.test/pkg/docs/get-started/installation/",
            "sections": [
                {"heading": "Install", "anchor": "install", "body": "pip install bengal-pkg"},
                {"heading": "Verify", "anchor": "verify", "body": "Check the installed version."},
            ],
        },
    ]
    if not workers:
        page.add_init_script("window.Worker = undefined")
    page.route("**/search.json*", lambda route: route.fulfill(json={"entries": entries}))
    guide = "/pkg/docs/get-started/installation/"
    for query, destination in (
        ("install", guide),
        ("installation", guide),
        ("pkg install", guide),
        ("How do I install pkg?", guide),
        ("pip install bengal-pkg", guide),
        ("pip", guide + "#install"),
        ("verify installation", guide + "#verify"),
        ("getting started", "/pkg/docs/get-started/"),
        ("quick start", "/pkg/docs/get-started/quickstart/"),
        ("CLI", "/pkg/docs/reference/cli/"),
        ("pkg.cli", "/pkg/api/pkg/cli/"),
        ("install wizard", "/pkg/docs/tutorial/wizard/"),
    ):
        page.goto("https://manual.test/search/?" + urlencode({"q": query}))
        first = page.locator("#search-results-panel .search-page__result-link").first
        assert first.get_attribute("href") == destination, query
        suggested = page.evaluate(
            """async q => (await FuraStaticSearch.suggest(q)).querySelector('a')?.getAttribute('href')""",
            query,
        )
        assert suggested == destination, query


@pytest.mark.parametrize("workers", [True, False])
def test_heading_beats_repeated_body_mentions(page: Page, workers: bool) -> None:
    entries = [
        {
            "title": "Formatter API",
            "url": "/api/",
            "lang": "en",
            "sections": [
                {"heading": f"Method {i}", "anchor": f"m{i}", "body": "Verify the input."}
                for i in range(15)
            ],
        },
        {
            "title": "Installation",
            "url": "/install/",
            "lang": "en",
            "sections": [{"heading": "Verify Installation", "anchor": "verify", "body": ""}],
        },
    ]
    page.route("**/search.json*", lambda route: route.fulfill(json={"entries": entries}))
    if not workers:
        page.add_init_script("window.Worker = undefined")
    page.goto("https://manual.test/search/?q=verify")
    results = page.locator("#search-results-panel .search-page__result-link")
    results.nth(1).wait_for()
    assert results.first.get_attribute("href") == "/install/#verify"
    assert results.nth(1).get_attribute("href") == "/api/#m0"
    assert len(page.workers) == int(workers)


@pytest.mark.parametrize("page", ["default", "custom"], indirect=True)
def test_search_hits_keep_context_below_title_and_preview_separate(page: Page) -> None:
    """Keep title width stable like the reader's command rows, even on a narrow phone."""
    entry = {
        "title": "Build an Install Wizard",
        "section": "applied-tutorials",
        "lang": "en",
        "url": "/docs/applied-tutorials/forms/wizard/",
        "description": "Install a multi-screen wizard with forms, validation and side effects. "
        * 3,
    }
    page.route("**/search.json*", lambda route: route.fulfill(json={"entries": [entry]}))
    page.set_viewport_size({"width": 320, "height": 640})
    page.reload()
    page.keyboard.press("Control+k")
    field = page.locator("#search-modal").get_by_role("combobox")
    field.fill("install")
    for compact in (True, False):
        if not compact:
            page.goto("https://manual.test/search/?q=install")
        row = page.locator(
            "#search-modal .search-modal__result"
            if compact
            else "#search-results-panel .search-page__result-item"
        ).first
        title = row.locator(".search-modal__result-title")
        badge = row.locator(".search-modal__result-badge")
        eye = row.locator("[data-search-preview]")
        expect(title).to_have_text(entry["title"])
        expect(badge).to_have_text("applied tutorials")
        expect(eye).to_have_accessible_name("Preview · " + entry["title"])
        t, b, e = title.bounding_box(), badge.bounding_box(), eye.bounding_box()
        assert t and b and e
        assert b["y"] >= t["y"] + t["height"] - 1
        assert e["width"] >= 40 and e["height"] >= 40
        assert t["x"] + t["width"] <= e["x"]
        assert row.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        detail = row.locator(".search-modal__result-detail")
        lines = detail.evaluate(
            "el => el.clientHeight / parseFloat(getComputedStyle(el).lineHeight)"
        )
        if compact:
            assert 1.9 < lines < 2.1
            expect(row.locator(".fura-suggestion-path")).to_have_text("forms")
            expect(field).to_be_focused()
            field.press("Alt+p")
            expect(eye).to_have_attribute("aria-expanded", "true")
            eye.click()
            expect(eye).to_have_attribute("aria-expanded", "false")
        else:
            assert lines > 2


@pytest.mark.parametrize("workers", [True, False])
def test_mobile_search_prefers_a_title_word_to_repeated_api_substrings(
    page: Page, workers: bool
) -> None:
    entries = [
        {
            "title": "project.really_long_package_name_for_deployment.targets",
            "url": "/api/",
            "lang": "en",
            "section": "api",
            "sections": [
                {"heading": f"project.target_{i}", "anchor": f"t{i}", "body": "target"}
                for i in range(30)
            ],
        },
        {
            "title": "Get Started",
            "url": "/docs/get-started/",
            "lang": "en",
            "section": "get-started",
            "sections": [{"heading": "Prerequisites", "anchor": "req", "body": "Get ready"}],
        },
    ]
    page.route("**/search.json*", lambda route: route.fulfill(json={"entries": entries}))
    if not workers:
        page.add_init_script("window.Worker = undefined")
    page.set_viewport_size({"width": 320, "height": 720})
    page.goto("https://manual.test/docs/reader/")
    page.keyboard.press("Control+k")
    page.locator("#search-modal").get_by_role("combobox").fill("get")
    results = page.locator("#search-modal [role=option]")
    results.nth(1).wait_for()
    assert results.first.get_attribute("href") == "/docs/get-started/"
    assert results.nth(1).get_attribute("href") == "/api/#t0"
    assert not results.first.locator(".search-modal__result-badge").count()
    title = results.nth(1).locator(".search-modal__result-title")
    assert title.text_content() == entries[0]["title"]
    assert title.locator("wbr").count()
    badge = results.nth(1).locator(".search-modal__result-badge")
    assert badge.evaluate("""el => {
        const range = document.createRange();
        range.selectNodeContents(el);
        return range.getClientRects().length === 1 && el.scrollWidth <= el.clientWidth + 1;
    }""")
    assert len(page.workers) == int(workers)


@pytest.mark.parametrize("workers", [True, False])
def test_search_worker_reuses_index_and_recovers_from_failure(page: Page, workers: bool) -> None:
    attempts = []
    entries = [
        {
            "title": "Reference",
            "url": "/reference/",
            "lang": "en",
            "sections": [{"heading": "サービス", "body": "サービス"}] * 10,
        },
        {"title": "サービス", "url": "/ja/service/", "lang": "ja"},
    ]

    def serve_index(route: Route) -> None:
        attempts.append(route.request.url)
        if len(attempts) == 1:
            route.fulfill(status=503)
        else:
            route.fulfill(json={"entries": entries})

    page.route("**/search.json*", serve_index)
    if not workers:
        page.add_init_script("window.Worker = undefined")
    page.goto("https://manual.test/search/?q=test")
    page.locator("#search-results-panel").get_by_text(
        "load the search index", exact=False
    ).wait_for()
    page.locator("#search-page-input").fill("サービス")
    first = page.locator("#search-results-panel .search-page__result-link").first
    first.wait_for()
    assert first.get_attribute("href") == "/ja/service/"
    assert (
        page.evaluate(
            """async () => (await FuraStaticSearch.suggest('Reference')).querySelector('a').pathname"""
        )
        == "/reference/"
    )
    assert len(attempts) == 2
    assert len(page.workers) == int(workers)


@pytest.mark.parametrize("missing", [False, True])
def test_compact_search_loads_body_matches_only_on_demand(
    page: Page, tmp_path: Path, missing: bool
) -> None:
    from furatena.catalog.static_export import _write_reader_index

    records = [
        {
            "title": f"Pod {i}",
            "url": f"/manual/pod-{i}/",
            "lang": "en",
            "section": "api",
            "tags": ["api"],
            "provenance": {"path": "not-for-suggestions.md"},
            "sections": [{"heading": "Status", "anchor": "status", "body": "ready"}],
        }
        for i in range(260)
    ]
    records[-1]["sections"] = [
        {"heading": "Mounted secrets", "anchor": "details", "body": "稀有例子"}
    ]
    payload = json.dumps({"entries": records})
    (tmp_path / "search.json").write_text(payload)
    _write_reader_index(tmp_path)
    requests = []

    def serve(route: Route) -> None:
        name = urlsplit(route.request.url).path.removeprefix("/manual/")
        requests.append(name)
        if missing and name != "_search/v1.bin":
            route.fulfill(status=404)
        else:
            route.fulfill(path=tmp_path / name)

    page.route("**/manual/_search/*", serve)
    page.route(
        "**/search.json*",
        lambda route: (
            requests.append("search.json"),
            route.fulfill(body=payload, content_type="application/json"),
        ),
    )
    page.add_init_script("""Object.defineProperty(window, 'FURA_STATIC', {
        set(config) { this.config = {...config, readerIndex:'/manual/_search/v1.bin'} },
        get() { return this.config }
    })""")
    page.goto("https://manual.test/")

    def first(query: str) -> str:
        return page.evaluate(
            """async query =>
            (await FuraStaticSearch.suggest(query)).querySelector('a').getAttribute('href')""",
            query,
        )

    assert first("Pod") == "/manual/pod-0/"
    assert first("Pod 12") == "/manual/pod-12/"
    assert requests == ["_search/v1.bin"]
    assert first("Mounted secrets") == "/manual/pod-259/#details"
    assert len(requests) == (3 if missing else 2)
    assert first("稀有例子") == "/manual/pod-259/#details"
    assert ("search.json" in requests) is missing
    assert len(requests) == (3 if missing else 4)
    before = requests.copy()
    assert first("稀有例子") == "/manual/pod-259/#details"
    assert requests == before


@pytest.mark.parametrize("workers", [True, False])
def test_static_answer_uses_only_the_requested_edition(page: Page, workers: bool) -> None:
    if not workers:
        page.add_init_script("window.Worker = undefined")

    entries = [
        {
            "url": f"/{edition}/guide/",
            "title": "Guide",
            "edition": edition,
            "sections": [
                {
                    "heading": "Start the server",
                    "anchor": "start",
                    "body": f"Run {edition} locally.",
                }
            ],
        }
        for edition in ("stable", "old")
    ]
    page.route(
        "**/search.json*",
        lambda route: route.fulfill(json={"entries": entries}),
    )
    page.goto("https://manual.test/search/?q=How+do+I+start+the+server%3F&channel=stable")
    citation = page.locator("#search-results-panel .search-answer")
    assert citation.get_attribute("href") == "/stable/guide/#start"
    assert "Run stable locally." in citation.text_content()
    assert not page.locator('#search-results-panel a[href*="/old/"]').count()
    page.goto("https://manual.test/docs/reader/?channel=stable")
    page.keyboard.press("Control+k")
    field = page.locator("#search-modal-input")
    field.fill("How do I start the server?")
    assert (
        page.locator("#search-modal .search-answer").get_attribute("href") == "/stable/guide/#start"
    )
    field.fill("How do I start the underwater server?")
    page.locator("#search-modal .search-answer-gap").wait_for()
    assert not page.locator("#search-modal .search-answer, [data-search-gap]").count()
