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
        ("different", "Reference", "# Read the API\n\n## Details"),
        ("later", "Notes", "Read this first.\n\n# Notes"),
        ("choices", "Choices", _cards("1-2-3")),
        ("fixed", "Fixed", _cards("3")),
        ("pair", "Pair", _cards("1-2")),
        (
            "commands",
            "Commands",
            "::::{tabs}\n### From Source\n\n~~~bash\ngit clone https://example.org/organization/example-manual.git project\n~~~\n::::{/tabs}\n\n"
            "::::{steps}\n### Build\n\n~~~bash\nmake build EXTRA_ARGUMENTS=keep-this-entire-command-readable-on-mobile\n~~~\n::::{/steps}",
        ),
        ("literal", "Literal", "~~~md\n# Literal\n~~~"),
        ("guides/_index", "Guides", ":::{child-cards}\n:columns: 1-2-3\n:::{/child-cards}"),
        ("guides/one", "First guide", "First steps."),
        ("guides/two", "Second guide", "Second steps."),
        ("stack/_index", "Resources", ":::{child-cards}\n:columns: 1\n:::{/child-cards}"),
        ("stack/first", "Introduction", "Start here."),
        ("stack/second", "Next", "Keep reading."),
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
def test_redundant_title_keeps_inbound_fragment_and_subheading(page: Page) -> None:
    _visit(page, "docs/get-started/#installation")
    assert page.locator("#installation").count() == 1
    assert page.locator("#installation").is_visible()
    assert page.locator("article h2").all_inner_texts() == ["Installation"]
    assert page.locator("#main h1:visible").all_inner_texts() == ["Installation"]


@pytest.mark.browser
@pytest.mark.browser_responsive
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
@pytest.mark.parametrize(
    ("slug", "source", "columns", "expected"),
    [
        ("choices", "choices.md", "1-2-3", [1, 2, 3]),
        ("pair", "pair.md", "1-2", [1, 2, 2]),
        ("guides", "guides/_index.md", "1-2-3", [1, 2, 3]),
        ("stack", "stack/_index.md", "1", [1, 1, 1]),
    ],
)
def test_responsive_grid_or_located_diagnostic(
    manual: Path, page: Page, slug: str, source: str, columns: str, expected: list[int]
) -> None:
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
    if counts == expected:
        assert grid.get_attribute("data-fura-cols") == columns
        return
    result = run_command(
        ["--app-root", str(manual), "check", "--content-only", "--warnings-as-errors"]
    )
    assert result is not None
    assert any(
        (d.source_path or "").endswith(source)
        and d.line
        and columns in d.message
        and "column" in d.message.lower()
        for d in result.diagnostics
    ), (counts, grid.get_attribute("data-fura-cols"), result.diagnostics)


@pytest.mark.browser
@pytest.mark.browser_responsive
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
@pytest.mark.browser_responsive
def test_nested_code_controls_leave_first_line_clear(page: Page) -> None:
    _visit(page, "docs/commands/")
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
