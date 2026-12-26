"""Shared Plume checks for the candidate wheel and the deployed site."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal, NamedTuple

from playwright.sync_api import Browser, Page, Response, expect
from plume.browser import (
    check_contrast,
    check_in_view,
    check_stacked,
    check_viewport,
    click_stable,
)

from furatena.catalog.theme_audit import check_code_blocks, check_wide_layout


class Search(NamedTuple):
    query: str
    section: str
    destination: str


INSTALL = "docs/get-started/installation/#"
VERIFY = Search("Verify", "Verify Installation", INSTALL + "verify-installation")
SEARCH = {
    "chirp": Search("Optional extras", "Optional extras", INSTALL + "optional-extras"),
    "kida": VERIFY,
    "milo-cli": Search(
        "What gets installed",
        "What gets installed",
        INSTALL + "what-gets-installed",
    ),
    "patitas": VERIFY,
    "pounce": Search("Verify", "Verify", INSTALL + "verify"),
    "rosettes": VERIFY,
    "zoomies": Search(
        "Handshake",
        "Handshake",
        "docs/concepts/connection-lifecycle/#handshake",
    ),
}
MISSING = "missing-plume-audit/"
# A short laptop screen exercises the fold. On small screens the search field
# used to wrap its submit button on focus and move the first result on blur.
VIEWS: tuple[tuple[int, int, Literal["light", "dark"]], ...] = (
    (1440, 768, "light"),
    (390, 844, "light"),
    (320, 740, "dark"),
    (1366, 768, "dark"),
)


def _open(page: Page, url: str, status: int, digest: str | None) -> None:
    response = page.goto(url, timeout=40000)
    if response is None or response.status != status or page.url != url:
        raise ValueError(f"Expected HTTP {status} at {url}, received {response}")
    if digest and hashlib.sha256(response.body()).hexdigest() != digest:
        raise ValueError(f"{url} does not match the deployment archive")
    page.evaluate("document.fonts.ready")


def _vanilla(page: Page) -> None:
    for kind, pack in (("layout", "docs"), ("skin", "vanilla")):
        meta = page.locator(f'meta[name="furatena:presentation-{kind}"]')
        expect(meta).to_have_attribute("content", re.compile(rf"^{pack}@.+:packaged$"))
    expect(page.locator("[data-plume-timeline]")).to_have_count(0)
    home = page.locator('.fura-landing[data-home-layout="search"]')
    expect(home.get_by_role("searchbox")).to_be_visible()
    # Sites on packaged defaults get the derived header, whose appearance menu
    # replaces the docs-site dark-mode switch. Either theme control must be visible.
    theme_controls = page.locator(
        ".docs-site [data-fura-theme-switch] svg:visible, "
        "[data-fura-primary-nav] .theme-dropdown__button:visible"
    )
    expect(theme_controls).to_have_count(1)
    example = home.locator(".landing-copy pre").first
    expect(example).to_contain_text("pip install bengal-zoomies")
    check_viewport(page)
    check_in_view(example)
    check_contrast(example.locator("code"))
    check_contrast(home.locator(".landing-title"))
    check_contrast(home.locator(".landing-find button"))


def _custom_home(page: Page, name: str, base: str, capture: Path) -> None:
    check_viewport(page)
    for selector in (".nav-search-trigger:visible", "button.mode:visible, button.switch:visible"):
        check_in_view(page.locator(selector).first)
    if name == "chirp":
        # The printed cover is textured. Its update button has a solid fill.
        update = page.locator("button[data-update]")
        check_in_view(update)
        check_contrast(update)
        check_in_view(page.locator(".lede").first)
        action = page.locator(".actions a").first
        destination = "docs/get-started/search/"
    else:
        quickstart = name == "rosettes" and page.locator("h1 + p").count() > 0
        title = "h1 + h2" if name in ("rosettes", "milo-cli") and not quickstart else "h1"
        action = page.locator("h1 ~ div a.cta").first
        destination = "product/components/" if name == "kida" else "docs/get-started/"
        if quickstart:
            destination = "docs/get-started/quickstart/"
        for target in (page.locator(title).first, page.locator(title + " + p").first):
            check_in_view(target)
            check_contrast(target)
        check_contrast(action)
    check_in_view(action)
    # Some releases put the primary tutorial directly on the home page.
    inline = {"kida": "#run", "patitas": "#heading"}.get(name)
    if inline and action.get_attribute("href") == inline:
        destination = inline
    href = destination if destination.startswith("#") else f"/{name}/{destination}"
    expect(action).to_have_attribute("href", href)
    page.screenshot(path=capture)
    click_stable(action)
    expect(page).to_have_url(base + destination)
    if destination == "#run":
        heading = page.locator("#run h2").first
        expect(heading).to_have_text("Run it locally")
        expect(heading).to_be_in_viewport()
        expect(page.locator("#run pre").first).to_be_visible()
    elif destination == "#heading":
        heading = page.locator("#heading h2").first
        expect(heading).to_have_text("Make it a heading")
        expect(heading).to_be_in_viewport()
        example = page.locator("#booktext .after").first
        expect(example).to_be_hidden()
        page.locator("#make-heading").check()
        expect(example).to_be_visible()
        expect(example).to_have_text("##")
    expect(page.locator("h1:visible").first).to_be_visible()
    page.evaluate("document.fonts.ready")
    check_viewport(page)


def _recover(page: Page, name: str, base: str, capture: Path) -> None:
    search = SEARCH[name]
    check_viewport(page)
    field = page.locator("#recovery-search")
    field.fill(search.query)
    field.press("Enter")
    row = page.locator(".recovery-match").first
    trail = row.locator(".recovery-trail")
    title = row.locator(".recovery-title")
    section = row.locator(".recovery-section")
    expect(section).to_have_text(search.section)
    expect(title).to_have_text(re.compile(r"\S"))
    result_title = title.inner_text()
    expect(title).to_have_attribute("href", f"/{name}/{search.destination}")
    # Inherited list colors can transition for one frame even under reduced
    # motion. Measure the settled result, without suppressing the transition
    # or retrying a failing contrast assertion.
    page.evaluate("new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")
    page.wait_for_function(
        """() => {
            const panel = document.querySelector("#recovery-results");
            return panel && !panel.getAnimations({subtree: true}).some(animation =>
                ["color", "background-color"].includes(animation.transitionProperty)
                && (animation.pending || animation.playState === "running")
            );
        }""",
        timeout=3000,
    )
    expect(field).to_be_focused()
    check_viewport(page)
    check_stacked(trail, title, section)
    for label in (
        page.locator(".recovery-matches h2"),
        trail,
        title,
        section,
        row.locator("p"),
        page.locator("[data-static-recovery] button"),
        *page.locator(".recovery-jump, .recovery-more").all(),
    ):
        check_contrast(label)
    title.evaluate("el => el.scrollIntoView({block: 'center', behavior: 'instant'})")
    expect(field).to_be_focused()
    page.screenshot(path=capture)
    click_stable(title)
    expect(page).to_have_url(base + search.destination)
    # The installed reader can be tested against several pinned content revisions.
    # The top result must name the actual article, even when its nav label is shorter.
    expect(page.locator('h1[data-fura-part="article-title"]')).to_have_text(result_title)
    expect(page.locator("#" + search.destination.split("#")[1])).to_be_in_viewport()
    check_viewport(page)


def verify_journey(
    name: str,
    browser: Browser,
    base: str,
    out: Path,
    report: dict[str, Any],
    *,
    serve: Callable[[Page], None] | None = None,
    files: dict[str, str] | None = None,
) -> None:
    """Use the same interactions under a local Pages mount or the real public origin."""
    if (serve is None) == (files is None):
        raise ValueError("Choose either a mounted export or verified deployment hashes")
    engine = browser.browser_type.name
    phase = "candidate" if serve else "live"
    failures: list[Exception] = []
    for width, height, scheme in VIEWS:
        key = f"{phase}-{engine}-{width}-{scheme}"
        for stage in ("home", "recovery"):
            case = f"{key}-{stage}"
            result = report.setdefault(name, {})[case] = {
                "passed": False,
                "base": base,
                "height": height,
                "stage": stage,
            }
            page = browser.new_page(
                viewport={"width": width, "height": height},
                color_scheme=scheme,
                reduced_motion="reduce",
                # Playwright's worker-blocking shim throws inside Kida's sandboxed
                # playground frame. Each view already has a fresh, isolated context.
                service_workers="allow" if name == "kida" and stage == "home" else "block",
            )
            try:
                if serve:
                    serve(page)
                errors = _observe(page, base)
                if stage == "home":
                    _open(page, base, 200, files[""] if files is not None else None)
                    check_code_blocks(page)
                    if width == 1440:
                        check_wide_layout(page)
                    capture = out / f"{case}.png"
                    if name == "zoomies":
                        _vanilla(page)
                        page.screenshot(path=capture)
                    else:
                        _custom_home(page, name, base, capture)
                else:
                    _open(
                        page, base + MISSING, 404, files["404.html"] if files is not None else None
                    )
                    _recover(page, name, base, out / f"{case}.png")
                if errors:
                    raise ValueError(f"Browser errors: {errors[:4]}")
                result.update(passed=True, url=page.url)
            except Exception as exc:
                result.update(url=page.url, error=str(exc))
                exc.add_note(f"{name} {case} at {page.url}")
                failures.append(exc)
                if not page.is_closed():
                    page.screenshot(path=out / f"{case}-failure.png", full_page=True)
            finally:
                page.close()
    if failures:
        raise ExceptionGroup(f"{name} {phase} checks failed in {engine}", failures)


def _observe(page: Page, base: str) -> list[str]:
    errors: list[str] = []

    def observe(response: Response) -> None:
        if response.status >= 400 and not (
            response.url == base + MISSING
            and response.status == 404
            and response.request.resource_type == "document"
        ):
            errors.append(f"{response.status} {response.url}")

    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("response", observe)
    return errors
