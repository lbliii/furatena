"""Browser coverage for local author surfaces."""

from __future__ import annotations

import asyncio
import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.async_api import Browser, Page, Response, async_playwright, expect
from playwright.async_api import Error as PlaywrightError

from tests.support import copy_app_theme, write_inline_mounts, write_minimal_docs_yaml

REPO = Path(__file__).resolve().parents[1]
APP_ROOT = REPO / "app"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_server(url: str, proc: subprocess.Popen[bytes], *, timeout: float = 20.0) -> None:
    deadline = time.monotonic() + timeout
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"fura serve exited with status {proc.returncode} before startup")
        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return
        except (OSError, urllib.error.URLError) as exc:
            last_error = exc
        time.sleep(0.2)
    raise TimeoutError(f"fura serve did not start at {url}: {last_error}")


def _write_author_fixture(app_root: Path, *, project_theme: bool = True) -> Path:
    if project_theme:
        copy_app_theme(app_root, APP_ROOT)
    write_minimal_docs_yaml(app_root / "docs.yaml")
    content = app_root / "content"
    docs = content / "docs"
    docs.mkdir(parents=True)
    page = docs / "page.md"
    page.write_text(
        "---\ntitle: Page\n---\n# Page\n\n"
        "Hello from browser SSE.\n\n"
        "[Target](/docs/target/)\n"
        "[Catalog](/catalog.json)\n"
        "[LLMs](/llms.txt)\n"
        "[Sitemap](/sitemap.xml)\n",
        encoding="utf-8",
    )
    pairs = '::::{code-tabs}\n:sync: tools\n\n```bash title="uv"\nuv run app\n```\n\n```bash title="pip"\npip install app\n```\n::::\n'
    (docs / "tabs.md").write_text(
        f"---\ntitle: Tools\n---\n# Tools\n\n{pairs}\n{pairs}\n[Target](/docs/target/)\n",
        encoding="utf-8",
    )
    (docs / "target.md").write_text(
        "---\ntitle: Target\n---\n# Target\n\nPreloaded target response.\n",
        encoding="utf-8",
    )
    write_inline_mounts(app_root / "docs.yaml", content)
    return page


def _write_journey_fixture(app_root: Path) -> None:
    copy_app_theme(app_root, APP_ROOT)
    write_minimal_docs_yaml(app_root / "docs.yaml")
    with (app_root / "docs.yaml").open("a", encoding="utf-8") as handle:
        handle.write(
            """
catalog:
  append_unlisted: false
  sections:
    - { id: adopt, label: Adopt, sections: [get-started, about] }
    - { id: author, label: Author, sections: [authoring, theming] }
    - { id: publish, label: Publish, pages: [operations, operations/deploy] }
    - { id: operate, label: Operate, pages: [operations/serve-and-author] }
    - id: integrate
      label: Integrate
      href: /docs/operations/consume-agent-outputs/
      sections: [concepts, reference]
      pages: [operations/consume-agent-outputs]
"""
        )
    docs = app_root / "content" / "docs"
    docs.mkdir(parents=True)
    (docs / "_index.md").write_text("---\ntitle: Docs\n---\n# Docs\n", encoding="utf-8")
    pages = {
        "get-started/_index.md": "Get Started",
        "about/_index.md": "About",
        "authoring/_index.md": "Authoring",
        "theming/_index.md": "Theming",
        "concepts/_index.md": "Concepts",
        "reference/_index.md": "Reference",
        "operations/_index.md": "Operations",
        "operations/deploy.md": "Deploy",
        "operations/serve-and-author.md": "Serve and author",
        "operations/consume-agent-outputs.md": "Consume agent outputs",
    }
    for relative, title in pages.items():
        path = docs / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"---\ntitle: {title}\n---\n# {title}\n", encoding="utf-8")
    write_inline_mounts(app_root / "docs.yaml", app_root / "content")


@pytest.fixture()
async def browser() -> AsyncIterator[Browser]:
    async with async_playwright() as playwright:
        try:
            browser = await playwright.chromium.launch()
        except PlaywrightError as exc:
            if os.environ.get("FURA_REQUIRE_CHROMIUM"):
                pytest.fail(
                    f"Studio preflight needs Chromium. Run uv run playwright install chromium. {exc}"
                )
            if os.environ.get("CI"):
                raise
            pytest.skip(f"Playwright Chromium is not installed: {exc}")
        try:
            yield browser
        finally:
            await browser.close()


@pytest.fixture()
def author_server(tmp_path: Path, request: pytest.FixtureRequest) -> Iterator[tuple[str, Path]]:
    branded = getattr(request, "param", None) in ("branded", "separate")
    page = _write_author_fixture(tmp_path, project_theme=not branded)
    if getattr(request, "param", None) == "release":
        for slug in ("first", "second"):
            (page.parent / f"{slug}.md").write_text(
                f"---\ntitle: {slug.title()}\nvisibility: draft\ndraft: true\n---\n\n{slug} page\n\n[Other article](/docs/target/)\n"
            )
    if getattr(request, "param", None) == "siblings":
        # Put these leaves in one rail. Independent sections live in the switcher.
        with (tmp_path / "docs.yaml").open("a") as stream:
            stream.write(
                "\ncatalog:\n  sections:\n"
                "    - { id: guides, label: Guides, pages: [page, target, tabs] }\n"
            )
    if getattr(request, "param", None) == "long":
        with page.open("a") as stream:
            for n in range(75):
                stream.write(f"\nParagraph {n} has enough words for multiple lines on mobile.\n")
    if getattr(request, "param", None) == "sections":
        page.write_text(
            page.read_text()
            + (
                "\n## Setup\n\nChoose a name.\n\nSee [[docs/target|target]].\n\n### Details\n\nRun the installer.\n"
                "\n```md\n## Example\n```\n\n## Next\n\nContinue.\n"
                "\n## Repeat\n\nFirst.\n\n## Repeat\n\nLast.\n"
            )
        )
    if branded:
        import yaml

        from furatena.catalog.brand import initial_brand

        with (tmp_path / "docs.yaml").open("a") as stream:
            stream.write(
                "\nsite: {name: Old name}\nbrand: brand/brand.yaml\n"
                "presentation: {layout: docs, skin: vanilla}\n"
            )
        (tmp_path / "content/_index.md").write_text("---\ntitle: Home\nlayout: home\n---\n")
        kit = initial_brand("Canopy")
        kit["colors"]["light"]["accent"] = "#767676"
        kit["colors"]["dark"]["accent"] = "#FFE31A"
        if request.param == "separate":
            kit["colors"]["light"]["button"] = "#FFE31A"
            kit["colors"]["dark"]["button"] = "#101010"
        kit["fonts"]["body"] = "Verdana"
        kit["identity"]["logo"] = "assets/logo.svg"
        (tmp_path / "brand/assets").mkdir(parents=True)
        (tmp_path / "brand/assets/logo.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20">'
            '<circle cx="10" cy="10" r="9" fill="green"/></svg>'
        )
        (tmp_path / "brand/brand.yaml").write_text(yaml.safe_dump(kit))
    if getattr(request, "param", None) in ("settings", "artwork"):
        with (tmp_path / "docs.yaml").open("a") as stream:
            stream.write("\nbrand: true\nstandards: true\n")
        if request.param == "artwork":
            from tests.support import write_artwork_pack

            write_artwork_pack(tmp_path)
    port = _free_port()
    env = os.environ.copy()
    env["FURA_APP_ROOT"] = str(tmp_path)
    env["PYTHONUNBUFFERED"] = "1"
    proc = subprocess.Popen(
        [
            str(Path(sys.executable).with_name("fura")),
            "serve",
            "--no-autodoc",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=REPO,
        env=env,
        # Inherit pytest capture. Undrained pipes can stall the server on a log write.
    )
    base_url = f"http://127.0.0.1:{port}"
    try:
        _wait_for_server(f"{base_url}/docs/page/", proc)
        yield base_url, page
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=10)


@pytest.fixture()
def htmx4_author_server(
    tmp_path: Path, request: pytest.FixtureRequest
) -> Iterator[tuple[str, Path]]:
    configured = getattr(request, "param", ("docs",))
    layout = configured[0]
    review = "review" in configured[1:]
    page = _write_author_fixture(tmp_path, project_theme=layout == "docs")
    if layout == "vanilla":
        with (tmp_path / "docs.yaml").open("a", encoding="utf-8") as config:
            config.write("\npresentation:\n  layout: vanilla\n")
    port = _free_port()
    env = os.environ.copy()
    env["FURA_APP_ROOT"] = str(tmp_path)
    env["PYTHONUNBUFFERED"] = "1"
    env.pop("FURA_STUDIO_REVIEW_TOKEN", None)
    if review:
        env["FURA_STUDIO_REVIEW_REPOSITORY"] = "example/docs"
        env["FURA_STUDIO_REVIEW_BASE"] = "main"
        env["FURA_STUDIO_REVIEW_TRANSPORT"] = "memory"
    proc = subprocess.Popen(
        [
            str(Path(sys.executable).with_name("fura")),
            "serve",
            "--no-autodoc",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=REPO,
        env=env,
        # Inherit pytest capture. Undrained pipes can stall the server on a log write.
    )
    base_url = f"http://127.0.0.1:{port}"
    try:
        _wait_for_server(f"{base_url}/docs/page/", proc)
        yield base_url, page
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=10)


@pytest.fixture()
def journey_server(tmp_path: Path) -> Iterator[str]:
    _write_journey_fixture(tmp_path)
    port = _free_port()
    env = os.environ.copy()
    env["FURA_APP_ROOT"] = str(tmp_path)
    env["PYTHONUNBUFFERED"] = "1"
    proc = subprocess.Popen(
        [
            str(Path(sys.executable).with_name("fura")),
            "serve",
            "--no-autodoc",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=REPO,
        env=env,
        # Inherit pytest capture. Undrained pipes can stall the server on a log write.
    )
    base_url = f"http://127.0.0.1:{port}"
    try:
        _wait_for_server(f"{base_url}/docs/operations/consume-agent-outputs/", proc)
        yield base_url
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=10)


def _dirty_page(page_path: Path, body: str) -> None:
    page_path.write_text(f"---\ntitle: Page\n---\n# Page\n\n{body}\n", encoding="utf-8")
    future = time.time() + 5
    os.utime(page_path, (future, future))


async def _wait_for_request_count(
    items: list[str], *, count: int = 1, timeout: float = 10.0
) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if len(items) >= count:
            return
        await asyncio.sleep(0.05)
    raise AssertionError("expected browser request was not observed")


