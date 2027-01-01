"""Reader parity on a real starter export, including the Markdown downloads."""

from __future__ import annotations

import asyncio
import json
import os
import re
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal
from urllib.parse import unquote, urlsplit

import pytest
from playwright.sync_api import Browser, Locator, Page, Route, expect, sync_playwright
from playwright.sync_api import Error as PlaywrightError

from furatena.catalog.docs_app import DocsApp
from furatena.catalog.mcp import FuraMCPServer
from furatena.catalog.runtime import ServeConfig, ServeMode
from furatena.cli.main import run_command

_WELCOME = "Welcome to the release guide."
_ORIGIN = "https://manual.test"


def _cards(columns: str) -> str:
    items = "\n".join(
        f":::{{card}} {title}\n:link: /docs/get-started/\n:::{{/card}}"
        for title in ("Install", "Configure", "Publish")
    )
    return f":::{{cards}}\n:columns: {columns}\n:gap: medium\n\n{items}\n:::{{/cards}}"


@pytest.fixture(scope="module")
def manual(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("reader") / "manual"
    run_command(["init", str(root), "--name", "Example manual"])
    home = root / "content/_index.md"
    home.write_text(home.read_text() + f"\n{_WELCOME}\n")
    docs = root / "content/docs"
    for slug, title, body in (
        (
            "get-started",
            "Installation",
            "# Installation\n\nInstall the package.\n\n## Installation",
        ),
        (
            "callouts",
            "Reader hints",
            "## Testing\n\n"
            + "Context. " * 100
            + "\n\n:::{tip} Zircon boundary\nKeep the existing pin.\n:::\n",
        ),
        ("partial", "Zircon introduction", "## Zircon\n\n[Install](/docs/get-started/)"),
        ("module", "guide.api", "# `guide.api`\n\n## Usage"),
        ("comment", "Guide", "<!-- markdownlint-disable MD025 -->\n\n# Guide"),
        ("different", "Reference", "# Read the API\n\n## Details"),
        ("later", "Notes", "Read this first.\n\n# Notes"),
        (
            "samples",
            "Examples",
            ":::{tab-set}\n:::{tab-item} First\n\nOne\n:::{/tab-item}\n"
            ":::{tab-item} Second\n\nTwo\n:::{/tab-item}\n:::{/tab-set}\n",
        ),
        (
            "examples",
            "Command samples",
            "## Running\n\n"
            "::::{cards}\n:::{card} Tourmaline\n:description: Quicksilver loader\n:link: /docs/get-started/\n"
            "Check required packages.\n:::{/card}\n::::{/cards}\n\n"
            "::::{tabs}\n:::{tab-item} Tungsten\n~~~bash\nrun frobnicate\n~~~\n"
            ":::{/tab-item}\n::::{/tabs}\n",
        ),
        ("choices", "Choices", _cards("1-2-3")),
        ("fixed", "Fixed", _cards("3")),
        ("pair", "Pair", _cards("1-2")),
        ("literal", "Literal", "~~~md\n# Literal\n~~~"),
        ("guides/_index", "Guides", ":::{child-cards}\n:columns: 1-2-3\n:::{/child-cards}"),
        ("guides/one", "First guide", "First steps."),
        (
            "guides/ink",
            "Ink",
            "Use `print`.\n\n~~~python\nfrom example import greet\ngreet('hello')\n~~~\n\n"
            "| Example | Value |\n| --- | --- |\n| Ink | Paper |",
        ),
        (
            "guides/play",
            "Play",
            "~~~javascript\nconsole.log([1, 2].map(n => n * 3).join(','))\n~~~\n\n"
            '~~~python\nprint(sum(range(5)))\n~~~\n\n~~~json\n{"example":true}\n~~~',
        ),
        (
            "guides/handlers",
            "Handler examples",
            '~~~python\nreturn "Hello"\n~~~\n\n'
            "~~~py\nfrom chirp import App\nprint(App())\n~~~\n\n"
            "~~~python\nprint(response.status)\n~~~\n\n"
            "~~~python\ndef hello():\n    return 42\n~~~\n\n"
            "~~~js\nconsole.log(window.location)\n~~~\n\n"
            "~~~python\ndef hello():\n    return 42\n\nprint(hello())\n~~~",
        ),
        ("guides/two", "Second guide", "Second steps."),
        ("stack/_index", "Resources", ":::{child-cards}\n:columns: 1\n:::{/child-cards}"),
        ("stack/first", "Introduction", "Start here."),
        ("tutorials/_index", "Tutorials", "# Write a plugin\n\n## Setup\n\nInstall it."),
        ("tutorials/part-one", "Part one", "Create your plugin."),
        ("stack/second", "Next", "Keep reading."),
        ("operations/_index", "Quality and Operations", "Operations guide."),
        (
            "pipeline",
            "Pipeline",
            "~~~mermaid\nflowchart LR\n"
            "A[Template Source] --> B[Lexer] --> C[Parser] --> D[Kida AST] --> "
            "E[Compiler] --> F[Python AST] --> G[Output]\n~~~",
        ),
    ):
        path = docs / f"{slug}.md"
        path.parent.mkdir(exist_ok=True)
        path.write_text(f"---\ntitle: {title}\n---\n\n{body}\n")
    result = run_command(
        [
            "--app-root",
            str(root),
            "build",
            "--full",
            "--base-path",
            "/manual",
            "--base-url",
            _ORIGIN + "/manual",
        ]
    )
    assert result is None or result.ok, result
    return root


@pytest.fixture(scope="module")
def browser(manual: Path) -> Iterator[Browser]:
    with sync_playwright() as pw:
        try:
            chromium = pw.chromium.launch()
        except PlaywrightError as exc:
            if os.environ.get("CI"):
                raise
            pytest.skip(f"Chromium is unavailable: {exc}")
        try:
            yield chromium
        finally:
            chromium.close()


@pytest.fixture
def page(manual: Path, browser: Browser) -> Iterator[Page]:
    tab = browser.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    _serve_export(tab, manual / "public")
    try:
        yield tab
    finally:
        tab.close()


def _serve_export(tab: Page, public: Path) -> None:
    def serve(route: Route) -> None:
        url = urlsplit(route.request.url)
        path = (public / unquote(url.path).removeprefix("/manual/")).resolve()
        if url.netloc != "manual.test" or not path.is_relative_to(public):
            route.abort()
            return
        if path.is_dir():
            path /= "index.html"
        if path.is_file():
            route.fulfill(path=path)
        else:
            route.fulfill(status=404, body="")

    tab.route("**/*", serve)


def _visit(page: Page, slug: str = "") -> None:
    response = page.goto(f"{_ORIGIN}/manual/{slug}")
    assert response and response.ok


@pytest.mark.browser
@pytest.mark.browser_responsive
@pytest.mark.browser_full
@pytest.mark.browser_smoke
def test_starter_shows_authored_home_copy(manual: Path, page: Page) -> None:
    _visit(page)
    for filename in ("index.md", "index.txt"):
        text = (manual / "public" / filename).read_text()
        assert text.count(_WELCOME) == 1
        assert text.splitlines().count("# Welcome to Example manual") == 1
    assert page.locator("#main h1:visible").all_inner_texts() == ["Welcome to Example manual"]
    assert page.locator("#welcome-to-example-manual").is_visible()
    assert page.locator("#main :is(h1, h2)").first.inner_text() == "Welcome to Example manual"
    expect(page.locator(".docs-atlas")).to_be_hidden()
    page.set_viewport_size({"width": 1280, "height": 800})
    expect(page.locator(".docs-atlas")).to_be_visible()
    assert _WELCOME in page.locator(".chirp-theme-home__hero-copy").inner_text()
    assert page.locator("#main").inner_text().count(_WELCOME) == 1


@pytest.mark.parametrize(
    "filename", ["get-started/index.md", "get-started.md", "get-started/index.txt"]
)
def test_agent_copy_has_one_leading_title(manual: Path, filename: str) -> None:
    body = (manual / "public/docs" / filename).read_text()
    assert "## Installation" in body
    assert len(re.findall(r"^# Installation$", body, re.MULTILINE)) == 1


@pytest.mark.browser
@pytest.mark.browser_responsive
@pytest.mark.browser_full
def test_section_label_does_not_duplicate_authored_heading(page: Page) -> None:
    _visit(page, "docs/tutorials/#write-a-plugin")
    assert page.locator("#main h1:visible").all_inner_texts() == ["Write a plugin"]
    assert page.locator(".fura-hero__title#write-a-plugin").is_visible()
    assert page.locator("#write-a-plugin").count() == 1
    assert page.locator("article h2#setup").is_visible()


@pytest.mark.browser
@pytest.mark.browser_responsive
@pytest.mark.browser_full
def test_redundant_title_keeps_inbound_fragment_and_subheading(page: Page) -> None:
    _visit(page, "docs/get-started/#installation")
    assert page.locator("#installation").count() == 1
    assert page.locator(".fura-hero__title#installation").is_visible()
    assert page.locator("article h2").all_inner_texts() == ["Installation"]
    assert page.locator("#main h1:visible").all_inner_texts() == ["Installation"]


@pytest.mark.parametrize(("slug", "anchor"), [("module", "guideapi"), ("comment", "guide")])
def test_export_promotes_only_the_leading_rendered_title(
    manual: Path, slug: str, anchor: str
) -> None:
    html = (manual / f"public/docs/{slug}/index.html").read_text()
    assert html.count("<h1") == 1
    assert f'<h1 data-fura-part="article-title" class="fura-hero__title" id="{anchor}">' in html


@pytest.mark.browser
@pytest.mark.browser_responsive
@pytest.mark.browser_full
@pytest.mark.parametrize(("width", "column", "heading"), [(1440, 690, 34), (390, 351, 29)])
def test_docs_reader_geometry_and_palette(
    page: Page, width: int, column: int, heading: int
) -> None:
    page.set_viewport_size({"width": width, "height": 740})
    page.emulate_media(color_scheme="dark")
    _visit(page, "docs/get-started/")
    title = page.locator(".fura-hero__title")
    content = page.locator(".docs-content")
    for element in (title, content):
        box = element.bounding_box()
        assert box and round(box["width"]) == column
    assert title.evaluate("e => getComputedStyle(e).fontSize") == f"{heading}px"
    assert content.evaluate("e => getComputedStyle(e).fontSize") == "15px"
    assert title.evaluate("""e =>
        Math.abs(e.getBoundingClientRect().left -
            document.querySelector('.docs-content').getBoundingClientRect().left) < 1""")
    link = page.locator(".docs-footer a").first
    menu = page.locator(".chirp-theme-page-actions__menu")
    page.get_by_role("button", name="Open page actions").click()
    assert menu.is_visible()
    assert menu.evaluate("""e => {
        const r = e.getBoundingClientRect();
        return r.left >= 0 && r.top >= 0 && r.right <= innerWidth && r.bottom <= innerHeight;
    }""")
    for scheme, paper, ink, accent in (
        ("dark", "rgb(16, 22, 34)", "rgb(238, 243, 255)", "rgb(148, 181, 255)"),
        ("light", "rgb(255, 255, 255)", "rgb(20, 33, 59)", "rgb(36, 84, 204)"),
    ):
        page.emulate_media(color_scheme=scheme)
        expect(menu).to_have_css("background-color", paper)
        expect(menu.locator(".chirp-theme-page-actions__item").first).to_have_css("color", ink)
        expect(link).to_have_css("color", accent)

    # An adopter can independently change the palette and column dimensions.
    page.evaluate("""() => {
        const style = document.body.style;
        style.setProperty('--accent', '#7e1742');
        style.setProperty('--paper', '#fff9fa');
        style.setProperty('--reader-width', '80%');
    }""")
    expect(menu).to_have_css("background-color", "rgb(255, 249, 250)")
    expect(link).to_have_css("color", "rgb(126, 23, 66)")
    assert page.locator(".chirp-theme-docs-layout").evaluate(
        "e => Math.abs(e.getBoundingClientRect().width - 0.8 * innerWidth) < 1"
    )


@pytest.mark.browser
@pytest.mark.browser_responsive
@pytest.mark.browser_full
@pytest.mark.parametrize(("slug", "heading"), [("different", "Read the API"), ("later", "Notes")])
def test_intentional_body_heading_survives(
    manual: Path, page: Page, slug: str, heading: str
) -> None:
    _visit(page, f"docs/{slug}/")
    assert page.locator("article h1:visible").all_inner_texts() == [heading]
    md = (manual / f"public/docs/{slug}/index.md").read_text()
    assert md.splitlines().count(f"# {heading}") == (2 if slug == "later" else 1)


@pytest.mark.browser
@pytest.mark.browser_responsive
@pytest.mark.browser_full
@pytest.mark.parametrize(
    ("slug", "columns", "expected"),
    [
        ("choices", "1-2-3", [1, 2, 3]),
        ("pair", "1-2", [1, 2, 2]),
        ("guides", "1-2-3", [1, 2, 3]),
        ("stack", "1", [1, 1, 1]),
    ],
)
def test_responsive_grid(page: Page, slug: str, columns: str, expected: list[int]) -> None:
    _visit(page, "docs/fixed/")
    assert page.locator(".chirp-theme-directive-cards").first.get_attribute("data-fura-cols") == "3"
    _visit(page, f"docs/{slug}/")
    grid = page.locator(".chirp-theme-directive-cards").first
    assert grid.is_visible()
    assert grid.locator(":scope > *").count() >= max(expected)
    counts = []
    for width in (390, 768, 1220):
        page.set_viewport_size({"width": width, "height": 844})
        counts.append(
            grid.evaluate("g => getComputedStyle(g).gridTemplateColumns.split(' ').length")
        )
    assert counts == expected
    assert grid.get_attribute("data-fura-cols") == columns


@pytest.mark.browser
@pytest.mark.browser_responsive
@pytest.mark.browser_full
@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_flowchart_paint_under_live_style_policy(
    manual: Path, page: Page, scheme: Literal["light", "dark"]
) -> None:
    # The live shell requires a nonce. Mermaid's SVG stylesheet has none.
    page.route(
        "**/docs/pipeline/",
        lambda route: route.fulfill(
            path=manual / "public/docs/pipeline/index.html",
            headers={"Content-Security-Policy": "style-src 'self' 'nonce-dGVzdA=='"},
        ),
    )
    page.emulate_media(color_scheme=scheme)
    _visit(page, "docs/pipeline/")
    diagram = page.locator(".mermaid[data-fura-mermaid-done] svg")
    diagram.wait_for(state="visible")
    edges = diagram.locator("path.flowchart-link")
    assert edges.count() == 6
    assert edges.evaluate_all("""paths => paths.every(path => {
        const style = getComputedStyle(path);
        return style.fill === 'none' && style.stroke !== 'none';
    })""")
    assert diagram.locator(".marker path").first.evaluate(
        "arrow => getComputedStyle(arrow).fill === "
        "getComputedStyle(arrow.closest('svg').querySelector('.flowchart-link')).stroke"
    )
    assert diagram.locator(".node rect").first.evaluate(
        "rect => getComputedStyle(rect).stroke !== 'none'"
    )


@pytest.mark.browser
@pytest.mark.browser_responsive
@pytest.mark.browser_full
def test_phone_diagram_has_a_readable_view(page: Page) -> None:
    _visit(page, "docs/pipeline/")
    diagram = page.locator(".mermaid-wrapper").first
    label = diagram.locator("svg .nodeLabel").first
    label.wait_for(state="visible")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    # Detect severe shrinkage relative to the authored diagram's own font size.
    # A real enlargement action must also expose the enlarged content by keyboard.
    ratio = label.evaluate(
        "e => e.getBoundingClientRect().height / parseFloat(getComputedStyle(e).fontSize)"
    )
    if ratio < 0.75:
        enlarge = diagram.get_by_role("button", name=re.compile("zoom|enlarge|expand", re.I))
        assert enlarge.count(), (
            f"Label height is {ratio:.2f} of its font size, with no enlarge control"
        )
        enlarge.first.press("Enter")
        page.wait_for_function("""() => [...document.querySelectorAll('svg .nodeLabel')].some(
            e => e.getBoundingClientRect().height >= 0.75 * parseFloat(getComputedStyle(e).fontSize))""")


def test_literal_heading_is_not_a_title(manual: Path) -> None:
    body = (manual / "public/docs/literal/index.md").read_text()
    assert body.startswith("# Literal\n")
    assert "~~~md\n# Literal\n~~~" in body


@pytest.mark.parametrize("name", ["cards", "child-cards"])
def test_invalid_columns_report_source_and_choices(tmp_path: Path, name: str) -> None:
    from furatena.catalog.check import check_content_lint
    from furatena.catalog.loader import DocCatalog

    grid = (
        _cards("1-foo")
        if name == "cards"
        else ":::{child-cards}\n:columns: 1-foo\n:::{/child-cards}"
    )
    (tmp_path / "choices.md").write_text(f"Choose a guide.\n\n{grid}\n")
    errors, warnings = check_content_lint(DocCatalog(tmp_path, autodoc=False))
    assert not errors
    assert any(w.startswith("choices.md:3:") and "1-foo" in w and "1-2-3" in w for w in warnings), (
        warnings
    )


@pytest.mark.browser
@pytest.mark.browser_responsive
@pytest.mark.browser_full
def test_wide_diagram_scrolls_locally_and_fits_print(page: Page) -> None:
    _visit(page, "docs/pipeline/")
    region = page.get_by_role("region", name=re.compile("diagram", re.I))
    region.wait_for(state="visible")
    assert region.get_attribute("tabindex") == "0"
    assert region.evaluate("e => e.scrollWidth > e.clientWidth && e.scrollLeft === 0")
    region.focus()
    page.keyboard.press("ArrowRight")
    page.wait_for_function("document.activeElement.scrollLeft > 0")
    assert page.evaluate("window.scrollX") == 0
    region.evaluate("e => e.scrollLeft = e.scrollWidth")
    assert region.evaluate("e => Math.abs(e.scrollWidth - e.scrollLeft - e.clientWidth) <= 1")
    page.emulate_media(media="print")
    diagram = page.locator(".mermaid-wrapper .mermaid").first
    assert diagram.evaluate("e => e.scrollWidth <= e.clientWidth + 1")


@pytest.mark.browser
def test_callout_phrase_opens_its_section(page: Page) -> None:
    _visit(page, "search/?q=Zircon%20boundary")
    result = page.locator("#search-results-panel .search-page__result-link").first
    result.wait_for()
    assert result.get_attribute("href") == "/manual/docs/callouts/#testing"
    assert "Zircon boundary" in result.inner_text()
    result.click()
    assert page.locator("#main aside .fura-callout__title").inner_text() == "Zircon boundary"
    assert page.url == _ORIGIN + "/manual/docs/callouts/#testing"


@pytest.mark.browser
@pytest.mark.browser_responsive
@pytest.mark.browser_full
@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_reader_palette_and_sibling_navigation(
    page: Page, scheme: Literal["light", "dark"]
) -> None:
    page.set_viewport_size({"width": 1079, "height": 865})
    page.emulate_media(color_scheme=scheme, reduced_motion="no-preference")
    _visit(page, "docs/guides/ink/")
    # A presentation can supply a palette after the base CSS loads.
    page.evaluate("""() => {
        const palette = document.body.style;
        palette.setProperty('--ink', 'light-dark(#141012, #fff8f2)');
        palette.setProperty('--card', 'light-dark(#fcfaf3, #201718)');
        palette.setProperty('--accent', 'light-dark(#872111, #ffa78d)');
        palette.setProperty('--selection', 'light-dark(#ffeede, #442321)');
    }""")
    dark = scheme == "dark"

    def css(selector: str, prop: str) -> str:
        return page.locator(selector).first.evaluate("(el, key) => getComputedStyle(el)[key]", prop)

    assert css(".docs-content p > code", "color") == (
        "rgb(255, 248, 242)" if dark else "rgb(20, 16, 18)"
    )
    assert css(".docs-content .syntax-import", "color") == (
        "rgb(255, 167, 141)" if dark else "rgb(135, 33, 17)"
    )
    assert css(".docs-content .syntax-string", "color") != css(
        ".docs-content .syntax-import", "color"
    )
    page.locator(".docs-content tbody tr").first.hover()
    page.wait_for_function(
        "expected => getComputedStyle(document.querySelector('.docs-content tbody tr')).backgroundColor === expected",
        arg="rgb(68, 35, 33)" if dark else "rgb(255, 238, 222)",
    )
    page.keyboard.press("Control+k")
    assert page.locator("#search-modal").is_visible()
    assert css(".search-modal__container", "backgroundColor") == (
        "rgb(32, 23, 24)" if dark else "rgb(252, 250, 243)"
    )
    page.keyboard.press("Escape")
    sidebar = page.locator("#docs-sidebar")
    # The initial HTML after a navigation can contain both the reader control
    # and a hidden copy for visitors without JavaScript. Query the control a
    # reader can use, while still requiring exactly one in the accessibility tree.
    card = sidebar.get_by_role("button", name=re.compile(r"^Switch section, "))
    expect(card).to_have_count(1)
    expect(card).to_have_accessible_name("Switch section, Guides")
    expect(card.locator("strong")).to_have_text("Guides")
    overview = page.locator('#docs-sidebar .chirp-theme-docs-nav a[href="/manual/docs/guides/"]')
    assert overview.inner_text().strip() == "Overview"
    sibling = '#reader-sections a[href="/manual/docs/stack/"]'
    assert not page.locator(sibling).is_visible()
    assert not page.get_by_role("button", name="All sections", exact=True).count()
    focus = page.get_by_role("button", name="Focus mode", exact=True)
    assert focus.locator("span").is_hidden()
    assert focus.get_attribute("title") is None
    hint = page.locator("[data-reader-tooltip]")
    assert not hint.count()
    focus.hover()
    assert hint.inner_text() == "Focus mode"
    page.keyboard.press("Escape")
    assert not hint.count()
    page.mouse.move(0, 0)
    focus.focus()
    page.keyboard.press("Tab")
    page.keyboard.press("Shift+Tab")
    assert hint.inner_text() == "Focus mode"
    card.press("Enter")
    assert page.locator("#reader-sections").is_visible()
    assert not hint.count()
    page.keyboard.press("Escape")
    card.click()
    assert page.locator(sibling).is_visible()
    assert css(sibling, "opacity") == "1"
    page.locator(sibling).click()
    page.wait_for_function("location.pathname === '/manual/docs/stack/'", timeout=5000)
    page.locator(".docs-content").get_by_text("Introduction", exact=True).first.wait_for(
        timeout=5000
    )
    expect(card).to_have_count(1)
    expect(card).to_have_accessible_name("Switch section, Resources")
    expect(card.locator("strong")).to_have_text("Resources")


@pytest.mark.browser
@pytest.mark.browser_full
def test_compact_static_sidebar_works_without_javascript(browser: Browser, manual: Path) -> None:
    tab = browser.new_page(viewport={"width": 1280, "height": 900}, java_script_enabled=False)
    try:
        _serve_export(tab, manual / "public")
        _visit(tab, "docs/guides/ink/")
        sidebar = tab.locator("#docs-sidebar")
        tree = sidebar.locator("[data-fura-nav-nojs]")
        expect(tree.get_by_role("link", name="Ink", exact=True)).to_have_attribute(
            "aria-current", "page"
        )
        card = sidebar.get_by_role("button", name="Switch section, Guides", exact=True)
        expect(card).to_have_count(1)
        expect(card).to_be_visible()
        expect(tree.locator('.chirp-theme-docs-nav a[href="/manual/docs/stack/"]')).to_have_count(0)
        card.click()
        expect(tab.locator('#reader-sections a[href="/manual/docs/stack/"]')).to_be_visible()
        tab.keyboard.press("Escape")
        tree.get_by_role("link", name="Second guide", exact=True).click()
        expect(tab).to_have_url(f"{_ORIGIN}/manual/docs/guides/two/")
        expect(tree.get_by_role("link", name="Second guide", exact=True)).to_have_attribute(
            "aria-current", "page"
        )
    finally:
        tab.close()


@pytest.mark.browser
@pytest.mark.browser_full
def test_native_lazy_image_and_flat_marketing_code(page: Page) -> None:
    _visit(page)
    # Mimic a CSS-only image switcher without any image enhancement script.
    page.evaluate("""() => {
        const art = document.createElement("img");
        art.id = "alternate";
        art.loading = "lazy";
        art.hidden = true;
        art.src = "data:image/svg+xml," + encodeURIComponent(
            '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20"><circle r="20"/></svg>');
        const root = document.querySelector("#page-content");
        root.prepend(art);
        root.insertAdjacentHTML("beforeend", '<div class="code-block-wrapper" id="command"><pre>install</pre></div>');
    }""")
    image = page.locator("#alternate")
    image.evaluate("el => { el.hidden = false; el.scrollIntoView() }")
    page.wait_for_function("() => document.querySelector('#alternate').naturalWidth === 20")
    assert image.evaluate("el => getComputedStyle(el).opacity") == "1"
    for selector in ("#command", "#command pre"):
        assert page.locator(selector).evaluate(
            "el => [getComputedStyle(el).animationName, getComputedStyle(el).boxShadow]"
        ) == ["none", "none"]


@pytest.mark.browser
@pytest.mark.browser_responsive
@pytest.mark.browser_full
def test_mobile_section_card_keeps_home_and_wraps_long_labels(page: Page) -> None:
    _visit(page, "docs/guides/ink/")
    home = page.locator('[data-reader-bar] a[href="/manual/"]').first
    assert home.is_visible() and home.inner_text().strip()
    assert (
        page.locator("[data-reader-bar]")
        .get_by_role("button", name="Open appearance menu")
        .is_visible()
    )
    page.locator(".docs-sidebar-toggle").click()
    card = page.locator("#docs-sidebar").get_by_role(
        "button", name="Switch section, Guides", exact=True
    )
    expect(card).to_have_count(1)
    card.click()
    sheet = page.locator("#reader-sections")
    label = sheet.get_by_text("Quality and Operations", exact=True)
    assert label.is_visible()
    assert label.evaluate("""el => {
        const col = el.closest('#reader-sections').getBoundingClientRect();
        const box = el.getBoundingClientRect();
        return box.left >= col.left && box.right <= col.right && el.scrollWidth <= el.clientWidth;
    }""")
    page.keyboard.press("Escape")
    assert not sheet.is_visible() and card.is_visible()
    page.keyboard.press("Escape")
    assert not card.is_visible()


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_responsive
@pytest.mark.parametrize("width", [375, 1440])
def test_theme_audit_operates_reader_tools_by_keyboard(page: Page, width: int) -> None:
    from furatena.catalog.theme_audit import _reader

    page.set_viewport_size({"width": width, "height": 865})
    _visit(page, "docs/guides/ink/")
    expect(page.locator("[data-reader-guide]")).to_have_attribute("data-ready", "true")
    formats = page.get_by_role("button", name="Page formats", exact=True)
    assert not formats.is_visible()
    _reader(page)
    assert not formats.is_visible()


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_responsive
def test_focus_mode_pauses_in_drawer_layout(page: Page) -> None:
    page.set_viewport_size({"width": 1024, "height": 844})
    _visit(page, "docs/guides/ink/")
    focus = page.locator("[data-reader-focus]")
    more = page.get_by_role("button", name="Open page actions")
    focus.click()
    expect(more).to_be_hidden()
    page.set_viewport_size({"width": 1023, "height": 844})
    expect(focus).to_be_hidden()
    expect(more).to_be_visible()
    page.set_viewport_size({"width": 390, "height": 844})
    page.reload()
    expect(page.locator("[data-reader-guide]")).to_have_attribute("data-ready", "true")
    expect(focus).to_be_hidden()
    expect(focus).to_have_attribute("aria-pressed", "false")
    expect(page.locator('[data-action="copy-url"]')).to_be_visible()
    expect(more).to_be_visible()
    page.locator(".docs-sidebar-toggle").click()
    expect(page.locator("#docs-sidebar")).to_be_visible()
    page.keyboard.press("Escape")
    page.keyboard.press("Control+k")
    page.locator("#search-modal-input").fill("> focus")
    expect(page.locator("#search-modal [role=option]")).to_have_count(0)
    page.keyboard.press("Escape")
    page.set_viewport_size({"width": 1024, "height": 844})
    expect(focus).to_be_visible()
    expect(focus).to_have_accessible_name("Show navigation")
    expect(more).to_be_hidden()
    focus.click()
    expect(page.locator("#docs-sidebar")).to_be_visible()
    expect(more).to_be_visible()


# One small real fence for every lexer in the pinned Rosettes distribution.
# Plain text deliberately produces no spans.
_FENCES = {
    "bash": 'echo "Hello $USER" # greet',
    "c": "int count = 42;",
    "clojure": '(def name "Ada")',
    "cpp": "int main() { return 1; }",
    "csharp": 'var value = "ok";',
    "css": "body { color: #333; }",
    "csv": 'name,age\n"Ada",42',
    "cuda": "__global__ void add(int n) {}",
    "cue": 'name: "Ada"',
    "dart": "final answer = 42;",
    "diff": "@@ -1,1 +1,1 @@\n-old\n+new",
    "dockerfile": 'FROM alpine:3\nRUN echo "ok"',
    "elixir": "def add(n), do: n + 1",
    "env": 'APP_NAME="docs"\n# note',
    "gleam": "pub fn main() { 42 }",
    "go": "var count = 42",
    "graphql": "query Get { user(id: 2) { name } }",
    "groovy": "def value = 42",
    "haskell": 'main = putStrLn "Hello"',
    "hcl": 'resource "host" "site" { size = 3 }',
    "html": '<p id="one">Hello</p>',
    "http": "GET /docs HTTP/1.1\nHost: example.org",
    "ini": '[site]\nname = "Ada"',
    "java": "int count = 42;",
    "javascript": 'const name = "Ada";',
    "jinja": "{% if user %}{{ user }}{% endif %}",
    "json": '{"count": 42, "name": "Ada"}',
    "julia": "function f(x)\n  x + 1\nend",
    "kida": "{% if user %}{{ user }}{% end %}",
    "kotlin": "val count = 42",
    "lua": "local x = 42",
    "makefile": 'build:\n\techo "hello"',
    "markdown": "# Title\n**bold** [guide](/docs/)",
    "merge": "<<<<<<< HEAD\nfirst\n=======\nsecond\n>>>>>>> other",
    "mojo": 'fn main():\n    print("hello")',
    "nginx": "server {\n  listen 80;\n}",
    "nim": "let count = 42",
    "perl": 'my $name = "Ada";',
    "php": '<?php echo "hello"; ?>',
    "pkl": 'name = "Ada"',
    "plaintext": "An unstyled sample",
    "powershell": '$name = "Ada"',
    "protobuf": "message Note { string text = 1; }",
    "python": 'from math import pi\nprint("hello", 42)',
    "r": "count <- 42",
    "ruby": 'def greet\n  puts "hello"\nend',
    "rust": "let count = 42;",
    "scala": "val count = 42",
    "solidity": "contract A { uint public count = 42; }",
    "sql": "SELECT name FROM users WHERE id = 42;",
    "stan": "data { int N; }",
    "swift": "let count = 42",
    "toml": '[site]\nname = "Ada"',
    "tree": "(identifier) @variable",
    "triton": "@triton.jit\ndef add(x):\n    return x + 1",
    "typescript": "const count: number = 42;",
    "v": 'fn main() { println("Hi") }',
    "xml": '<site id="1">Hello</site>',
    "yaml": "site:\n  name: Furatena\n  href: /docs/get-started/\n  items: 42 # count",
    "zig": "const count: u32 = 42;",
}


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_smoke
@pytest.mark.parametrize(
    ("layout", "skin", "palette"),
    [
        ("docs", "vanilla", "default"),
        ("docs", "", "default"),
        ("vanilla", "", "default"),
        ("docs", "", "monochrome"),
        ("docs", "", "brand"),
        ("docs", "vanilla", "brand"),
        ("vanilla", "", "brand"),
    ],
)
def test_syntax_palette(
    browser: Browser, tmp_path: Path, layout: str, skin: str, palette: str
) -> None:
    import json

    import rosettes

    from furatena.catalog.brand import initial_brand
    from furatena.catalog.config import load_docs_config
    from furatena.catalog.static_export import StaticExportOptions, export_static_site
    from tests.test_builtin_layouts import _app, _write_site

    assert set(_FENCES) == set(rosettes.list_languages())
    root, _ = _write_site(tmp_path)
    settings = root / "docs.yaml"
    with settings.open("a") as stream:
        stream.write(f"\npresentation:\n  layout: {layout}\n")
        if skin:
            stream.write(f"  skin: {skin}\n  trusted_capabilities: [scripts]\n")
        if palette == "brand":
            stream.write("brand: brand/brand.yaml\n")
            kit = initial_brand("Code samples")
            kit["colors"]["light"] = {
                "background": "#fff3e1",
                "text": "#221829",
                "accent": "#86223f",
            }
            kit["colors"]["dark"] = {
                "background": "#201329",
                "text": "#ffecec",
                "accent": "#ffae80",
            }
            (root / "brand").mkdir()
            (root / "brand/brand.yaml").write_text(json.dumps(kit))
    article = root / "content/doc.md"
    with article.open("a") as stream:
        for lang, source in _FENCES.items():
            stream.write(f"\n~~~{lang}\n{source}\n~~~\n")
    app = _app(load_docs_config(settings), tmp_path)
    public = tmp_path / "public"
    options = StaticExportOptions(
        output_dir=public, site_url=_ORIGIN + "/manual", base_path="/manual"
    )
    # The sync Playwright fixture already owns an event loop on this thread.
    with ThreadPoolExecutor(max_workers=1) as worker:
        worker.submit(export_static_site, app, options).result()
    tab = browser.new_page(reduced_motion="reduce")
    try:
        _serve_export(tab, public)
        _visit(tab, "doc/")
        if layout == "vanilla":
            # Vanilla has no mode script. Its initial colors follow system preferences.
            for preference in ("dark", "light"):
                tab.emulate_media(color_scheme=preference)
                tab.wait_for_function(_COLORS_SETTLED)
                _, paper = tab.evaluate(_SYNTAX_COLORS)
                assert (_luminance(paper) > 0.5) == (preference == "light")
        if palette == "monochrome":
            # A custom pack can supply only the standard reader tokens. Even a
            # monochrome accent must leave syntax distinguishable.
            tab.add_style_tag(
                content="""
                body { --bg: #fff; --ink: #111; --accent: var(--ink); }
                [data-theme="dark"] body { --bg: #111; --ink: #fff; }
            """
            )
        for mode in ("light", "dark"):
            # Force the page and OS preferences to disagree.
            tab.emulate_media(color_scheme="dark" if mode == "light" else "light")
            tab.evaluate("mode=>document.documentElement.dataset.theme=mode", mode)
            tab.wait_for_function(_COLORS_SETTLED)
            colors, paper = tab.evaluate(_SYNTAX_COLORS)
            assert (_luminance(paper) > 0.5) == (mode == "light"), (mode, paper)
            assert set(colors) == {rosettes.get_lexer(lang).name for lang in _FENCES}
            for lang, entries in colors.items():
                if lang == "plaintext":
                    assert not entries
                    continue
                assert len({tuple(color) for color in entries.values()}) > 1, (lang, mode, entries)
                for role, color in entries.items():
                    low, high = sorted((_luminance(paper), _luminance(color)))
                    assert (high + 0.05) / (low + 0.05) >= 4.5, (lang, mode, role, color, paper)
            yaml = colors["yaml"]
            assert yaml["attribute"] != yaml["string"]
            assert yaml["string"] != yaml["number"]
            # An unquoted path, including the leading slash, is one value.
            assert tab.locator(".rosettes[data-language=yaml] pre code").evaluate(
                """code => {
                    const value = getComputedStyle(code.querySelector('.syntax-string')).color;
                    const path = [...code.querySelectorAll('span')].filter(
                        span => span.textContent.includes('/'));
                    return path.map(span => span.textContent).join('') === '/docs/get-started/'
                        && path.every(span => getComputedStyle(span).color === value
                            && getComputedStyle(span).textDecorationLine === 'none');
                }"""
            )
            if palette == "monochrome":
                assert paper == ([255] * 3 if mode == "light" else [17] * 3)
            if palette == "brand":
                assert paper == ([255, 243, 225] if mode == "light" else [32, 19, 41])
        block = tab.locator(".rosettes[data-language=yaml]")
        block.evaluate("el => el.style.setProperty('--reader-attribute', '#f4bd87')")
        tab.wait_for_function(_COLORS_SETTLED)
        overridden, _ = tab.evaluate(_SYNTAX_COLORS)
        assert overridden["yaml"]["attribute"] == [244, 189, 135]
        assert overridden["yaml"]["string"] == yaml["string"]
    finally:
        tab.close()


def _luminance(rgb: list[int]) -> float:
    r, g, b = (v / 255 for v in rgb)
    return sum(
        weight * (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4)
        for weight, v in zip((0.2126, 0.7152, 0.0722), (r, g, b), strict=True)
    )


_COLORS_SETTLED = """() => !document.getAnimations().some(
    a => a instanceof CSSTransition && a.playState === 'running')"""


_SYNTAX_COLORS = """() => {
 const ctx=document.createElement('canvas').getContext('2d',{willReadFrequently:true});
 function rgb(value) {
   ctx.fillStyle=value;
   ctx.fillRect(0,0,1,1);
   return [...ctx.getImageData(0,0,1,1).data].slice(0,3);
 }
 const result={};
 for(const block of document.querySelectorAll('.rosettes[data-language]')){
   const colors={};
   for(const span of block.querySelectorAll('pre code span[class^=syntax-]')){
     const role=span.className.slice(7);
     colors[role] ??=rgb(getComputedStyle(span).color);
   }
   result[block.dataset.language]=colors;
 }
 const code=document.querySelector('.rosettes pre code');
 return [result,rgb(getComputedStyle(code).backgroundColor)];
}"""


@pytest.fixture(scope="module")
def reference_manual(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("reference") / "manual"
    run_command(["init", str(root), "--name", "Reference manual"])
    (root / "config").mkdir(exist_ok=True)
    (root / "config/autodoc.yaml").write_text(
        "autodoc:\n  python:\n    source_dirs: [sample]\n"
        "  openapi:\n    enabled: true\n    output_prefix: rest\n    specs: [spec.yaml]\n"
    )
    (root / "spec.yaml").write_text(
        """openapi: 3.1.0
info: {title: Teams, version: 1.0.0}
servers:
  - {url: 'https://example.org/v1/', description: Production}
  - {url: 'https://sandbox.example.org', description: Sandbox}
paths:
  /teams:
    post:
      operationId: createTeam
      summary: Create a team
      tags: [Teams, Admin]
      requestBody:
        content:
          application/json:
            schema:
              type: object
              properties:
                name: {type: string, default: never-publish-this}
                members:
                  type: array
                  items:
                    type: object
                    required: [handle]
                    properties:
                      handle: {type: string}
                      password: {type: string, format: password, example: never-publish-this}
                      role:
                        oneOf: [{type: string}, {type: integer}]
                secret: {type: string, writeOnly: true, example: never-publish-this}
                id: {type: integer, readOnly: true}
      responses:
        '201':
          description: Created
          content:
            application/json:
              schema:
                type: array
                items: {$ref: '#/components/schemas/Team'}
        '409': {$ref: '#/components/responses/Conflict'}
  /teams/{id}:
    parameters:
      - {in: query, name: lookup, description: Superseded}
    get:
      operationId: getTeam
      summary: Get a team
      tags: [Teams]
      parameters:
        - {in: path, name: id, required: true, schema: {type: string}}
        - {in: query, name: lookup, required: true, description: 'Name | <img>', schema: {type: string}}
      responses:
        '200': {description: Success}
components:
  responses:
    Conflict: {description: Team name already in use}
  schemas:
    Team:
      type: object
      properties:
        id: {type: integer, example: 7}
        secret: {type: string, writeOnly: true, example: never-publish-this}
"""
    )
    (root / "sample").mkdir()
    (root / "sample/__init__.py").write_text('"""Team API."""')
    (root / "sample/teams.py").write_text(
        "def get(team, /, *, name): ...\ndef update(team, name): ...\n"
    )
    (root / "content/docs/commands.md").write_text(
        "---\ntitle: Commands\n---\n\n## CLI commands and options\n\n"
        "### `team list`\n\nList teams.\n\n### `team get`\n\nGet a team.\n\n"
        "| Argument or option | Required | Default | Choices | Type | Purpose |\n"
        "| --- | --- | --- | --- | --- | --- |\n"
        "| `--name` | yes | — | — | str | Team name |\n\n"
        "## Other\n\n### `unrelated`\n"
    )
    # Playwright can already own the event loop on the module fixture thread.
    args = ["--app-root", str(root), "build", "--full", "--base-path", "/manual"]
    with pytest.MonkeyPatch.context() as env, ThreadPoolExecutor(max_workers=1) as worker:
        env.delenv("FURA_PLAYGROUND_URL", raising=False)
        result = worker.submit(run_command, args).result()
        assert result is None or result.ok, result
    return root / "public"


def test_static_reference_keeps_operation_layout_and_agent_text(reference_manual: Path) -> None:
    operation = reference_manual / "rest/teams/getteam"
    html = (operation / "index.html").read_text()
    assert 'data-chirp-theme-surface="api-reference"' in html
    assert 'data-path="/teams/{id}"' in html
    assert "GET /teams/{id}" in (operation / "index.md").read_text()
    assert "lookup · required" in html and "Superseded" not in html
    assert "Query parameters" in (operation / "index.md").read_text()
    index = (reference_manual / "rest/index.html").read_text()
    assert 'data-chirp-theme-surface="api-reference"' in index
    assert 'href="/manual/rest/teams/getteam/"' in index
    assert "<code>/teams/{id}</code>" in index
    assert 'id="operations"' in index


def test_frozen_reference_is_retrievable_without_the_reader(reference_manual: Path) -> None:
    root = reference_manual.parent
    frozen = root / "frozen"
    docs = DocsApp.from_paths(
        root / "docs.yaml",
        repo_root=root,
        frozen_dir=frozen,
        serve=ServeConfig(ServeMode.PREVIEW, frozen, True, False),
        workers=2,
    )
    server = FuraMCPServer(docs)
    for slug, evidence in (
        ("rest/teams/getteam", "getTeam"),
        ("api/sample/teams", "def get(team, /, *, name)"),
        ("docs/commands", "--name"),
    ):
        node = docs.catalog.get_by_slug(slug)
        assert node is not None
        result = server.call_tool("retrieve_node", {"node_id": node.node_id})
        assert not result["isError"]
        payload = result["structuredContent"]
        assert any(evidence in chunk["text"] for chunk in payload["chunks"])
        if slug == "rest/teams/getteam":
            assert payload["api_operation"]["operation_id"] == evidence


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_responsive
def test_reference_shortcuts_and_local_request(reference_manual: Path) -> None:
    # The module-scoped synchronous browser owns the main thread's event loop.
    with ThreadPoolExecutor(max_workers=1) as worker:
        worker.submit(asyncio.run, _check_reference_reader(reference_manual)).result()


async def _check_reference_reader(reference_manual: Path) -> None:
    from playwright.async_api import Route as AsyncRoute
    from playwright.async_api import async_playwright

    outside = []

    async def serve(route: AsyncRoute) -> None:
        url = urlsplit(route.request.url)
        path = (reference_manual / unquote(url.path).removeprefix("/manual/")).resolve()
        if url.netloc != "manual.test" or not path.is_relative_to(reference_manual):
            outside.append(url.netloc)
            await route.abort()
        elif path.is_dir():
            await route.fulfill(path=path / "index.html")
        elif path.is_file():
            await route.fulfill(path=path)
        else:
            await route.fulfill(status=404, body="")

    async with async_playwright() as pw:
        try:
            browser = await pw.chromium.launch()
        except PlaywrightError as exc:
            if os.environ.get("CI"):
                raise
            pytest.skip(f"Chromium unavailable: {exc}")
        try:
            page = await browser.new_page(
                viewport={"width": 390, "height": 844}, reduced_motion="reduce"
            )
            page.set_default_timeout(10000)
            await page.route("**/*", serve)
            await page.goto(_ORIGIN + "/manual/rest/")
            search = page.locator(".fura-jump input")
            inspector = page.locator(".fura-inspector")
            assert "createTeam" in await inspector.inner_text()
            await search.press("ArrowDown")
            assert "getTeam" in await inspector.inner_text()
            assert await inspector.get_by_role("link").get_attribute("href") == (
                "/manual/rest/teams/getteam/"
            )
            tags = page.get_by_role("combobox", name="Filter by tag")
            await tags.select_option(label="Admin")
            assert await page.locator(".fura-endpoints li:visible").count() == 1
            assert "createTeam" in await inspector.inner_text()
            await tags.select_option(label="All tags")
            methods = page.get_by_role("group", name="Operation filters")
            await methods.get_by_role("button", name="POST").click()
            await search.fill("getTeam")
            assert await page.locator(".fura-jump [role=status]").inner_text() == "No matches"
            await search.fill("team")
            assert await page.locator(".fura-endpoints li:visible small").all_inner_texts() == [
                "createTeam"
            ]
            await search.press("Enter")
            await page.wait_for_url("**/manual/rest/teams/createteam/")
            example = page.locator("[data-response-example]")
            assert not await page.locator(".fura-request__schema .code-block-wrapper").count()
            await example.wait_for(state="visible")
            assert json.loads(await example.inner_text()) == [{"id": 7}]
            assert await example.locator(".syntax-number").inner_text() == "7"
            assert await example.locator(".syntax-attribute").inner_text() == '"id"'
            assert "never-publish-this" not in await page.content()
            await page.get_by_role("button", name="Schema", exact=True).click()
            assert "integer" in await page.locator("[data-schema-tree]").inner_text()
            await page.get_by_role("button", name="JSON", exact=True).click()
            body = page.locator("[data-body] textarea")
            await page.locator(".fura-response-notes summary").click()
            assert (
                "Team name already in use"
                in await page.locator(".fura-response-notes").inner_text()
            )
            add_name = page.get_by_role("button", name="Add name", exact=True)
            await body.fill("[]")
            assert await add_name.is_disabled()
            await body.fill('{"id":9876543210987654321,"id":2}')
            await add_name.click()
            await page.keyboard.insert_text("Ada")
            assert '{"id":9876543210987654321,"id":2,' in await body.input_value()
            assert json.loads(await body.input_value())["name"] == "Ada"
            assert await page.get_by_role("button", name="Included name").is_disabled()
            await body.fill("")
            await page.get_by_role("button", name="Insert template").click()
            assert json.loads(await body.input_value()) == {
                "name": "string",
                "members": [{"handle": "string"}],
            }
            await body.fill("{}")
            await page.locator(".fura-property summary").click()
            await page.get_by_label("members item 1.handle", exact=True).fill("ada")
            await page.get_by_role("checkbox", name="role").check()
            await page.get_by_label("members item 1.role type").select_option(label="integer")
            await page.get_by_label("members item 1.role", exact=True).fill("2")
            await page.get_by_role("button", name="+ Item").click()
            await page.get_by_label("members item 2.handle", exact=True).fill("grace")
            await page.get_by_role("button", name="Add members").click()
            assert json.loads(await body.input_value()) == {
                "members": [{"handle": "ada", "role": 2}, {"handle": "grace"}]
            }
            await body.fill("{")
            assert await body.get_attribute("aria-invalid") == "true"
            assert await page.locator("[data-format-json]").is_disabled()
            await body.fill('{"id":9876543210987654321,"text":"a, b"}')
            await page.locator("[data-format-json]").click()
            assert '  "id": 9876543210987654321,' in await body.input_value()
            await page.locator('[data-lang="python"]').click()
            await page.locator("[data-expand-code]").click()
            assert "import requests" in await page.locator(".fura-code-viewer").inner_text()
            await page.keyboard.press("Escape")
            await page.goto(_ORIGIN + "/manual/rest/")
            await search.fill("GET /teams")
            assert await page.locator(".fura-endpoints li:visible small").all_inner_texts() == [
                "getTeam"
            ]
            await search.press("Enter")
            await page.wait_for_url("**/manual/rest/teams/getteam/")
            panel = page.locator(".fura-request")
            await panel.locator("[data-snippet]").wait_for(state="visible")
            assert "import requests" in await panel.locator("[data-snippet]").inner_text()
            await panel.get_by_label("Server").select_option(label="Sandbox")
            await panel.get_by_label("id", exact=True).fill("design / QA")
            assert await panel.locator("[data-preview]").inner_text() == (
                "GET https://sandbox.example.org/teams/design%20%2F%20QA"
            )
            await page.get_by_role("button", name="Open client").click()
            client = page.get_by_role("dialog", name="API client")
            await client.locator(".fura-http summary").click()
            auth = client.get_by_label("Authentication", exact=True)
            await auth.select_option("basic")
            await client.get_by_role("button", name="+ Header").click()
            name = client.get_by_label("Header name", exact=True)
            await name.fill("Prefer")
            await client.get_by_label("Header value", exact=True).fill("return=minimal")
            snippet = client.locator("[data-snippet]")
            assert 'os.environ["API_PASSWORD"]' in await snippet.inner_text()
            assert "return=minimal" in await snippet.inner_text()
            toggle = client.get_by_role("checkbox", name="Include Header")
            assert await toggle.evaluate("""el => {
                const label = el.labels[0];
                return label.offsetWidth >= 40 && label.offsetHeight >= 40;
            }""")
            assert await name.evaluate("el => parseFloat(getComputedStyle(el).fontSize) >= 16")
            await toggle.locator("..").click(position={"x": 4, "y": 5})
            assert not await toggle.is_checked()
            assert "return=minimal" not in await snippet.inner_text()
            await toggle.check()
            assert "return=minimal" in await snippet.inner_text()
            await name.fill("Authorization")
            assert await client.get_by_role("button", name="Copy example", exact=True).is_disabled()
            await name.fill("Prefer")
            await client.get_by_role("button", name="+ Query").click()
            await client.get_by_label("Query name", exact=True).fill("q")
            await client.get_by_label("Query value", exact=True).fill("a & b")
            assert "q=a+%26+b" in await snippet.inner_text()
            await client.get_by_role("button", name="Duplicate").click()
            await auth.select_option("cookie")
            assert "API_COOKIE" in await snippet.inner_text()
            await client.get_by_label("id", exact=True).fill("second")
            await client.get_by_label("Request drafts").select_option(index=0)
            assert await auth.input_value() == "basic"
            assert await client.get_by_label("id", exact=True).input_value() == "design / QA"
            await client.get_by_role("button", name="Discard").click()
            assert await client.get_by_label("id", exact=True).input_value() == "second"
            await client.get_by_role("button", name="Close", exact=True).click()
            assert await panel.get_by_label("id", exact=True).input_value() == "second"
            assert "example.org" not in outside and "sandbox.example.org" not in outside
            assert await panel.locator("[data-action]").count() == 0
            assert await page.evaluate("document.body.scrollWidth") <= 390
            await page.goto(_ORIGIN + "/manual/docs/commands/")
            await search.fill("nonexistent flag")
            assert await page.locator(".fura-jump [role=status]").inner_text() == "No matches"
            assert await page.locator("article h3").count() == 3
            await search.fill("--name")
            assert await page.locator(".fura-jump a").all_inner_texts() == ["team get"]
            await search.press("Enter")
            await page.wait_for_url("**/#team-get")
            assert await page.locator("table.fura-options").evaluate(
                "t=>t.scrollWidth <= t.clientWidth"
            )
            await page.goto(_ORIGIN + "/manual/api/")
            await search.fill("teams")
            assert await page.locator(".fura-directory li:visible a").all_inner_texts() == [
                "sample.teams"
            ]
            await search.press("Enter")
            await page.wait_for_url("**/manual/api/sample/teams/")
            await search.fill("update")
            await page.locator(".fura-jump a").click()
            assert page.url.endswith("#sampleteamsupdate")
            assert await page.locator("article h2 code").first.text_content() == "sample.teams.get"
            assert await page.evaluate("document.body.scrollWidth") <= 390
        finally:
            await browser.close()


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_responsive
def test_theme_audit_finds_shrinking_cover_before_the_title_wraps(page: Page) -> None:
    from furatena.catalog.theme_audit import check_wide_layout

    page.set_content("""
        <style>
            main { display:grid; grid-template-columns:1fr 1fr }
            aside { min-width:0; padding-inline:max(40px, (100vw - 1280px)/2) }
        </style>
        <main><div><h1>Render HTML<br>with Python.</h1></div><aside>Example</aside></main>
    """)
    original = page.viewport_size
    with pytest.raises(ValueError, match=r"1920px.*aside narrowed.*1440px"):
        check_wide_layout(page)
    assert page.viewport_size == original
    page.add_style_tag(content="aside { padding-left: 40px }")
    check_wide_layout(page)
    assert page.viewport_size == original


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_responsive
@pytest.mark.parametrize("mode", ["light", "dark"])
def test_cover_code_uses_reader_without_navigation(page: Page, mode: str) -> None:
    from furatena.catalog.theme_audit import check_code_blocks

    _visit(page, "docs/guides/ink/")
    # Reuse a published fence as a full-bleed pack would, next to a custom demo.
    page.evaluate(
        """mode => {
            document.documentElement.dataset.theme = mode;
            const root = document.querySelector('#page-root');
            root.dataset.furaSurface = 'app';
            const fence = root.querySelector('.rosettes');
            root.innerHTML = '<div class="cover" data-fura-full-bleed><pre>Demo</pre>' +
                '<section class="body"></section></div>';
            root.querySelector('section').append(fence);
        }""",
        mode,
    )
    page.add_style_tag(
        content="""
        #page-root .cover { --bg: light-dark(white, #151515); --ink: light-dark(#151515, white);
            --accent: var(--ink); }
        #page-root .cover .body {width: 215px}
        #page-root .cover pre {background: #182230; color: white}
        #page-root .cover .body pre > code {background: none; color: inherit}
        #page-root .cover .body .syntax-string {color: #fffaca}
    """
    )
    page.wait_for_function(_COLORS_SETTLED)
    expect(page.locator(".cover > pre")).to_have_css("background-color", "rgb(24, 34, 48)")
    block = page.locator(".code-block-wrapper")
    expect(block.get_by_role("button", name="Copy")).to_be_visible()
    assert block.locator("pre").evaluate("el => el.scrollWidth > el.clientWidth")
    check_code_blocks(page)
    page.locator(".cover .body").evaluate("""section => {
        section.classList.add("docs-content");
        section.insertAdjacentHTML("afterbegin", "<p><strong>Install</strong> <code>demo</code></p>");
    }""")
    page.wait_for_function(_COLORS_SETTLED)
    check_code_blocks(page)
    toolbar = block.locator(".code-header-inline")
    toolbar.evaluate("el => el.style.cssText = 'position:absolute; inset:0 0 auto'")
    with pytest.raises(ValueError, match="covered"):
        check_code_blocks(page)
    toolbar.evaluate("el => el.removeAttribute('style')")
    block.locator("pre").evaluate("el => el.style.overflow = 'hidden'")
    with pytest.raises(ValueError, match="clipped"):
        check_code_blocks(page)
    block.locator("pre").evaluate("el => el.style.removeProperty('overflow')")
    block.locator(".syntax-string").evaluate("el => el.style.color = 'var(--bg)'")
    page.wait_for_function(_COLORS_SETTLED)
    with pytest.raises(ValueError, match="contrast"):
        check_code_blocks(page)


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_smoke
def test_edge_reference_waits_only_for_intersecting_images(page: Page) -> None:
    from furatena.catalog.theme_audit import _edges

    page.set_content("""
        <style>body {margin:0} img {display:block;width:100%;height:64px}</style>
        <main id="main"><div id="page-root"><img><img></div></main>
    """)
    page.evaluate("""async () => {
        window.decoded = [];
        await Promise.all([...document.images].map(async (img, i) => {
            img.src = "data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg'/>";
            await img.decode();
            img.decode = async () => { window.decoded.push(i); };
        }));
    }""")
    _edges(page)
    assert page.evaluate("window.decoded") == [0]


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_smoke
@pytest.mark.parametrize(("width", "mode"), [(375, "light"), (820, "dark")])
def test_theme_edges_follow_swapped_app_root(page: Page, width: int, mode: str) -> None:
    """A product cover can replace inset prose without leaking into the next page."""
    from furatena.catalog.theme_audit import _edges

    page.set_viewport_size({"width": width, "height": 865})
    _visit(page)
    page.evaluate(
        """mode => {
        document.documentElement.dataset.theme = mode;
        document.body.classList.remove('chirp-theme-shell--rail-only');
        document.body.classList.replace('fura-surface--catalog','fura-surface--app');
        const shell = document.querySelector('#main');
        shell.innerHTML = '<div id="page-root" data-fura-surface="app"><section>Cover</section></div>';
        shell.querySelector('section').style.cssText = 'height:120px;background:#eb4657;color:#141819';
    }""",
        mode,
    )
    root = page.locator("#page-root")
    page.wait_for_function(
        "parseFloat(getComputedStyle(document.querySelector('#main')).paddingTop) > 0"
    )
    original = root.evaluate("el => el.getBoundingClientRect().top")
    with pytest.raises(ValueError, match="Painted top edge"):
        _edges(page)
    page.locator("#page-root > section").evaluate(
        "el => el.setAttribute('data-fura-full-bleed','')"
    )
    page.wait_for_function("getComputedStyle(document.querySelector('#main')).paddingTop === '0px'")
    _edges(page)
    root.evaluate("el => el.replaceChildren(document.createElement('article'))")
    page.wait_for_function(
        "top => document.querySelector('#page-root').getBoundingClientRect().top === top",
        arg=original,
    )


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_smoke
def test_appearance_menu_tracks_device_and_reader_choice(page: Page) -> None:
    page.emulate_media(color_scheme="dark")
    _visit(page)
    trigger = page.get_by_role("button", name="Open appearance menu")
    trigger.click()
    menu = page.locator("#theme-menu-desktop")
    expect(menu).to_have_css("background-color", "rgb(16, 22, 34)")
    expect(menu.get_by_role("button", name="System")).to_have_attribute("aria-pressed", "true")
    menu.get_by_role("button", name="Light").click()
    _visit(page, "docs/get-started/")
    trigger.click()
    expect(menu).to_have_css("background-color", "rgb(255, 255, 255)")
    expect(menu.get_by_role("button", name="Light")).to_have_attribute("aria-pressed", "true")
    menu.get_by_role("button", name="OLED").click()
    expect(page.locator("body")).to_have_css("background-color", "rgb(0, 0, 0)")


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_smoke
def test_section_shortcuts_and_fallback_keep_export_prefix(page: Page) -> None:
    _visit(page)
    page.keyboard.press("Control+k")
    dialog = page.locator("#search-modal")
    dialog.get_by_role("combobox").press("ArrowDown")
    shortcut = dialog.locator("[data-search-shortcuts] a").first
    expect(shortcut).to_be_focused()
    assert (shortcut.get_attribute("href") or "").startswith("/manual/")
    shortcut.press("Enter")
    expect(page).to_have_url(_ORIGIN + "/manual/docs/reference/")
    expect(page.locator("[data-reader-guide]")).to_have_attribute("data-ready", "true")
    page.locator(".docs-sidebar-toggle").click()
    page.locator('#docs-sidebar button[popovertarget="reader-sections"]').click()
    field = page.locator("#reader-sections input")
    field.fill("zircon & silver")
    expect(page.locator("#reader-sections a:visible")).to_have_attribute(
        "href", _ORIGIN + "/manual/search/?q=zircon+%26+silver"
    )
    field.fill("Resources")
    field.press("Enter")
    expect(page).to_have_url(_ORIGIN + "/manual/docs/stack/")


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_smoke
def test_expand_code_and_filter_quick_search_with_keyboard(page: Page) -> None:
    _visit(page, "docs/guides/ink/")
    expand = page.get_by_role("button", name="Expand code")
    expand.click()
    expect(page.locator(".fura-code-viewer pre")).to_contain_text("from example import greet")
    viewer = page.locator(".fura-code-viewer")
    viewer.get_by_role("button", name="Edit").click()
    viewer.get_by_role("textbox").fill("temporary")
    viewer.get_by_role("button", name="Reset").click()
    expect(viewer.locator("pre")).to_contain_text("from example import greet")
    page.keyboard.press("Escape")
    expect(expand).to_be_focused()
    page.keyboard.press("Control+k")
    search = page.locator("#search-modal-input")
    search.fill("guide")
    picker = page.get_by_role("combobox", name="Filter suggestions by section")
    expect(picker).to_be_visible()
    options = picker.locator("option")
    visible = page.locator("#search-modal .search-modal__result-link:visible")
    total = visible.count()
    expect(options.first).to_have_text(f"All sections ({total})")
    search.press("Tab")
    expect(picker).to_be_focused()
    picker.select_option("guides")
    expect(picker).to_be_focused()
    expect(visible.first).to_have_attribute("data-search-section", "guides")
    expect(
        page.locator("#search-modal .search-modal__result-link:not([data-search-section=guides])")
    ).to_have_count(0)
    expect(page.locator("[data-search-all]")).to_have_attribute(
        "href", re.compile("section=guides")
    )
    page.keyboard.press("Control+k")
    expect(search).to_be_focused()
    search.press("ArrowUp")
    expect(visible.last).to_have_attribute("aria-selected", "true")
    assert page.locator("#search-option-0").count() == 1
    picker.select_option(index=0)
    expect(visible).to_have_count(total)
    search.clear()
    expect(picker).to_be_hidden()
    search.fill("guide")
    expect(picker).to_be_visible()
    expect(picker).to_have_value("")
    expect(visible).to_have_count(total)


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.parametrize("width", [320, 1280])
def test_search_section_pickers_fit_the_reader(page: Page, width: int) -> None:
    # Leave room for the phone keyboard. The section field must fit in a
    # single reader row and leave the first suggestion directly actionable.
    page.set_viewport_size({"width": width, "height": 420 if width == 320 else 800})
    _visit(page, "docs/get-started/")
    page.keyboard.press("Control+k")
    page.locator("#search-modal-input").fill("guide")
    picker = page.get_by_role("combobox", name="Filter suggestions by section")
    expect(picker).to_be_visible()
    first = page.locator("#search-modal-results-list").get_by_role("option").first
    expect(first).to_be_in_viewport()

    def check_field(field: Locator) -> None:
        expect(field).to_be_visible()
        assert field.evaluate("""el => {
            const css = getComputedStyle(el), rect = el.getBoundingClientRect();
            return rect.height >= parseFloat(css.getPropertyValue('--reader-row'))
                && rect.height <= parseFloat(css.getPropertyValue('--reader-touch')) + 4
                && rect.left >= 0 && rect.right <= innerWidth
                && el === document.elementFromPoint(rect.left + 5, rect.bottom - 5);
        }""")

    check_field(picker)
    longest = picker.locator("option").evaluate_all(
        "options => options.reduce((best, option) => option.text.length > best.length ? option.text : best, '')"
    )
    picker.select_option(label=longest)
    check_field(picker)
    search = page.locator("#search-modal-input")
    assert search.evaluate("""el => {
        const input = el.getBoundingClientRect();
        const control = el.parentElement.querySelector(".search-scope-control");
        const picker = control.getBoundingClientRect();
        const caption = control.querySelector(":scope > span");
        const fits = caption.scrollWidth <= caption.clientWidth + 1;
        if (innerWidth < 370) {
            return input.width >= 90 && input.bottom <= picker.top && picker.right <= innerWidth && fits;
        }
        return input.width >= 90 && input.right <= picker.left && input.top < picker.bottom && input.bottom > picker.top && fits;
    }""")
    picker.select_option("guides")
    search.fill("guide missing-result-zq")
    expect(first).to_have_count(0)
    expect(picker).to_have_value("guides")
    search.fill("guide")
    expect(first).to_have_attribute("data-search-section", "guides")
    page.locator("[data-search-all]").click()
    expect(page.locator("#search-page-input")).to_have_value("guide")
    section = page.locator("#search-page-section")
    expect(section).to_have_value("guides")
    rail = page.get_by_role("navigation", name="Catalog sections")
    if width == 320:
        check_field(section)
        expect(page.locator(".search-workspace__input-wrap #search-page-section")).to_be_visible()
        expect(rail).to_be_hidden()
    else:
        expect(section).to_be_hidden()
        expect(rail).to_be_visible()


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_responsive
def test_docs_without_a_skin_keeps_one_section_filter(browser: Browser, tmp_path: Path) -> None:
    # Branded sites like Milo use the Docs layout without Vanilla's CSS.
    from tests.test_builtin_layouts import _write_site

    root, _ = _write_site(tmp_path)
    with (root / "docs.yaml").open("a") as stream:
        stream.write("\npresentation:\n  layout: docs\n")
    for section in ("tutorials", "guides"):
        folder = root / "content" / section
        folder.mkdir()
        (folder / "_index.md").write_text(
            f"---\ntitle: Install {section}\ndescription: Learn to install the package.\n---\n"
            "## Example\n\n```mermaid\nflowchart LR\nA --> B[Install]\n```\n"
        )
    args = ["--app-root", str(root), "build", "--full", "--base-path", "/manual"]
    with ThreadPoolExecutor(max_workers=1) as worker:
        result = worker.submit(run_command, args).result()
    assert result is None or result.ok, result
    tab = browser.new_page(viewport={"width": 390, "height": 700}, has_touch=True)
    try:
        _serve_export(tab, root / "public")
        _visit(tab, "guides/")
        tab.keyboard.press("Control+k")
        tab.locator("#search-modal-input").fill("install")
        result = tab.locator("#search-modal-results-list [role=option]").filter(
            has_text="Install tutorials"
        )
        expect(result.locator(".search-modal__result-snippet")).to_have_text(
            "Learn to install the package."
        )
        tab.keyboard.press("Escape")
        _visit(tab, "search/?q=install")
        picker = tab.locator("#search-page-section")
        rail = tab.locator(".search-shell-scope-rail")
        expect(picker).to_be_visible()
        picker.select_option("guides")
        expect(tab).to_have_url(re.compile(r"section=guides"))
        # Like quick search, keep clearing and filtering in the query row.
        # The first hit must immediately follow it, including on branded exports.
        expect(tab.get_by_text("pages indexed", exact=False)).to_have_count(0)
        expect(tab.locator(".search-workspace-panel__topics")).to_have_count(0)
        count = tab.locator(".search-workspace__intro #search-page-count")
        expect(count).to_have_text("1 result")
        reset = tab.locator(".search-workspace__input-wrap").get_by_role(
            "link", name="Clear search and filters"
        )
        expect(reset).to_be_visible()
        assert reset.evaluate("""el => {
            const target = parseFloat(getComputedStyle(el).getPropertyValue('--reader-touch'));
            return el.offsetWidth >= target && el.offsetHeight >= target;
        }""")
        for width in (1280, 1024, 320):
            tab.set_viewport_size({"width": width, "height": 700})
            expect(picker).to_have_value("guides")
            assert count.evaluate("""el => {
                const title = el.parentElement.querySelector("h1").getBoundingClientRect();
                const box = el.getBoundingClientRect();
                return box.top < title.bottom && box.left >= title.right &&
                    document.documentElement.scrollWidth <= innerWidth;
            }""")
            expect(tab.locator("#search-workspace-panel")).to_be_hidden()
            if width > 1024:
                expect(picker).to_be_hidden()
                expect(rail).to_be_visible()
                expect(tab.locator(".search-discovery__nav")).to_be_hidden()
                expect(rail.locator('[aria-current="true"]')).to_contain_text("Guides")
            else:
                expect(picker).to_be_visible()
                expect(rail).to_be_hidden()
        reset.click()
        expect(tab).to_have_url(re.compile(r"/manual/search/?$"))
        expect(tab.locator("#search-page-input")).to_have_value("")
        expect(tab.locator("#search-page-input")).to_be_focused()
        expect(picker).to_have_value("")
        expect(count).to_be_empty()
        expect(reset).to_be_hidden()
    finally:
        tab.close()


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_smoke
def test_quick_search_opens_first_static_match_and_short_outline(page: Page) -> None:
    _visit(page, "docs/get-started/")
    page.keyboard.press("Control+k")
    search = page.locator("#search-modal-input")
    search.fill("First guide")
    # A fast reader presses Enter before the first index lookup returns.
    search.press("Enter")
    expect(page).to_have_url(_ORIGIN + "/manual/docs/guides/one/")
    _visit(page, "docs/tutorials/")
    page.keyboard.press("/")
    search.fill("# setup")
    expect(page.locator("#search-modal [role=option]")).to_have_text("Setup")
    search.press("Enter")
    expect(page).to_have_url(_ORIGIN + "/manual/docs/tutorials/#setup")


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_smoke
def test_search_replaces_prompt_and_announces_one_empty_state(page: Page) -> None:
    from playwright.sync_api import expect

    _visit(page, "docs/get-started/")
    page.keyboard.press("Control+k")
    dialog = page.locator("#search-modal")
    field = dialog.get_by_role("combobox", name="Search", exact=True)
    prompt = dialog.locator("#search-modal-empty")
    expect(field).to_be_focused()
    expect(prompt).to_be_visible()
    field.fill("Zircon")
    expect(dialog.get_by_role("listbox").get_by_role("option").first).to_be_visible()
    expect(dialog.locator("mark").first).to_have_text("Zircon")
    expect(prompt).to_be_hidden()
    field.fill("zzzznosuchtopic9821")
    expect(dialog.locator('[role="status"]')).to_contain_text("No matches")
    expect(dialog.locator("#search-modal-results-list")).to_be_empty()
    expect(field).to_have_attribute("aria-expanded", "false")
    field.clear()
    expect(prompt).to_be_visible()
    field.press("Escape")
    expect(dialog).to_be_hidden()


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_smoke
def test_theme_edges_detect_matching_background_before_padding_transitions(page: Page) -> None:
    from furatena.catalog.theme_audit import _edges

    # The reference screenshot looks identical. Restoring the padding takes time.
    page.set_content("""
        <style>body {margin:0} #main {padding-block:24px 40px; transition:padding 2s}</style>
        <main id="main"><div id="page-root" style="height:100px"></div></main>
    """)
    with pytest.raises(ValueError, match="Unexpected space"):
        _edges(page)
    assert page.locator("#main").get_attribute("style") is None


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_smoke
def test_only_reader_can_reserve_bottom_space(page: Page) -> None:
    from furatena.catalog.theme_audit import _edges

    page.set_viewport_size({"width": 375, "height": 865})
    page.set_content("""
        <main id="main" style="padding-bottom:40px">
          <div id="page-root" data-fura-surface="catalog">Article</div>
        </main>
    """)
    _edges(page)
    page.locator("#page-root").evaluate("el => el.dataset.furaSurface = 'app'")
    with pytest.raises(ValueError, match="Unexpected space"):
        _edges(page)


@pytest.mark.browser
@pytest.mark.browser_smoke
@pytest.mark.browser_full
@pytest.mark.parametrize("width", [390, 1200])
def test_default_home_motion_follows_reading_order(page: Page, width: int) -> None:
    page.set_viewport_size({"width": width, "height": 810})
    page.emulate_media(reduced_motion="no-preference")
    page.add_init_script("""window.intro = [];
        document.addEventListener("animationstart", event => {
            if (event.target.closest('[data-fura-part="home-intro"]'))
                intro.push(event.target);
        });
    """)
    _visit(page)
    hero = page.locator('[data-fura-part="home-intro"]')
    page.wait_for_function("intro.some(el => el.matches('.fura-marketing-cluster'))")
    assert hero.evaluate("""el => {
        const parts = [el.firstElementChild, el.querySelector('h1'),
            el.querySelector('.prose p'), el.querySelector('.fura-marketing-cluster')];
        return parts.every((part, i) => intro.includes(part) &&
            parseFloat(getComputedStyle(part).animationDelay) === .04 * i);
    }""")
    hero.evaluate("el => Promise.all(el.getAnimations({subtree:true}).map(a => a.finished))")
    assert hero.evaluate("""el => {
        const center = item => {
            const box = item.getBoundingClientRect();
            return box.x + box.width / 2;
        };
        return Math.abs(center(el) - center(el.querySelector('h1'))) < 1 &&
            document.documentElement.scrollWidth <= innerWidth &&
            !window.PlumeMotion;
    }""")
    action = hero.locator(".fura-marketing-button")
    action.hover()
    expect(action).to_have_css("translate", "0px -2px")
    page.mouse.down()
    expect(action).to_have_css("scale", "0.985")
    page.mouse.move(0, 0)
    page.mouse.up()
    page.emulate_media(reduced_motion="reduce")
    _visit(page)
    expect(hero.locator("h1")).to_have_css("animation-name", "none")
    action.hover()
    expect(action).to_have_css("translate", "none")
    assert page.evaluate("intro.length") == 0


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_smoke
def test_default_menus_announce_and_reverse_without_stale_focus(page: Page) -> None:
    page.emulate_media(reduced_motion="no-preference")
    page.set_viewport_size({"width": 1200, "height": 810})
    _visit(page)
    menu = page.locator("[data-fura-shell-mega]").first
    trigger = menu.locator("button").first
    panel = menu.locator(".fura-dropdown__menu")
    panel.evaluate("""el => {
        window.menuFades = [];
        el.addEventListener('transitionrun', e => {
            if (e.target === el && e.propertyName === 'opacity')
                menuFades.push(el.previousElementSibling.getAttribute('aria-expanded'));
        });
    }""")
    trigger.hover()
    expect(trigger).to_have_attribute("aria-expanded", "true")
    expect(panel).to_have_css("opacity", "1")
    page.wait_for_function("menuFades.includes('true')")
    panel.locator("a").first.focus()
    page.keyboard.press("Escape")
    expect(trigger).to_be_focused()
    expect(trigger).to_have_attribute("aria-expanded", "false")
    expect(panel).to_have_attribute("inert", "")
    expect(panel).to_have_css("pointer-events", "none")
    page.wait_for_function("menuFades.includes('false')")
    page.keyboard.press("Enter")
    expect(panel).to_have_css("opacity", "1")
    expect(panel).not_to_have_attribute("inert", "")
    # The open menu must receive clicks even where it covers the landing title.
    panel.locator("a").first.click(trial=True)
    page.mouse.click(8, 8)
    expect(panel).to_be_hidden()

    page.set_viewport_size({"width": 390, "height": 810})
    toggle = page.locator('[aria-controls="fura-shell-mobile-nav"]')
    drawer = page.locator("#fura-shell-mobile-nav")
    toggle.click()
    expect(drawer).to_have_attribute("aria-hidden", "false")
    page.keyboard.press("Escape")
    expect(toggle).to_be_focused()
    expect(drawer).to_have_attribute("inert", "")
    page.keyboard.press("Enter")
    expect(drawer.get_by_role("dialog")).to_be_visible()
    page.keyboard.press("Escape")
    expect(drawer).to_be_hidden()
    expect(toggle).to_be_focused()
    toggle.click()
    page.set_viewport_size({"width": 1200, "height": 810})
    expect(toggle).to_have_attribute("aria-expanded", "false")
    assert page.evaluate("document.body.style.overflow") == ""


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_smoke
@pytest.mark.parametrize("width", [390, 1200])
def test_restored_home_binds_each_menu_once(page: Page, width: int) -> None:
    page.set_viewport_size({"width": width, "height": 810})
    _visit(page)
    selector = (
        '[aria-controls="fura-shell-mobile-nav"]'
        if width < 768
        else "[data-fura-shell-mega] button"
    )
    trigger = page.locator(selector).first
    trigger.click()
    # A replacement menu under the pointer receives a fresh pointerenter.
    # Move away while it is pinned open so we measure history restoration alone.
    page.mouse.move(0, 0)
    expect(trigger).to_have_attribute("aria-expanded", "true")
    page.evaluate("""() => {
        const root = document.querySelector('#page-root');
        root.replaceWith(root.cloneNode(true));
        document.body.dispatchEvent(new Event('htmx:before:history:restore', {bubbles: true}));
    }""")
    expect(trigger).to_have_attribute("aria-expanded", "false")
    assert page.evaluate("document.body.style.overflow") == ""
    page.evaluate("""() => {
        for (const name of ['htmx:after:settle'])
            document.body.dispatchEvent(new Event(name));
    }""")
    trigger.click()
    expect(trigger).to_have_attribute("aria-expanded", "true")
    page.keyboard.press("Escape")
    expect(trigger).to_have_attribute("aria-expanded", "false")


@pytest.mark.browser
@pytest.mark.browser_full
def test_default_card_and_tab_feedback(page: Page) -> None:
    page.emulate_media(reduced_motion="no-preference")
    _visit(page, "docs/choices/")
    card = page.locator("a.fura-card--link").first
    card.hover()
    expect(card).to_have_css("translate", "0px -2px")
    page.emulate_media(reduced_motion="reduce")
    expect(card).to_have_css("translate", "none")
    expect(card).to_have_css("transform", "none")
    page.emulate_media(reduced_motion="no-preference")
    _visit(page, "docs/samples/")
    tabs = page.get_by_role("tab")
    tabs.first.focus()
    page.keyboard.press("ArrowRight")
    expect(tabs.nth(1)).to_have_attribute("aria-selected", "true")
    panel = page.get_by_role("tabpanel")
    expect(panel).to_have_css("animation-name", "fura-read")
    page.emulate_media(reduced_motion="reduce")
    expect(panel).to_have_css("animation-name", "none")
    expect(tabs.nth(1)).to_be_focused()


@pytest.mark.browser
@pytest.mark.browser_smoke
@pytest.mark.browser_full
def test_reader_motion_respects_preference_changes(page: Page) -> None:
    from furatena.catalog._scene_audit import _reader_motion

    page.add_init_script("""
        window.articleFaded = false;
        document.addEventListener("animationstart", event => {
            if (event.animationName === "fura-read" &&
                event.target.matches("[data-reader-article] > article")) window.articleFaded = true;
        });
    """)
    page.emulate_media(reduced_motion="no-preference")
    _visit(page, "docs/get-started/")
    page.wait_for_function("window.articleFaded", timeout=3000)
    assert page.locator("[data-reader-article] > article").evaluate(
        "el => getComputedStyle(el).translate === 'none' && getComputedStyle(el).transform === 'none'"
    )
    _reader_motion(page)
    page.reload()
    assert not page.evaluate("window.articleFaded")
    assert page.locator("[data-reader-article] > article").evaluate(
        "el => getComputedStyle(el).animationName !== 'fura-read'"
    )


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_smoke
def test_cover_motion_replacement_and_visual_sensitivity(page: Page) -> None:
    from furatena.catalog._scene_audit import _scenes
    from furatena.catalog.paths import BROWSER_ASSETS

    page.set_content("""
        <main data-plume-timeline="fura-fold">
            <button data-fura-cue>Turn</button>
            <div data-plume-track="leaf" style="background:navy;height:100px"></div>
            <div data-plume-track="imprint">Edition A</div>
        </main>
    """)
    for script in ("plume-motion.js", "fura-scenes.js", "fura-scenes.js"):
        page.add_script_tag(path=BROWSER_ASSETS / "js" / script)
    with pytest.raises(ValueError, match="Expected one fura-press"):
        _scenes(page, 751, expected="fura-press")
    _scenes(page, 751, expected="fura-fold")
    page.evaluate("""() => {
        const el = document.querySelector("main");
        el.addEventListener("click", () => PlumeMotion.getTimeline(el).seek(0),
                            {capture: true, once: true});
    }""")
    with pytest.raises(ValueError, match="one reduced-motion update"):
        _scenes(page, 751, expected="fura-fold")
    page.emulate_media(reduced_motion="no-preference")
    page.evaluate("""() => {
        const el = document.querySelector("main");
        window.oldClock = PlumeMotion.getTimeline(el);
        el.querySelector("button").click();
        el.replaceWith(el.cloneNode(true));
    }""")
    page.wait_for_function("""() => !oldClock.playing &&
        PlumeMotion.getTimeline(document.querySelector("main")) !== undefined""")
    page.emulate_media(reduced_motion="reduce")
    page.add_style_tag(content="[data-plume-track] { visibility: hidden }")
    with pytest.raises(ValueError, match="No painted change"):
        _scenes(page, 751)


@pytest.mark.browser
@pytest.mark.browser_smoke
@pytest.mark.browser_full
def test_motion_recipe_isolation_and_atomic_replay(page: Page) -> None:
    from furatena.catalog.paths import BROWSER_ASSETS

    page.set_content("""
        <div data-plume-timeline="fura-fit"></div>
        <main data-plume-timeline="fura-fold">
            <button data-fura-cue><span>Turn</span></button>
            <div data-plume-track="leaf">Page</div>
            <div data-plume-track="imprint">Foot</div>
        </main>
    """)
    errors: list[str] = []
    page.on(
        "console", lambda message: errors.append(message.text) if message.type == "error" else None
    )
    for script in ("plume-motion.js", "fura-scenes.js", "fura-scenes.js"):
        page.add_script_tag(path=BROWSER_ASSETS / "js" / script)
    assert any("fura-fit" in error for error in errors)
    assert page.evaluate("""() => {
        const clock = PlumeMotion.getTimeline(document.querySelector("main"));
        const seen = [];
        clock.subscribe(p => seen.push(p));
        const button = document.querySelector("button");
        button.replaceWith(button.cloneNode(true));
        seen.length = 0;
        document.querySelector("span").click();
        return seen;
    }""") == [1]


@pytest.mark.browser
@pytest.mark.browser_full
def test_press_waits_for_selected_engraving_and_rejects_broken_image(page: Page) -> None:
    from furatena.catalog._scene_audit import _wait_for_plate

    page.set_content("""
        <main><div data-plume-track="print">
          <img hidden loading="lazy" src="data:,unused">
          <img width="32" height="32" src="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='32' height='32'/%3E">
        </div></main>
    """)
    scene = page.locator("main")
    image = scene.locator("img").last
    image.evaluate("""img => {
        const decode = img.decode.bind(img);
        img.decode = async () => {
            await decode();
            await new Promise(requestAnimationFrame);
            img.dataset.decoded = 'true';
        };
    }""")
    _wait_for_plate(scene)
    assert image.get_attribute("data-decoded") == "true"
    image.evaluate("img => img.src = 'data:,broken'")
    with pytest.raises(ValueError, match="decode the selected"):
        _wait_for_plate(scene)


@pytest.mark.browser
@pytest.mark.browser_full
def test_motion_subject_cannot_hide_behind_changing_siblings(page: Page) -> None:
    from furatena.catalog._scene_audit import _pixels
    from furatena.catalog._scene_contracts import SCENES, check_paint

    for name, (subject, _) in SCENES.items():
        page.set_content(f"""
            <main data-plume-timeline="{name}">
              <div data-plume-track="{subject}" style="height:24px;background:teal"></div>
              <div data-plume-track="other" style="height:48px;background:navy"></div>
            </main>
        """)
        scene = page.locator("main")
        check_paint(scene, name, _pixels(scene.screenshot()))
        scene.locator("div").first.evaluate("el => el.style.visibility = 'hidden'")
        scene.locator("div").last.evaluate("el => el.style.background = 'orange'")
        with pytest.raises(ValueError, match=f"{name}/{subject}"):
            check_paint(scene, name, _pixels(scene.screenshot()))


@pytest.mark.parametrize(
    ("metric", "value"),
    [("finished", 0), ("frames", 1), ("p95", 81), ("max", 351), ("slow", 10), ("duration", 2000)],
)
def test_motion_budget_rejects_regressions(metric: str, value: float) -> None:
    from furatena.catalog._scene_contracts import SCENES, check_budget

    for name, (_, duration) in SCENES.items():
        report: dict[str, float] = {
            "finished": 1,
            "frames": 50,
            "p95": 17,
            "max": 19,
            "slow": 0,
            "duration": duration,
        }
        check_budget(name, report)
        with pytest.raises(ValueError, match=name):
            check_budget(name, {**report, metric: value})


@pytest.mark.browser
@pytest.mark.browser_smoke
@pytest.mark.browser_full
def test_motion_packet_must_follow_its_caption(page: Page) -> None:
    from furatena.catalog._scene_contracts import check_trajectory
    from furatena.catalog.paths import BROWSER_ASSETS

    page.set_content("""
        <main data-plume-timeline="fura-relay">
          <svg viewBox="0 0 560 88" width="320">
            <circle data-plume-track="hop" cx="60" cy="44" r="8"/>
            <circle data-plume-track="hop" cx="280" cy="44" r="8"/>
            <circle data-plume-track="hop" cx="500" cy="44" r="8"/>
            <rect data-plume-track="packet" x="46" y="34" width="28" height="20"/>
          </svg>
          <div data-fura-steps hidden>
            <button data-fura-stop="0">Receive</button>
            <button data-fura-stop="0.5">Advance</button>
            <button data-fura-stop="1">Send</button>
          </div>
          <p data-fura-note="0">Receive</p>
          <p data-fura-note="0.5">Advance</p>
          <p data-fura-note="1">Send</p>
          <button data-fura-cue data-fura-replay hidden>Trace</button>
        </main>
    """)
    for script in ("plume-motion.js", "fura-scenes.js"):
        page.add_script_tag(path=BROWSER_ASSETS / "js" / script)
    scene = page.locator("main")
    check_trajectory(scene, "fura-relay", 0.35)
    page.add_style_tag(content="[data-plume-track=packet] { transform:none!important }")
    with pytest.raises(ValueError, match="packet off path"):
        check_trajectory(scene, "fura-relay", 0.35)
    assert scene.evaluate("el => PlumeMotion.getTimeline(el).progress") == 1


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_smoke
def test_large_catalog_navigation(browser: Browser, tmp_path: Path) -> None:
    """Cover large-catalog controls without checking in a vendor spec or using the network."""
    root = tmp_path / "volume"
    run_command(["init", str(root), "--name", "Volume"])
    (root / "config").mkdir(exist_ok=True)
    (root / "config/autodoc.yaml").write_text(
        "autodoc:\n  python:\n    enabled: false\n"
        "  openapi:\n    enabled: true\n    output_prefix: rest\n    specs: [spec.json]\n"
    )
    schema = {"type": "object", "properties": {f"field{i}": {"type": "string"} for i in range(12)}}
    query = {"in": "query", "name": "per_page", "schema": {"type": "integer"}}
    paths = {
        f"/records/{i:02}": {
            "delete" if i == 2 else "get": {
                "operationId": f"read{i:02}",
                "summary": f"Read record {i:02}",
                "tags": ["records" if i < 34 else "jobs"],
                "parameters": [{"$ref": "#/components/parameters/page"}]
                + [dict(query, name=f"option{j}") for j in range(8)],
                "responses": {
                    "200": {
                        "description": "OK",
                        "content": {"application/json": {"schema": schema}},
                    }
                },
            }
        }
        for i in range(40)
    }
    (root / "spec.json").write_text(
        json.dumps(
            {
                "openapi": "3.1.0",
                "info": {"title": "Volume", "version": "1.0.0"},
                "paths": paths,
                "components": {"parameters": {"page": query}},
            }
        )
    )
    for i in range(28):
        headings = "".join(f"## Heading {j}\n\nText.\n\n" for j in range(8))
        (root / f"content/docs/guides/item{i}.md").write_text(
            f"---\ntitle: Item {i}\n---\n\n{headings}"
        )
    args = ["--app-root", str(root), "build", "--full", "--base-path", "/manual"]
    with pytest.MonkeyPatch.context() as env, ThreadPoolExecutor(max_workers=1) as worker:
        env.delenv("FURA_PLAYGROUND_URL", raising=False)
        result = worker.submit(run_command, args).result()
        assert result is None or result.ok, result
    public = root / "public"
    index = (public / "rest/index.html").read_text()
    assert all(f'href="/manual/rest/volume/read{i:02}/"' in index for i in range(40))
    tab = browser.new_page(viewport={"width": 1440, "height": 860}, reduced_motion="reduce")
    try:
        _serve_export(tab, public)
        _visit(tab, "rest/")
        rows = tab.locator(".fura-endpoints > li:visible")
        expect(rows).to_have_count(12)
        tab.keyboard.press("Control+k")
        tab.locator("#search-modal-input").fill("records")
        expect(tab.locator("#search-modal-results-list a").first).to_contain_text("GET")
        tab.keyboard.press("Escape")
        resources = tab.locator(".fura-resource-list button[value]")
        tab.get_by_role("button", name="Sort by operation count").click()
        expect(resources.first).to_have_attribute("value", "records")
        tab.get_by_role("button", name="Pin jobs").click()
        expect(resources.first).to_have_attribute("value", "jobs")
        tab.reload()
        expect(tab.get_by_role("button", name="Pin jobs")).to_have_attribute("aria-pressed", "true")
        tab.get_by_label("Filter API resources").fill("job")
        expect(tab.locator(".fura-resource-list button[value]:visible")).to_have_count(1)
        resources.first.click()
        expect(rows).to_have_count(6)
        tab.locator(".fura-resource-all").click()
        expect(rows).to_have_count(12)
        tab.locator(".fura-operation-pages").get_by_text("Next").click()
        expect(rows.first).to_contain_text("/records/12")
        field = tab.locator(".fura-jump input")
        field.fill("nothing-matches")
        expect(tab.locator(".fura-jump [role=status]")).to_be_visible()
        origin = field.bounding_box()
        assert origin
        expect(tab.locator(".fura-resource-all span")).to_have_text("0")
        field.fill("/records/39")
        expect(tab.locator(".fura-resource-all span")).to_have_text("1")
        expect(resources.first).to_contain_text("1")
        expect(field).to_be_visible()
        position = field.bounding_box()
        assert position and abs(origin["y"] - position["y"]) < 1
        expect(rows).to_have_count(1)
        field.press("Enter")
        expect(tab.locator(".fura-all-operations")).to_have_attribute("href", "/manual/rest/")
        expect(tab.locator(".fura-api-links li[data-operation]")).to_have_count(6)
        expect(tab.locator(".fura-api-links [aria-current=page]")).to_contain_text("/records/39")
        expect(tab.locator("[data-local-field=per_page]")).to_be_visible()
        tab.locator("[data-local-fields] details summary").click()
        tab.get_by_placeholder("Filter optional parameters").fill("option7")
        expect(tab.locator("details [data-local-field]:visible")).to_have_count(1)
        tab.get_by_placeholder("Filter response fields").fill("field11")
        expect(tab.locator(".fura-response-fields [data-variant]:visible")).to_have_count(1)
        tab.go_back()
        expect(field).to_have_value("/records/39")
        expect(rows).to_have_count(1)
        expect(tab.locator(".fura-inspector h3")).to_have_text("Read record 39")
        _visit(tab, "docs/guides/item27/")
        sidebar = tab.get_by_placeholder("Filter this section")
        expect(sidebar).to_be_visible()
        expect(tab.locator(".nav-search-trigger:visible")).to_have_count(1)
        expect(
            tab.locator('#docs-sidebar .chirp-theme-docs-nav a[aria-current="page"]')
        ).to_be_visible()
        sidebar.fill("Item 13")
        expect(tab.locator("div[data-tree-filter] a")).to_have_count(1)
        sidebar.fill("")
        tab.keyboard.press("Control+k")
        tab.locator("#search-modal-input").fill("# Heading 7")
        expect(tab.locator("#search-modal-results-list a")).to_have_count(1)
        tab.locator("#search-modal-input").press("Enter")
        expect(tab).to_have_url(re.compile("#heading-7$"))
        expect(tab.locator("#search-modal")).not_to_be_visible()
    finally:
        tab.close()


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_smoke
def test_vanilla_code_contrast(page: Page) -> None:
    from furatena.catalog.theme_audit import check_code_blocks

    _visit(page, "docs/guides/play/")
    expect(page.locator(".code-block-wrapper pre code").first).to_be_visible()
    for mode in ("light", "dark"):
        page.locator("html").evaluate("(el, theme) => el.dataset.theme = theme", mode)
        page.wait_for_function(_COLORS_SETTLED)
        check_code_blocks(page)


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_smoke
def test_candidate_rejects_unreadable_code(page: Page, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from scripts.migrated_readers import _measure

    _visit(page, "docs/guides/play/")
    page.add_style_tag(content="* {transition: none !important}")
    page.emulate_media(color_scheme="light")
    page.evaluate("document.fonts.ready")
    code = page.locator(".code-block-wrapper pre code").first
    code.evaluate("el => el.style.cssText = 'background: white; color: #fafafa'")

    def measure() -> None:
        _measure(
            page,
            390,
            require_backlinks=False,
            python_index=False,
            baseline=False,
            deployed_version=None,
            view={},
            image=None,
        )

    with pytest.raises(ValueError, match=r"contrast.*console\.log"):
        measure()
    code.evaluate("el => el.removeAttribute('style')")
    measure()


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_smoke
def test_deployed_and_candidate_titles_are_not_interchangeable(
    page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from scripts.migrated_readers import _measure

    _visit(page, "docs/guides/play/")
    page.add_style_tag(content="* {transition: none !important}")

    def measure(version: str | None) -> None:
        _measure(
            page,
            390,
            require_backlinks=False,
            python_index=False,
            baseline=False,
            deployed_version=version,
            view={},
            image=None,
        )

    measure(None)
    with pytest.raises(AssertionError, match="expected 32px title, got 29px"):
        measure("0.8.6")
    page.keyboard.press("Escape")
    page.add_style_tag(content='[data-fura-part="article-title"] {font-size:32px!important}')
    measure("0.8.6")
    with pytest.raises(AssertionError, match="expected 29px title, got 32px"):
        measure(None)


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_responsive
@pytest.mark.parametrize(("width", "mode"), [(320, "light"), (390, "dark"), (1280, "light")])
def test_code_viewer_follows_reader_controls(page: Page, width: int, mode: str) -> None:
    page.set_viewport_size({"width": width, "height": 844})
    page.emulate_media(color_scheme="dark" if mode == "light" else "light")
    _visit(page, "docs/guides/play/")
    page.locator("html").evaluate("(el, theme) => el.dataset.theme = theme", mode)
    block = page.locator(".code-block-wrapper").first
    expand = block.get_by_role("button", name="Expand code")
    expand.click()
    viewer = page.get_by_role("dialog", name="Code example")
    page.evaluate("document.fonts.ready")
    page.wait_for_function(_COLORS_SETTLED)
    paper = block.evaluate("el => getComputedStyle(el).backgroundColor")
    expect(viewer).to_have_css("background-color", paper)
    expect(viewer.locator("pre")).to_have_text(block.locator("pre").text_content() or "")
    token = block.locator("code span").first
    expect(viewer.locator("code span").first).to_have_css(
        "color", token.evaluate("el => getComputedStyle(el).color")
    )
    for bar, size in (
        (block.locator(".code-header-inline"), 24),
        (viewer.locator(".fura-code-toolbar"), 30),
    ):
        assert bar.evaluate(
            """(bar, size) => {
                const center = el => el.getBoundingClientRect().top + el.getBoundingClientRect().height / 2;
                const mid = bar.getBoundingClientRect().top + bar.clientHeight / 2;
                const buttons = [...bar.querySelectorAll('button')].filter(el => el.offsetWidth);
                return buttons.length === 4 && buttons.every(el =>
                    el.offsetHeight === size && el.offsetWidth === size &&
                    Math.abs(center(el) - mid) < 1 &&
                    Math.abs(center(el.querySelector('svg')) - mid) < 1);
            }""",
            40 if width < 1024 else size,
        )
    select = viewer.get_by_label("Code examples")
    assert select.evaluate("el => el.offsetWidth === el.closest('dialog').clientWidth")
    viewer.get_by_role("button", name="Edit").click()
    editor = viewer.get_by_label("Edit example")
    expect(editor).to_be_focused()
    expect(editor).to_have_css("background-color", paper)
    assert editor.evaluate("el => el.offsetWidth === el.closest('dialog').clientWidth")
    editor.fill("<b>my draft</b>")
    select.select_option(index=1)
    select.select_option(index=0)
    expect(viewer.locator("pre")).to_have_text("<b>my draft</b>")
    page.evaluate("""() => Object.defineProperty(navigator, 'clipboard', {
        configurable: true, value: {writeText: async text => {window.copied = text}}
    })""")
    viewer.get_by_role("button", name="Copy code").click()
    expect(viewer.get_by_role("status")).to_have_text("Copied")
    assert page.evaluate("window.copied") == "<b>my draft</b>"
    viewer.get_by_role("button", name="Close").click()
    expect(expand).to_be_focused()


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_smoke
def test_run_isolated_examples(page: Page) -> None:
    _visit(page, "docs/guides/play/")
    block = page.locator(".code-block-wrapper").first
    block.locator("[data-try-code]").click()
    expect(block.get_by_label("Example output")).to_have_text("3,6")
    block.locator("[data-inline-edit]").click()
    inline = block.get_by_label("Edit inline example")
    inline.fill("console.log(40 + 2)")
    inline.press("Control+Enter")
    expect(block.get_by_label("Example output")).to_have_text("42")
    block.locator("[data-expand-code]").click()
    viewer = page.locator(".fura-code-viewer")
    result = viewer.get_by_label("Example output")
    expect(viewer.locator("pre")).to_have_text("console.log(40 + 2)")
    viewer.get_by_role("button", name="Edit").click()
    editor = viewer.get_by_label("Edit example")
    editor.fill("console.log(typeof document, typeof localStorage)")
    editor.press("Control+Enter")
    expect(result).to_have_text("undefined undefined")
    editor.fill("await fetch('https://manual.test/no-network')")
    editor.press("Control+Enter")
    expect(viewer.get_by_role("status")).to_contain_text("Error")
    expect(result).to_contain_text("TypeError")
    editor.fill("while(true){}")
    editor.press("Control+Enter")
    viewer.get_by_role("button", name="Stop").click()
    expect(viewer.get_by_role("status")).to_have_text("Stopped")
    viewer.get_by_label("Code examples").select_option(index=1)
    viewer.get_by_role("button", name="Run").click()
    expect(result).to_have_text("10")
    viewer.get_by_label("Code examples").select_option(index=2)
    viewer.get_by_role("button", name="Validate").click()
    expect(result).to_contain_text('"example": true')
    page.keyboard.press("Escape")
    expect(page.locator("iframe[title='Example runtime']")).to_have_count(0)


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_smoke
@pytest.mark.parametrize("width", [320, 1280])
def test_run_requires_a_standalone_example(page: Page, width: int) -> None:
    # Like the JSON validator, Run applies to the current code in either toolbar.
    page.set_viewport_size({"width": width, "height": 844})
    _visit(page, "docs/guides/handlers/")
    blocks = page.locator(".code-block-wrapper")
    expect(blocks).to_have_count(6)
    expect(page.get_by_role("button", name="Run", exact=True)).to_have_count(1)
    block = blocks.first
    block.get_by_role("button", name="Edit example").click()
    editor = block.get_by_label("Edit inline example")
    expect(editor).to_be_focused()
    expect(editor).to_have_value(re.compile('return "Hello"'))
    editor.press("Control+Enter")
    expect(block.locator(".fura-console")).to_have_count(0)
    editor.fill('return "Hi"')
    editor.press("Control+Enter")
    expect(block.get_by_label("Example output")).to_contain_text("Put return inside a function")
    editor.fill('print("Hello")')
    block.get_by_role("button", name="Run").click()
    expect(block.get_by_label("Example output")).to_have_text("Hello")
    block.get_by_role("button", name="Reset example").click()
    expect(block.get_by_role("button", name="Run")).to_have_count(0)
    block.get_by_role("button", name="Expand code").click()
    viewer = page.get_by_role("dialog", name="Code example")
    run = viewer.get_by_role("button", name="Run")
    expect(run).to_have_count(0)
    viewer.get_by_role("button", name="Edit").click()
    draft = viewer.get_by_label("Edit example")
    draft.fill("print(6 * 7)")
    draft.press("Control+Enter")
    expect(viewer.get_by_label("Example output")).to_have_text("42")
    viewer.get_by_role("button", name="Reset").click()
    expect(run).to_have_count(0)
    viewer.get_by_label("Code examples").select_option(index=5)
    run.click()
    expect(viewer.get_by_label("Example output")).to_have_text("42")
    viewer.get_by_role("button", name="Close").click()
    expect(block.get_by_role("button", name="Expand code")).to_be_focused()
    expect(block.locator("pre")).to_have_text('return "Hello"')
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_smoke
def test_static_example_search_finds_card_and_tab_labels(page: Page) -> None:
    _visit(page, "docs/get-started/")
    page.keyboard.press("Control+k")
    search = page.locator("#search-modal-input")
    for term in ("Tourmaline", "Quicksilver", "Tungsten", "frobnicate"):
        search.fill(term)
        expect(page.locator("#search-modal [role=option]").first).to_have_attribute(
            "href", "/manual/docs/examples/#running"
        )
    search.press("Enter")
    expect(page).to_have_url(_ORIGIN + "/manual/docs/examples/#running")
    expect(page.locator("#running")).to_be_in_viewport()


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_smoke
def test_saved_outline_reopens_in_prefixed_export(page: Page) -> None:
    _visit(page, "docs/tutorials/")
    outline = page.locator("[data-reader-outline]")
    outline.locator("summary").click()
    outline.get_by_role("button", name="Bookmark · Setup").click()
    page.reload()
    page.keyboard.press("Control+k")
    saved = page.locator("[data-reading=saved]")
    expect(saved).to_have_count(1)
    expect(saved).to_have_attribute("href", "#setup")
    expect(page.locator("#search-modal a[href='#setup']:visible")).to_have_count(1)
    saved.click()
    expect(page).to_have_url(_ORIGIN + "/manual/docs/tutorials/#setup")
