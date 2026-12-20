"""Static Python API sidebars show short module labels once the shared nav fragment loads (NEW-5)."""

import concurrent.futures
import functools
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from playwright.async_api import async_playwright

from furatena.catalog.docs_app import DocsApp
from furatena.catalog.static_export import StaticExportOptions, export_static_site
from tests.test_kida_shell_browser import REPO, _launch_chromium, _packaged_site

LABELS_JS = """() => Array.from(
  document.querySelectorAll('#docs-sidebar a.chirp-theme-docs-nav__link--api[title]')
).map(a => [a.title, (a.querySelector('.chirp-theme-docs-nav__label') || a).textContent.trim()])"""


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass

    def do_GET(self) -> None:
        # The real shared sidebar fragment is large and arrives after the page
        # enhancers run; delay it so the fixture reproduces that order.
        if "/_nav/" in self.path:
            time.sleep(1.0)
        super().do_GET()


def _static_python_site(tmp_path: Path) -> Path:
    site = _packaged_site(tmp_path)
    src = tmp_path / "src" / "furatena"
    (src / "catalog").mkdir(parents=True)
    for rel in ("__init__.py", "catalog/__init__.py", "catalog/freeze.py"):
        (src / rel).write_bytes((REPO / "src" / "furatena" / rel).read_bytes())
    # Add enough modules to push the API sidebar past the 40-link inline
    # threshold, so the export ships only the shared fragment, as on the real
    # site's Python API pages.
    for i in range(45):
        (src / "catalog" / f"extra_{i:02d}.py").write_text(
            f'"""Extra module {i}."""\n\nVALUE = {i}\n', encoding="utf-8"
        )
    config = tmp_path / "autodoc.yaml"
    config.write_text(
        "autodoc:\n  github_repo: org/project\n  github_branch: trunk\n  python:\n"
        "    output_prefix: api\n    source_dirs: [src/furatena]\n"
    )
    docs = DocsApp.from_paths(site, repo_root=tmp_path, autodoc_config=config)
    out = tmp_path / "public"
    # Export on a worker thread: it runs its own event loop, which cannot start
    # inside the running pytest-asyncio loop.
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(export_static_site, docs, StaticExportOptions(output_dir=out)).result()
    return out


def _serve(directory: Path) -> tuple[ThreadingHTTPServer, str]:
    handler = functools.partial(_QuietHandler, directory=str(directory))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def _assert_short_labels(pairs: list[list[str]]) -> None:
    titles = {title: label for title, label in pairs}
    assert "furatena.catalog" in titles, pairs
    assert titles["furatena.catalog"] == "catalog", pairs
    nested = [t for t in titles if t.startswith("furatena.catalog.")]
    assert nested, pairs
    for title in nested:
        assert titles[title] == title.rsplit(".", 1)[-1], (title, titles[title])


async def _labels_after_nav(page, url: str) -> list[list[str]]:
    await page.goto(url, wait_until="networkidle")
    await page.wait_for_function(
        """() => {
          const a = document.querySelector(
            '#docs-sidebar a.chirp-theme-docs-nav__link--api[title="furatena.catalog"]');
          const label = a && a.querySelector('.chirp-theme-docs-nav__label');
          return !!label && label.textContent.trim() === 'catalog';
        }""",
        timeout=10000,
    )
    return await page.evaluate(LABELS_JS)


@pytest.mark.browser
@pytest.mark.browser_full
async def test_static_python_api_sidebar_uses_short_module_labels(tmp_path: Path) -> None:
    out = _static_python_site(tmp_path)
    pages = sorted(p.parent for p in (out / "api").rglob("index.html"))
    assert pages, "autodoc produced no Python API pages"
    module_pages = [p for p in pages if p != out / "api" and "furatena" in p.relative_to(out).parts]
    assert module_pages
    server, origin = _serve(out)
    try:
        async with async_playwright() as playwright:
            browser = await _launch_chromium(playwright)
            try:
                page = await browser.new_page(viewport={"width": 1440, "height": 940})
                errors: list[str] = []
                page.on("pageerror", lambda error: errors.append(str(error)))

                # DocsApp exports carry the dev-reload client. On a static file
                # server its event stream fails, and the client reloads the page;
                # the reload applies the cached fragment before enhancers run,
                # which would hide the bug. Give it an inert EventSource.
                await page.add_init_script(
                    "window.EventSource = class { addEventListener() {} close() {} };"
                )
                # A temporary fragment failure leaves working links and an
                # accessible retry. A successful retry restores the full tree.
                await page.route("**/_nav/**", lambda route: route.fulfill(status=503), times=1)
                await page.goto(f"{origin}/api/")
                retry = page.locator("[data-nav-retry] button")
                await retry.wait_for(timeout=5000)
                assert await page.locator(
                    "#docs-sidebar .fura-sidebar--fallback a"
                ).first.is_visible()
                await retry.click()
                await page.locator("#docs-sidebar[data-fura-nav-loaded]").wait_for(timeout=8000)
                assert not await retry.count()
                await page.evaluate("sessionStorage.clear()")

                for target in [out / "api", module_pages[0], module_pages[-1]]:
                    rel = target.relative_to(out).as_posix()
                    _assert_short_labels(await _labels_after_nav(page, f"{origin}/{rel}/"))
                # Reload reuses the sessionStorage-cached fragment.
                await page.reload(wait_until="networkidle")
                _assert_short_labels(await _labels_after_nav(page, page.url))
                assert not errors
            finally:
                await browser.close()
    finally:
        server.shutdown()
        server.server_close()
