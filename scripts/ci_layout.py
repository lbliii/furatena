"""Check the rendered geometry of every page in the official Pages export."""

from __future__ import annotations

import asyncio
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from playwright.async_api import Page, Route, async_playwright

from furatena.catalog.theme_audit import WIDE_PROBE, WIDE_WIDTHS

PREFIX = "/furatena/"
ORIGIN = "https://layout.test" + PREFIX
WIDTHS = (320, 390, 768, 1280, 1680)

# Match roles in the shared templates. A reading column can be narrow, while
# the surrounding shell and background bands must still reach both edges.
MEASURE = """async () => {
    const root = document.documentElement;
    await document.fonts.ready;
    const width = root.clientWidth;
    const problems = [];
    const name = el => el.id ? '#' + el.id :
        el.localName + [...el.classList].map(c => '.' + c).join('');
    const box = el => el.getBoundingClientRect();
    const visible = el => el.checkVisibility({visibilityProperty: true, opacityProperty: true}) &&
                          box(el).width > 0 && box(el).height > 0;
    if (root.scrollWidth > width + 1)
        problems.push('document overflows by ' + (root.scrollWidth - width) + 'px');

    for (const selector of ['#main', '#page-root', '#page-content', '.gilded-header', '.valley-footer']) {
        const el = document.querySelector(selector);
        if (!el || !visible(el)) problems.push(selector + ' missing or collapsed');
    }
    const full = '#main, #page-root, .gilded-header, .valley-footer, .gilded-hero, .story-hero, .gilded .band';
    const centered = '.gilded .wrap, .chirp-theme-docs-layout';
    for (const el of document.querySelectorAll(full + ', ' + centered)) {
        if (!visible(el)) continue;
        const {left, right} = box(el);
        const gap = width - right;
        const bad = el.matches(full) ? Math.abs(left) > 1 || Math.abs(gap) > 1 :
            Math.abs(left - gap) > 2 || left < -1 || gap < -1;
        if (bad) problems.push(name(el) + ' left/right gaps ' + left.toFixed(1) + '/' + gap.toFixed(1) + 'px');
    }

    // Detect content cut off by overflow: clip even when the page cannot scroll.
    for (const el of document.querySelectorAll(
        '#page-content, [data-reader-article], .docs-content, h1, h2, h3, p, button, summary'
    )) {
        if (!visible(el) || el.closest('[aria-hidden=true]')) continue;
        const rect = box(el);
        const style = getComputedStyle(el);
        // Screen-reader-only headings deliberately occupy a clipped 1px square.
        if (rect.width <= 1 && rect.height <= 1 && style.overflowX === 'hidden') continue;
        const wide = el.matches('h1, h2, h3, p, button, summary') &&
            el.clientWidth && el.scrollWidth > el.clientWidth + 2 &&
            !['auto', 'scroll'].includes(style.overflowX) && style.textOverflow !== 'ellipsis';
        if (rect.left >= -1 && rect.right <= width + 1 && !wide) continue;
        let parent = el.parentElement;
        while (parent && getComputedStyle(parent).overflowX === 'visible') parent = parent.parentElement;
        if (parent && ['auto', 'scroll'].includes(getComputedStyle(parent).overflowX)) continue;
        problems.push(name(el) + (wide ? ' content overflows by ' + (el.scrollWidth - el.clientWidth) + 'px'
            : ' outside viewport at ' + rect.left.toFixed(1) + '..' + rect.right.toFixed(1) + 'px'));
    }

    function checkOverlap(selector) {
        const items = [...document.querySelectorAll(selector)].filter(visible);
        for (const [i, item] of items.entries()) {
            const a = box(item);
            for (const other of items.slice(i + 1)) {
                const b = box(other);
                if (Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 &&
                    Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1)
                    problems.push(name(item) + ' overlaps ' + name(other));
            }
        }
    }
    checkOverlap('.fura-shell-nav > *');
    checkOverlap('.gilded-header, #page-content, .valley-footer');
    checkOverlap('.chirp-theme-docs-layout > :is(#page-content, #docs-sidebar, [data-reader-guide])');
    return problems;
}"""


async def check_page(page: Page, path: str) -> list[str]:
    """Measure each breakpoint after the current document and fonts load."""
    failures = []
    if path == "/":
        peaks = {}
        for width in WIDE_WIDTHS:
            await page.set_viewport_size({"width": width, "height": 844})
            result = await page.evaluate(WIDE_PROBE, peaks)
            peaks = result["peaks"]
            if result["issues"]:
                failures.extend(f"{path} at {width}px: {issue}" for issue in result["issues"])
                break
    for width in WIDTHS:
        await page.set_viewport_size({"width": width, "height": 844})
        for problem in await page.evaluate(MEASURE):
            failures.append(f"{path} at {width}px: {problem}")
    return failures


async def audit(root: Path) -> int:
    """Render only files in this export. Never follow requests to the public site."""
    root = root.resolve()
    if not (root / "index.html").is_file():
        raise FileNotFoundError(f"Missing {root}/index.html. Run make pages-build first.")
    paths = sorted(
        file.relative_to(root).as_posix()
        for file in root.rglob("*.html")
        # Shared sidebar fragments are partials fetched by pages, not pages.
        if not file.relative_to(root).as_posix().startswith("_nav/")
        # The isolated worker and OAuth callback never render the site shell.
        and file.relative_to(root).as_posix()
        not in {"docs-theme/local/examples/runner.html", "docs-theme/local/examples/oauth.html"}
    )

    async def serve(route: Route) -> None:
        url = route.request.url
        if not url.startswith(ORIGIN):
            await route.abort()
            return
        path = unquote(urlsplit(url).path.removeprefix(PREFIX))
        file = (root / (path + "index.html" if not path or path.endswith("/") else path)).resolve()
        if file.is_relative_to(root) and file.is_file():
            await route.fulfill(path=file)
        else:
            await route.fulfill(status=404, body="Missing file")

    failures = 0
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        try:
            page = await browser.new_page(
                viewport={"width": WIDTHS[-1], "height": 844},
                reduced_motion="reduce",
                service_workers="block",
            )
            await page.route("**/*", serve)
            for index, path in enumerate(paths):
                if index % 25 == 0:
                    print(f"Checking {index + 1}/{len(paths)}: {path}", flush=True)
                route = path.removesuffix("index.html") if Path(path).name == "index.html" else path
                url = ORIGIN + quote(route)
                response = await page.goto(url)
                if not response or not response.ok or page.url != url:
                    raise RuntimeError(f"Could not render {url}")
                issues = await check_page(page, "/" + route)
                if issues:
                    if failures < 30:
                        print(*issues[: 30 - failures], sep="\n", flush=True)
                    failures += len(issues)
        finally:
            await browser.close()
    if failures > 30:
        print(f"Showing the first 30 of {failures} layout problems.")
    print(f"Checked {len(paths)} pages at {WIDTHS} px. Found {failures} layout problems.")
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(asyncio.run(audit(Path("app/public"))))