async def _wait_for_window_state(page: Page, predicate: str, *, timeout: float = 30) -> None:
    """Poll the application directly without Playwright's in-page eval under CSP."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if await page.evaluate(predicate):
            return
        await asyncio.sleep(0.05)
    raise AssertionError(f"Browser state did not settle: {predicate}")


async def _wait_for_htmx(page: Page) -> None:
    await _wait_for_window_state(page, "window.__furaHtmxReady === true", timeout=10)


async def _studio_command(page: Page, name: str) -> None:
    menu = ".fura-format-tools" if name in {"Bold", "Undo", "Redo"} else ".fura-page-options"
    await page.locator(f"{menu} summary").click()
    await page.get_by_role("button", name=name, exact=True).click()
    await expect(page.locator(f"{menu} .fura-popover")).to_be_hidden()


async def _expect_review_toolbar(page: Page) -> None:
    """Private drafts autosave. Review opens choices without applying a file change."""
    toolbar = page.locator(".fura-writing-bar")
    review = toolbar.locator(".fura-review > summary")
    await expect(review).to_have_accessible_name("Review")
    await expect(review).to_have_attribute("title", "Review")
    await expect(review).to_have_text("Review")
    await expect(toolbar.get_by_role("button", name=re.compile(r"\bsave\b", re.I))).to_have_count(0)
    await expect(review.locator("span")).to_be_visible()
    # Check actual text lines, since even a wrapped label can fit in a 40px target.
    problems = await toolbar.evaluate(
        """async bar => {
            // The resize event precedes the observer that moves Preview to Page options.
            // Measure the following frame, after the toolbar has been laid out again.
            await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
            const minimum = matchMedia("(pointer: coarse), (width < 64rem)").matches ? 40 : 30;
            const bounds = bar.getBoundingClientRect();
            const issues = [];
            const column = bar.closest(".fura-inline-editor")?.getBoundingClientRect();
            if (column && (bounds.left < column.left - 1 || bounds.right > column.right + 1))
                issues.push("toolbar clipped by the article column");
            if (bar.scrollWidth > bar.clientWidth || document.documentElement.scrollWidth > innerWidth)
                issues.push("horizontal overflow");
            const status = bar.querySelector(".fura-save-state");
            if (status.offsetHeight > 40) issues.push("autosave status exceeds two lines");
            if (bar.offsetHeight > 48) issues.push("toolbar exceeds one control row");
            for (const tool of bar.querySelectorAll("summary, button, a")) {
                if (!tool.getClientRects().length || tool.closest(".fura-popover")) continue;
                const name = tool.getAttribute("aria-label") || tool.innerText;
                const box = tool.getBoundingClientRect();
                if (box.width < minimum || box.height < minimum)
                    issues.push(name + " target below " + minimum + "px");
                if (box.left < bounds.left - 1 || box.right > bounds.right + 1)
                    issues.push(name + " outside toolbar");
                if (!tool.innerText.trim()) continue;
                const text = document.createRange();
                const label = tool.querySelector("span") || tool;
                text.selectNodeContents(label);
                const line = text.getBoundingClientRect();
                if (text.getClientRects().length !== 1 || line.left < box.left ||
                    line.right > box.right || label.scrollWidth > label.clientWidth ||
                    tool.scrollWidth > tool.clientWidth)
                    issues.push(name + " wraps or clips");
            }
            return issues;
        }"""
    )
    assert not problems, f"Studio toolbar at {page.viewport_size}: {problems}"


async def _expect_private_backup(page: Page) -> None:
    await page.locator(".fura-page-options summary").click()
    await expect(page.get_by_text("Private draft saved · kept for 7 days")).to_be_visible()
    await expect(page.locator(".fura-save-state")).to_have_text("Private draft saved")
    await expect(page.locator(".fura-save-state")).to_be_visible()
    await page.keyboard.press("Escape")
    await expect(page.locator(".fura-page-options summary")).to_be_focused()


def _is_studio_save(response: Response) -> bool:
    # Recovery and live previews also POST while the writer is editing.
    return (
        response.request.method == "POST"
        and response.url.endswith("/_author/studio/save")
        and "mode=preview" not in (response.request.post_data or "")
    )


async def _apply_studio(page: Page) -> None:
    menu = page.locator(".fura-review")
    if await menu.get_attribute("open") is None:
        await menu.locator("summary").click()
    await menu.locator('[data-draft-actions] [form="author-studio-form"]').click()


async def _submit_studio(page: Page) -> None:
    async with page.expect_response(
        _is_studio_save,
        timeout=20_000,
    ) as response_info:
        await _apply_studio(page)
    response = await response_info.value
    assert response.ok, f"studio POST returned {response.status}: {await response.text()}"
    await page.locator('[data-author-studio-saved="true"]').wait_for(timeout=20_000)


@pytest.mark.browser
@pytest.mark.browser_smoke
@pytest.mark.browser_responsive
@pytest.mark.browser_full
async def test_journey_rail_is_complete_active_and_responsive(
    browser: Browser,
    journey_server: str,
) -> None:
    expected = ["Adopt", "Author", "Publish", "Operate", "Integrate"]
    for viewport in ({"width": 1280, "height": 900}, {"width": 390, "height": 844}):
        context = await browser.new_context(
            viewport=viewport,
            is_mobile=viewport["width"] < 500,
        )
        page = await context.new_page()
        try:
            await page.goto(
                f"{journey_server}/docs/operations/consume-agent-outputs/",
                wait_until="domcontentloaded",
            )
            rail = page.locator(
                ".chirp-theme-doc-catalog-rail__group--sections .chirp-theme-doc-catalog-rail__item"
            )
            assert await rail.count() == 5
            assert (
                await rail.evaluate_all(
                    "items => items.map(item => item.getAttribute('aria-label'))"
                )
                == expected
            )
            assert await rail.filter(has=page.locator("[aria-hidden='true']")).count() == 5
            assert await rail.filter(has_text="Integrate").get_attribute("aria-current") == "page"
            assert await page.evaluate("document.documentElement.scrollWidth") <= viewport["width"]
        finally:
            await context.close()


@pytest.mark.browser
@pytest.mark.browser_smoke
@pytest.mark.browser_authoring
@pytest.mark.browser_full
async def test_author_sse_updates_preview_without_polling(
    browser: Browser,
    author_server: tuple[str, Path],
) -> None:
    base_url, page_path = author_server
    context = await browser.new_context(viewport={"width": 1280, "height": 900})
    page = await context.new_page()
    stale_requests: list[str] = []
    event_requests: list[str] = []
    author_reload_requests: list[str] = []

    def record_request(request: Any) -> None:
        if "/docs/_author/stale" in request.url:
            stale_requests.append(request.url)
        if "/docs/_author/events" in request.url:
            event_requests.append(request.url)
        if request.headers.get("hx-docs-author-reload") == "1":
            author_reload_requests.append(request.url)

    page.on("request", record_request)

    try:
        await page.goto(f"{base_url}/docs/page/", wait_until="domcontentloaded")
        await _wait_for_request_count(event_requests)
        assert await page.evaluate("window.__furaAuthorReloadMode") == "sse"
        await asyncio.sleep(0.25)
        assert len(event_requests) == 1
        await page.locator("#page-root").get_by_text("Hello from browser SSE.").wait_for()

        await page.evaluate(
            """
            () => {
              const spacer = document.createElement("div");
              spacer.style.height = "1600px";
              spacer.setAttribute("data-e2e-spacer", "1");
              document.body.appendChild(spacer);
              const probe = document.createElement("textarea");
              probe.id = "fura-e2e-focus-probe";
              probe.value = "preserve-me";
              document.body.appendChild(probe);
              probe.focus({preventScroll: true});
              probe.setSelectionRange(2, 8);
              probe.dataset.scrollFinished = "false";
              document.addEventListener("scrollend", () => {
                probe.dataset.scrollFinished = "true";
              }, {once: true});
              window.scrollTo({top: 320, behavior: "smooth"});
            }
            """
        )
        _dirty_page(page_path, "Updated through a real browser SSE event.")
        # Wait on the actual swap. Playwright's string predicates require eval
        # while the author page intentionally forbids it.
        await _wait_for_request_count(author_reload_requests, timeout=20.0)
        await (
            page.locator("#page-root")
            .get_by_text("Updated through a real browser SSE event.")
            .wait_for(timeout=10_000)
        )

        assert await page.evaluate("window.__furaAuthorReloadMode") == "sse"
        assert await page.evaluate("window.__furaAuthorLastReloadStatus") == 200
        assert await page.evaluate("window.__furaAuthorReloadCount") == 1
        assert len(event_requests) == 1
        await expect(page.locator("#fura-e2e-focus-probe")).to_be_focused(timeout=5_000)
        assert await page.evaluate(
            """
            () => {
              const probe = document.getElementById("fura-e2e-focus-probe");
              return probe && [probe.selectionStart, probe.selectionEnd];
            }
            """
        ) == [2, 8]
        await expect(page.locator("#fura-e2e-focus-probe")).to_have_attribute(
            "data-scroll-finished", "true", timeout=5000
        )
        assert await page.evaluate("window.scrollY") == 320
        assert stale_requests == []
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
async def test_author_reload_restores_header_toc_and_live_status(
    browser: Browser,
    author_server: tuple[str, Path],
) -> None:
    """Saving a preview edit re-enhances the swapped page root.

    User action: keep a local preview open and save a Markdown edit.
    Automatic result: live reload replaces #page-root. Header navigation, the
    contents panel, and the author connection status must match a fresh load.
    Reference: docs-enhance.js re-enhances #page-root on htmx:afterSettle.
    """
    base_url, page_path = author_server
    page_path.write_text(
        "---\ntitle: Page\n---\n# Page\n\n"
        "Hello from browser SSE.\n\n"
        "## Setup\n\nChoose a name.\n\n"
        "## Next\n\nContinue.\n",
        encoding="utf-8",
    )
    context = await browser.new_context(viewport={"width": 1280, "height": 900})
    page = await context.new_page()
    reload_requests: list[str] = []

    def record_request(request: Any) -> None:
        if request.headers.get("hx-docs-author-reload") == "1":
            reload_requests.append(request.url)

    page.on("request", record_request)
    try:
        await page.goto(f"{base_url}/docs/page/", wait_until="domcontentloaded")
        await _wait_for_window_state(page, "window.__furaAuthorReloadMode === 'sse'")
        await expect(page.locator("#fura-author-chrome")).to_have_attribute(
            "data-author-connection", "connected"
        )
        await expect(page.get_by_role("navigation", name="Primary navigation")).to_be_visible()
        await expect(page.get_by_role("button", name="Search documentation")).to_be_visible()
        await expect(page.locator("#toc-panel [data-toc-bound='true']")).to_be_visible()
        await expect(page.locator("[data-reader-guide]")).to_have_attribute("data-ready", "true")

        page_path.write_text(
            "---\ntitle: Page\n---\n# Page\n\n"
            "Updated through a real browser SSE event.\n\n"
            "## Setup\n\nChoose a name.\n\n"
            "## Next\n\nContinue.\n",
            encoding="utf-8",
        )
        future = time.time() + 5
        os.utime(page_path, (future, future))
        await _wait_for_request_count(reload_requests, timeout=20.0)
        await (
            page.locator("#page-root")
            .get_by_text("Updated through a real browser SSE event.")
            .wait_for(timeout=10_000)
        )
        await expect(page.locator("#toc-panel [data-toc-bound='true']")).to_be_visible(
            timeout=5_000
        )
        await expect(page.locator("[data-reader-guide]")).to_have_attribute("data-ready", "true")
        await expect(page.get_by_role("navigation", name="Primary navigation")).to_be_visible()
        await expect(page.get_by_role("button", name="Search documentation")).to_be_visible()
        await expect(page.locator("#fura-author-chrome")).to_have_attribute(
            "data-author-connection", "connected"
        )
        await expect(
            page.locator("#fura-author-chrome [data-author-connection-status]").first
        ).to_contain_text("Live updates")
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
async def test_legacy_studio_preserves_unsaved_source_on_invalidation(
    browser: Browser, author_server: tuple[str, Path]
) -> None:
    base_url, page_path = author_server
    context = await browser.new_context()
    page = await context.new_page()
    streams: list[str] = []
    reloads: list[str] = []

    def record(request: Any) -> None:
        if "/docs/_author/events" in request.url:
            streams.append(request.url)
        if request.headers.get("hx-docs-author-reload") == "1":
            reloads.append(request.url)

    page.on("request", record)
    try:
        response = await page.goto(f"{base_url}/docs/_author/studio?slug=docs/page")
        assert response and response.ok
        assert await page.evaluate("htmx.version") == "4.0.2"
        assert await page.locator('script[data-chirp="htmx"]').count() == 1
        await _wait_for_request_count(streams)
        await _wait_for_window_state(page, "window.__furaAuthorReloadMode === 'sse'")
        editor = page.locator("#author-studio-source")
        revision = page.locator('input[name="source_revision"]')
        original_revision = await revision.input_value()
        assert original_revision
        draft = "Keep this unsaved draft."
        await editor.fill(draft)
        await editor.evaluate("el => el.setSelectionRange(2, 8)")
        _dirty_page(page_path, "New source from another editor.")
        await (
            page.get_by_label("Rendered preview")
            .get_by_text("New source from another editor.")
            .wait_for()
        )
        await expect(editor).to_be_focused(timeout=5_000)
        assert await editor.input_value() == draft
        assert await editor.evaluate("el => [el.selectionStart, el.selectionEnd]") == [2, 8]
        assert await revision.input_value() == original_revision
        assert len(streams) == len(reloads) == 1
        async with page.expect_response(_is_studio_save) as stale_save:
            await _apply_studio(page)
        assert (await stale_save.value).status == 409
        await page.locator('[data-author-studio-ok="false"]').wait_for()
        assert await revision.input_value() == original_revision
        assert "New source from another editor." in page_path.read_text()
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
@pytest.mark.parametrize("form_shape", ["clean", "standalone", "missing-revision"])
async def test_legacy_studio_refresh_handles_custom_forms_and_sibling_panels(
    browser: Browser, author_server: tuple[str, Path], form_shape: str
) -> None:
    base_url, page_path = author_server
    context = await browser.new_context()
    page = await context.new_page()
    try:
        await page.goto(f"{base_url}/docs/_author/studio?slug=docs/page")
        await _wait_for_window_state(page, "window.__furaAuthorReloadMode === 'sse'")
        editor = page.locator("#author-studio-source")
        if form_shape == "standalone":
            await editor.evaluate("el => el.form.replaceWith(el)")
        elif form_shape == "missing-revision":
            await page.locator('input[name="source_revision"]').evaluate("el => el.remove()")
        if form_shape != "clean":
            await editor.fill("Unsaved override draft")

        # A bare workspace response can carry panels owned by the outer shell.
        await page.evaluate("""() => {
            for (const id of ["toc-panel", "docs-sidebar"]) {
                document.getElementById(id)?.remove();
                const panel = document.createElement("aside");
                panel.id = id;
                document.body.appendChild(panel);
            }
        }""")

        async def add_sibling_panels(route):
            response = await route.fetch()
            body = await response.text()
            await route.fulfill(
                response=response,
                body=body
                + '<aside id="toc-panel">New TOC</aside><nav id="docs-sidebar">New sidebar</nav>',
            )

        await page.route("**/docs/_author/studio?**", add_sibling_panels)
        _dirty_page(page_path, "External source update.")
        await (
            page.get_by_label("Rendered preview").get_by_text("External source update.").wait_for()
        )
        assert await page.locator("body > #toc-panel").inner_text() == "New TOC"
        assert await page.locator("body > #docs-sidebar").inner_text() == "New sidebar"
        assert (
            await page.locator("#toc-panel").count()
            == await page.locator("#docs-sidebar").count()
            == 1
        )
        if form_shape == "clean":
            assert "External source update." in await editor.input_value()
        else:
            assert await editor.input_value() == "Unsaved override draft"
            assert await page.locator('input[name="source_revision"]').count() == 0
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_smoke
@pytest.mark.browser_full
@pytest.mark.browser_htmx4
async def test_htmx4_preview_full_boost_oob_history_and_error_contract(
    browser: Browser,
    htmx4_author_server: tuple[str, Path],
) -> None:
    base_url, _page_path = htmx4_author_server
    context = await browser.new_context(viewport={"width": 1280, "height": 900})
    page = await context.new_page()
    partial_headers: list[dict[str, str]] = []

    def record_request(request: Any) -> None:
        if request.url.endswith("/docs/target/"):
            partial_headers.append(request.headers)

    page.on("request", record_request)
    try:
        await page.goto(f"{base_url}/docs/page/", wait_until="domcontentloaded")
        assert await page.evaluate("htmx.version") == "4.0.2"
        assert await page.locator('script[src*="/docs-vendor/htmx-4.0.2.min.js"]').count() == 1
        await page.locator("#page-root").get_by_text("Hello from browser SSE.").wait_for()

        target = page.locator('#page-content a[href="/docs/target/"]').first
        assert await target.get_attribute("hx-preload") == "fura-intent"
        await target.hover()
        deadline = time.monotonic() + 10
        while not partial_headers and time.monotonic() < deadline:
            await asyncio.sleep(0.05)
        assert partial_headers
        await target.click()
        await page.wait_for_url(f"{base_url}/docs/target/")
        await page.locator("#page-root").get_by_text("Preloaded target response.").wait_for()
        await expect(page).to_have_title("Target")
        assert partial_headers
        # Known beta5 blocker: a targeted boosted link is classified as a full
        # request even though the response is swapped into #main.
        assert partial_headers[-1].get("hx-request-type") == "full"

        await page.go_back(wait_until="domcontentloaded")
        await page.wait_for_url(f"{base_url}/docs/page/")
        await page.locator("#page-root").get_by_text("Hello from browser SSE.").wait_for()

        await page.goto(f"{base_url}/search?q=browser", wait_until="domcontentloaded")
        async with page.expect_response(
            lambda response: "/search?" in response.url and "q=target" in response.url,
        ) as search_response_info:
            await page.locator("#search-page-input").fill("target")
        search_response = await search_response_info.value
        assert search_response.status == 200
        await page.locator("#search-results-panel").get_by_text("Target").first.wait_for()
        assert "q=target" in page.url

        await page.evaluate(
            """
            () => {
              window.__furaHtmx4ErrorStatus = null;
              document.body.addEventListener("htmx:response:error", (event) => {
                window.__furaHtmx4ErrorStatus = event.detail.ctx.response.status;
              }, { once: true });
              const button = document.createElement("button");
              button.id = "htmx4-error-probe";
              button.setAttribute("hx-get", "/definitely-missing-page/");
              button.setAttribute("hx-target", "#page-root");
              button.setAttribute("hx-swap", "innerHTML");
              document.body.appendChild(button);
              htmx.process(button);
            }
            """
        )
        async with page.expect_response(
            lambda response: response.url.endswith("/definitely-missing-page/"),
        ) as response_info:
            await page.locator("#htmx4-error-probe").click()
        response = await response_info.value
        assert response.status == 404
        assert response.request.headers["x-csrf-token"]
        await _wait_for_window_state(page, "window.__furaHtmx4ErrorStatus === 404")
        await page.locator("#page-root").get_by_text("404").first.wait_for()
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
@pytest.mark.browser_htmx4
async def test_htmx4_preview_sse_preserves_focus_and_selection(
    browser: Browser,
    htmx4_author_server: tuple[str, Path],
) -> None:
    base_url, page_path = htmx4_author_server
    context = await browser.new_context(viewport={"width": 1280, "height": 900})
    page = await context.new_page()
    event_requests: list[str] = []
    reload_requests: list[str] = []

    def record_request(request: Any) -> None:
        if "/docs/_author/events" in request.url:
            event_requests.append(request.url)
        if request.headers.get("hx-docs-author-reload") == "1":
            reload_requests.append(request.url)

    async def delay_sse_connection(route: Any) -> None:
        await asyncio.sleep(0.25)
        await route.continue_()

    page.on("request", record_request)
    await page.route("**/docs/_author/events?**", delay_sse_connection)
    try:
        await page.goto(f"{base_url}/docs/page/", wait_until="domcontentloaded")
        await _wait_for_window_state(page, "window.__furaAuthorReloadMode === 'sse'")
        marker = page.locator("#fura-author-sse")
        assert await marker.get_attribute("hx-sse:connect")
        assert await marker.get_attribute("data-fura-sse-extension-active") == "1"
        await _wait_for_window_state(
            page, "document.getElementById('fura-author-sse')._htmx?.sse != null"
        )
        await asyncio.sleep(0.1)
        assert len(event_requests) == 1

        await page.evaluate(
            """
            () => {
              const probe = document.createElement("textarea");
              probe.id = "htmx4-focus-probe";
              probe.value = "preserve-me";
              document.body.appendChild(probe);
              probe.focus();
              probe.setSelectionRange(2, 8);
            }
            """
        )
        _dirty_page(page_path, "Updated through the htmx 4 SSE extension.")
        # Count requests outside the page so a full navigation cannot reset the evidence.
        await _wait_for_request_count(reload_requests, timeout=20.0)
        await (
            page.locator("#page-root")
            .get_by_text("Updated through the htmx 4 SSE extension.")
            .wait_for()
        )
        await _wait_for_window_state(page, "window.__furaAuthorReloadMode === 'sse'")
        await asyncio.sleep(0.5)
        assert len(reload_requests) == 1
        probe = page.locator("#htmx4-focus-probe")
        await expect(probe).to_be_focused()
        await expect(probe).to_have_value("preserve-me")
        assert await probe.evaluate("el => [el.selectionStart, el.selectionEnd]") == [2, 8]
        assert await page.evaluate("window.__furaAuthorReloadMode") == "sse"
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
async def test_author_eventsource_fallback_owns_one_stream_without_htmx_sse(
    browser: Browser,
    author_server: tuple[str, Path],
) -> None:
    base_url, page_path = author_server
    context = await browser.new_context(viewport={"width": 1280, "height": 900})
    page = await context.new_page()
    stale_requests: list[str] = []
    event_requests: list[str] = []

    def record_request(request: Any) -> None:
        if "/docs/_author/stale" in request.url:
            stale_requests.append(request.url)
        if "/docs/_author/events" in request.url:
            event_requests.append(request.url)

    page.on("request", record_request)
    await page.route("**/hx-sse-4.0.2.min.js*", lambda route: route.abort())

    try:
        await page.goto(f"{base_url}/docs/page/", wait_until="domcontentloaded")
        await _wait_for_window_state(page, "window.__furaAuthorReloadMode === 'sse'")
        await _wait_for_request_count(event_requests)
        await asyncio.sleep(0.25)
        assert len(event_requests) == 1
        assert (
            await page.locator("#fura-author-sse").get_attribute("data-fura-sse-extension-active")
            is None
        )

        _dirty_page(page_path, "Updated through the EventSource compatibility fallback.")
        await _wait_for_window_state(page, "window.__furaAuthorReloadCount === 1", timeout=20)
        await (
            page.locator("#page-root")
            .get_by_text("Updated through the EventSource compatibility fallback.")
            .wait_for(timeout=10_000)
        )

        assert stale_requests == []
        assert len(event_requests) == 1
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
async def test_htmx_cleanup_closes_author_sse_before_the_next_page_stream(
    browser: Browser,
    author_server: tuple[str, Path],
) -> None:
    base_url, _page_path = author_server
    context = await browser.new_context(viewport={"width": 1280, "height": 900})
    page = await context.new_page()
    event_requests: list[str] = []
    ended_event_requests: list[str] = []
    stale_requests: list[str] = []

    def record_request(request: Any) -> None:
        if "/docs/_author/events" in request.url:
            event_requests.append(request.url)
        if "/docs/_author/stale" in request.url:
            stale_requests.append(request.url)

    def record_end(request: Any) -> None:
        if "/docs/_author/events" in request.url:
            ended_event_requests.append(request.url)

    page.on("request", record_request)
    page.on("requestfinished", record_end)
    page.on("requestfailed", record_end)

    try:
        await page.goto(f"{base_url}/docs/page/", wait_until="domcontentloaded")
        await _wait_for_window_state(page, "window.__furaAuthorReloadMode === 'sse'")
        await _wait_for_request_count(event_requests)
        assert len(event_requests) == 1

        await page.evaluate(
            """
            () => {
              const marker = document.getElementById("fura-author-sse");
              // A real swap runs htmx 4's extension cleanup, including hx-sse.
              return htmx.swap({
                sourceElement: marker,
                target: "#fura-author-sse",
                swap: "delete",
                text: "",
              });
            }
            """
        )
        await expect(page.locator("#fura-author-sse")).to_have_count(0)
        await _wait_for_request_count(ended_event_requests)
        assert len(ended_event_requests) == 1
        assert "slug=docs/page" in ended_event_requests[0]

        await page.goto(f"{base_url}/docs/target/", wait_until="domcontentloaded")
        await page.locator("#page-root").get_by_text("Preloaded target response.").wait_for()
        await _wait_for_window_state(page, "window.__furaAuthorReloadMode === 'sse'")
        await _wait_for_request_count(event_requests, count=2)
        await asyncio.sleep(0.25)

        assert len(event_requests) == 2
        assert len(ended_event_requests) == 1
        assert "slug=docs/target" in event_requests[1]
        assert stale_requests == []
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_responsive
@pytest.mark.browser_full
@pytest.mark.parametrize("width", [320, 390])
async def test_author_mobile_layout_keeps_actions_and_content_non_overlapping(
    browser: Browser,
    author_server: tuple[str, Path],
    width: int,
) -> None:
    base_url, _page_path = author_server
    viewport = {"width": width, "height": 844}
    context = await browser.new_context(viewport=viewport, is_mobile=True)
    page = await context.new_page()
    try:
        await page.goto(f"{base_url}/docs/page/", wait_until="domcontentloaded")
        await _wait_for_window_state(page, "window.__furaAuthorReloadMode === 'sse'")

        chrome = page.locator("#fura-author-chrome")
        actions = page.locator("[data-chirp-page-actions]").first
        article = page.locator(".chirp-theme-docs-layout__article").first
        await chrome.wait_for()

        assert await chrome.get_attribute("data-fura-author-tray-open") == "false"
        assert await article.is_visible()
        assert await chrome.locator("[data-fura-author-open-workflow]").is_visible()
        assert await chrome.locator(".fura-author-tray").is_hidden()

        read_boxes = {
            "chrome": await chrome.bounding_box(),
            "actions": await actions.bounding_box(),
            "article": await article.bounding_box(),
        }
        assert all(box is not None for box in read_boxes.values())
        assert read_boxes["chrome"] is not None
        assert read_boxes["actions"] is not None
        assert read_boxes["article"] is not None
        assert read_boxes["chrome"]["y"] >= (
            read_boxes["actions"]["y"] + read_boxes["actions"]["height"]
        )
        assert read_boxes["article"]["y"] >= read_boxes["chrome"]["y"]
        assert await chrome.locator("#fura-author-truth-title").inner_text() == "Author"
        breadcrumb = page.get_by_role("navigation", name="Breadcrumb", exact=True)
        current = breadcrumb.locator('[aria-current="page"]')
        assert await current.inner_text() == "Page"
        assert await breadcrumb.get_by_role("link", name="Page", exact=True).count() == 0
        assert await breadcrumb.get_by_role("link", name="Home", exact=True).is_visible()
        assert await chrome.locator(".fura-author-chrome__read-actions").evaluate(
            """bar => [...bar.querySelectorAll('button, a')].every(el =>
                el.title && el.getAttribute('aria-label') && el.querySelector('svg') &&
                !el.innerText.trim() && el.offsetWidth <= 44)"""
        )
        workflow_box = await chrome.locator("[data-fura-author-open-workflow]").bounding_box()
        assert workflow_box is not None
        for box in (workflow_box, read_boxes["chrome"], read_boxes["article"]):
            assert box["x"] + box["width"] <= viewport["width"] + 1

        await chrome.locator("[data-fura-author-open-workflow]").click()
        await expect(page.locator("#fura-author-chrome")).to_have_attribute(
            "data-fura-author-tray-open", "true"
        )

        details = chrome.locator(".fura-author-chrome__details")
        details_panel = chrome.locator(".fura-author-chrome__details-panel")

        assert await chrome.locator(".fura-author-tray").is_visible()
        close = chrome.locator(".fura-author-tray [data-fura-author-close-workflow]")
        await close.click(trial=True)
        toggle = chrome.get_by_label("Details for Validate", exact=True)
        await expect(toggle).to_have_css("height", "40px")
        step = chrome.locator('[data-author-action="validate"]')
        assert await step.evaluate(
            "el => el.offsetHeight <= 48 && el.scrollWidth <= el.clientWidth"
        )
        await toggle.press("Enter")
        await expect(step.locator("dl")).to_be_visible()
        await toggle.press("Enter")
        await expect(step.locator("dl")).to_be_hidden()
        assert await article.is_visible()
        assert await chrome.locator('[data-author-plane="lifecycle"]').is_visible()
        assert await chrome.locator('[data-author-plane="repository"]').count() == 0
        assert await chrome.locator("[data-author-action]").count() == 11
        assert await chrome.get_by_role("heading", name="State and actions").is_visible()
        assert await chrome.locator('button[aria-disabled="true"]').count() >= 1
        assert await details_panel.is_hidden()

        await details.locator("summary").click()
        await details_panel.wait_for(state="visible")

        confirmation = chrome.locator(
            '[data-author-action="mark_draft"] .fura-author-truth__confirm'
        )
        confirmation_summary = confirmation.locator("summary")
        await confirmation_summary.focus()
        await confirmation_summary.press("Enter")
        assert await confirmation.get_attribute("open") is not None
        assert await confirmation.get_by_role(
            "button", name=re.compile("Confirm Mark draft")
        ).is_visible()

        chrome_box = await chrome.bounding_box()
        details_box = await details_panel.bounding_box()
        assert chrome_box is not None
        assert details_box is not None
        assert read_boxes["actions"]["width"] <= viewport["width"]
        assert chrome_box["width"] <= viewport["width"]
        tray_box = await chrome.locator(".fura-author-tray").bounding_box()
        assert tray_box is not None
        assert 0 <= tray_box["x"] <= details_box["x"]
        assert details_box["x"] + details_box["width"] <= tray_box["x"] + tray_box["width"]
        assert tray_box["x"] + tray_box["width"] <= viewport["width"]
        assert await page.evaluate("document.documentElement.scrollWidth") <= viewport["width"]
        assert await page.locator("#fura-author-sse").count() == 1
        assert await page.evaluate("window.__furaAuthorReloadMode") == "sse"
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
@pytest.mark.parametrize("server_fixture", ["author_server", "htmx4_author_server"])
async def test_author_htmx_failure_keeps_status_focus_recovery_and_one_sse_owner(
    browser: Browser,
    request: pytest.FixtureRequest,
    server_fixture: str,
) -> None:
    base_url, page_path = request.getfixturevalue(server_fixture)
    source_before = page_path.read_bytes()
    context = await browser.new_context(viewport={"width": 1280, "height": 900})
    page = await context.new_page()
    try:
        await page.goto(f"{base_url}/docs/page/", wait_until="domcontentloaded")
        await _wait_for_window_state(page, "window.__furaAuthorReloadMode === 'sse'")
        await page.locator("[data-fura-author-open-workflow]").click()
        await expect(page.locator("#fura-author-chrome")).to_have_attribute(
            "data-fura-author-tray-open", "true"
        )
        confirmation = page.locator('[data-author-action="mark_draft"] .fura-author-truth__confirm')
        await confirmation.locator("summary").click()
        confirm = confirmation.get_by_role("button", name=re.compile("Confirm Mark draft"))
        await confirm.evaluate("button => { button.value = '0'; }")

        async with page.expect_response(
            lambda response: (
                response.request.method == "POST" and "/docs/_author/transition" in response.url
            ),
            timeout=20_000,
        ) as response_info:
            await confirm.click()
        response = await response_info.value
        assert response.status == 422

        feedback = page.locator("#fura-author-feedback")
        await feedback.wait_for()
        await expect(feedback).to_be_focused()
        assert await feedback.get_attribute("data-author-feedback-ok") == "false"
        assert await page.locator("#fura-author-sse").count() == 1
        assert page_path.read_bytes() == source_before
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_responsive
@pytest.mark.browser_full
async def test_author_truth_and_confirmation_remain_usable_without_javascript(
    browser: Browser,
    author_server: tuple[str, Path],
) -> None:
    base_url, page_path = author_server
    source_before = page_path.read_bytes()
    context = await browser.new_context(
        viewport={"width": 390, "height": 844},
        is_mobile=True,
        java_script_enabled=False,
    )
    page = await context.new_page()
    try:
        response = await page.goto(f"{base_url}/docs/page/", wait_until="domcontentloaded")
        assert response is not None and response.status == 200

        actions = page.get_by_role("button", name="Open page actions")
        await actions.focus()
        await actions.press("Enter")
        menu = page.get_by_role("dialog", name="Page actions")
        assert await menu.is_visible()
        assert await menu.get_by_role("link", name="Open LLM text").is_visible()
        await page.keyboard.press("Escape")
        await expect(menu).to_be_hidden()
        assert await actions.evaluate("button => button === document.activeElement")

        chrome = page.locator("#fura-author-chrome")
        await chrome.wait_for()
        # Publication is not connected in this fixture, so only the lifecycle
        # plane renders; the repository/artifact/deployment planes appear once a
        # publication workflow is connected.
        assert await chrome.locator("[data-author-plane]").count() == 1
        assert await chrome.locator("[data-author-action]").count() == 11
        assert (
            await chrome.locator('[data-author-action="mark_public"] button:disabled').count() == 1
        )

        # Without JavaScript the tray starts hidden and is revealed by navigating
        # to its anchor (the "Open state and actions" link), keeping the workflow
        # and confirmation actions reachable via native browser behaviour.
        tray = chrome.locator(".fura-author-tray")
        await tray.wait_for(state="hidden")
        await page.goto(
            f"{base_url}/docs/page/#fura-author-workflow", wait_until="domcontentloaded"
        )
        await tray.wait_for(state="visible")

        confirmation = chrome.locator(
            '[data-author-action="mark_draft"] .fura-author-truth__confirm'
        )
        summary = confirmation.locator("summary")
        await summary.focus()
        await summary.press("Enter")
        assert await confirmation.get_attribute("open") is not None
        assert await confirmation.get_by_role(
            "button", name=re.compile("Confirm Mark draft")
        ).is_visible()
        assert page_path.read_bytes() == source_before

        described = chrome.locator('button[aria-disabled="true"]').first
        recovery_id = await described.get_attribute("aria-describedby")
        assert recovery_id is not None
        assert await chrome.locator(f"#{recovery_id}").count() == 1
        assert await page.evaluate("document.documentElement.scrollWidth") <= 390
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
async def test_studio_profile_outline_and_saved_guidance(
    browser: Browser,
    author_server: tuple[str, Path],
) -> None:
    base_url, page_path = author_server
    context = await browser.new_context(viewport={"width": 390, "height": 844})
    page = await context.new_page()
    page.set_default_timeout(10000)
    target = page_path.parent / "profiled.md"
    try:
        await page.goto(f"{base_url}/docs/_author/studio?new=1&slug=docs/profiled&title=Profiled")
        await page.locator(".fura-profile summary").click()
        await page.get_by_label("Content profile").select_option("reference")
        await page.get_by_role("button", name="Start fresh").click()
        panel = page.locator('[data-content-profile="reference"]')
        await panel.wait_for()
        assert not target.exists()
        source = page.locator("#author-studio-source")
        outline = await source.input_value()
        assert "profile: reference" in outline and "## Syntax" in outline
        assert "Add content under Syntax" in await panel.inner_text()
        assert await page.evaluate("document.documentElement.scrollWidth") <= 390
        await source.fill(outline.replace("## Syntax", "## Syntax\n\nUse the command."))
        await _submit_studio(page)
        assert "Outline complete" in await panel.inner_text()
        assert "profile: reference" in target.read_text()
        assert "visibility: draft" in target.read_text()
        await source.fill(outline.replace("## Syntax", "## Other"))
        await _submit_studio(page)
        await panel.get_by_text("Add a Syntax section").wait_for()
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
async def test_author_studio_save_and_create_refresh_preview(
    browser: Browser,
    author_server: tuple[str, Path],
) -> None:
    base_url, page_path = author_server
    context = await browser.new_context(viewport={"width": 1280, "height": 900})
    page = await context.new_page()
    draft_path = page_path.parent / "studio-draft.md"
    await page.add_init_script(
        """
        document.addEventListener("htmx:after:process", () => {
          window.__furaHtmxReady = true;
        });
        """
    )

    try:
        await page.goto(
            f"{base_url}/docs/_author/studio?slug=docs/page", wait_until="domcontentloaded"
        )
        await _wait_for_htmx(page)
        await page.locator("#author-studio-workspace").wait_for()
        await (
            page.get_by_label("Rendered preview").get_by_text("Hello from browser SSE.").wait_for()
        )

        edited = "---\ntitle: Page\n---\n# Page\n\nSaved through the browser studio.\n"
        await page.locator("#author-studio-source").fill(edited)
        await _submit_studio(page)
        await (
            page.get_by_label("Rendered preview")
            .get_by_text("Saved through the browser studio.")
            .wait_for()
        )
        assert page_path.read_text(encoding="utf-8") == edited

        await page.goto(
            f"{base_url}/docs/_author/studio?new=1&slug=docs/studio-draft&title=Studio%20Draft",
            wait_until="domcontentloaded",
        )
        await _wait_for_htmx(page)
        await page.locator("#author-studio-workspace").wait_for()
        assert (
            await page.locator("#author-studio-workspace").get_attribute("data-author-studio-mode")
            == "create"
        )
        await page.locator("#author-studio-source").fill(
            "# Studio Draft\n\nCreated as a private draft.\n"
        )
        await _submit_studio(page)
        await (
            page.get_by_label("Rendered preview")
            .get_by_text("Created as a private draft.")
            .wait_for()
        )

        assert draft_path.is_file()
        draft_source = draft_path.read_text(encoding="utf-8")
        assert "visibility: draft" in draft_source
        assert "draft: true" in draft_source
        assert "Created as a private draft." in draft_source
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_smoke
@pytest.mark.browser_full
async def test_search_result_navigates_to_document(
    browser: Browser,
    author_server: tuple[str, Path],
) -> None:
    base_url, _page_path = author_server
    context = await browser.new_context(viewport={"width": 1280, "height": 900})
    page = await context.new_page()
    try:
        await page.goto(f"{base_url}/search?q=browser", wait_until="domcontentloaded")
        results = page.locator("#search-results-panel")
        await results.wait_for()
        result = results.locator('a[href="/docs/page/"]').first
        await result.wait_for()
        await page.locator("#search-page-input").fill("target")
        assert await results.evaluate("panel => panel.inert")
        await page.wait_for_url("**/search?q=target*")
        await results.get_by_text("Target").first.wait_for()
        assert not await results.evaluate("panel => panel.inert")
        await page.locator("#search-page-input").fill("browser")
        await page.wait_for_url("**/search?q=browser*")
        await result.click()
        # Boosted navigation updates history with pushState instead of a full load event.
        await page.wait_for_url(f"{base_url}/docs/page/")
        await page.locator("#page-root").get_by_text("Hello from browser SSE.").wait_for()
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_smoke
@pytest.mark.browser_full
async def test_hover_preloads_boosted_link_and_click_reuses_preloaded_response(
    browser: Browser,
    author_server: tuple[str, Path],
) -> None:
    base_url, _page_path = author_server
    context = await browser.new_context(viewport={"width": 1280, "height": 900})
    page = await context.new_page()
    target_url = f"{base_url}/docs/target/"
    target_requests: list[Any] = []

    def record_request(request: Any) -> None:
        if request.url == target_url:
            target_requests.append(request)

    page.on("request", record_request)
    try:
        await page.goto(f"{base_url}/docs/page/", wait_until="domcontentloaded")
        target = page.locator('#page-content a[href="/docs/target/"]').first
        await target.wait_for()
        assert await target.get_attribute("hx-boost") == "true"
        assert await target.get_attribute("hx-preload") == "fura-intent"
        assert await target.evaluate("link => link._htmx?.preload ?? null") is None

        async with page.expect_response(
            lambda response: response.url == target_url
        ) as preload_info:
            await target.hover()
        preload_response = await preload_info.value
        assert preload_response.ok
        assert preload_response.request.headers.get("hx-request-type") == "full"
        await page.wait_for_function(
            "selector => Boolean(document.querySelector(selector)?._htmx?.preload)",
            arg='#page-content a[href="/docs/target/"]',
        )
        assert len(target_requests) == 1

        await target.click()
        await page.wait_for_url(target_url)
        await page.locator("#page-root").get_by_text("Preloaded target response.").wait_for()
        # htmx 4 keeps the hover fetch and hands it to the click, so no second request is sent.
        await page.wait_for_timeout(250)
        assert len(target_requests) == 1
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_smoke
@pytest.mark.browser_full
async def test_directive_tabs_keyboard_sync_and_readable_fallback(
    browser: Browser, author_server: tuple[str, Path]
) -> None:
    base_url, _ = author_server
    url = f"{base_url}/docs/tabs/"
    for scripting in (False, True):
        context = await browser.new_context(java_script_enabled=scripting)
        try:
            page = await context.new_page()
            response = await page.goto(url)
            assert response is not None and response.ok
            groups = page.locator("fura-doc-tabs")
            assert await groups.count() == 2
            if not scripting:
                assert await page.locator("fura-doc-tabs [data-tab-controls]:visible").count() == 0
                assert await page.locator("fura-doc-tabs .fura-tab-panel:visible").count() == 4
                assert await page.locator(".fura-tab-panel__label:visible").count() == 4
                continue

            first, second = groups.nth(0), groups.nth(1)
            tabs = first.get_by_role("tab")
            await tabs.first.focus()
            await tabs.first.press("ArrowRight")
            assert await tabs.last.evaluate("tab => tab === document.activeElement")
            assert (
                await second.get_by_role("tab", name="pip").get_attribute("aria-selected") == "true"
            )
            assert "pip install app" in await first.get_by_role("tabpanel").inner_text()
            assert await tabs.last.get_attribute("aria-controls") == await first.get_by_role(
                "tabpanel"
            ).get_attribute("id")
            await tabs.last.press("Home")
            assert await tabs.first.get_attribute("aria-selected") == "true"
            await tabs.first.press("End")
            assert await tabs.last.get_attribute("aria-selected") == "true"
            await second.get_by_role("tab", name="uv").click()
            assert await tabs.first.get_attribute("aria-selected") == "true"
            await second.get_by_role("tab", name="pip").click()
            await page.reload()
            assert (
                await first.get_by_role("tab", name="pip").get_attribute("aria-selected") == "true"
            )
            await page.emulate_media(media="print")
            assert await page.locator("fura-doc-tabs [data-tab-controls]:visible").count() == 0
            assert await page.locator("fura-doc-tabs .fura-tab-panel:visible").count() == 4
            assert await page.locator(".fura-tab-panel__label:visible").count() == 4
        finally:
            await context.close()


@pytest.mark.browser
@pytest.mark.browser_smoke
@pytest.mark.browser_full
async def test_navigation_intent_skips_flybys_and_reuses_keyboard_focus(
    browser: Browser, author_server: tuple[str, Path]
) -> None:
    base, _ = author_server
    page = await browser.new_page()
    page.set_default_timeout(6000)
    requests: list[str] = []
    url = base + "/docs/target/"
    page.on("request", lambda request: requests.append(request.url))
    try:
        await page.goto(base + "/docs/page/")
        target = page.locator('#page-content a[href="/docs/target/"]').first
        # Hydrated rails and replacement content introduce links after page load.
        await target.evaluate(
            """link => {
                for (let i = 0; i < 6; i++) {
                    const peer = link.cloneNode(true);
                    link.after(peer);
                    htmx.process(peer);
                    peer.dispatchEvent(new PointerEvent("pointerover", {bubbles:true}));
                    peer.dispatchEvent(new MouseEvent("mouseover", {bubbles:true}));
                    peer.dispatchEvent(new PointerEvent("pointerout", {bubbles:true}));
                }
            }"""
        )
        await page.wait_for_timeout(180)
        assert url not in requests
        # Private controls, explicit downloads and a live editor are never warmed.
        assert (
            await target.evaluate(
                """link => {
                const warmed = [];
                document.addEventListener("fura-intent", e => warmed.push(e.target.href), true);
                const press = a => a.dispatchEvent(
                    new PointerEvent("pointerdown", {button:0, bubbles:true}));
                for (const href of ["/docs/_author/dashboard/", "/docs/page/#heading",
                                    "/docs/target/?preview=1", "https://example.org/docs/"]) {
                    const peer = link.cloneNode(true);
                    peer.href = href;
                    link.after(peer);
                    press(peer);
                    peer.remove();
                }
                link.download = "file";
                press(link);
                link.removeAttribute("download");
                const editor = document.createElement("main");
                editor.id = "author-studio-workspace";
                document.body.append(editor);
                press(link);
                editor.remove();
                return warmed;
            }"""
            )
            == []
        )
        peer = page.locator('#page-content a[href="/docs/target/"]').last
        async with page.expect_response(url) as warm:
            await peer.focus()
        assert (await warm.value).request.headers["hx-request-type"] == "full"
        await page.keyboard.press("Enter")
        await page.wait_for_url(url)
        await expect(page.get_by_text("Preloaded target response.")).to_be_visible()
        assert requests.count(url) == 1
    finally:
        await page.close()


@pytest.mark.browser
@pytest.mark.browser_smoke
@pytest.mark.browser_full
async def test_reduced_data_skips_navigation_intent_but_keeps_clicks(
    browser: Browser, author_server: tuple[str, Path]
) -> None:
    base, _ = author_server
    page = await browser.new_page()
    page.set_default_timeout(6000)
    requests: list[str] = []
    url = base + "/docs/target/"
    page.on("request", lambda request: requests.append(request.url))
    try:
        await page.add_init_script(
            "Object.defineProperty(navigator, 'connection', {value: {saveData:true}})"
        )
        await page.goto(base + "/docs/page/")
        target = page.locator('#page-content a[href="/docs/target/"]').first
        await target.hover()
        await page.mouse.down()
        await page.wait_for_timeout(180)
        assert url not in requests
        await page.mouse.up()
        await page.wait_for_url(url)
        await expect(page.get_by_text("Preloaded target response.")).to_be_visible()
        assert requests.count(url) == 1
    finally:
        await page.close()


@pytest.mark.browser
@pytest.mark.browser_smoke
@pytest.mark.browser_full
async def test_touch_preload_started_just_before_click_still_navigates(
    browser: Browser, author_server: tuple[str, Path]
) -> None:
    base_url, _ = author_server
    context = await browser.new_context()
    page = await context.new_page()
    allow_navigation = asyncio.Event()
    navigation_started = asyncio.Event()
    target_url = f"{base_url}/docs/target/"

    async def delay_navigation(route):
        navigation_started.set()
        await allow_navigation.wait()
        await route.continue_()

    try:
        await page.route(target_url, delay_navigation)
        await page.goto(f"{base_url}/docs/page/", wait_until="domcontentloaded")
        target = page.locator('#page-content a[href="/docs/target/"]').first
        await target.wait_for()
        # A press starts warming immediately, even with no preceding hover.
        await target.dispatch_event("pointerdown", {"pointerType": "touch", "button": 0})
        await asyncio.wait_for(navigation_started.wait(), 5)
        await target.evaluate("link => link.click()")
        allow_navigation.set()
        await page.wait_for_url(target_url, timeout=5_000)
        await page.get_by_text("Preloaded target response.").wait_for()
    finally:
        allow_navigation.set()
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_smoke
@pytest.mark.browser_full
@pytest.mark.browser_htmx4
@pytest.mark.parametrize("htmx4_author_server", [("docs",)], indirect=True)
async def test_htmx4_stable_hover_click_and_history(
    browser: Browser, htmx4_author_server: tuple[str, Path]
) -> None:
    base_url, _page_path = htmx4_author_server
    context = await browser.new_context()
    page = await context.new_page()
    await page.add_init_script("""document.addEventListener("securitypolicyviolation", e => {
        if (e.effectiveDirective.startsWith("script-src")) {
            (window.furaBlockedScripts ||= []).push(e.blockedURI);
        }
    });""")
    try:
        initial = await page.goto(f"{base_url}/docs/page/", wait_until="domcontentloaded")
        assert initial is not None
        assert "script-src 'self'" in initial.headers["content-security-policy"]
        nonce = await page.locator("script[nonce]").first.evaluate("el => el.nonce")
        assert nonce and f"'nonce-{nonce}'" in initial.headers["content-security-policy"]
        assert await page.evaluate("window.furaBlockedScripts || []") == []
        assert await page.evaluate("htmx.version") == "4.0.2"
        initial_title = await page.title()
        target = page.locator('#page-content a[href="/docs/target/"]').first
        target_url = f"{base_url}/docs/target/"
        assert await target.get_attribute("hx-select") == "#fura-page-stage"
        async with page.expect_response(lambda r: r.url == target_url) as preload:
            await target.hover()
        response = await preload.value
        assert response.request.headers["hx-request-type"] == "full"
        assert "<html" in (await response.text()).lower()
        assert {"hx-request", "hx-request-type"} <= {
            field.strip().lower() for field in response.headers["vary"].split(",")
        }
        await target.click()
        await page.wait_for_url(target_url)
        await page.locator("#page-root h1").filter(has_text="Target").first.wait_for()
        await expect(page).to_have_title(re.compile("Target"))
        active = await page.locator('#docs-sidebar a[aria-current="page"]').evaluate_all(
            "links => [...new Set(links.map(link => link.getAttribute('href')))]"
        )
        assert active == ["/docs/target/"]
        await page.go_back(wait_until="domcontentloaded")
        await page.wait_for_url(f"{base_url}/docs/page/")
        await page.locator("#page-root h1").filter(has_text="Page").first.wait_for()
        assert await page.title() == initial_title
        active = await page.locator('#docs-sidebar a[aria-current="page"]').evaluate_all(
            "links => [...new Set(links.map(link => link.getAttribute('href')))]"
        )
        assert active == ["/docs/page/"]
        await page.goto(f"{base_url}/search")
        async with page.expect_response(
            lambda r: "/search?" in r.url and "q=target" in r.url
        ) as result:
            await page.locator("#search-page-input").fill("target")
        result_response = await result.value
        assert result_response.request.headers["hx-request-type"] == "partial"
        assert "<html" not in (await result_response.text()).lower()
        assert "hx-request-type" in result_response.headers["vary"].lower()
        await page.locator("#search-results-panel").get_by_text("Target").first.wait_for()
        # Repeated searches replace the panel, including its wrapper. They
        # must not accumulate nested panels or reveal redundant source filters.
        async with page.expect_response(lambda r: "/search?" in r.url and "q=page" in r.url):
            await page.locator("#search-page-input").fill("page")
        await page.locator("#search-results-panel").get_by_text("Page").first.wait_for()
        await expect(page.locator("#search-results-panel")).to_have_count(1)
        await expect(page.locator(".search-shell-mount-rail")).to_have_count(0)
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
@pytest.mark.browser_htmx4
@pytest.mark.parametrize("htmx4_author_server", [("docs",)], indirect=True)
async def test_htmx4_stable_studio_draft_save_and_teardown(
    browser: Browser, htmx4_author_server: tuple[str, Path]
) -> None:
    base_url, page_path = htmx4_author_server
    context = await browser.new_context()
    page = await context.new_page()
    streams, reloads, closed = [], [], []

    def record(request: Any) -> None:
        if "/docs/_author/events?" in request.url:
            streams.append(request.url)
        if request.headers.get("hx-docs-author-reload") == "1":
            reloads.append(request.url)

    def record_closed(request: Any) -> None:
        if "/docs/_author/events?" in request.url:
            closed.append(request.url)

    page.on("request", record)
    page.on("requestfailed", record_closed)
    page.on("requestfinished", record_closed)
    try:
        await page.goto(
            f"{base_url}/docs/_author/studio?slug=docs/page", wait_until="domcontentloaded"
        )
        assert await page.evaluate("htmx.version") == "4.0.2"
        actions = page.locator(".fura-writing-bar")
        await actions.locator(".fura-page-options summary").click()
        page_link = actions.get_by_role("link", name="View page", exact=True)
        await expect(actions.locator(':scope > button[form="author-studio-form"]')).to_have_count(0)
        page_classes = await page_link.get_attribute("class") or ""
        assert "chirpui-btn" not in page_classes
        assert "chirp-theme-author-studio__button--secondary" in page_classes
        link_paint = await page_link.evaluate(
            """el => {
              const style = getComputedStyle(el);
              return {
                textDecorationLine: style.textDecorationLine,
                backgroundColor: style.backgroundColor,
              };
            }"""
        )
        assert link_paint["textDecorationLine"] == "none"
        assert link_paint["backgroundColor"] in {"rgba(0, 0, 0, 0)", "transparent"}
        await _wait_for_request_count(streams)
        await _wait_for_window_state(page, "window.__furaAuthorReloadMode === 'sse'")
        source = page.locator("#author-studio-source")
        revision = page.locator('input[name="source_revision"]')
        initial_revision = await revision.input_value()
        draft = "---\ntitle: Page\n---\n# Page\n\nKeep my draft.\n"
        missing_token = await page.request.post(
            f"{base_url}/docs/_author/studio/save", form={"slug": "docs/page", "source": draft}
        )
        assert missing_token.status == 403
        await source.fill(draft)
        await source.evaluate("el => el.setSelectionRange(2, 8)")
        _dirty_page(page_path, "Concurrent source change.")
        await (
            page.get_by_label("Rendered preview")
            .get_by_text("Concurrent source change.")
            .wait_for()
        )
        await expect(source).to_be_focused()
        assert await source.input_value() == draft
        assert await source.evaluate("el => [el.selectionStart, el.selectionEnd]") == [2, 8]
        assert await revision.input_value() == initial_revision
        assert len(streams) == len(reloads) == 1
        async with page.expect_response(_is_studio_save) as stale_save:
            await _apply_studio(page)
        rejected = await stale_save.value
        assert rejected.status == 409
        assert rejected.request.headers["x-csrf-token"]
        await page.locator('[data-author-studio-ok="false"]').wait_for()
        assert await source.input_value() == draft
        assert await revision.input_value() == initial_revision
        async with page.expect_response(_is_studio_save) as retry:
            await _apply_studio(page)
        assert (await retry.value).status == 409
        assert "Concurrent source change." in page_path.read_text()
        await page.reload(wait_until="domcontentloaded")
        await _wait_for_request_count(streams, count=2)
        await _wait_for_window_state(page, "window.__furaAuthorReloadMode === 'sse'")
        # Reconnecting replays the edit already rendered by the fresh page.
        # That signal must not replace the editor during the next keystroke.
        await _wait_for_window_state(
            page, "window.__furaAuthorLastInvalidation?.current?.slug === 'docs/page'"
        )
        assert await page.evaluate("window.__furaAuthorReloadCount || 0") == 0
        await source.fill("")
        async with page.expect_response(_is_studio_save) as invalid:
            await _apply_studio(page)
        validation = await invalid.value
        assert validation.request.headers["hx-request-type"] == "partial"
        assert parse_qs(validation.request.post_data or "", keep_blank_values=True)["source"] == [
            ""
        ]
        assert validation.status == 422
        await (
            page.get_by_label("Save diagnostics")
            .get_by_text("source text must not be empty")
            .wait_for()
        )
        assert "Concurrent source change." in page_path.read_text()
        await source.fill(draft)
        async with page.expect_response(_is_studio_save) as saving:
            await _apply_studio(page)
        saved = await saving.value
        assert saved.status == 200
        assert saved.request.headers["hx-request-type"] == "partial"
        assert saved.request.headers["x-csrf-token"]
        await page.locator('[data-author-studio-saved="true"]').wait_for(timeout=5000)
        assert page_path.read_text() == draft
        swapped_save = page.locator('button[form="author-studio-form"]')
        swapped_classes = await swapped_save.get_attribute("class") or ""
        assert "chirpui-btn" not in swapped_classes
        assert "chirp-theme-author-studio__button--primary" in swapped_classes
        await page.goto(f"{base_url}/docs/target/", wait_until="domcontentloaded")
        await _wait_for_request_count(closed, count=2)
        assert [parse_qs(urlsplit(url).query).get("slug") for url in closed[:2]] == [
            ["docs/page"],
            ["docs/page"],
        ], (streams, closed)
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_authoring
@pytest.mark.browser_responsive
@pytest.mark.parametrize(
    "htmx4_author_server",
    [("docs", "review")],
    indirect=True,
)
async def test_studio_review_keeps_unsaved_edits(
    browser: Browser, htmx4_author_server: tuple[str, Path]
) -> None:
    base_url, path = htmx4_author_server
    context = await browser.new_context(viewport={"width": 320, "height": 640}, is_mobile=True)
    page = await context.new_page()
    posts: list[str] = []
    page.on("request", lambda r: posts.append(r.url) if r.method == "POST" else None)
    # Keep the editor open if the development server also offers a browser reload.
    page.on("dialog", lambda dialog: dialog.dismiss())
    # Once the Save response is rendered, Studio skips same-revision events.
    # Hold that response until the original editor has requested a refresh,
    # then deliver the refresh after the review receipt.
    refresh_started = asyncio.Event()
    release_refresh = asyncio.Event()

    async def defer_save(route: Any) -> None:
        response = await route.fetch()
        await asyncio.wait_for(refresh_started.wait(), timeout=10)
        await route.fulfill(response=response)

    async def defer_refresh(route: Any) -> None:
        if route.request.headers.get("hx-docs-author-reload"):
            refresh_started.set()
            await release_refresh.wait()
        await route.continue_()

    await page.route("**/_author/studio/save", defer_save)
    await page.route("**/docs/_author/studio?**", defer_refresh)
    try:
        await page.goto(f"{base_url}/docs/_author/studio?slug=docs/page")
        source = page.locator("#author-studio-source")
        review = page.locator('button[form="author-studio-review"]')
        hint = page.locator("#studio-review-hint")
        original = await source.input_value()
        draft = original + "\nAn unsaved paragraph.\n"
        await source.fill(draft)
        await expect(review).to_be_disabled()
        await expect(hint).to_contain_text("Submitting updates the file first.")
        assert await page.evaluate("document.documentElement.scrollWidth") <= 320
        assert await page.locator("#author-studio-review").evaluate(
            """form => {
                const event = new Event("submit", {bubbles: true, cancelable: true});
                return !form.dispatchEvent(event);
            }"""
        )
        # Private recovery may run, but neither a review nor a file save can start.
        assert all(url.endswith("/studio/save?recovery=1") for url in posts)
        assert path.read_text() == original
        assert await source.input_value() == draft
        await source.fill(original)
        await expect(review).to_be_enabled()
        await source.fill(draft)
        await _apply_studio(page)
        await expect(review).to_be_enabled()
        assert path.read_text() == draft
        await expect(hint).to_contain_text("saved page")
        await page.set_viewport_size({"width": 1280, "height": 900})
        preview = page.get_by_label("Rendered preview")
        await expect(preview).to_be_visible()
        editor = page.locator("#author-studio-form")
        left, right = await editor.bounding_box(), await preview.bounding_box()
        assert left and right and abs(left["y"] - right["y"]) < 2
        assert left["x"] + left["width"] <= right["x"]

        pending = []

        async def inspect_pending_review(route: Any) -> None:
            pending.append(await source.is_disabled())
            await route.continue_()

        await page.route("**/_author/studio/review", inspect_pending_review)
        await page.locator(".fura-review summary").click()
        await review.click()
        receipt = page.locator('[data-review-ok="true"]')
        await expect(receipt).to_be_visible()
        assert pending == [True]
        await editor.evaluate("form => form.setAttribute('data-before-refresh', '')")
        release_refresh.set()
        await page.locator("[data-before-refresh]").wait_for(state="detached", timeout=10000)
        await expect(receipt).to_be_visible()
        await expect(receipt).to_have_count(1)
        await expect(source).to_be_enabled()
        await expect(source).to_have_value(draft)
        await source.click()
        await source.fill(original)
        await expect(review).to_be_disabled()
    finally:
        release_refresh.set()
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_authoring
@pytest.mark.parametrize("htmx4_author_server", [("docs", "review"), ("docs",)], indirect=True)
async def test_studio_defers_metadata_reload_with_unsaved_edits(
    browser: Browser, htmx4_author_server: tuple[str, Path]
) -> None:
    base_url, path = htmx4_author_server
    context = await browser.new_context()
    page = await context.new_page()
    try:
        await page.goto(f"{base_url}/docs/_author/studio?slug=docs/page")
        await _wait_for_window_state(page, "window.__furaAuthorReloadMode === 'sse'")
        editor = page.locator("#author-studio-source")
        saved = await editor.input_value()
        draft = saved + "\nA draft in progress.\n"
        await editor.fill(draft)
        assert not await page.evaluate(
            """() => window.dispatchEvent(new Event("beforeunload", {cancelable:true}))"""
        )
        path.write_text("---\ntitle: Revised title\n---\n# Revised heading\n\nOther text.\n")
        await expect(editor).to_have_attribute("data-reload-pending", "", timeout=10000)
        assert await page.evaluate("window.__furaAuthorLastReloadKind") == "full"
        await expect(editor).to_have_value(draft)
        await expect(
            page.get_by_text("The page changed. Copy your edits before reloading.")
        ).to_be_visible()
        review = page.locator('button[form="author-studio-review"]')
        if await review.count():
            await editor.fill(saved)
            await expect(review).to_be_disabled()
        await page.reload()
        await expect(editor).to_have_value(path.read_text())
        await expect(editor).not_to_have_attribute("data-reload-pending", "")
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_authoring
@pytest.mark.parametrize("htmx4_author_server", [("docs", "review")], indirect=True)
async def test_studio_review_without_script_preserves_editor(
    browser: Browser, htmx4_author_server: tuple[str, Path]
) -> None:
    base_url, path = htmx4_author_server
    context = await browser.new_context(java_script_enabled=False, reduced_motion="reduce")
    page = await context.new_page()
    try:
        await page.goto(f"{base_url}/docs/_author/studio?slug=docs/page")
        original = path.read_text()
        source = page.locator("#author-studio-source")
        await source.fill("Unsaved changes")
        await page.locator(".fura-review summary").click()
        await expect(page.get_by_role("button", name="Update file")).to_be_visible()
        async with context.expect_page(timeout=5000) as receipt:
            await page.get_by_role("button", name="Submit for review").click()
        await (await receipt.value).locator('[data-review-ok="true"]').wait_for(timeout=5000)
        assert await source.input_value() == "Unsaved changes"
        assert path.read_text() == original
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_full
@pytest.mark.browser_authoring
@pytest.mark.browser_htmx4
@pytest.mark.parametrize("htmx4_author_server", [("docs", "review")], indirect=True)
async def test_htmx4_stable_studio_submit_for_review_swaps_workspace(
    browser: Browser, htmx4_author_server: tuple[str, Path]
) -> None:
    base_url, _page_path = htmx4_author_server
    context = await browser.new_context()
    page = await context.new_page()
    try:
        await page.goto(
            f"{base_url}/docs/_author/studio?slug=docs/page", wait_until="domcontentloaded"
        )
        assert await page.evaluate("htmx.version") == "4.0.2"
        button = page.locator('button[form="author-studio-review"]')
        await page.locator(".fura-review summary").click()
        await button.wait_for()
        classes = await button.get_attribute("class") or ""
        assert "chirpui-btn" not in classes
        assert "chirp-theme-author-studio__button--secondary" in classes
        painted = await button.evaluate(
            """el => {
              const style = getComputedStyle(el);
              return {
                borderTopWidth: style.borderTopWidth,
                backgroundColor: style.backgroundColor,
              };
            }"""
        )
        assert painted["borderTopWidth"] == "1px"
        assert painted["backgroundColor"] in {"rgba(0, 0, 0, 0)", "transparent"}
        async with page.expect_response(
            lambda response: (
                response.request.method == "POST"
                and response.url.endswith("/docs/_author/studio/review")
            )
        ) as submitted:
            await button.click()
        response = await submitted.value
        assert response.status == 200
        assert response.request.headers["hx-request-type"] == "partial"
        assert response.request.headers["x-csrf-token"]
        notice = page.locator("[data-review-ok='true']")
        await notice.wait_for()
        await expect(notice).to_contain_text("Submitted for review as #1")
        preview = notice.get_by_role("link", name="Protected preview")
        href = await preview.get_attribute("href")
        token = await notice.get_attribute("data-review-share-code")
        assert href is not None and token
        assert href.startswith("/docs/_review/1/")
        assert token not in href
        swapped = page.locator('button[form="author-studio-review"]')
        assert "chirpui-btn" not in (await swapped.get_attribute("class") or "")
        assert await page.locator("#author-studio-workspace").count() == 1

        # A refresh for a different revision must drop the old receipt.
        _dirty_page(_page_path, "A newer revision.")
        await (
            page.get_by_label("Rendered preview")
            .get_by_text("A newer revision.")
            .wait_for(timeout=10000)
        )
        await expect(notice).to_have_count(0)
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_smoke
@pytest.mark.browser_full
@pytest.mark.browser_htmx4
@pytest.mark.parametrize("htmx4_author_server", [("vanilla",)], indirect=True)
async def test_htmx4_stable_vanilla_navigation_without_javascript(
    browser: Browser, htmx4_author_server: tuple[str, Path]
) -> None:
    base_url, _page = htmx4_author_server
    context = await browser.new_context(java_script_enabled=False)
    page = await context.new_page()
    try:
        response = await page.goto(f"{base_url}/docs/page/")
        assert response and response.ok
        assert await page.locator('link[href*="/vanilla/"]').count() > 0
        assert await page.locator('script[src*="/docs-vendor/"]').count() == 0
        await page.get_by_role("link", name="Target", exact=True).first.click()
        await page.wait_for_url(f"{base_url}/docs/target/")
        await page.get_by_role("heading", name="Target", exact=True).first.wait_for()
        await page.go_back()
        await page.wait_for_url(f"{base_url}/docs/page/")
        await page.get_by_role("heading", name="Page", exact=True).first.wait_for()
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
@pytest.mark.parametrize("author_server", ["settings"], indirect=True)
async def test_reviewed_settings_and_article_starter(
    browser: Browser, author_server: tuple[str, Path]
) -> None:
    url, source = author_server
    root = source.parents[2]
    page = await browser.new_page()
    page.set_default_timeout(5000)
    try:
        await page.goto(url + "/docs/_author/settings")
        await expect(page.locator("#actions .icon:visible").first).to_have_css("height", "30px")
        await expect(page.get_by_label("Site name")).to_have_css("height", "32px")

        async def click(name: str) -> None:
            await page.get_by_role("button", name=name, exact=True).click()

        await page.get_by_label("Favicon", exact=True).set_input_files(
            {
                "name": "favicon.png",
                "mimeType": "image/png",
                "buffer": await page.screenshot(clip={"x": 0, "y": 0, "width": 24, "height": 16}),
            }
        )
        await expect(
            page.get_by_text("24 \N{MULTIPLICATION SIGN} 16 px.", exact=False)
        ).to_contain_text("square icon")
        await click("Remove favicon")
        await expect(page.get_by_text("No custom icon.", exact=True)).to_be_visible()
        await click("Cobalt")
        await expect(page.locator("#notes")).to_contain_text("Button")
        await expect(page.locator("#preview .sample")).to_have_css("color", "rgb(255, 255, 255)")
        await page.get_by_label("Site name").fill("Field manual")
        await expect(page.get_by_role("radio", name="Minimal")).to_be_checked()
        await page.get_by_label("Custom artwork", exact=True).set_input_files(
            {
                "name": "share.png",
                "mimeType": "image/png",
                "buffer": await page.screenshot(
                    clip={"x": 0, "y": 0, "width": 1200, "height": 630}
                ),
            }
        )
        await expect(page.get_by_role("radio", name="Minimal")).not_to_be_checked()
        await page.get_by_text("Dots", exact=True).click()
        await expect(page.get_by_role("radio", name="Dots")).to_be_checked()
        await click("Preview link")
        preview = page.get_by_role("dialog").get_by_role("img")
        await expect(preview).to_have_js_property("naturalHeight", 630)
        await click("X · 1200 \N{MULTIPLICATION SIGN} 600")
        await expect(preview).to_have_js_property("naturalHeight", 600)
        await click("Close")
        chooser = page.get_by_label("Page to customize")
        await chooser.select_option("404")
        await page.get_by_label("Headline", exact=True).fill("Find another guide")
        await page.get_by_label("Page illustration").set_input_files(
            {
                "name": "guide.svg",
                "mimeType": "image/svg+xml",
                "buffer": b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><circle cx="5" cy="5" r="4"/></svg>',
            }
        )
        await page.get_by_label("Image description", exact=True).fill("Circle")
        await expect(page.locator("#preview .hero img")).to_have_attribute("alt", "Circle")
        await chooser.select_option("offline")
        await page.get_by_label("Headline", exact=True).fill("Reconnect to continue")
        await chooser.select_option("404")
        await expect(page.locator("#preview h1")).to_have_text("Find another guide")
        await click("Edit YAML")
        await expect(page.get_by_label("Current draft")).to_have_value(re.compile("Field manual"))
        await click("Apply to draft")
        await click("Submit for review")
        await expect(page.get_by_role("dialog")).to_be_visible()
        assert not (root / "brand/brand.yaml").exists()
        await click("Approve revision")
        await expect(page.locator("#message")).to_contain_text("Approved")
        saved = (root / "brand/brand.yaml").read_text()
        assert "#325FD4" in saved
        assert "social_pattern: dots" in saved and "social_image" not in saved
        await expect(page.get_by_role("radio", name="Dots")).to_be_checked()
        assert "Reconnect to continue" in saved and "Find another guide" in saved
        await click("Standards")
        await page.get_by_label("Upload guide", exact=False).set_input_files(
            {
                "name": "Voice.md",
                "mimeType": "text/markdown",
                "buffer": b"Internal writing guidance.",
            }
        )
        await expect(page.get_by_label("Title", exact=True)).to_have_value("Voice")
        await click("How-to guide")
        await page.get_by_label("Check for all template sections").check()
        await click("Submit for review")
        await click("Approve revision")
        await expect(page.locator("#message")).to_contain_text("Approved")
        await click("Author view")
        await click("How-to guide")
        await expect(page.locator("#preview")).to_contain_text("Internal writing guidance.")
        await click("Use template")
        draft = page.get_by_label("Markdown draft")
        assert "## Steps" in await draft.input_value()
        assert "Internal writing" not in await draft.input_value()
        await draft.fill("# Draft\n\n## Steps")
        await click("Check sections")
        await expect(page.locator("#dialogStatus")).to_contain_text("Verify the result")
        await click("Close")
        await click("MCP preview")
        await click("Voice")
        await expect(page.locator("#preview")).to_contain_text("Internal writing guidance.")
    finally:
        await page.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
@pytest.mark.parametrize("author_server", ["settings"], indirect=True)
async def test_narrow_settings_preserve_the_editing_position(
    browser: Browser, author_server: tuple[str, Path]
) -> None:
    url, _ = author_server
    page = await browser.new_page(viewport={"width": 320, "height": 720}, has_touch=True)
    page.set_default_timeout(5000)
    try:
        await page.goto(url + "/docs/_author/dashboard")
        summary = page.locator(".chirp-theme-author-dashboard__summary")
        await expect(summary).to_be_hidden()
        await page.get_by_role("link", name="Site health", exact=True).click()
        await expect(summary).to_be_visible()
        health = page.get_by_role("link", name="Site health JSON", exact=True)
        await expect(health).to_be_visible()
        await expect(health).to_have_attribute("href", "/docs/_author/dashboard?json=1")
        assert await summary.evaluate(
            "el => el.offsetHeight <= 100 && el.scrollWidth <= el.clientWidth"
        )
        await page.get_by_role("link", name="Close site health").click()
        await expect(summary).to_be_hidden()
        await page.goto(url + "/docs/_author/settings")
        jump = page.get_by_role("button", name="Jump to preview")
        await expect(jump).to_have_css("height", "40px")
        await page.get_by_label("Site name").fill("Field notes")
        before = await page.evaluate("scrollY")
        await jump.click()
        await expect(page.locator("#preview .bar")).to_contain_text("Field notes")
        await page.get_by_role("button", name="Dark mode", exact=True).click()
        await page.get_by_role("button", name="Back to settings").click()
        await expect(jump).to_be_focused()
        assert abs(await page.evaluate("scrollY") - before) <= 1
        assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        await expect(page.get_by_label("Site name")).to_have_value("Field notes")
    finally:
        await page.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
@pytest.mark.parametrize("author_server", ["branded"], indirect=True)
async def test_approved_kit_reaches_docs_and_landing_controls(
    browser: Browser, author_server: tuple[str, Path]
) -> None:
    url, _ = author_server
    page = await browser.new_page(reduced_motion="reduce")
    try:
        await page.goto(url + "/docs/_author/settings")
        await expect(page.locator("#notes")).to_contain_text("4.62:1 with black text")
        await expect(page.locator("#preview .sample")).to_have_css("color", "rgb(0, 0, 0)")
        await expect(page.get_by_text("Scalable SVG.", exact=True)).to_be_visible()
        for mode, accent, ink in (
            ("light", "rgb(118, 118, 118)", "rgb(24, 46, 38)"),
            ("dark", "rgb(255, 227, 26)", "rgb(235, 245, 239)"),
        ):
            await page.emulate_media(color_scheme=mode)
            await page.goto(url + "/docs/page/")
            await page.evaluate("m => document.documentElement.dataset.theme = m", mode)
            bar = page.locator("[data-fura-primary-nav]")
            await expect(bar).to_contain_text("Canopy")
            await expect(bar.locator(".brand-mark")).to_have_css(
                "background-image", re.compile("/docs-theme/kit/")
            )
            await expect(bar.locator(".nav-search-trigger svg")).to_have_css("color", ink)
            await expect(
                page.locator("#page-content p a").filter(has_text="Target").first
            ).to_have_css("color", accent)
            await expect(page.locator("#page-content p").first).to_have_css(
                "font-family", re.compile("Verdana")
            )
            await page.goto(url + "/")
            await page.evaluate("m => document.documentElement.dataset.theme = m", mode)
            action = page.locator(".landing-find button")
            await expect(action).to_have_css("background-color", accent)
            await expect(action).to_have_css("color", "rgb(0, 0, 0)")
            await action.hover()
            await expect(action).to_have_css("background-color", accent)
            await action.focus()
            await expect(action).to_have_css("outline-color", ink)
    finally:
        await page.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
async def test_author_tabs_follow_code_undo_and_redo(
    browser: Browser, author_server: tuple[str, Path]
) -> None:
    base_url, page_path = author_server
    context = await browser.new_context()
    try:
        tabs = [await context.new_page() for _ in range(2)]
        for tab in tabs:
            await tab.goto(f"{base_url}/docs/page/", wait_until="domcontentloaded")
            await _wait_for_window_state(tab, "window.__furaAuthorReloadMode === 'sse'")
        for name in ("first", "other", "first", "other"):
            page_path.write_text(
                f"---\ntitle: Page\n---\n# Page\n\n## Example\n\n```python\n{name}()\n```\n"
            )
            for tab in tabs:
                await expect(tab.locator("#page-root pre code")).to_contain_text(
                    name, timeout=10000
                )
                await expect(tab.locator("#toc-panel")).to_have_count(1)
                await expect(tab.locator("#fura-author-sse")).to_have_count(1)
                await expect(tab.locator("#fura-author-chrome")).to_have_count(1)
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
async def test_edit_while_preview_response_is_in_flight(
    browser: Browser, author_server: tuple[str, Path]
) -> None:
    base_url, page_path = author_server
    context = await browser.new_context()
    tab = await context.new_page()
    captured = asyncio.Event()
    release = asyncio.Event()

    async def hold_first_preview(route: Any) -> None:
        if not route.request.headers.get("x-fura-author-revision") or captured.is_set():
            await route.continue_()
            return
        response = await route.fetch()
        captured.set()
        await release.wait()
        await route.fulfill(response=response)

    try:
        await tab.route("**/docs/page/", hold_first_preview)
        await tab.goto(f"{base_url}/docs/page/", wait_until="domcontentloaded")
        await _wait_for_window_state(tab, "window.__furaAuthorReloadMode === 'sse'")
        _dirty_page(page_path, "First version.")
        await asyncio.wait_for(captured.wait(), timeout=10)
        _dirty_page(page_path, "Final version.")
        await _wait_for_window_state(tab, "window.__furaAuthorReloadCount >= 2", timeout=10)
        release.set()
        await expect(tab.locator("#page-root")).to_contain_text("Final version.", timeout=10000)
        await expect(tab.locator("#page-root")).not_to_contain_text("First version.")
        await expect(tab.locator("#fura-author-sse")).to_have_count(1)
    finally:
        release.set()
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
@pytest.mark.parametrize("author_server", ["separate"], indirect=True)
async def test_button_override_keeps_links_separate(
    browser: Browser, author_server: tuple[str, Path]
) -> None:
    url, _ = author_server
    page = await browser.new_page(reduced_motion="reduce")
    try:
        await page.goto(url + "/docs/_author/settings")
        toggle = page.get_by_label("Separate button fill")
        await expect(toggle).to_be_checked()
        await expect(page.locator("#notes")).to_contain_text("16.25:1 with black text")
        await toggle.uncheck()
        await expect(page.locator("#notes")).to_contain_text("4.62:1 with black text")
        await toggle.check()
        await page.get_by_label("light button", exact=True).fill("#112233")
        await expect(page.locator("#preview .sample span")).to_have_css(
            "color", "rgb(255, 255, 255)"
        )
        for mode, fill, label, link in (
            ("light", "rgb(255, 227, 26)", "rgb(0, 0, 0)", "rgb(118, 118, 118)"),
            ("dark", "rgb(16, 16, 16)", "rgb(255, 255, 255)", "rgb(255, 227, 26)"),
        ):
            await page.emulate_media(color_scheme=mode)
            await page.goto(url + "/")
            await page.evaluate("m=>document.documentElement.dataset.theme=m", mode)
            action = page.locator(".landing-find button")
            await expect(action).to_have_css("background-color", fill)
            await action.hover()
            await action.focus()
            await expect(action).to_have_css("outline-style", "solid")
            await page.mouse.down()
            await expect(action).to_have_css("color", label)
            await expect(action).to_have_css("box-shadow", re.compile("inset"))
            await expect(action).to_have_css("background-color", fill)
            await page.mouse.move(0, 0)
            await page.mouse.up()
            # Exercise the product template selector with the same approved kit.
            await page.locator("#page-root").evaluate("""root=>{
                const group=document.createElement("div");
                group.className="gilded";
                group.innerHTML='<button class="btn" id="example-action">Example</button>';
                root.prepend(group);
            }""")
            product = page.locator("#example-action")
            await product.hover()
            await expect(product).to_have_css("filter", "none")
            await expect(product).to_have_css("color", label)
            await expect(product).to_have_css("background-color", fill)
            await page.goto(url + "/docs/page/")
            await page.evaluate("m=>document.documentElement.dataset.theme=m", mode)
            await expect(
                page.locator("#page-content p a").filter(has_text="Target").first
            ).to_have_css("color", link)
    finally:
        await page.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
@pytest.mark.parametrize("author_server", ["artwork"], indirect=True)
async def test_artwork_preview_and_removal(
    browser: Browser, author_server: tuple[str, Path]
) -> None:
    url, _ = author_server
    page = await browser.new_page()
    page.set_default_timeout(4500)
    try:
        await page.goto(url + "/docs/_author/settings")
        await expect(page.get_by_text("Add an image before approval.")).to_be_visible()
        await expect(page.get_by_label("Image for studio.poster")).to_have_count(0)
        await page.get_by_label("Image for studio.cover").set_input_files(
            {
                "name": "image.png",
                "mimeType": "image/png",
                "buffer": await page.screenshot(clip={"x": 0, "y": 0, "width": 120, "height": 80}),
            }
        )
        await expect(page.get_by_text("Different aspect ratio.", exact=False)).to_be_visible()
        await page.get_by_label("Alt text for studio.cover").fill("A forest.")
        for label in ("Dark mode", "Mobile"):
            await page.get_by_role("button", name=label, exact=True).click()
            await expect(page.locator("#preview figure img")).to_have_attribute("alt", "A forest.")
        await page.get_by_role("button", name="Remove studio.cover").click()
        await expect(page.locator("#preview figure img")).to_have_count(0)
        await expect(page.locator("#preview")).to_contain_text("Supply before publishing.")
    finally:
        await page.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
async def test_studio_from_reader_preserves_metadata_and_previews_without_saving(
    browser: Browser,
    author_server: tuple[str, Path],
) -> None:
    base_url, path = author_server
    original = path.read_text()
    context = await browser.new_context()
    page = await context.new_page()
    page.set_default_timeout(6000)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    try:
        await page.goto(base_url + "/docs/page/")
        # A reader heading can legitimately have the same slug as Studio's main.
        await page.locator(".docs-content").first.evaluate(
            """article => article.insertAdjacentHTML("beforeend",
                '<h2 id="author-dashboard">Author dashboard</h2>' +
                '<h2 id="author-studio-workspace">Author Studio workspace</h2>')"""
        )
        await expect(page.locator("h2#author-dashboard")).not_to_have_css("display", "grid")
        reader_font = await page.locator(".docs-content p").first.evaluate(
            "el => getComputedStyle(el).fontFamily"
        )
        edit_action = page.get_by_role("link", name="Edit page", exact=True)
        await edit_action.click()
        await expect(page.get_by_role("textbox", name="Visual editor")).to_be_visible()
        await _studio_command(page, "Body")
        body = page.get_by_label("Page body", exact=True)
        await expect(body).to_have_value(re.compile(r"^# Page"))
        await expect(page.locator("#author-studio-workspace")).to_have_attribute(
            "data-view", "write"
        )
        await expect(page.get_by_role("button", name="Write", exact=True)).to_be_hidden()
        await expect(page.get_by_label("Rendered preview")).to_be_hidden()
        await expect(body).to_have_css("font-family", reader_font)
        await expect(page.get_by_role("button", name="Save source")).to_have_count(0)
        await body.fill("## Installation\n\nQuick start")
        await body.evaluate("el => el.setSelectionRange(17, 22)")
        await _studio_command(page, "Bold")
        await expect(body).to_have_value("## Installation\n\n**Quick** start")
        await expect(page.locator(".fura-save-state")).to_have_text("Private draft saved")
        await _studio_command(page, "Split")
        await expect(page.get_by_label("Live preview")).to_be_checked()
        preview = page.get_by_label("Rendered preview")
        await expect(preview.locator(".docs-content p").first).to_have_css(
            "font-family", reader_font
        )
        await expect(preview.locator("strong")).to_have_text("Quick")
        assert path.read_text() == original
        await page.get_by_label("Live preview").uncheck()
        await expect(preview).to_contain_text("Hello from browser SSE.")
        await _studio_command(page, "Source")
        source = page.locator("#author-studio-source")
        expected = "---\ntitle: Page\n---\n## Installation\n\n**Quick** start"
        await expect(source).to_have_value(expected)
        await _studio_command(page, "Body")
        await body.press("Control+s")
        await expect(page.locator(".fura-save-state")).to_have_text("Private draft saved")
        assert path.read_text() == original
        await _apply_studio(page)
        await expect(page.locator('[data-author-studio-saved="true"]')).to_be_visible()
        assert path.read_text() == expected
        await expect(body).to_be_visible()
        await expect(preview.locator("strong")).to_have_text("Quick")
        await page.set_viewport_size({"width": 390, "height": 844})
        await expect(preview).to_be_hidden()
        await body.fill("## Updated on mobile")
        await page.route("**/studio/save", lambda route: route.fulfill(status=413), times=1)
        await page.get_by_role("button", name="Preview", exact=True).click()
        await expect(preview.get_by_text("512 KiB", exact=False)).to_be_in_viewport()
        options = page.locator(".fura-page-options")
        await options.locator("summary").click()
        await options.get_by_label("Live preview").uncheck()
        await options.locator("summary").click()
        await expect(preview.get_by_text("Saved preview")).to_be_in_viewport()
        await options.locator("summary").click()
        await options.get_by_label("Live preview").check()
        await options.locator("summary").click()
        await expect(preview).to_contain_text("Updated on mobile")
        await page.set_viewport_size({"width": 1024, "height": 844})
        await expect(preview.get_by_label("Live preview")).to_be_visible()
        await expect(preview.get_by_label("Live preview")).to_be_checked()
        await page.set_viewport_size({"width": 390, "height": 844})
        await expect(options.get_by_label("Live preview")).to_be_attached()
        await expect(body).to_be_hidden()
        await page.get_by_role("button", name="Write", exact=True).click()
        await expect(body).to_have_value("## Updated on mobile")
        await expect(body).to_be_focused()
        await page.set_viewport_size({"width": 320, "height": 760})
        await expect(page.locator(".fura-studio-crumb a")).to_have_css("white-space", "nowrap")
        assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
async def test_studio_preview_links_keep_the_editor_open(
    browser: Browser, author_server: tuple[str, Path]
) -> None:
    base, path = author_server
    original = path.read_text()
    context = await browser.new_context()
    page = await context.new_page()
    page.set_default_timeout(6000)
    url = base + "/docs/_author/studio?slug=docs/page"
    preview = page.get_by_label("Rendered preview")
    source = page.locator("#author-studio-source")
    draft = (
        original
        + """
