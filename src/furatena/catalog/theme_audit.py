"""Offline visual checks for a staged Furatena site. Requires Playwright and the selected browser."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import unquote, urlsplit

from PIL import ImageChops

from furatena.catalog._scene_audit import _pixels, _reader_motion, _reader_trigger, _scenes

if TYPE_CHECKING:
    from playwright.sync_api import FloatRect, Page, Route


# Ship Plume's browser probe with the audit, outside the public site assets.
WIDE_PROBE = Path(__file__).with_name("_wide_probe.js").read_text(encoding="utf-8")
WIDE_WIDTHS = (1440, 1920, 2048, 2560, 3440, 3840, 4096, 5120)


def check_wide_layout(page: Page) -> None:
    """Check the loaded homepage once, independently of reader and theme interactions."""
    original = page.viewport_size
    if original is None:
        raise ValueError("Wide layout checks require a fixed browser viewport.")
    peaks = {}
    try:
        for width in WIDE_WIDTHS:
            page.set_viewport_size({"width": width, "height": original["height"]})
            result = page.evaluate(WIDE_PROBE, peaks)
            peaks = result["peaks"]
            if result["issues"]:
                details = "; ".join(result["issues"])
                raise ValueError(
                    f"The wide layout check failed for {page.url} at {width}px. {details}."
                )
    finally:
        page.set_viewport_size(original)


def _asset(root: Path, prefix: str, url: str) -> Path | None:
    path = unquote(urlsplit(url).path)
    if not path.startswith(prefix):
        return None
    target = root / path.removeprefix(prefix)
    if target.is_dir():
        target /= "index.html"
    target = target.resolve()
    return target if target.is_relative_to(root) and target.is_file() else None


def _edges(page: Page) -> None:
    # A same-frame reference avoids platform font and antialiasing differences.
    # Compare only the painted top edge, then independently check both insets.
    shell = page.locator("#main")
    region: FloatRect = {"x": 0, "y": 0, "width": page.evaluate("innerWidth"), "height": 32}
    # WebKit can finish navigation before the hero image is decoded. A late
    # first paint between the two shots looks exactly like a spurious inset.
    page.evaluate(
        """async height => {
        const images = [...document.images].filter(img => {
            const box = img.getBoundingClientRect();
            return box.top < height && box.bottom > 0 && box.width > 0 && img.currentSrc;
        });
        if (!images.length) return;
        await Promise.all(images.map(img => img.decode()));
        await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
    }""",
        region["height"],
    )
    actual = _pixels(page.screenshot(clip=region, animations="disabled"))
    # Restoring the inline style can start a transition from the reference layout.
    # Measure the real geometry before making any changes, even in reduced motion.
    flush_layout = shell.evaluate("""el => {
        const root = el.querySelector(':scope > #page-root');
        const box = root.getBoundingClientRect();
        // Catalog readers reserve space below the article on small screens.
        const reader = root.dataset.furaSurface === 'catalog';
        return box.top === el.getBoundingClientRect().top && box.width === el.clientWidth &&
            (reader || parseFloat(getComputedStyle(el).paddingBottom) === 0);
    }""")
    previous = shell.get_attribute("style")
    try:
        shell.evaluate("el => el.style.setProperty('padding-block', '0', 'important')")
        flush = _pixels(page.screenshot(clip=region, animations="disabled"))
    finally:
        if previous is None:
            shell.evaluate("el => el.removeAttribute('style')")
        else:
            shell.evaluate("(el,s) => el.setAttribute('style',s)", previous)
    red, green, blue = ImageChops.difference(actual, flush).split()
    diff = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    if sum(diff.histogram()[10:]) >= actual.width:
        raise ValueError("Painted top edge differs from the flush shell. Check the cover marker.")
    if not flush_layout:
        raise ValueError("Unexpected space above, below or beside the page. Check shell padding.")


def _contrast(page: Page, selector: str) -> None:
    """Check solid text/background pairs. Artwork needs separate visual review."""
    issues = page.evaluate(
        """selector => {
        const paint = document.createElement('canvas').getContext('2d', {willReadFrequently:true});
        function rgba(color) {
            paint.clearRect(0, 0, 1, 1);
            paint.fillStyle = color;
            paint.fillRect(0, 0, 1, 1);
            return paint.getImageData(0,0,1,1).data;
        }
        function luminance([r,g,b]) {
            const channel = x => (x/=255) <= .04045 ? x/12.92 : ((x+.055)/1.055)**2.4;
            return .2126*channel(r) + .7152*channel(g) + .0722*channel(b);
        }
        const failures = [];
        for (const el of document.querySelectorAll(selector)) {
            if (!el.offsetWidth || !el.offsetHeight || el.matches(':disabled')) continue;
            const style = getComputedStyle(el);
            const fg = rgba(style.color);
            for (let parent=el; parent; parent=parent.parentElement) {
                const surface = getComputedStyle(parent);
                if (surface.backgroundImage !== 'none') break;
                const bg = rgba(surface.backgroundColor);
                if (!bg[3]) continue;
                if (bg[3] !== 255 || fg[3] !== 255) break;
                const light = luminance(fg), dark = luminance(bg);
                const ratio = (Math.max(light,dark)+.05)/(Math.min(light,dark)+.05);
                const large = parseFloat(style.fontSize) >= (Number(style.fontWeight)>=700 ? 18.66 : 24);
                if (ratio < (large || !el.innerText.trim() ? 3 : 4.5)) {
                    failures.push([el.className, el.innerText.slice(0,30), ratio.toFixed(2)]);
                }
                break;
            }
        }
        return failures;
    }""",
        selector,
    )
    if issues:
        raise ValueError(
            f"Insufficient foreground contrast against the background. Check {issues[:5]}."
        )


def check_code_blocks(page: Page) -> None:
    """Raise ValueError for low contrast, clipped code or toolbars covering examples."""
    issues = page.locator(".code-block-wrapper:visible").evaluate_all(
        """blocks => blocks.flatMap(block => {
            const pre = block.querySelector('pre');
            const toolbar = block.querySelector('.code-header-inline');
            if (!pre || !toolbar) return [];
            const range = document.createRange();
            range.selectNodeContents(pre.querySelector('code') || pre);
            const first = [...range.getClientRects()].find(rect => rect.width > 0);
            const controls = [...toolbar.children].map(el => el.getBoundingClientRect());
            const hidden = pre.scrollWidth > pre.clientWidth + 1 &&
                !['auto', 'scroll'].includes(getComputedStyle(pre).overflowX);
            const overlap = first && controls.some(rect =>
                rect.height && rect.bottom > first.top && rect.top < first.bottom);
            return overlap || hidden ? [pre.innerText.slice(0, 45)] : [];
        })"""
    )
    if issues:
        raise ValueError(f"Code is clipped or covered by the toolbar. Check {issues[:3]}.")
    _contrast(
        page,
        ".code-block-wrapper :is(pre code, pre code span[class^=syntax-], "
        ".code-language, .code-copy-button), "
        '#page-root[data-fura-surface="app"] .docs-content :is(strong, :not(pre) > code)',
    )


def _reader_targets(page: Page, selector: str) -> None:
    """Check the actual hit areas, including branded controls in compact headers."""
    missed = page.locator(selector).evaluate_all("""controls => controls.flatMap(el => {
        const style = getComputedStyle(el);
        const size = parseFloat(style.getPropertyValue('--reader-target'));
        const box = el.getBoundingClientRect();
        if (!box.width || !box.height || style.visibility === 'hidden') return [];
        if (box.width >= size && box.height >= size) return [];
        return [el.getAttribute('aria-label') || el.textContent.trim() || el.className];
    })""")
    if missed:
        raise ValueError(f"Reader controls smaller than the target size: {', '.join(missed)}")


def _reader(page: Page) -> None:
    from playwright.sync_api import expect

    guide = page.locator("[data-reader-guide]")
    expect(guide).to_have_attribute("data-ready", "true")
    _reader_targets(
        page,
        ".docs-bar :is(.nav-search-trigger, [data-fura-theme-switch], .theme-dropdown__button)",
    )
    focus = page.locator("[data-reader-focus]")
    if page.evaluate("""() => matchMedia(document.querySelector('.vanilla-page')
            ? '(min-width: 48rem)' : '(min-width: 64rem)').matches"""):
        expect(focus).to_be_visible()
        for state in ("true", "false"):
            focus.press("Enter")
            expect(focus).to_have_attribute("aria-pressed", state)
    else:
        expect(focus).to_be_hidden()
        expect(focus).to_have_attribute("aria-pressed", "false")
    toggle = guide.locator("[data-reader-toggle]")
    more = page.locator('[data-fura-part="page-actions-trigger"]')
    for name in ("sections", "formats", "links", "agent"):
        if name == "formats" and toggle.is_visible():
            expect(toggle).to_have_attribute("aria-expanded", "false")
            toggle.press("Enter")
            expect(toggle).to_have_attribute("aria-expanded", "true")
        trigger = _reader_trigger(page, name)
        sheet = guide.locator(f"#reader-{name}")
        expect(trigger).to_be_visible()
        trigger.press("Enter")
        expect(sheet).to_be_visible()
        if not sheet.evaluate("""el => {
            const b=el.getBoundingClientRect();
            return b.x>=0 && b.y>=0 && b.right<=innerWidth+1 && b.bottom<=innerHeight+1 &&
                el.scrollWidth<=el.clientWidth+1;
        }"""):
            raise ValueError(f"The {name} reader panel extends beyond the visible viewport.")
        _reader_targets(page, f"#reader-{name} :is(button[popovertargetaction], summary)")
        _contrast(page, f"#reader-{name} :is(a,button,input)")
        page.keyboard.press("Escape")
        expect(sheet).to_be_hidden()
        expect(trigger).to_be_focused()
        if name == "sections" and page.locator("#docs-sidebar[data-open]").count():
            page.keyboard.press("Escape")
    if page.locator('[data-fura-part="page-actions-menu"]').is_visible():
        page.keyboard.press("Escape")
        expect(more).to_be_focused()
        expect(page.locator('[data-fura-part="page-actions-menu"]')).to_be_hidden()
    if toggle.is_visible():
        page.keyboard.press("Escape")
        expect(toggle).to_have_attribute("aria-expanded", "false")
        expect(toggle).to_be_focused()


def _controls(page: Page, theme: str) -> None:
    from playwright.sync_api import expect

    switch = page.locator("[data-fura-theme-switch]:visible").first
    if switch.count():
        for mode in ("light" if theme == "dark" else "dark", theme):
            switch.click()
            expect(page.locator("html")).to_have_attribute("data-theme", mode)
            expect(switch).to_have_attribute("aria-checked", str(mode == "dark").lower())
            if switch.evaluate("el => !!el.closest('.docs-site')"):
                expect(switch.locator("svg:visible")).to_have_count(1)
    primary = ".fura-marketing-button--primary"
    _contrast(page, primary)
    button = page.locator(primary + ":visible").first
    if button.count():
        button.hover()
        _contrast(page, primary)
        page.mouse.move(0, 0)


def _search(page: Page, root: Path, prefix: str) -> None:
    from playwright.sync_api import expect

    dialog = page.locator("#search-modal")
    field = dialog.locator("#search-modal-input")
    trigger = page.locator(".nav-search-trigger:visible").first
    if trigger.count():
        trigger.focus()
        trigger.press("Enter")
    else:
        page.keyboard.press("Control+k")
    expect(field).to_be_focused()
    expect(dialog.locator("#search-modal-empty")).to_be_visible()
    # The field includes the search icon and surrounding padding.
    dialog.locator(".search-modal__close").focus()
    dialog.locator(".search-modal__input-wrapper").click(position={"x": 8, "y": 8})
    expect(field).to_be_focused()
    field.fill("get")
    options = dialog.get_by_role("listbox").get_by_role("option")
    expect(options.nth(1)).to_be_visible()
    expect(dialog.locator("#search-modal-empty")).to_be_hidden()
    expect(options.first).to_have_attribute("aria-selected", "true")
    picker = dialog.locator(".search-suggestion-filters")
    if picker.is_visible() and not picker.evaluate("""el => {
        const row = parseFloat(getComputedStyle(el).getPropertyValue('--reader-row'));
        const rect = el.getBoundingClientRect();
        return rect.height === row && rect.left >= 0 && rect.right <= innerWidth;
    }"""):
        raise ValueError("The section picker must fit in one reader row.")
    _contrast(
        page,
        "#search-modal :is(input,button,select,.docs-all-results,.search-modal__result-title,.search-modal__result-snippet,.search-modal__result-badge)",
    )
    before = _pixels(options.first.screenshot(animations="disabled"))
    field.press("ArrowDown")
    expect(options.nth(1)).to_have_attribute("aria-selected", "true")
    after = _pixels(options.first.screenshot(animations="disabled"))
    if before.size == after.size and not ImageChops.difference(before, after).getbbox():
        raise ValueError(
            "Keyboard selection did not change the painted result. Check the active style."
        )
    for link in [options.nth(1), dialog.locator("[data-search-all]")]:
        if not _asset(root, prefix, link.evaluate("el => el.href")):
            raise ValueError(
                f"The selected search destination is missing from the export. Check {link.get_attribute('href')}."
            )
    footer = dialog.locator("[data-search-all]")
    if not footer.evaluate("""el => {
        const b=el.getBoundingClientRect();
        return b.right<=innerWidth && b.left>=0 && b.bottom<=innerHeight &&
          el.contains(document.elementFromPoint(b.x+b.width/2,b.y+b.height/2));
    }"""):
        raise ValueError("The full search link is clipped or covered. Check the dialog footer.")
    field.fill("zzzznosuchtopic9821")
    expect(dialog.locator('[role="status"]')).to_contain_text("No matches")
    expect(options).to_have_count(0)
    expect(dialog.locator(".search-modal__no-results-text")).to_have_count(0)
    field.press("Escape")
    expect(dialog).to_be_hidden()
    if trigger.count():
        expect(trigger).to_be_focused()
    page.keyboard.press("Control+k")
    expect(field).to_have_value("")
    dialog.get_by_role("button", name="Close search").click()
    expect(dialog).to_be_hidden()


def audit(
    root: Path,
    prefix: str,
    start: str = "",
    *,
    expect_scene: str | None = None,
    engine: str = "chromium",
    seed: int | None = None,
) -> None:
    """Exercise the staged site at its deployment prefix, starting at a relative route."""
    from playwright.sync_api import sync_playwright

    root = root.resolve()
    prefix = "/" + prefix.strip("/") + "/" if prefix.strip("/") else "/"
    base = "https://layout.test" + prefix
    cover = root / "index.html"
    interactive = cover.is_file() and "data-fura-cue" in cover.read_text(encoding="utf-8")

    def serve(route: Route) -> None:
        url = route.request.url
        path = _asset(root, prefix, url) if url.startswith(base) else None
        if path:
            route.fulfill(path=path)
        else:
            route.fulfill(status=404, body="Missing asset")

    with sync_playwright() as pw:
        engines = {"chromium": pw.chromium, "firefox": pw.firefox, "webkit": pw.webkit}
        if engine not in engines:
            raise ValueError(f"Unknown engine {engine}. Choose chromium, firefox or webkit.")
        browser = engines[engine].launch()
        try:
            for width, theme in [
                (375, "light"),
                (820, "dark"),
                (1440, "light"),
                (375, "dark"),
                (820, "light"),
                (1440, "dark"),
            ]:
                page = browser.new_page(
                    viewport={"width": width, "height": 865}, reduced_motion="reduce"
                )
                page.set_default_timeout(5000)
                page.route("**/*", serve)
                errors: list[Exception] = []
                page.on("pageerror", lambda error, bucket=errors: bucket.append(error))
                page.add_init_script(f"localStorage.setItem('fura-theme','{theme}')")
                print(f"Checking {prefix}{start} at {width}px in {theme} with {engine}", flush=True)
                if width == 1440 and theme == "light" and cover.is_file():
                    # --start can point at a reader article even for a custom homepage.
                    page.goto(base)
                    check_wide_layout(page)
                page.goto(base + start)
                page.evaluate("document.fonts.ready")
                if page.evaluate("document.documentElement.scrollWidth > innerWidth + 1"):
                    raise ValueError(
                        "The page extends beyond the viewport. Check the widest component."
                    )
                _edges(page)
                check_code_blocks(page)
                _controls(page, theme)
                _search(page, root, prefix)
                if not start:
                    page.goto(base + "docs/get-started/")
                    check_code_blocks(page)
                _reader(page)
                if interactive or expect_scene:
                    _reader_motion(page)
                    page.goto(base)
                    _scenes(
                        page,
                        width * 2 + int(theme == "dark") if seed is None else seed,
                        expected=expect_scene,
                    )
                if errors:
                    raise ExceptionGroup(
                        "Browser scripts failed while exercising the exported theme controls.",
                        errors,
                    )
                page.close()
        finally:
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--base-path", required=True)
    parser.add_argument("--start", default="")
    parser.add_argument("--expect-scene", help="Require this interactive timeline on the cover.")
    parser.add_argument("--engine", choices=("chromium", "firefox", "webkit"), default="chromium")
    parser.add_argument(
        "--seed", type=int, help="Replay a single scene seed across sizes and themes."
    )
    args = parser.parse_args()
    audit(
        args.root,
        args.base_path,
        args.start,
        expect_scene=args.expect_scene,
        engine=args.engine,
        seed=args.seed,
    )
