"""Reader parity on a real starter export, including the Markdown downloads."""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest
from playwright.sync_api import Browser, Page, Route, sync_playwright
from playwright.sync_api import Error as PlaywrightError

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
        ("partial", "Zircon introduction", "## Zircon\n\nOther boundary text."),
        ("different", "Reference", "# Read the API\n\n## Details"),
        ("later", "Notes", "Read this first.\n\n# Notes"),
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
        ("guides/two", "Second guide", "Second steps."),
        ("stack/_index", "Resources", ":::{child-cards}\n:columns: 1\n:::{/child-cards}"),
        ("stack/first", "Introduction", "Start here."),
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
            "export",
            "--fresh",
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
    public = manual / "public"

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

    tab = browser.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    tab.route("**/*", serve)
    try:
        yield tab
    finally:
        tab.close()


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
def test_redundant_title_keeps_inbound_fragment_and_subheading(page: Page) -> None:
    _visit(page, "docs/get-started/#installation")
    assert page.locator("#installation").count() == 1
    assert page.locator("#installation").is_visible()
    assert page.locator("article h2").all_inner_texts() == ["Installation"]
    assert page.locator("#main h1:visible").all_inner_texts() == ["Installation"]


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
def test_flowchart_paint_under_live_style_policy(manual: Path, page: Page, scheme: str) -> None:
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
    from furatena.catalog import DocCatalog
    from furatena.catalog.check import check_content_lint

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
def test_reader_palette_and_sibling_navigation(page: Page, scheme: str) -> None:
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
    sibling = '.chirp-theme-doc-catalog__primary a[href$="/docs/stack/"]'
    assert page.locator(sibling).is_visible()
    assert css(sibling + " strong", "opacity") == "1"
    sections = page.get_by_role("button", name="All sections", exact=True)
    assert sections.locator("span").is_hidden()
    assert sections.get_attribute("title") is None
    hint = "el => getComputedStyle(el, '::after').content"
    assert sections.evaluate(hint) == "none"
    sections.hover()
    assert sections.evaluate(hint) == '"All sections"'
    page.keyboard.press("Escape")
    assert sections.evaluate(hint) == "none"
    page.mouse.move(0, 0)
    sections.focus()
    page.keyboard.press("Tab")
    page.keyboard.press("Shift+Tab")
    assert sections.evaluate(hint) == '"All sections"'
    page.keyboard.press("Enter")
    assert page.locator("#reader-sections").is_visible()
    assert sections.evaluate(hint) == "none"
    page.keyboard.press("Escape")
    page.locator(sibling).click()
    page.wait_for_function("location.pathname === '/manual/docs/stack/'", timeout=5000)
    page.locator(".docs-content").get_by_text("Introduction", exact=True).first.wait_for(
        timeout=5000
    )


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
def test_mobile_rail_uses_site_mark_and_wraps_long_labels(page: Page) -> None:
    _visit(page, "docs/guides/ink/")
    page.locator(".docs-sidebar-toggle").click()
    rail = page.locator(".chirp-theme-doc-catalog__primary")
    mark = rail.locator(".chirp-theme-doc-catalog-rail__brand-mark")
    assert mark.is_visible()
    assert mark.inner_text().strip()
    assert mark.evaluate("el => getComputedStyle(el).backgroundImage") == "none"
    label = rail.get_by_text("Quality and Operations", exact=True)
    assert label.is_visible()
    assert label.evaluate("""el => {
        const col = el.closest('.chirp-theme-doc-catalog__primary').getBoundingClientRect();
        const box = el.getBoundingClientRect();
        return box.left >= col.left && box.right <= col.right && el.scrollWidth <= el.clientWidth;
    }""")
    page.keyboard.press("Escape")
    assert not rail.is_visible()