[Relative](../target/?test=yes#target) [[docs/target|Wiki]]
[External](https://example.org/guide) [Skip](#more)

<a href="/docs/target/" target="_self" ping="/track" hx-get="/other" download>Raw</a>
<a href="data:text/plain,no">Blocked</a> [Mail](mailto:docs@example.org)
![Illustration](/no-preview-fetch.png)
"""
        + "\nParagraph.\n" * 60
        + "\n## More\n\nLast line."
    )
    requests = []
    context.on("request", lambda request: requests.append(request.url))
    try:
        await page.goto(url)
        saved_link = preview.get_by_role("link", name="Target", exact=True)
        await expect(saved_link).to_have_attribute("target", "_blank")
        await source.fill(draft)
        relative = preview.get_by_role("link", name="Relative")
        await expect(relative).to_have_attribute("href", base + "/docs/target/?test=yes#target")
        await expect(preview.get_by_role("link", name="Wiki")).to_have_attribute(
            "href", base + "/docs/target/"
        )
        external = preview.get_by_role("link", name="External")
        await expect(external).to_have_attribute("rel", "noopener noreferrer")
        await expect(external).to_have_attribute("target", "_blank")
        raw = preview.get_by_role("link", name="Raw")
        await expect(raw).to_have_attribute("target", "_blank")
        await expect(preview.locator("[ping], [hx-get], [download], img")).to_have_count(0)
        for text in ("Blocked", "Mail"):
            await expect(preview.get_by_role("link", name=text)).to_have_count(0)
        await source.evaluate("el => el.setSelectionRange(6, 10)")
        async with context.expect_page() as opened:
            await relative.press("Enter")
        target = await opened.value
        await expect(target).to_have_url(base + "/docs/target/?test=yes#target")
        await expect(target.get_by_text("Preloaded target response.")).to_be_visible()
        assert await target.evaluate("!window.opener && !document.referrer")
        await target.close()
        await expect(source).to_have_value(draft)
        assert await source.evaluate("el => [el.selectionStart, el.selectionEnd]") == [6, 10]
        await preview.get_by_role("link", name="Skip").click()
        more = preview.get_by_role("heading", name="More")
        await expect(more).to_be_focused()
        await expect(more).to_be_in_viewport()
        await expect(page).to_have_url(url)
        await page.get_by_label("Live preview").uncheck()
        async with context.expect_page() as opened:
            await saved_link.click()
        target = await opened.value
        await expect(target).to_have_url(base + "/docs/target/")
        await target.close()
        await expect(page).to_have_url(url)
        await expect(source).to_have_value(draft)
        assert path.read_text() == original
        assert not any("example.org" in u or "/no-preview-fetch.png" in u for u in requests)
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_smoke
@pytest.mark.browser_authoring
@pytest.mark.browser_responsive
@pytest.mark.browser_full
async def test_new_draft_preview_link_on_touch(
    browser: Browser, author_server: tuple[str, Path]
) -> None:
    base, path = author_server
    context = await browser.new_context(viewport={"width": 390, "height": 700}, has_touch=True)
    page = await context.new_page()
    page.set_default_timeout(6000)
    try:
        await page.goto(base + "/docs/_author/studio?new=1&slug=docs/guide&title=Guide&view=body")
        body = page.get_by_label("Page body")
        draft = "# Guide\n\n" + "A long draft.\n\n" * 50 + "[Read next](../target/)"
        await body.fill(draft)
        await body.press("Control+End")
        await expect(page.locator(".fura-save-state")).to_have_text("Private draft saved")
        position = "el => [el.scrollTop, el.selectionStart, el.selectionEnd]"
        before = await body.evaluate(position)
        assert before[0] > 0
        await page.get_by_role("button", name="Preview", exact=True).tap()
        preview = page.get_by_label("Rendered preview")
        link = preview.get_by_role("link", name="Read next")
        await expect(link).to_have_css("text-decoration-line", "underline")
        await _expect_review_toolbar(page)
        await expect(page.get_by_role("heading", name="Guide", exact=True)).to_have_count(1)
        await expect(page.get_by_text("Start from an outline")).to_be_hidden()
        # Only the writing toolbar sits between the site header and the reading column.
        assert await preview.locator("article").evaluate(
            """article => {
                const bar = document.querySelector(".fura-writing-bar").getBoundingClientRect();
                const pane = article.getBoundingClientRect();
                const text = article.querySelector(".docs-content").getBoundingClientRect();
                return pane.top - bar.bottom <= 12 && innerHeight - pane.bottom <= 16 &&
                  text.width >= bar.width - 2;
            }"""
        )
        async with context.expect_page() as opened:
            await link.tap()
        reader = await opened.value
        await expect(reader).to_have_url(base + "/docs/target/")
        await reader.close()
        await expect(link).to_be_in_viewport()
        await page.get_by_role("button", name="Write", exact=True).tap()
        await expect(body).to_have_value(draft)
        await expect(page.get_by_role("heading", name="Guide", exact=True)).to_be_visible()
        await expect(page.get_by_text("Start from an outline")).to_be_visible()
        assert await body.evaluate(position) == before
        assert not (path.parent / "guide.md").exists()
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_smoke
@pytest.mark.browser_authoring
@pytest.mark.browser_responsive
@pytest.mark.browser_full
async def test_studio_design_preflight(browser: Browser, author_server: tuple[str, Path]) -> None:
    """Exercise real autosave and toolbar geometry in one disposable Studio session."""
    base, source = author_server
    original = source.read_bytes()
    draft = source.with_name("guide.md")
    page = await browser.new_page(viewport={"width": 390, "height": 844})
    page.set_default_timeout(6000)
    try:
        for query, action in [
            ("new=1&slug=docs/guide&title=Guide", "Create file"),
            ("slug=docs/page", "Update file"),
        ]:
            await page.goto(f"{base}/docs/_author/studio?{query}&view=body")
            body = page.get_by_label("Page body", exact=True)
            edit = f"# {'Guide' if 'new=1' in query else 'Page'}\n\nA private edit."
            await body.fill(edit)
            status = page.locator(".fura-save-state")
            await expect(status).to_have_text("Private draft saved")
            await page.reload()
            await expect(body).to_have_value(edit)
            await expect(status).to_have_text("Private draft saved")
            # Visual adds the Insert control, leaving less room for the save status.
            if action == "Create file":
                await _studio_command(page, "Visual")
                await expect(page.get_by_label("Visual editor")).to_contain_text("A private edit.")
            await page.evaluate("document.fonts.ready")
            for width in (1280, 320, 390):
                await page.set_viewport_size({"width": width, "height": 844})
                await _expect_review_toolbar(page)
                await expect(status).to_be_in_viewport()
            await page.get_by_role("button", name="Preview", exact=True).click()
            await expect(page.get_by_label("Rendered preview")).to_contain_text("A private edit.")
            await _expect_review_toolbar(page)
            await page.locator(".fura-review > summary").click()
            apply = page.get_by_role("button", name=action, exact=True)
            await expect(apply).to_be_in_viewport()
            await expect(apply).to_have_text(action)
            await page.keyboard.press("Escape")
            await expect(apply).to_be_hidden()
            assert not draft.exists()
            assert source.read_bytes() == original
    finally:
        await page.close()


@pytest.mark.browser
@pytest.mark.browser_smoke
@pytest.mark.browser_authoring
@pytest.mark.browser_responsive
@pytest.mark.browser_full
async def test_pages_finds_and_creates_a_draft(
    browser: Browser,
    author_server: tuple[str, Path],
) -> None:
    base_url, path = author_server
    draft = path.parent / "getting-started.md"
    context = await browser.new_context(viewport={"width": 390, "height": 844})
    page = await context.new_page()
    page.set_default_timeout(6000)
    try:
        await page.goto(base_url + "/docs/page/")
        await page.locator("#fura-author-chrome").get_by_role("link", name="Pages").click()
        search = page.get_by_role("searchbox", name="Search by title or path")
        await search.fill("target.md")
        await search.press("Enter")
        await expect(page.locator(".fura-page-row")).to_have_count(1)
        await page.locator(".fura-page-row").click()
        await expect(page.get_by_label("Visual editor")).to_contain_text("Preloaded target")
        await _studio_command(page, "Body")
        await expect(page.get_by_label("Page body")).to_have_value(re.compile("Preloaded target"))
        await page.locator(".fura-studio-crumb a").click()
        toggle = page.locator(".fura-new-page summary")
        closed = await toggle.bounding_box()
        await toggle.click()
        await expect(toggle).to_have_attribute("title", "Close new page")
        assert await toggle.bounding_box() == closed
        await page.locator(".fura-new-page input[name=title]").fill("Getting started")
        await expect(page.locator('.fura-new-page input[name="slug"]')).to_have_value(
            "docs/getting-started"
        )
        await expect(page.get_by_label("Page path", exact=True)).to_be_visible()
        await page.get_by_label("Page path", exact=True).fill("docs/page")
        await page.get_by_role("button", name="Start writing").click()
        await expect(page.get_by_text("That path is unavailable.", exact=False)).to_be_visible()
        await expect(page.locator(".fura-new-page input[name=title]")).to_have_value(
            "Getting started"
        )
        await page.get_by_label("Page path", exact=True).fill("docs/getting-started")
        assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        await page.get_by_role("button", name="Start writing").click()
        visual = page.get_by_label("Visual editor")
        await expect(visual).to_contain_text("Getting started")
        await visual.locator("h1").click()
        await page.keyboard.press("End")
        await page.keyboard.insert_text(" today")
        await expect(page.locator("#author-studio-workspace h1:visible")).to_have_count(1)
        await _expect_private_backup(page)
        review = page.locator(".fura-review > summary")
        assert not draft.exists()
        toolbar = page.locator(".fura-writing-bar")
        for width in (1280, 430, 320, 360, 390):
            await page.set_viewport_size({"width": width, "height": 844})
            await _expect_review_toolbar(page)
            await expect(toolbar.locator("[data-studio-view=preview]")).to_be_visible(
                visible=width not in (320, 360)
            )
            status = toolbar.locator(".fura-save-state")
            await expect(status).to_have_text("Private draft saved")
            assert await status.evaluate(
                "el => parseFloat(getComputedStyle(el).fontSize) >= 12 && el.offsetHeight <= 40"
            )
            assert await toolbar.evaluate(
                "bar => bar.offsetHeight <= 48 && bar.scrollWidth <= bar.clientWidth"
            )
        await review.press("Enter")
        create = page.get_by_role("button", name="Create file", exact=True)
        await expect(create).to_be_visible()
        await expect(create).to_have_text("Create file")
        await expect(create).to_have_attribute("title", "Create file")
        await expect(create).to_have_accessible_description("docs/getting-started.md Draft")
        destination = page.locator("[data-draft-actions] small").first
        await expect(destination).to_have_text("docs/getting-started.md")
        assert await destination.evaluate("el => el.scrollWidth <= el.clientWidth")
        assert not draft.exists()
        await page.keyboard.press("Escape")
        await expect(create).to_be_hidden()
        await expect(review).to_be_focused()
        await _studio_command(page, "Undo")
        await _studio_command(page, "Body")
        await expect(page.get_by_label("Page body")).to_have_value(re.compile("Getting started"))
        assert not draft.exists()
        await _submit_studio(page)
        assert "visibility: draft" in draft.read_text()
        await expect(review).to_have_text("Review")
        await page.locator(".fura-studio-crumb a").click()
        await page.locator(".fura-library select").select_option("draft")
        await search.press("Enter")
        await expect(page.locator(".fura-library")).to_contain_text("Getting started")
        await expect(page.locator(".fura-library")).not_to_contain_text("target.md")
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
async def test_studio_failed_save_keeps_body_editable_for_retry(
    browser: Browser,
    author_server: tuple[str, Path],
) -> None:
    base_url, path = author_server
    context = await browser.new_context()
    page = await context.new_page()
    page.set_default_timeout(6000)
    original = path.read_text()
    try:
        await page.goto(base_url + "/docs/_author/studio?slug=docs/page&view=body")
        body = page.get_by_label("Page body", exact=True)
        await body.fill("A draft that must survive.")
        status = page.locator(".fura-save-state")
        await page.route("**/studio/save", lambda route: route.abort(), times=1)
        await _apply_studio(page)
        await expect(status).to_contain_text("connection")
        await expect(body).to_be_editable()
        await page.route(
            "**/studio/save",
            lambda route: route.fulfill(status=403, json={"error": "Session expired"}),
            times=1,
        )
        await _apply_studio(page)
        await expect(status).to_contain_text("access")
        await expect(body).to_be_editable()
        await expect(body).to_have_value("A draft that must survive.")
        assert path.read_text() == original
        await _apply_studio(page)
        await expect(status).to_have_text("File updated")
        await expect(body).to_be_editable()
        assert path.read_text().endswith("A draft that must survive.")
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
@pytest.mark.parametrize("author_server", ["sections"], indirect=True)
async def test_studio_section_and_recovery(
    browser: Browser, author_server: tuple[str, Path]
) -> None:
    base, path = author_server
    original = path.read_text()
    context = await browser.new_context()
    page = await context.new_page()
    page.set_default_timeout(5000)
    try:
        await page.goto(base + "/docs/page/#setup")
        await expect(page.locator(".fura-edit-section")).to_have_count(3)
        link = page.locator("#setup .fura-edit-section")
        await page.set_viewport_size({"width": 320, "height": 844})
        assert await link.evaluate("""link => {
            const heading = link.parentElement.getBoundingClientRect();
            const icon = link.getBoundingClientRect();
            return icon.width === 40 && icon.height === 40 &&
                Math.abs(icon.right - heading.right) < 1 &&
                Math.abs(icon.top + icon.height / 2 - heading.top - heading.height / 2) < 1;
        }""")
        await page.get_by_role("button", name="Open page actions").click()
        menu = page.locator(".chirp-theme-page-actions__menu")
        await expect(menu.get_by_role("link", name="Studio", exact=True)).to_have_count(1)
        await page.keyboard.press("Escape")
        await page.set_viewport_size({"width": 1280, "height": 720})
        target = await link.get_attribute("href")
        assert target
        await page.get_by_text("Choose a name.", exact=True).evaluate(
            """p => getSelection().setBaseAndExtent(p.firstChild, 0, p.firstChild, 6)"""
        )
        await link.click()
        await expect(page.get_by_label("Visual editor")).to_be_visible()
        assert await page.evaluate("getSelection().toString()") == "Choose"
        await _studio_command(page, "Section")
        editor = page.get_by_label("Section Markdown")
        section = await editor.input_value()
        assert section == original[original.index("## Setup") : original.index("## Next")].rstrip()
        assert (
            await editor.evaluate("e => e.value.substring(e.selectionStart,e.selectionEnd)")
            == "Choose"
        )
        await editor.fill(section.replace("Choose", "Pick"))
        await _apply_studio(page)
        await expect(page.locator("[data-author-studio-saved]")).to_be_visible()
        assert path.read_text() == original.replace("Choose", "Pick")
        await page.keyboard.press("Escape")
        await expect(page).to_have_url(base + "/docs/page/#setup")
        await page.goto(target)
        await expect(page.get_by_text("Section changed", exact=False)).to_be_visible()
        await page.goto(base + "/docs/page/")
        await link.click()
        await _studio_command(page, "Section")
        await editor.fill(section.replace("Choose", "Enter"))
        await _expect_private_backup(page)
        url = page.url
        await page.close(run_before_unload=False)
        assert path.read_text() == original.replace("Choose", "Pick")
        other = await browser.new_page()
        await other.goto(url)
        await expect(other.locator("[data-recovery-panel] strong")).to_be_attached()
        await expect(other.locator("[data-recovery-panel]")).to_be_hidden()
        await expect(other.locator("[data-open-recovery]")).to_be_hidden()
        await other.close()
        page = await context.new_page()
        await page.goto(url)
        await expect(page.get_by_label("Visual editor")).to_contain_text("Enter a name.")
        await expect(page.locator(".fura-save-state")).to_have_text("Private draft saved")
        await expect(page.locator("[data-open-recovery]")).to_be_hidden()
        await page.goto("about:blank")
        await page.goto(url + "#drafts")
        await expect(page.locator("[data-recovery-panel]")).to_be_visible()
        await page.keyboard.press("Escape")
        trigger = page.get_by_role("button", name="Recover drafts")
        await expect(trigger).to_be_visible()
        await expect(page.locator("[data-recovery-panel]")).to_be_hidden()
        await expect(page.get_by_label("Visual editor")).to_be_visible()
        await expect(page.locator("#author-studio-workspace > header h1")).to_be_hidden()
        toolbar = page.locator(".fura-writing-bar")
        for width in (390, 320):
            await page.set_viewport_size({"width": width, "height": 760})
            preview = toolbar.locator("[data-studio-view=preview]")
            await expect(preview).to_be_visible(visible=width == 390)
            assert await toolbar.locator("button:visible, a:visible, summary:visible").evaluate_all(
                """items => items.every(el => !el.innerText.trim() && el.title &&
                   el.offsetWidth >= 40 && el.offsetHeight >= 40 &&
                   el.getAttribute('aria-label') && el.querySelector('svg[aria-hidden=true]'))"""
            )
            assert await toolbar.evaluate(
                "e => e.offsetHeight <= 48 && e.scrollWidth <= e.clientWidth"
            )
        await _studio_command(page, "Preview")
        await page.get_by_role("button", name="Write", exact=True).click()
        await expect(page.get_by_label("Visual editor")).to_be_focused()
        expand = page.get_by_role("button", name="Edit whole page")
        await expect(expand).to_be_visible()
        await expect(expand).to_have_attribute("title", re.compile("Edit whole page"))
        await expect(page).to_have_url(url)
        await trigger.click()
        await page.keyboard.press("Escape")
        await expect(trigger).to_be_focused()
        await expect(page).to_have_url(url)
        await trigger.click()
        for name in ("Restore", "Compare", "Discard"):
            action = page.get_by_role("button", name=name, exact=True)
            await expect(action).to_have_attribute("title", name)
            await expect(action.locator("svg")).to_be_visible()
            await expect(action).to_have_text("")
        await page.get_by_role("button", name="Restore", exact=True).click(timeout=5000)
        await expect(page.get_by_label("Markdown source")).to_have_value(
            original.replace("Choose", "Enter")
        )
        await _apply_studio(page)
        await expect(page.locator("[data-author-studio-saved]")).to_be_visible()
        assert path.read_text() == original.replace("Choose", "Enter")
        await page.goto(base + "/docs/page/")
        await page.locator("#setup .fura-edit-section").click()
        await _studio_command(page, "Section")
        edited = page.get_by_label("Section Markdown")
        await edited.fill(section.replace("Choose", "Type"))
        await edited.evaluate(
            "e => e.setSelectionRange(e.value.indexOf('Type'), e.value.indexOf('Type') + 4)"
        )
        await expand.press("Enter")
        await expect(expand).to_be_hidden()
        assert "section=" not in page.url
        full = page.get_by_label("Page body")
        body = await full.input_value()
        assert "Type a name." in body and "## Next" in body
        assert await full.evaluate("e => e.value.slice(e.selectionStart, e.selectionEnd)") == "Type"
        await _apply_studio(page)
        await expect(page.locator("[data-author-studio-saved]")).to_be_visible()
        assert path.read_text() == original.replace("Choose", "Type")
        await page.goto(base + "/docs/page/")
        await page.get_by_text("Type a name.", exact=True).evaluate(
            """p => getSelection().setBaseAndExtent(p.firstChild, 0, p.firstChild, 4)"""
        )
        await page.locator("#setup .fura-edit-section").click()
        visual = page.get_by_label("Visual editor")
        await expect(visual).to_be_visible()
        await expand.click()
        await expect(visual).to_contain_text("Continue.")
        await expect(visual).to_be_focused()
        assert await page.evaluate("getSelection().toString()") == "Type"
        await page.goto(base + "/docs/_author/dashboard")
        await expect(page.locator("[data-recovery-panel] strong")).to_be_attached()
        await expect(page.locator("[data-recovery-panel]")).to_be_hidden()
        await expect(page.locator("[data-open-recovery]")).to_be_hidden()
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
async def test_studio_stale_recovery(browser: Browser, author_server: tuple[str, Path]) -> None:
    base, path = author_server
    original = path.read_text()
    context = await browser.new_context(viewport={"width": 375, "height": 740})
    try:
        page = await context.new_page()
        url = base + "/docs/_author/studio?slug=docs/page&view=body"
        await page.goto(url)
        await page.get_by_label("Page body").fill("Interrupted work")
        await _expect_private_backup(page)
        await page.close(run_before_unload=False)
        current = original + "\nSomeone else's edit.\n"
        path.write_text(current)
        page = await context.new_page()
        await page.goto(url)
        panel = page.locator("[data-recovery-panel]")
        await page.get_by_role("button", name="Recover drafts").click()
        await expect(panel.get_by_text("File changed", exact=False)).to_be_visible()
        await expect(panel.get_by_role("button", name="Restore")).to_have_count(0)
        await panel.get_by_role("button", name="Compare").click()
        await expect(panel.get_by_label("Current file")).to_have_value(current)
        await expect(panel.get_by_label("Recovery copy")).to_have_value(
            re.compile("Interrupted work")
        )
        assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.once("dialog", lambda dialog: dialog.accept())
        await panel.get_by_role("button", name="Discard").click()
        await expect(panel).to_be_hidden()
        assert path.read_text() == current
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
async def test_pages_resumes_private_draft_by_title_or_path(
    browser: Browser, author_server: tuple[str, Path]
) -> None:
    base, path = author_server
    context = await browser.new_context()
    other = await browser.new_context()
    try:
        page = await context.new_page()
        page.set_default_timeout(6000)
        dashboard = base + "/docs/_author/dashboard"
        await page.goto(
            base + "/docs/_author/studio?new=1&slug=docs/printer&title=Office&view=body"
        )
        body = page.get_by_label("Page body")
        await body.fill("## Private instructions")
        await _expect_private_backup(page)
        await page.locator(".fura-studio-crumb a").click()
        search = page.get_by_role("searchbox", name="Search by title or path")
        drafts = page.get_by_role("region", name="Private drafts")
        resume = drafts.get_by_role("link", name="Office docs/printer Resume")
        await expect(resume).to_be_visible()
        await expect(page.get_by_role("heading", name="Saved pages")).to_be_visible()
        for query in ("Office", "printer.md"):
            await search.fill(query)
            await search.press("Enter")
            await expect(resume).to_be_visible()
            await expect(page.get_by_text("No matching pages.")).to_be_hidden()
        stranger = await other.new_page()
        async with stranger.expect_response("**/studio/save?recovery=1") as response:
            await stranger.goto(dashboard + "?q=Office")
        result = await response.value
        assert (await result.json())["copies"] == []
        await expect(stranger.get_by_text("No matching pages.")).to_be_visible()
        await resume.click()
        await expect(body).to_have_value("## Private instructions")
        await _studio_command(page, "Split")
        await expect(page.get_by_label("Rendered preview")).to_contain_text("Private instructions")
        assert not (path.parent / "printer.md").exists()
        await _submit_studio(page)
        await expect(page.locator(".fura-save-state")).to_have_text("Draft file saved")
        # The editor also lists copies for its own slug after applying the file.
        async with page.expect_response(
            lambda r: (
                r.url.endswith("/studio/save?recovery=1")
                and parse_qs(r.request.post_data or "")
                == {"mode": ["recovery"], "recovery": ["list"]}
            )
        ) as response:
            await page.goto(dashboard + "?q=Office")
        result = await response.value
        assert (await result.json())["copies"] == []
        await expect(drafts).to_be_hidden()
        await expect(page.locator(".fura-page-row")).to_contain_text("Draft")
    finally:
        await other.close()
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
async def test_studio_recovery_new_page(browser: Browser, author_server: tuple[str, Path]) -> None:
    base, path = author_server
    context = await browser.new_context()
    try:
        page = await context.new_page()
        await page.goto(base + "/docs/_author/studio?new=1&slug=docs/intro&title=Intro&view=body")
        await page.get_by_label("Page body").fill("New page in progress")
        await _expect_private_backup(page)
        await page.reload()
        await expect(page.get_by_label("Page body")).to_have_value("New page in progress")
        await expect(page.locator(".fura-save-state")).to_have_text("Private draft saved")
        await page.close(run_before_unload=False)
        assert not (path.parent / "intro.md").exists()
        page = await context.new_page()
        await page.goto(base + "/docs/_author/dashboard")
        await page.get_by_role("button", name="Recover drafts").click(timeout=5000)
        await page.locator("[data-recovery-panel] a").click(timeout=5000)
        await expect(page.get_by_role("dialog", name="Recover drafts")).to_be_visible()
        await page.get_by_role("button", name="Restore", exact=True).click(timeout=5000)
        await expect(page.get_by_label("Markdown source")).to_have_value(
            re.compile("New page in progress")
        )
        await _submit_studio(page)
        await expect(page.locator("[data-author-studio-saved]")).to_be_visible()
        assert "New page in progress" in (path.parent / "intro.md").read_text()
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
@pytest.mark.parametrize("author_server", ["sections"], indirect=True)
async def test_studio_visual_components(browser: Browser, author_server: tuple[str, Path]) -> None:
    base, path = author_server
    original = path.read_text()
    page = await browser.new_page()
    page.set_default_timeout(5000)
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    try:
        await page.goto(base + "/docs/_author/studio?slug=docs/page&view=visual")
        visual = page.get_by_label("Visual editor", exact=True)
        await expect(visual).to_be_visible()
        await expect(visual.locator("h2").first).to_have_text("Setup")
        await expect(page.locator("#author-studio-workspace h1:visible")).to_have_count(1)
        await expect(page.locator(".fura-writing-bar [data-format]:visible")).to_have_count(0)
        await visual.get_by_text("Choose a name.").evaluate(
            """p => {p.closest('[contenteditable]').focus();
            getSelection().setBaseAndExtent(p.firstChild, 0, p.firstChild, 6)}"""
        )
        await _studio_command(page, "Bold")
        await expect(visual.locator("strong")).to_have_text("Choose")
        source = page.locator("#author-studio-source")
        await expect(source).to_have_value(original.replace("Choose", "**Choose**"))
        await visual.get_by_text("Run the installer.").click()
        await page.keyboard.press("End")
        await page.keyboard.press("Enter")
        await page.keyboard.type("/")
        dialog = page.get_by_role("dialog")
        await dialog.get_by_label("Find a block").fill("warning")
        await page.keyboard.press("Enter")
        await expect(dialog.get_by_label("Style")).to_have_value("warning")
        await dialog.get_by_label("Message").fill("Back up first.")
        await dialog.get_by_role("button", name="Insert callout").click()
        await expect(visual.get_by_text("Back up first.")).to_be_visible()
        await expect(visual.get_by_role("button", name="Remove block")).to_be_hidden()
        await _studio_command(page, "Undo")
        await expect(visual.get_by_text("Back up first.")).to_have_count(0)
        await _studio_command(page, "Redo")
        await page.get_by_role("button", name="Insert", exact=True).click()
        await dialog.get_by_role("button", name=re.compile("Code tabs")).click()
        await dialog.get_by_label("Tab label").fill("Python")
        await dialog.get_by_label("Language").fill("python")
        await dialog.get_by_label("Code", exact=True).fill("print(1)")
        await dialog.get_by_role("button", name="Insert code tabs").click()
        await expect(dialog.get_by_role("alert")).to_contain_text("unique")
        await dialog.get_by_label("Tab label").fill("Shell")
        await dialog.get_by_label("Language").fill("bash")
        await dialog.get_by_label("Code", exact=True).fill("echo 1")
        await dialog.get_by_role("button", name="Move left").click()
        await dialog.get_by_role("button", name="Insert code tabs").click()
        draft = await source.input_value()
        assert draft.index('title="Shell"') < draft.index('title="Python"')
        assert ":::{warning}\nBack up first.\n:::" in draft
        assert "[[docs/target|target]]" in draft
        assert path.read_text() == original
        await _expect_private_backup(page)
        await _apply_studio(page)
        await expect(page.locator("[data-author-studio-saved]")).to_be_visible()
        await visual.get_by_role("button", name="Python").click()
        await expect(visual.get_by_text("print(1)")).to_be_visible()
        assert path.read_text() == draft
        await page.locator(".fura-page-options summary").click()
        await page.locator("[data-return-page]").click()
        await expect(page.get_by_text("Back up first.")).to_be_visible()
        await expect(page.get_by_role("tab", name="Python")).to_be_visible()
        assert not errors
    finally:
        await page.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
async def test_studio_canvas_tables_and_reorder(
    browser: Browser, author_server: tuple[str, Path]
) -> None:
    base, path = author_server
    original = path.read_text()
    page = await browser.new_page()
    page.set_default_timeout(4000)
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    try:
        await page.goto(base + "/docs/_author/studio?slug=docs/page")
        source = page.locator("#author-studio-source")
        draft = (
            "---\ntitle: Page\n---\n\nFirst.\n\n"
            "| Name | Count |\n| :--- | ---: |\n| **Items** | 3 |\n\nLast.\n"
        )
        await source.fill(draft)
        await _studio_command(page, "Visual")
        visual = page.get_by_label("Visual editor", exact=True)
        await expect(visual.get_by_role("cell", name="3")).to_be_visible()
        await expect(source).to_have_value(draft)
        await visual.get_by_text("Last.").hover()
        grip = page.get_by_role("button", name="Drag block")
        await grip.drag_to(visual.get_by_text("First."), target_position={"x": 5, "y": 2})
        assert "\nLast.\n\nFirst." in await source.input_value()
        await page.keyboard.press("Alt+ArrowDown")
        assert "\nFirst.\n\nLast." in await source.input_value()
        await _studio_command(page, "Undo")
        await _studio_command(page, "Undo")
        await expect(source).to_have_value(draft)

        await page.set_viewport_size({"width": 320, "height": 700})
        await visual.get_by_role("cell", name="3").click()
        dialog = page.locator("#studio-insert")
        cell = dialog.get_by_label("Row 1, column 2")
        await expect(cell).to_be_focused()
        await cell.fill("A | B")
        await dialog.get_by_title("Add row below").click()
        await dialog.get_by_label("Row 2, column 2").fill("8")
        await dialog.get_by_title("Add column right").click()
        await dialog.get_by_label("Header, column 3").fill("Optional")
        await dialog.get_by_title("Remove column").click()
        await dialog.get_by_label("Row 2, column 1").fill("Next")
        await dialog.get_by_title("Apply changes").click()
        changed = draft.replace(" 3 |", " A \\| B |\n| Next | 8 |")
        await expect(source).to_have_value(changed)
        await page.evaluate(
            "new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))"
        )
        await expect(page.locator(".fura-format-tools .fura-popover")).to_be_hidden()
        assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        await visual.get_by_role("cell", name="Next").click()
        await dialog.get_by_title("Remove row").click()
        await dialog.get_by_title("Apply changes").click()
        assert "Next" not in await source.input_value()
        await _studio_command(page, "Undo")
        await expect(source).to_have_value(changed)
        await page.get_by_role("button", name="Insert", exact=True).click()
        await dialog.get_by_role("button", name="Table", exact=True).click()
        await dialog.get_by_label("Header, column 1").fill("Language")
        await dialog.get_by_label("Header, column 2").fill("Command")
        await dialog.get_by_label("Row 1, column 1").fill("Python")
        await dialog.get_by_label("Row 1, column 2").fill("pip")
        await dialog.get_by_label("Row 1, column 2").press("Control+Enter")
        await expect(visual.get_by_role("columnheader", name="Command")).to_be_visible()
        await expect(source).to_have_value(re.compile(r"\| Python \| pip \|"))
        assert path.read_text() == original
        assert not errors
    finally:
        await page.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
async def test_studio_canvas_image_import(
    browser: Browser, author_server: tuple[str, Path]
) -> None:
    base, path = author_server
    original = path.read_text()
    page = await browser.new_page(viewport={"width": 320, "height": 700}, has_touch=True)
    page.set_default_timeout(4500)
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    try:
        await page.goto(base + "/docs/_author/studio?slug=docs/page&view=visual")
        visual = page.get_by_label("Visual editor", exact=True)
        await visual.locator("p").first.click()
        dialog = page.locator("#studio-insert")
        library = path.parents[2] / "theme/assets/imported-images"
        for event in ("drop", "paste"):
            await visual.evaluate(
                """async (editor, event) => {
                const canvas = document.createElement("canvas");
                const bytes = await new Promise(resolve => canvas.toBlob(resolve));
                const data = new DataTransfer();
                data.items.add(new File([bytes], "image.png", {type:"image/png"}));
                const options = {bubbles:true, cancelable:true};
                editor.dispatchEvent(event === "drop"
                    ? new DragEvent(event, {...options, dataTransfer:data})
                    : new ClipboardEvent(event, {...options, clipboardData:data}));
            }""",
                event,
            )
            await expect(dialog.locator("canvas")).to_be_visible()
            assert not list(library.glob("*.png"))
            await dialog.get_by_label("Image description").fill("Illustration")
            if event == "drop":
                await page.keyboard.press("Escape")
                await expect(dialog).to_be_hidden()
        await dialog.get_by_label("Image description").press("Enter")
        await expect(dialog.get_by_title("Add public image")).to_be_focused()
        assert not list(library.glob("*.png"))
        await dialog.get_by_title("Add public image").click()
        image = visual.get_by_role("img", name="Illustration")
        await expect(image).to_be_visible()
        await expect(image).to_have_js_property("complete", True)
        assert await image.evaluate("el => el.naturalWidth === 300")
        (imported,) = library.glob("*.png")
        markdown = f"![Illustration](/docs-theme/imported-images/{imported.name})"
        assert markdown in await page.locator("#author-studio-source").input_value()
        await page.get_by_role("button", name="Insert", exact=True).click()
        await dialog.get_by_role("button", name="Image", exact=True).click()
        await dialog.get_by_role("button", name="Site images").click()
        await dialog.get_by_role("button", name=imported.name).click()
        await expect(dialog.get_by_label("Image path or URL")).to_have_value(
            f"/docs-theme/imported-images/{imported.name}"
        )
        await expect(dialog.get_by_label("Image description")).to_be_focused()
        await page.keyboard.press("Escape")
        assert path.read_text() == original
        await _submit_studio(page)
        assert markdown in path.read_text()
        await page.goto(base + "/docs/page/")
        image = page.get_by_role("img", name="Illustration")
        await expect(image).to_be_visible()
        await expect(image).to_have_js_property("naturalWidth", 300)
        assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors
    finally:
        await page.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
async def test_studio_visual_image_and_source_round_trip(
    browser: Browser, author_server: tuple[str, Path]
) -> None:
    base, path = author_server
    original = path.read_text()
    page = await browser.new_page(viewport={"width": 320, "height": 700}, has_touch=True)
    page.set_default_timeout(5000)
    try:
        await page.goto(base + "/docs/_author/studio?slug=docs/page")
        source = page.locator("#author-studio-source")
        untouched = (
            "\n\n<!-- keep this comment -->\n\n::::{custom}\n"
            ":::{nested}\nPreserve **all** text.\n:::\n::::\n\n"
            "\x60\x60\x60yaml\n  nested: true\n\x60\x60\x60\n"
        )
        draft = "---\n# keep\ntitle: Page\n---\n\nHello **world**." + untouched
        await source.fill(draft)
        await _studio_command(page, "Visual")
        visual = page.get_by_label("Visual editor", exact=True)
        await expect(visual.get_by_text("Source block", exact=True).first).to_be_visible()
        await expect(source).to_have_value(draft)
        await visual.locator("p").first.evaluate(
            """p => {p.closest('[contenteditable]').focus();
            getSelection().collapse(p.firstChild, 0)}"""
        )
        await page.keyboard.insert_text("Start. ")
        await expect(source).to_have_value(draft.replace("Hello", "Start. Hello"))
        await page.get_by_role("button", name="Insert", exact=True).click()
        dialog = page.get_by_role("dialog")
        search = dialog.get_by_label("Find a block")
        await search.fill("nothing here")
        await expect(dialog).to_contain_text("No matching blocks")
        await search.fill("image")
        await search.press("ArrowDown")
        await page.keyboard.press("Enter")
        await dialog.get_by_label("Image path or URL").fill("javascript:alert(1)")
        await dialog.get_by_label("Image description").fill("An example")
        await dialog.get_by_role("button", name="Insert image").click()
        await expect(dialog.get_by_role("alert")).to_be_visible()
        await dialog.get_by_label("Image path or URL").fill("/docs-theme/branding/mark.svg")
        await dialog.get_by_role("button", name="Insert image").click()
        await expect(visual.locator("img")).to_have_attribute("alt", "An example")
        await _expect_private_backup(page)
        toolbar = page.locator(".fura-writing-bar")
        assert await toolbar.evaluate("el => el.offsetHeight < 60")
        image_menu = visual.locator(".fura-visual-block").filter(has=page.locator("img"))
        trigger = image_menu.locator("summary")
        await expect(image_menu.get_by_role("button", name="Edit image")).to_be_hidden()
        await trigger.focus()
        await trigger.press("Enter")
        await expect(image_menu.get_by_role("button", name="Edit image")).to_be_visible()
        await expect(image_menu.locator(".fura-block-actions")).to_have_text("")
        await expect(image_menu.get_by_title("Edit image").locator("svg")).to_be_visible()
        await page.keyboard.press("Escape")
        await expect(trigger).to_be_focused()
        await trigger.click()
        await visual.get_by_role("button", name="Edit image").click()
        await dialog.get_by_label("Image description").fill("Furatena mountain mark")
        await dialog.get_by_role("button", name="Apply changes").click()
        await expect(visual.locator("img")).to_have_attribute("alt", "Furatena mountain mark")
        assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        await _studio_command(page, "Source")
        final = await source.input_value()
        assert "![Furatena mountain mark](/docs-theme/branding/mark.svg)" in final
        assert final.endswith(untouched)
        assert path.read_text() == original
        await page.route("**/studio/save?visual=1", lambda r: r.abort())
        await source.fill(final + "\nMore text.\n")
        await _studio_command(page, "Visual")
        await expect(page.locator("[data-visual-status]")).to_contain_text("Markdown is intact")
        await expect(page.get_by_label("Page body")).to_be_editable()
        await expect(source).to_have_value(final + "\nMore text.\n")
    finally:
        await page.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
async def test_pages_organize(browser: Browser, author_server: tuple[str, Path]) -> None:
    base, path = author_server
    context = await browser.new_context(viewport={"width": 360, "height": 740}, has_touch=True)
    page = await context.new_page()
    page.set_default_timeout(6000)
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    panel = page.locator(".fura-organizer")

    async def open_page():
        await page.get_by_role("button", name="Manage Page", exact=True).click()
        await expect(panel.get_by_role("button", name="Navigation")).to_be_visible()
        assert await panel.evaluate("e => e.scrollWidth <= e.clientWidth")

    try:
        await page.goto(base + "/docs/_author/dashboard")
        await open_page()
        down = panel.get_by_role("button", name="Move Page down")
        await expect(down.locator("svg")).to_be_visible()
        await expect(down).to_have_text("")
        await down.click()
        await expect(panel.locator("li").first).to_contain_text("Target")
        await panel.get_by_role("button", name="Save order").click()
        await expect(panel).not_to_be_visible()
        await open_page()
        await expect(panel.locator("li").first).to_contain_text("Target")
        await panel.get_by_role("button", name="Redirects", exact=True).click()
        await panel.get_by_role("button", name="Add redirect").click()
        await panel.get_by_label("Old path 1").fill("/docs/old/")
        await panel.get_by_role("button", name="Save redirects").click()
        await expect(panel).not_to_be_visible()
        response = await context.request.get(base + "/docs/old/")
        assert response.url == base + "/docs/page/"
        await open_page()
        await panel.get_by_role("button", name="Move", exact=True).click()
        await panel.get_by_label("Page slug").fill("target")
        await panel.get_by_role("button", name="Move page").click()
        await expect(panel.get_by_role("alert")).to_contain_text("already in use")
        await panel.get_by_label("Page slug").fill("guide/start")
        await panel.get_by_role("button", name="Move page").click()
        await expect(page.locator(".fura-page-row")).to_have_count(1)
        await expect(page.locator(".fura-page-row")).to_contain_text("docs/guide/start.md")
        assert not path.exists()
        assert "Hello from browser SSE." in (path.parent / "guide/start.md").read_text()
        for old in ("old", "page"):
            response = await context.request.get(base + f"/docs/{old}/")
            assert response.url == base + "/docs/guide/start/"
        await open_page()
        await panel.get_by_role("button", name="Redirects", exact=True).click()
        await panel.get_by_role("button", name="Remove redirect 1").click()
        await panel.get_by_role("button", name="Save redirects").click()
        await expect(panel).not_to_be_visible()
        assert (await context.request.get(base + "/docs/old/")).status == 404
        assert not errors
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
async def test_studio_publication(browser: Browser, author_server: tuple[str, Path]) -> None:
    base, path = author_server
    original = path.read_text()
    context = await browser.new_context(viewport={"width": 320, "height": 760}, has_touch=True)
    page = await context.new_page()
    page.set_default_timeout(6000)
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    try:
        await page.goto(base + "/docs/_author/studio?slug=docs/page&view=body")
        menu = page.locator(".fura-review summary")
        panel = page.locator("[data-impact]")
        body = page.get_by_label("Page body")
        await body.fill((await body.input_value()).replace("browser SSE", "a new revision"))
        await menu.click()
        await expect(panel).to_contain_text("Draft changes")
        await expect(panel.locator('[data-effect="Updated"]')).to_have_count(3)
        await expect(panel.locator("[data-impact-plan]")).to_be_hidden()
        for name in ("Website", "Search", "AI"):
            button = panel.get_by_role("button", name=re.compile("^" + name))
            await button.click()
            details = panel.locator("#impact-" + name)
            await expect(details).to_contain_text("Hello from browser SSE")
            await expect(details).to_contain_text("Hello from a new revision")
            highlights = await details.locator("ins mark").all_text_contents()
            assert "new" in "".join(highlights) and "Hello" not in "".join(highlights)
            assert await panel.evaluate("e => e.scrollWidth <= e.clientWidth")
            await button.click()
        assert path.read_text() == original
        await page.keyboard.press("Escape")
        await expect(menu).to_be_focused()
        await _apply_studio(page)
        await expect(page.locator("[data-author-studio-saved]")).to_be_visible()
        await menu.click()
        await expect(panel).to_contain_text("Changes since opening")
        await expect(panel.locator('[data-effect="Updated"]')).to_have_count(3)
        await panel.get_by_title("Review unpublishing").click()
        await expect(panel.locator('[data-effect="Removed"]')).to_have_count(3)
        await panel.get_by_title("Back to changes").click()
        await panel.get_by_title("Review unpublishing").click()
        assert "draft: true" not in path.read_text()
        async with page.expect_navigation():
            await panel.get_by_role("button", name="Make draft").click()
        assert "draft: true" in path.read_text()
        await menu.click()
        await expect(panel.get_by_role("button", name="Make public")).to_be_hidden()
        await panel.get_by_role("button", name="Review publishing").click()
        await expect(panel.locator('[data-effect="Added"]')).to_have_count(3)
        await page.keyboard.press("Escape")
        await body.fill((await body.input_value()).replace("a new revision", "the final revision"))
        await menu.click()
        update = page.get_by_role("button", name="Update file", exact=True)
        await expect(update).to_be_visible()
        await expect(panel.get_by_role("button", name="Make public")).to_be_hidden()
        await panel.get_by_role("button", name="Review publishing").click()
        await expect(panel.locator('[data-effect="Added"]')).to_have_count(3)
        await panel.get_by_role("button", name=re.compile("^Website")).click()
        await expect(panel.locator("#impact-Website")).to_contain_text("the final revision")
        await expect(update).to_be_hidden()
        await expect(panel.get_by_title("Back to changes")).to_be_in_viewport(ratio=1)
        await expect(panel.get_by_role("button", name="Make public")).to_be_in_viewport(ratio=1)
        await panel.get_by_title("Back to changes").click()
        await expect(update).to_be_visible()
        await panel.get_by_role("button", name="Review publishing").click()
        assert "the final revision" not in path.read_text()
        assert "draft: true" in path.read_text()
        async with page.expect_response(lambda r: r.url.endswith("/_author/transition")) as publish:
            await panel.get_by_role("button", name="Make public").click()
        assert (await publish.value).ok
        assert "visibility: public" in path.read_text()
        assert "the final revision" in path.read_text()
        assert "Hello from the final revision" in path.read_text()
        assert not errors
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_responsive
@pytest.mark.browser_full
async def test_studio_fits_its_pane(browser: Browser, author_server: tuple[str, Path]) -> None:
    """A pane can shrink or grow without the browser window changing."""
    base, path = author_server
    context = await browser.new_context(viewport={"width": 1152, "height": 740})
    page = await context.new_page()
    page.set_default_timeout(6000)
    try:
        await page.goto(base + "/docs/_author/dashboard")
        host = page.locator("#page-content")
        await expect(page.locator(".fura-library [role=search] input").first).to_have_css(
            "height", "32px"
        )
        await expect(page.locator(".fura-manage").first).to_have_css("height", "30px")
        await host.evaluate("el => el.style.maxWidth = '340px'")
        rows = page.locator(".fura-library li")
        await expect(rows.first).to_be_visible()
        assert await rows.evaluate_all(
            """rows => rows.every(row => {
                const title = row.querySelector('strong').getBoundingClientRect();
                const path = row.querySelector('small').getBoundingClientRect();
                return path.y >= title.bottom && path.x === title.x &&
                  row.scrollWidth <= row.clientWidth && row.offsetHeight <= 54;
            })"""
        )
        await page.goto(base + "/docs/_author/studio?slug=docs/page")
        workspace = page.locator("#author-studio-workspace")
        await expect(workspace).to_have_attribute("data-view", "split")
        preview = page.get_by_label("Rendered preview")
        assert await preview.evaluate(
            """panel => {
                const label = panel.querySelector('[data-preview-state]');
                const body = panel.querySelector('.docs-content');
                return Math.abs(label.getBoundingClientRect().x - body.getBoundingClientRect().x) < 1;
            }"""
        )
        source = page.get_by_label("Markdown source")
        draft = path.read_text() + "\nKeep this while resizing.\n"
        await source.fill(draft)
        await host.evaluate("el => el.style.maxWidth = '340px'")
        await expect(workspace).to_have_attribute("data-view", "write")
        await expect(preview).to_be_hidden()
        await host.evaluate("el => el.style.removeProperty('max-width')")
        await expect(workspace).to_have_attribute("data-view", "split")
        await expect(source).to_have_value(draft)
        await page.set_viewport_size({"width": 568, "height": 320})
        await expect(workspace).to_have_attribute("data-view", "write")
        assert await source.evaluate(
            """el => el.clientHeight > 100 && el.getBoundingClientRect().bottom <= innerHeight &&
              document.documentElement.scrollHeight <= innerHeight"""
        )
        bar = page.locator(".fura-writing-bar")
        await bar.locator(".fura-review summary").click()
        await expect(bar.locator('[data-effect="Updated"]').first).to_be_visible()
        await bar.locator('[aria-controls="impact-Website"]').click()
        assert await bar.locator(".fura-review .fura-popover").evaluate(
            """el => {
                const menu = el.getBoundingClientRect();
                const bar = el.closest('.fura-writing-bar').getBoundingClientRect();
                return menu.top > bar.bottom && menu.bottom <= innerHeight &&
                  menu.left >= bar.left && menu.right <= bar.right && el.scrollWidth <= el.clientWidth;
            }"""
        )
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_smoke
@pytest.mark.browser_authoring
@pytest.mark.browser_full
async def test_studio_autosave_retries_and_discards_without_applying(
    browser: Browser, author_server: tuple[str, Path]
) -> None:
    base, path = author_server
    original = path.read_text()
    context = await browser.new_context(viewport={"width": 320, "height": 700}, has_touch=True)
    page = await context.new_page()
    page.set_default_timeout(6000)
    posts: list[str] = []
    page.on("request", lambda req: posts.append(req.url) if req.method == "POST" else None)
    try:
        await page.goto(base + "/docs/_author/studio?slug=docs/page&view=body")
        await page.locator("[data-recovery-panel] header").wait_for(state="attached")
        body = page.get_by_label("Page body")
        initial = await body.input_value()
        status = page.locator(".fura-save-state")
        await page.route("**/studio/save?recovery=1", lambda route: route.abort(), times=1)
        await body.fill("Private work")
        await body.press("Control+s")
        await expect(page.locator("[data-recovery-state]")).to_have_text("Draft not saved")
        guard = """() => !window.dispatchEvent(new Event("beforeunload", {cancelable:true}))"""
        assert await page.evaluate(guard)
        retry = page.get_by_role("button", name="Retry autosave")
        await expect(retry).to_have_text("Retry autosave")
        assert await retry.evaluate("""button => {
            const review = document.querySelector(".fura-review > summary");
            return button.getBoundingClientRect().top > review.getBoundingClientRect().bottom;
        }""")
        assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        await retry.tap()
        await expect(status).to_have_text("Private draft saved")
        await expect(retry).to_be_hidden()
        assert not await page.evaluate(guard)
        await page.reload()
        await expect(body).to_have_value("Private work")
        await expect(status).to_have_text("Private draft saved")
        await expect(
            page.locator('.fura-writing-bar > button[form="author-studio-form"]')
        ).to_have_count(0)
        await _expect_review_toolbar(page)
        assert posts and all(url.endswith("/studio/save?recovery=1") for url in posts)
        page.once("dialog", lambda dialog: dialog.accept())
        await page.locator(".fura-review summary").click()
        update = page.get_by_role("button", name="Update file", exact=True)
        await expect(update).to_have_text("Update file")
        await expect(update).to_have_attribute("title", "Update file")
        assert path.read_text() == original
        await page.get_by_title("Discard private draft").click()
        await expect(body).to_have_value(initial)
        await expect(status).to_have_text("")
        await page.reload()
        await page.locator("[data-recovery-panel] header").wait_for(state="attached")
        await expect(body).to_have_value(initial)
        await expect(page.locator("[data-open-recovery]")).to_be_hidden()
        assert path.read_text() == original
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_smoke
@pytest.mark.browser_authoring
@pytest.mark.browser_full
async def test_studio_autosave_recovers_lost_acknowledgement(
    browser: Browser, author_server: tuple[str, Path]
) -> None:
    base, path = author_server
    original = path.read_text()
    page = await browser.new_page()
    try:
        await page.goto(base + "/docs/_author/studio?slug=docs/page")
        await page.locator("[data-recovery-panel] header").wait_for(state="attached")
        source = page.locator("#author-studio-source")
        status = page.locator(".fura-save-state")
        retry = page.get_by_role("button", name="Retry autosave")
        # Commit on the real server, then lose the first acknowledgement and
        # corrupt the next one. Neither is proof that it is safe to navigate.
        await page.evaluate("""() => {
            const fetch = window.fetch.bind(window);
            const timeout = AbortSignal.timeout.bind(AbortSignal);
            AbortSignal.timeout = ms => timeout(Math.min(1500, ms));
            let writes = 0;
            window.fetch = async (url, init) => {
                const response = await fetch(url, init);
                if (init?.body?.get?.("recovery") !== "put") return response;
                if (++writes === 1) {
                    window.committed = (await response.json()).ok;
                    return new Promise((resolve, reject) => {
                        init.signal.throwIfAborted();
                        init.signal.addEventListener("abort", () => reject(init.signal.reason));
                    });
                }
                if (writes === 2) return Response.json({ok: true});
                return response;
            };
        }""")
        await source.fill("A private edit")
        await expect(retry).to_be_visible()
        assert await page.evaluate("window.committed")
        guard = """() => !window.dispatchEvent(new Event("beforeunload", {cancelable:true}))"""
        assert await page.evaluate(guard)
        await retry.click()
        await expect(retry).to_be_visible()
        assert await page.evaluate(guard)
        await retry.click()
        await expect(status).to_have_text("Private draft saved")
        assert not await page.evaluate(guard)
        await source.fill("Latest private edit")
        await expect(status).to_have_text("Private draft saved")
        await page.reload()
        await expect(source).to_have_value("Latest private edit")
        assert path.read_text() == original
    finally:
        await page.close()


@pytest.mark.browser
@pytest.mark.browser_smoke
@pytest.mark.browser_authoring
@pytest.mark.browser_full
async def test_studio_autosave_keeps_later_edits_and_parallel_drafts(
    browser: Browser, author_server: tuple[str, Path]
) -> None:
    base, path = author_server
    original = path.read_text()
    context = await browser.new_context()
    page = await context.new_page()
    url = base + "/docs/_author/studio?slug=docs/page"
    try:
        await page.goto(url)
        await page.locator("[data-recovery-panel] header").wait_for(state="attached")
        # Hold only the first put acknowledgement in the browser. Both posts
        # use the real browser session, even if another draft query is pending.
        await page.evaluate("""() => {
            const fetch = window.fetch.bind(window);
            let held = false;
            window.fetch = async (url, init) => {
                const response = await fetch(url, init);
                if (!held && init?.body?.get?.("recovery") === "put") {
                    held = true;
                    await new Promise(resolve => {
                        window.releaseWrite = resolve;
                        document.body.dataset.writeHeld = "true";
                    });
                }
                return response;
            };
        }""")
        source = page.locator("#author-studio-source")
        await source.fill("First")
        await expect(page.locator("body")).to_have_attribute("data-write-held", "true")
        await source.fill("Second")
        await source.press("Meta+s")
        status = page.locator(".fura-save-state")
        await page.set_viewport_size({"width": 320, "height": 760})
        await expect(status).to_have_text("Saving…")
        assert await status.evaluate("el => parseFloat(getComputedStyle(el).fontSize) >= 12")
        await page.evaluate("window.releaseWrite()")
        await expect(status).to_have_text("Private draft saved")
        other = await context.new_page()
        await other.goto(url)
        await expect(other.locator("#author-studio-source")).to_have_value("Second")
        await source.fill("Local tab")
        await expect(status).to_have_text("Private draft saved")
        await other.locator("#author-studio-source").fill("Other tab")
        await expect(other.locator(".fura-save-state")).to_have_text("Private draft saved")
        await page.reload()
        await page.get_by_role("button", name="Recover drafts").click(timeout=5000)
        rows = page.locator("[data-recovery-panel] [data-copy]")
        await expect(rows).to_have_count(2)
        await expect(source).to_have_value(original)
        for row in await rows.all():
            await row.get_by_title("Compare").click()
        await expect(page.get_by_label("Recovery copy")).to_have_count(2)
        await expect(rows.first.get_by_label("Recovery copy")).to_have_value("Other tab")
        await expect(rows.last.get_by_label("Recovery copy")).to_have_value("Local tab")
        assert path.read_text() == original
    finally:
        await context.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
@pytest.mark.parametrize("htmx4_author_server", [("docs", "review")], indirect=True)
async def test_studio_explicit_combined_review(
    browser: Browser, htmx4_author_server: tuple[str, Path]
) -> None:
    base, path = htmx4_author_server
    page = await browser.new_page()
    page.set_default_timeout(6500)
    original = path.read_text()
    posts = []
    page.on(
        "request", lambda req: posts.append(req.url) if req.url.endswith("/studio/review") else None
    )
    try:
        await page.goto(base + "/docs/_author/studio?slug=docs/page")
        field = page.locator("#author-studio-source")
        await field.fill("")
        await page.locator(".fura-review summary").click()
        submit = page.get_by_role("button", name="Update file and submit for review")
        await submit.click()
        await expect(page.get_by_label("Save diagnostics")).to_be_visible()
        assert not posts and path.read_text() == original
        changed = original.replace("browser SSE", "the combined review")
        await field.fill(changed)
        await page.locator(".fura-review summary").click()
        await submit.click()
        await expect(page.locator("[data-review-ok=true]")).to_be_visible()
        assert len(posts) == 1 and path.read_text() == changed
    finally:
        await page.close()


@pytest.mark.browser
@pytest.mark.browser_smoke
@pytest.mark.browser_authoring
@pytest.mark.browser_full
async def test_studio_direct_prose_and_contextual_formatting(
    browser: Browser, author_server: tuple[str, Path]
) -> None:
    base, path = author_server
    original = path.read_text()
    page = await browser.new_page(viewport={"width": 320, "height": 720}, has_touch=True)
    page.set_default_timeout(5500)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    try:
        await page.goto(base + "/docs/page/")
        paragraph = page.locator(".docs-content > p").first
        measure = """p => {
            const style = getComputedStyle(p);
            return [style.fontSize, style.lineHeight, p.clientWidth];
        }"""
        reading = await paragraph.evaluate(measure)
        await paragraph.click(position={"x": 22, "y": 10})
        editor = page.get_by_role("textbox", name="Visual editor")
        await expect(editor).to_be_focused()
        assert page.url == base + "/docs/page/"
        assert await editor.locator("p").first.evaluate(measure) == reading
        await expect(page.locator(".fura-hero__actions").first).to_be_hidden()
        assert await page.evaluate("getSelection().focusNode.textContent.startsWith('Hello')")
        await editor.locator("p").first.evaluate(
            "p => getSelection().setBaseAndExtent(p.firstChild,0,p.firstChild,5)"
        )
        floating = page.locator(".fura-popover[popover]")
        await expect(floating).to_be_visible()
        assert await floating.evaluate(
            "el=>el.getBoundingClientRect().left >= 0 && el.getBoundingClientRect().right <= innerWidth"
        )
        await floating.get_by_title("Bold").click()
        await expect(editor.locator("strong")).to_have_text("Hello")
        await expect(floating).to_have_count(0)
        saved = page.locator(".fura-save-state")
        await expect(saved).to_have_text("Private draft saved")
        await expect(saved).to_have_attribute("title", re.compile("Private draft saved"))
        assert await page.locator(".fura-writing-bar").evaluate(
            "bar => bar.offsetHeight <= 48 && bar.scrollWidth <= bar.clientWidth"
        )
        await page.locator(".fura-writing-bar *").evaluate_all(
            """els => els.forEach(e => e.style.setProperty("font-family","monospace","important"))"""
        )
        await _expect_review_toolbar(page)
        assert path.read_text() == original
        await _submit_studio(page)
        assert path.read_text() == original.replace("Hello", "**Hello**")
        await page.get_by_title("Return to reading").click()
        await expect(page.locator(".docs-content > p strong").first).to_have_text("Hello")
        assert not errors
    finally:
        await page.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
async def test_command_palette_follows_studio_and_keeps_review_explicit(
    browser: Browser, author_server: tuple[str, Path]
) -> None:
    base, path = author_server
    original = path.read_text()
    page = await browser.new_page(viewport={"width": 1024, "height": 760})
    page.set_default_timeout(5500)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    try:
        await page.goto(base + "/docs/page/")
        await page.keyboard.press("Control+k")
        field = page.locator("#search-modal-input")
        await field.fill("> pages")
        await expect(page.locator("#search-modal .is-active")).to_have_text("Pages")
        await field.fill("> edit")
        await expect(page.locator("#search-modal .is-active")).to_have_text("Edit page")
        await field.press("Enter")
        editor = page.get_by_label("Visual editor")
        await expect(editor).to_be_visible()
        await editor.locator("p").first.click()
        await page.keyboard.press("End")
        await page.keyboard.type(" Changed")
        trigger = page.locator("[data-fura-search]:visible, .nav-search-trigger:visible").first
        await trigger.click()
        await field.fill("> review")
        await expect(page.locator("#search-modal [role=option]")).to_have_text(["Review"])
        await field.fill("> save")
        await expect(page.locator("#search-modal [role=option]")).to_have_text(["Review"])
        await field.press("Enter")
        await expect(page.locator(".fura-review .fura-popover")).to_be_visible()
        await expect(page.locator("#search-modal")).to_be_hidden()
        await page.keyboard.press("Escape")
        await trigger.click()
        await field.fill("> insert")
        await field.press("Enter")
        await expect(page.locator("#studio-insert")).to_be_visible()
        await page.keyboard.press("Control+k")
        await expect(page.locator("#search-modal")).to_be_hidden()
        await page.keyboard.press("Escape")
        await expect(editor).to_contain_text("Changed")
        await trigger.click()
        await field.fill("> jump")
        await field.press("Enter")
        await expect(field).to_have_value("# ")
        await expect(page.locator("#search-modal .is-active")).to_have_text("Page")
        await field.press("Enter")
        await expect(editor).to_be_focused()
        assert path.read_text() == original
        assert not errors
    finally:
        await page.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
@pytest.mark.parametrize("author_server", ["long"], indirect=True)
async def test_studio_reader_selection_and_preview_round_trip(
    browser: Browser, author_server: tuple[str, Path]
) -> None:
    base, path = author_server
    original = path.read_text()
    page = await browser.new_page(viewport={"width": 390, "height": 700})
    page.set_default_timeout(6000)
    try:
        await page.goto(base + "/docs/page/")
        await page.evaluate("document.fonts.ready")
        await page.evaluate(
            "new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve())))"
        )
        passage = page.locator(".docs-content > p").filter(has_text="Paragraph 53").first
        await passage.evaluate(
            """p => {
                p.scrollIntoView({block:'center',behavior:'instant'});
                getSelection().setBaseAndExtent(p.firstChild,0,p.firstChild,12);
            }"""
        )
        before = await page.evaluate("scrollY")
        assert before > 300
        # A reader can scroll back to the toolbar after selecting the passage.
        await page.evaluate("new Promise(resolve => requestAnimationFrame(() => resolve()))")
        await page.evaluate("scrollTo({top:0,behavior:'instant'})")
        await page.get_by_role("link", name="Edit page", exact=True).click()
        rich = page.get_by_role("textbox", name="Visual editor")
        await expect(rich).to_be_focused()
        assert await page.evaluate("getSelection().toString()") == "Paragraph 53"
        pane = page.locator("#studio-visual")
        await _wait_for_window_state(
            page, "document.getElementById('studio-visual').scrollTop > 300", timeout=4
        )
        top = await pane.evaluate("e => e.scrollTop")
        await page.get_by_role("button", name="Preview", exact=True).click()
        preview = page.get_by_label("Rendered preview").locator("article")
        await expect(preview).to_be_visible()
        assert await preview.evaluate("e => e.scrollTop > 300")
        await page.get_by_role("button", name="Write", exact=True).click()
        await expect(rich).to_be_focused()
        assert await page.evaluate("getSelection().toString()") == "Paragraph 53"
        assert await pane.evaluate("e => e.scrollTop") == top
        await page.locator(".fura-page-options summary").click()
        await page.locator("[data-return-page]").click()
        await expect(passage).to_be_in_viewport()
        await page.wait_for_function("top => Math.abs(window.scrollY - top) <= 2", arg=before)
        assert await page.evaluate("getSelection().toString()") == "Paragraph 53"
        assert path.read_text() == original
    finally:
        await page.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
async def test_studio_resume_caret_and_scroll(
    browser: Browser, author_server: tuple[str, Path]
) -> None:
    base, path = author_server
    original = path.read_text()
    page = await browser.new_page(viewport={"width": 390, "height": 700})
    page.set_default_timeout(6000)
    try:
        await page.goto(base + "/docs/_author/studio?slug=docs/page&view=visual")
        editor = page.get_by_role("textbox", name="Visual editor")
        await editor.locator("p").first.click()
        await page.keyboard.press("End")
        await page.keyboard.insert_text(" A private addition." * 100)
        await expect(page.locator(".fura-save-state")).to_have_text("Private draft saved")
        await editor.locator("p").first.evaluate(
            """p => {
                getSelection().setBaseAndExtent(p.firstChild, 400, p.firstChild, 405);
                document.getElementById("studio-visual").scrollTop=240;
            }"""
        )
        await page.wait_for_timeout(120)
        before = await page.evaluate("getSelection().toString()")
        top = await page.locator("#studio-visual").evaluate("e => e.scrollTop")
        assert before and top
        await page.reload()
        await expect(editor).to_contain_text("A private addition.")
        await _wait_for_window_state(page, "getSelection().focusOffset === 405")
        assert await page.evaluate("getSelection().toString()") == before
        assert await page.locator("#studio-visual").evaluate("e => e.scrollTop") == top
        await _studio_command(page, "Body")
        body = page.get_by_label("Page body", exact=True)
        await body.evaluate("""e => {
            e.setSelectionRange(430, 450, 'backward');
            e.scrollTop = 280;
        }""")
        await page.get_by_role("button", name="Preview", exact=True).click()
        await expect(page.locator("[data-preview-state]")).to_have_text("Draft preview")
        preview = page.get_by_label("Rendered preview").locator("article")
        assert await preview.evaluate("e => e.scrollTop > 0")
        await page.reload()
        await expect(body).to_be_focused()
        assert await body.evaluate(
            "e => [e.selectionStart,e.selectionEnd,e.selectionDirection,e.scrollTop]"
        ) == [430, 450, "backward", 280]
        assert not await page.evaluate(
            "JSON.stringify([sessionStorage,history.state]).includes('private addition')"
        )
        await page.goto(base + "/docs/page/")
        await page.get_by_role("link", name="Edit page", exact=True).click()
        await expect(editor).to_contain_text("A private addition.")
        assert path.read_text() == original
    finally:
        await page.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
async def test_pages_inline_rename_and_redirect(
    browser: Browser, author_server: tuple[str, Path]
) -> None:
    base, path = author_server
    page = await browser.new_page(viewport={"width": 320, "height": 700}, has_touch=True)
    page.set_default_timeout(6500)
    try:
        await page.goto(base + "/docs/_author/dashboard")
        rename = page.get_by_role("button", name="Rename address for Page", exact=True)
        await rename.click()
        address = page.get_by_label("New page path")
        await expect(address).to_be_focused()
        await address.fill("docs/target")
        await page.get_by_title("Move and redirect").click()
        await expect(page.locator(".fura-rename")).to_contain_text("already in use")
        assert path.exists()
        await address.press("Escape")
        await expect(rename).to_be_focused()
        await rename.click()
        await address.fill("docs/guides/introduction")
        await expect(page.get_by_title("Move and redirect")).to_be_enabled()
        await address.press("Enter")
        await expect(page.locator(".fura-page-row")).to_have_count(1)
        assert (path.parent / "guides/introduction.md").exists()
        assert (
            await page.request.get(base + "/docs/page/")
        ).url == base + "/docs/guides/introduction/"
        assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    finally:
        await page.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
@pytest.mark.parametrize("author_server", ["release"], indirect=True)
async def test_studio_group_release(browser: Browser, author_server: tuple[str, Path]) -> None:
    base, path = author_server
    first = path.parent / "first.md"
    second = path.parent / "second.md"
    files = [first, second]
    initial = [file.read_text() for file in files]
    page = await browser.new_page(viewport={"width": 320, "height": 740}, has_touch=True)
    page.set_default_timeout(6500)
    try:
        await page.goto(base + "/docs/_author/dashboard")
        opener = page.get_by_role("button", name="Releases", exact=True)
        await opener.click()
        panel = page.locator("dialog[data-release]")
        title = panel.locator("#release-title")
        await expect(title).to_be_focused()
        await expect(title).to_have_css("outline-style", "solid")
        await page.keyboard.press("Tab")
        await expect(panel.get_by_role("button", name="Close", exact=True)).to_be_focused()
        await panel.get_by_role("checkbox", name="First").check()
        await panel.get_by_role("checkbox", name="Second").check()
        await panel.get_by_role("button", name="Review changes").click()
        await expect(panel.get_by_role("button", name="Preview site")).to_be_visible()
        await panel.get_by_role("button", name="Preview site").click()
        preview = page.get_by_role("dialog", name="Site preview")
        frame = page.frame_locator('iframe[title="Proposed site"]')
        await expect(frame.locator("body")).to_contain_text("first page")
        await preview.get_by_label("Preview page").select_option("/docs/second/")
        await expect(frame.locator("body")).to_contain_text("second page")
        await frame.get_by_text("Other article", exact=True).click()
        await expect(frame.locator("body")).to_contain_text("Preloaded target response.")
        await preview.get_by_role("button", name="Back in preview").click()
        await expect(frame.locator("body")).to_contain_text("second page")
        await preview.get_by_role("button", name="Close preview").click()
        await expect(panel.get_by_role("button", name="Preview site")).to_be_focused()
        await panel.locator("section > details > summary").first.click()
        for name in ("Website", "Search", "AI"):
            await expect(panel.locator("summary").filter(has_text=name).first).to_be_visible()
        assert await panel.evaluate("e=> e.scrollWidth<=e.clientWidth")
        assert [file.read_text() for file in files] == initial
        await panel.get_by_role("button", name="Apply locally").click()
        await expect(panel.locator("strong")).to_have_text("Changes saved locally")
        await expect(panel).to_contain_text("Deploy the site")
        await expect(panel.locator("[data-live-page]")).to_have_count(0)
        assert all("visibility: public" in f.read_text() for f in files)
        async with page.expect_navigation():
            await panel.get_by_role("button", name="Done").click()
        await opener.click()
        await panel.get_by_role("button", name="Release history").click()
        await panel.locator("summary").first.click()
        await panel.get_by_role("button", name="Restore previous files").click()
        assert all("visibility: public" in f.read_text() for f in files)
        await panel.get_by_role("button", name="Restore files").click()
        await expect(panel.locator("strong")).to_have_text("Previous files restored")
        assert [file.read_text() for file in files] == initial
    finally:
        await page.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
@pytest.mark.parametrize("author_server", ["siblings"], indirect=True)
@pytest.mark.parametrize("action", ["drag", "keyboard"])
async def test_sidebar_reorder_and_undo(
    browser: Browser, author_server: tuple[str, Path], action: str
) -> None:
    base, path = author_server
    page = await browser.new_page()
    page.set_default_timeout(6500)
    try:
        await page.goto(base + "/docs/page/")
        target = page.locator('#docs-sidebar a[href="/docs/target/"]:visible').first
        tools = page.locator('#docs-sidebar a[href="/docs/tabs/"]:visible').first
        if action == "drag":
            await target.drag_to(tools)
        else:
            await target.press("Alt+ArrowDown")
        undo = page.locator("body > [data-organized] button")
        await expect(undo).to_be_visible()
        target_path = path.parent / "target.md"
        assert "journey_order: 3" in target_path.read_text().splitlines()
        await page.reload()
        leaves = page.locator("#docs-sidebar a.chirp-theme-docs-nav__leaf-link:visible")
        await expect(leaves).to_have_text(["Page", "Tools", "Target"])
        async with page.expect_response(
            lambda r: (
                r.url.endswith("/studio/save") and "action=order" in (r.request.post_data or "")
            )
        ) as restored:
            if action == "keyboard":
                await expect(undo).to_have_attribute("aria-keyshortcuts", "Control+Z Meta+Z")
                await tools.press("Control+z")
                await expect(undo).to_be_enabled()
                await target.press("Control+z")
            else:
                await undo.click()
        assert (await restored.value).ok
        assert "journey_order: 2" in target_path.read_text().splitlines()
        await expect(leaves).to_have_text(["Page", "Target", "Tools"])
    finally:
        await page.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
async def test_icon_hints_follow_author_controls_without_shifting_focus(
    browser: Browser, author_server: tuple[str, Path]
) -> None:
    base, _ = author_server
    page = await browser.new_page(
        viewport={"width": 320, "height": 700}, has_touch=True, reduced_motion="reduce"
    )
    page.set_default_timeout(5000)
    try:
        await page.goto(base + "/docs/_author/dashboard")
        hint = page.locator("[data-reader-tooltip]")
        new = page.locator(".fura-new-page summary")
        await new.hover()
        await expect(hint).to_have_text("New page")
        await expect(new).to_have_accessible_name("New page")
        assert await hint.evaluate("""el => {
            const r = el.getBoundingClientRect();
            return r.left >= 0 && r.right <= innerWidth && r.top >= 0 && r.bottom <= innerHeight &&
                parseFloat(getComputedStyle(el).transitionDuration) < 0.001;
        }""")
        await page.keyboard.press("Escape")
        await expect(hint).to_have_count(0)
        await expect(new).to_have_attribute("title", "New page")
        await new.tap()
        await expect(hint).to_have_count(0)
        await expect(new).to_have_accessible_name("Close new page")
        await page.goto(base + "/docs/_author/studio?slug=docs/page&view=visual")
        insert = page.locator('[data-visual-action="insert"]')
        await expect(insert).to_be_visible()
        await insert.focus()
        await page.keyboard.press("Tab")
        await page.keyboard.press("Shift+Tab")
        await expect(hint).to_have_text("Insert a block or type /")
        await expect(insert).to_be_focused()
        await page.keyboard.press("Escape")
        await expect(hint).to_have_count(0)
        await expect(insert).to_be_focused()
    finally:
        await page.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
async def test_studio_shared_feedback(browser: Browser, author_server: tuple[str, Path]) -> None:
    base, path = author_server
    original = path.read_text()
    writer = await browser.new_page()
    reviewer = await browser.new_page(viewport={"width": 320, "height": 740})
    try:
        for page in (writer, reviewer):
            page.set_default_timeout(5000)
        await writer.add_init_script("""Object.defineProperty(navigator, 'clipboard', {
            value: {writeText: async text => {window.reviewLink = text;}}
        })""")
        await writer.goto(base + "/docs/_author/studio?slug=docs/page&view=visual")
        editor = writer.locator(".ProseMirror")
        await editor.locator("p").first.click()
        await editor.locator("p").first.evaluate(
            "p => getSelection().setBaseAndExtent(p.firstChild,0,p.firstChild,5)"
        )
        await writer.locator(".fura-popover[popover]").get_by_title("Comments").click()
        panel = writer.get_by_role("dialog", name="Comments")
        await expect(panel.locator("q").first).to_have_text("Hello")
        await panel.get_by_label("Comment", exact=True).fill("Keep it concise.")
        await panel.get_by_title("Post comment").click()
        await expect(panel.locator("[data-notes]")).to_contain_text("Keep it concise.")
        await panel.get_by_title("Copy review link").click()
        await expect(panel.get_by_role("status")).to_contain_text("Link copied")
        link = await writer.evaluate("window.reviewLink")
        assert link.startswith(base + "/docs/_author/studio?slug=docs%2Fpage&view=visual#feedback-")
        await reviewer.goto(link)
        shared = reviewer.get_by_role("dialog", name="Comments")
        await expect(shared.locator("[data-notes]")).to_contain_text("Keep it concise.")
        await expect(shared.locator("[data-notes] strong")).to_have_text("Draft owner")
        await expect(shared.locator("[data-excerpt]")).to_contain_text("Target")
        await expect(shared.locator("[data-excerpt] a[href]")).to_have_count(0)
        await expect(shared.get_by_title("Approve snapshot")).to_be_hidden()
        await expect(shared.get_by_title("Resolve comment")).to_have_count(0)
        toggle = shared.get_by_role("button", name="Snapshot Markdown")
        await toggle.click()
        await expect(shared.locator("[data-excerpt]")).to_have_text(original)
        await toggle.click()
        paragraph = shared.locator("[data-excerpt] p").first
        await paragraph.evaluate(
            """p => {getSelection().setBaseAndExtent(p.firstChild,0,p.firstChild,5);
            p.dispatchEvent(new MouseEvent('mouseup', {bubbles:true}));}"""
        )
        await shared.get_by_title("Suggest replacement").click()
        await shared.get_by_label("Replacement", exact=True).fill("Hi")
        await shared.get_by_title("Post comment").click()
        await expect(shared.locator("ins")).to_have_text("Hi")
        await expect(shared.locator("[data-notes] strong").first).to_have_text("You")
        assert await shared.evaluate(
            "el=>el.scrollWidth <= el.clientWidth && el.offsetWidth <= innerWidth"
        )
        await paragraph.evaluate(
            """p => {getSelection().setBaseAndExtent(p.firstChild,6,p.firstChild,10);
            p.dispatchEvent(new MouseEvent('mouseup', {bubbles:true}));}"""
        )
        await shared.get_by_title("Suggest replacement").click()
        await shared.get_by_label("Replacement", exact=True).fill("via")
        await shared.get_by_title("Post comment").click()
        await expect(shared.locator("ins")).to_have_count(2)
        await panel.get_by_title("Refresh comments").click()
        await panel.get_by_title("Resolve comment").click()
        await expect(panel.locator("[data-notes]")).to_contain_text("Resolved")
        await panel.get_by_title("Accept suggestion").last.click()
        await expect(panel).to_be_hidden()
        await expect(editor).to_contain_text("Hi from browser SSE.")
        await editor.locator("p").first.click()
        await writer.keyboard.press("End")
        await writer.keyboard.type(" More.")
        await expect(editor).to_contain_text("More.")
        await expect(writer.locator(".fura-save-state")).to_have_text("Private draft saved")
        assert path.read_text() == original
        await writer.locator(".fura-review summary").click()
        await writer.locator(".fura-review").get_by_title("Comments").click()
        await expect(panel.get_by_role("status")).to_contain_text("Earlier snapshot")
        await expect(panel.locator("[data-notes]")).to_contain_text("Accepted")
        await panel.get_by_title("Compare with draft").click()
        compare = panel.get_by_label("Current draft")
        assert await compare.evaluate("e=>e.value.slice(e.selectionStart,e.selectionEnd)") == "from"
        await panel.get_by_title("Replace selected text").click()
        await expect(editor).to_contain_text("Hi via browser SSE. More.")
        await expect(writer.locator(".fura-save-state")).to_have_text("Private draft saved")
        assert path.read_text() == original
        await writer.locator(".fura-review summary").click()
        await writer.locator(".fura-review").get_by_title("Comments").click()
        writer.once("dialog", lambda dialog: dialog.accept())
        await panel.get_by_title("Revoke link and delete comments").click()
        await expect(panel).to_be_hidden()
        await shared.get_by_title("Refresh comments").click()
        await expect(shared.get_by_role("status")).to_have_text("This review link expired.")
        await expect(shared.locator("[data-excerpt]")).to_be_empty()
    finally:
        await writer.close()
        await reviewer.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
@pytest.mark.parametrize("author_server", ["release"], indirect=True)
async def test_review_release_in_studio(browser: Browser, author_server: tuple[str, Path]) -> None:
    """Exercise mobile confirmation and rechecking independently of GitHub credentials."""
    base, path = author_server
    page = await browser.new_page(viewport={"width": 320, "height": 740}, has_touch=True)
    page.set_default_timeout(6000)
    actions = []

    async def intercept(route):
        fields = parse_qs(route.request.post_data)
        action = fields["release"][0]
        actions.append(action)
        if action == "review":
            response = await route.fetch()
            await route.fulfill(
                json={**await response.json(), "repository": "example/docs", "base": "main"}
            )
        elif action in ("submit", "status"):
            assert (fields.get("confirmed") == ["1"]) == (action == "submit")
            done = action == "status"
            attempt = actions.count("status")
            if attempt == 3:
                await route.fulfill(status=503, json={"error": "Site unavailable."})
                return
            state = {1: "mismatch", 2: "verified", 4: "rollback"}.get(attempt, "")
            await route.fulfill(
                json={
                    "ok": True,
                    "review": {
                        "pull_number": 1,
                        "repository": "example/docs",
                        "review_status": "draft",
                        "state": "closed" if done else "open",
                        "merged": done,
                        "deployment_status": state,
                        "preview_url": "" if done else "/docs/_review/1/demo",
                        "preview_token": "sample" if not done else "",
                        "checks": [
                            {
                                "title": "First",
                                "url": "/docs/first/",
                                "live_url": "https://docs.example.com/docs/first/",
                                "status": "verified",
                            },
                            {
                                "title": "Second",
                                "url": "/docs/second/",
                                "live_url": "https://docs.example.com/docs/second/",
                                "status": "navigation" if attempt == 1 else "verified",
                            },
                        ]
                        if done and state != "rollback"
                        else [],
                    },
                }
            )
        else:
            await route.continue_()

    try:
        await page.route("**/docs/_author/transition", intercept)
        await page.goto(base + "/docs/_author/dashboard")
        await page.get_by_role("button", name="Releases", exact=True).click()
        panel = page.locator("dialog[data-release]")
        for name in ("First", "Second"):
            await panel.get_by_role("checkbox", name=name).check()
        await panel.get_by_role("button", name="Review changes").click()
        await expect(panel.get_by_text("Apply locally instead")).to_be_hidden()
        await panel.get_by_role("button", name="Continue").click()
        await expect(panel).to_contain_text("Anyone with access to example/docs")
        assert actions == ["list", "review"]
        await panel.get_by_role("button", name="Send for review").click()
        await expect(panel.get_by_role("link", name="Protected preview")).to_be_visible()
        await panel.get_by_text("Share preview access").click()
        await expect(panel.get_by_label("Preview password")).to_have_value("sample")
        assert await panel.evaluate("e=> e.scrollWidth<=e.clientWidth")
        await panel.get_by_role("button", name="Check status").click()
        await expect(panel).to_contain_text("Check the sidebar link")
        await expect(panel.get_by_text("First", exact=True)).to_have_count(0)
        await expect(panel.locator("[data-live-page]")).to_have_count(0)
        await panel.get_by_role("button", name="Check again").click()
        await expect(panel.locator("strong")).to_have_text("Your changes are live")
        for name in ("First", "Second"):
            link = panel.get_by_role("link", name=name, exact=True)
            await expect(link).to_have_attribute(
                "href", "https://docs.example.com/docs/" + name.lower() + "/"
            )
            await expect(link).to_have_attribute("target", "_blank")
        await page.context.route(
            "https://docs.example.com/**", lambda route: route.fulfill(body="Live page")
        )
        async with page.expect_popup() as opened:
            await panel.get_by_role("link", name="Second", exact=True).click()
        live = await opened.value
        await expect(live).to_have_url("https://docs.example.com/docs/second/")
        await live.close()
        await expect(panel.get_by_role("link", name="Open on GitHub")).to_have_count(0)
        await expect(panel.get_by_role("button", name="Done")).to_be_visible()
        assert await panel.evaluate("e=> e.scrollWidth<=e.clientWidth")
        await panel.get_by_text("Release details").click()
        await panel.get_by_role("button", name="Check again").click()
        await expect(panel.get_by_role("alert")).to_have_text("Site unavailable.")
        await expect(panel.locator("[data-live-page]")).to_have_count(0)
        await panel.get_by_role("button", name="Try again").click()
        await expect(panel).to_contain_text("Previous version restored")
        await expect(panel.locator("[data-live-page]")).to_have_count(0)
        assert actions == ["list", "review", "submit", "status", "status", "status", "status"]
        assert "draft: true" in (path.parent / "second.md").read_text()
    finally:
        await page.close()


@pytest.mark.browser
@pytest.mark.browser_authoring
@pytest.mark.browser_full
@pytest.mark.parametrize("author_server", ["release"], indirect=True)
async def test_managed_publication_controls(
    browser: Browser, author_server: tuple[str, Path]
) -> None:
    """Exercise confirmation, post-restart verification, reader answers and recovery."""
    base, _ = author_server
    page = await browser.new_page(viewport={"width": 360, "height": 740})
    page.set_default_timeout(6000)
    panel = page.locator("dialog[data-release]")
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    writes = []
    origin = "https://docs.example.com"

    async def intercept(route):
        fields = parse_qs(route.request.post_data)
        action = fields["release"][0]
        if action in ("list", "review"):
            result = await (await route.fetch()).json()
            await route.fulfill(
                json={
                    **result,
                    "group_review": True,
                    "managed": True,
                    "repository": "example/docs",
                    "base": "main",
                }
            )
            return
        review = {
            "repository": "example/docs",
            "pull_number": 1,
            "origin": origin,
            "merged": True,
            "state": "closed",
            "review_status": "approval_recorded",
        }
        if action == "submit":
            review.update(merged=False, state="open", review_status="draft")
        elif action in ("deploy", "restore"):
            assert fields["receipt"] == [action + "-ticket"] and fields["confirmed"] == ["1"]
            writes.append(action)
            review.update(deployment_status="deploying" if action == "deploy" else "restoring")
        elif not writes:
            review.update(deployment_status="ready", deploy="deploy-ticket", pages=["First"])
        elif writes == ["deploy"]:
            review.update(
                deployment_status="verified",
                restore="restore-ticket",
                can_check_answer=True,
                checks=[
                    {
                        "title": "First",
                        "url": "/docs/first/",
                        "live_url": origin + "/docs/first/",
                        "status": "verified",
                    }
                ],
            )
            if action == "answer":
                assert fields["question"] == ["How do I start the server?"]
                review["answer"] = {
                    "passage": "Run the cobalt command.",
                    "url": origin + "/docs/first/#start",
                    "edition": "latest",
                }
        else:
            review.update(deployment_status="restored")
        await route.fulfill(json={"ok": True, "review": review})

    async def click(label):
        await panel.get_by_role("button", name=label, exact=True).click()

    async def capture(name):
        assert await panel.evaluate("e=>e.scrollWidth<=e.clientWidth")
        if output := os.getenv("FURA_STUDIO_SCREENSHOTS"):
            await page.screenshot(path=Path(output) / f"{name}.png")

    try:
        await page.route("**/docs/_author/transition", intercept)
        await page.goto(base + "/docs/_author/dashboard")
        await page.get_by_role("button", name="Releases", exact=True).click()
        await panel.get_by_role("checkbox", name="First").check()
        for label in ("Review changes", "Continue", "Send for review", "Check status"):
            await click(label)
        await expect(panel).to_contain_text("Ready to publish")
        await capture("ready")
        await click("Publish to site")
        assert not writes
        await expect(panel).to_contain_text("First")
        await capture("confirm")
        await click("Publish to site")
        await expect(panel).to_contain_text("Publishing changes")
        await click("Check again")
        await expect(panel).to_contain_text("Your changes are live")
        await panel.get_by_text("Check a reader question").click()
        await panel.get_by_label("Reader question").fill("How do I start the server?")
        await click("Check answer")
        await expect(panel).to_contain_text("Run the cobalt command.")
        await expect(panel.get_by_label("Reader question")).to_have_value(
            "How do I start the server?"
        )
        await capture("answer")
        await click("Restore previous site")
        assert writes == ["deploy"]
        await capture("restore")
        await click("Restore previous site")
        await click("Check again")
        await expect(panel).to_contain_text("Previous site restored")
        assert writes == ["deploy", "restore"] and not errors
    finally:
        await page.close()
