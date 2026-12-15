#!/usr/bin/env python3
"""Generate and verify the shared browser/native PDF proof corpus."""

from __future__ import annotations

import argparse
import contextlib
import functools
import io
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator, Mapping
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from playwright.sync_api import Page, sync_playwright
from pypdf import PdfReader

from furatena.catalog.pdf_proof import apply_baseline, inspect_pdf, write_report

PUBLIC_SENTINEL = "FURA_PDF_PUBLIC_SENTINEL_434"
PROTECTED_SENTINEL = "FURA_PDF_PROTECTED_SENTINEL_434"
NATIVE_SITE_BUDGET_SECONDS = 30.0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app-root", type=Path, default=Path("app"))
    parser.add_argument("--site-root", type=Path)
    parser.add_argument("--browser-url", default="")
    parser.add_argument(
        "--browser-matrix",
        action="store_true",
        help="compare live source and rebuilt static fixtures",
    )
    parser.add_argument("--route", default="/proof/pdf-stress/")
    parser.add_argument("--collection", default="proof")
    parser.add_argument("--output", type=Path, default=Path("pdf-proof/artifacts"))
    parser.add_argument("--baseline", type=Path, default=Path("config/pdf-proof-baseline.json"))
    parser.add_argument("--hosted-only", action="store_true")
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()

    if args.browser_matrix and (not args.site_root or args.browser_url or args.hosted_only):
        parser.error("--browser-matrix requires a local --site-root and --app-root")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, Any]] = []
    revision = None
    if not args.hosted_only:
        records.extend(
            _native_records(
                args.app_root.resolve(),
                output,
                args.route,
                args.collection,
            )
        )

    if args.browser_url:
        records.extend(_browser_records(args.browser_url, output, scope="hosted"))
    elif args.site_root:
        with _site_server(args.site_root.resolve()) as origin:
            records.extend(_browser_records(f"{origin}{args.route}", output, scope="local"))
            if args.browser_matrix:
                from print_matrix import browser_matrix

                revision = subprocess.check_output(
                    ["git", "rev-parse", "HEAD"], cwd=Path(__file__).resolve().parents[1], text=True
                ).strip()
                with _live_server(args.app_root.resolve(), output) as live_origin:
                    records.extend(browser_matrix(live_origin, origin, output, revision))
                    _verify_print_navigation(live_origin, origin)
    else:
        parser.error("provide --site-root or --browser-url")

    baseline = {} if args.strict else _load_baseline(args.baseline)
    outcome = apply_baseline(records, baseline)
    payload = {
        "schema_version": 1,
        "source_revision": revision,
        "browser_matrix": {
            "navigation_verified": bool(args.browser_matrix),
            "head_comparison": "live source and fresh frozen export",
        }
        if args.browser_matrix
        else None,
        "fixture": {
            "route": args.route,
            "collection": args.collection,
            "public_sentinel": PUBLIC_SENTINEL,
            "protected_sentinel": PROTECTED_SENTINEL,
        },
        "records": records,
        "outcome": outcome,
    }
    write_report(output / "report.json", payload)
    (output / "summary.md").write_text(_summary(payload), encoding="utf-8")
    print(json.dumps({"ok": outcome["ok"], "report": str(output / "report.json")}))
    return 0 if outcome["ok"] else 1


def _native_records(
    app_root: Path,
    output: Path,
    route: str,
    collection: str,
) -> list[dict[str, Any]]:
    native_dir = output / "native"
    commands = (
        ("page-letter", "page", ["--page", route, "--paper", "letter"]),
        ("page-a4-grayscale", "page", ["--page", route, "--paper", "a4", "--grayscale"]),
        ("collection-letter", "collection", ["--collection", collection, "--paper", "letter"]),
        ("site-letter", "site", ["--paper", "letter"]),
    )
    records: list[dict[str, Any]] = []
    for profile, scope, selectors in commands:
        # Both page exports use the CLI's route-based filename. The original
        # shared download contained A4, so retain Letter in its own directory.
        destination = native_dir / profile if profile == "page-letter" else native_dir
        command = [
            sys.executable,
            "-m",
            "furatena.cli.main",
            "--app-root",
            str(app_root),
            "pdf",
            str(destination),
            *selectors,
            "--live",
            "--json",
            "--no-autodoc",
            "--no-channels",
            "--base-url",
            "https://furatena.example",
        ]
        generation_started = time.perf_counter()
        completed = subprocess.run(command, check=True, capture_output=True, text=True)
        generation_seconds = time.perf_counter() - generation_started
        result = json.loads(completed.stdout)
        data = result["data"]
        pdf_path = Path(data["paths"][0])
        required_metadata = {"Author": "Furatena"}
        if scope == "page":
            required_metadata.update(
                {
                    "Title": "Cross-head PDF publication proof - Furatena",
                    "Subject": "https://furatena.example/proof/pdf-stress/",
                }
            )
        verification_started = time.perf_counter()
        record = inspect_pdf(
            pdf_path,
            raster_dir=output / "rasters" / f"native-{profile}",
            sentinels=(PUBLIC_SENTINEL,),
            forbidden_sentinels=(PROTECTED_SENTINEL,),
            require_tagged=True,
            require_outline=True,
            require_annotations=True,
            required_structure_types=("H1", "H2", "P", "L", "Table", "Code"),
            required_metadata=required_metadata,
            reported_page_count=int(data["page_count"]),
        )
        verification_seconds = time.perf_counter() - verification_started
        if scope == "site" and generation_seconds > NATIVE_SITE_BUDGET_SECONDS:
            record["diagnostics"].append(
                {
                    "rule": "pdf.performance-budget",
                    "message": (
                        f"full-site generation took {generation_seconds:.3f}s; "
                        f"budget is {NATIVE_SITE_BUDGET_SECONDS:.1f}s"
                    ),
                }
            )
        record.update(
            {
                "head": "native",
                "scope": scope,
                "profile": profile,
                "performance": {
                    "generation_seconds": round(generation_seconds, 3),
                    "verification_seconds": round(verification_seconds, 3),
                    "generation_budget_seconds": (
                        NATIVE_SITE_BUDGET_SECONDS if scope == "site" else None
                    ),
                },
            }
        )
        records.append(record)
    return records


def _browser_records(url: str, output: Path, *, scope: str) -> list[dict[str, Any]]:
    browser_dir = output / "browser"
    browser_dir.mkdir(parents=True, exist_ok=True)
    profiles = (
        ("letter-color", "Letter", True, False, "light"),
        ("letter-dark-source", "Letter", True, False, "dark"),
        ("a4-background-off", "A4", False, False, "light"),
        ("letter-grayscale", "Letter", True, True, "light"),
    )
    records: list[dict[str, Any]] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page()
        response = page.goto(url, wait_until="networkidle")
        if response is None or not response.ok:
            status = response.status if response is not None else "no response"
            raise RuntimeError(f"browser proof page failed to load: {url} ({status})")
        provenance = {
            "source_url": page.url,
            "title": page.title(),
            "canonical_url": page.locator('link[rel="canonical"]').first.get_attribute("href"),
        }
        proof_css = urllib.parse.urljoin(page.url, "/__print-proof.css")
        page.route(
            proof_css,
            lambda route: route.fulfill(
                content_type="text/css",
                body=(
                    "html.pdf-proof-grayscale, html.pdf-proof-grayscale body { "
                    "background: white !important; } "
                    "html.pdf-proof-grayscale *, html.pdf-proof-grayscale *::before, "
                    "html.pdf-proof-grayscale *::after { color: #222 !important; "
                    "border-color: #999 !important; background-color: transparent !important; "
                    "background-image: none !important; "
                    "box-shadow: none !important; text-shadow: none !important; } "
                    "html.pdf-proof-grayscale pre, html.pdf-proof-grayscale code, "
                    "html.pdf-proof-grayscale table { background: #f3f3f3 !important; }"
                ),
            ),
        )
        page.add_style_tag(url=proof_css)
        for profile, paper, print_background, grayscale, source_theme in profiles:
            pdf_path = browser_dir / f"{scope}-{profile}-pdf-stress.pdf"
            page.emulate_media(media="print")
            page.evaluate(
                """profile => {
                  document.documentElement.dataset.theme = profile.sourceTheme;
                  document.documentElement.classList.toggle('pdf-proof-grayscale', profile.grayscale);
                }""",
                {"grayscale": grayscale, "sourceTheme": source_theme},
            )
            lifecycle_before = _print_state(page)
            page.pdf(
                path=str(pdf_path),
                format=paper,
                print_background=print_background,
                prefer_css_page_size=False,
                tagged=True,
                outline=True,
            )
            lifecycle_after = _print_state(page)
            record = inspect_pdf(
                pdf_path,
                raster_dir=output / "rasters" / f"browser-{scope}-{profile}",
                sentinels=(PUBLIC_SENTINEL,),
                forbidden_sentinels=(PROTECTED_SENTINEL,),
                require_tagged=True,
                require_outline=True,
                require_annotations=True,
            )
            record.update(
                {
                    "head": "browser",
                    "scope": scope,
                    "profile": profile,
                    "provenance": provenance,
                    "print_lifecycle": {
                        "stable": lifecycle_before == lifecycle_after,
                        "before": lifecycle_before,
                        "after": lifecycle_after,
                    },
                }
            )
            if lifecycle_before != lifecycle_after:
                record["diagnostics"].append(
                    {
                        "rule": "browser.print-lifecycle",
                        "message": f"print state did not clean up exactly for profile {profile}",
                    }
                )
            records.append(record)
        browser.close()
    return records


def _print_state(page: Any) -> dict[str, Any]:
    return page.evaluate(
        """() => ({
          htmlClass: document.documentElement.className,
          htmlStyle: document.documentElement.getAttribute('style') || '',
          bodyClass: document.body.className,
          bodyStyle: document.body.getAttribute('style') || '',
          openDetails: document.querySelectorAll('details[open]').length,
          hidden: document.querySelectorAll('[hidden]').length
        })"""
    )


class _ProofServer(ThreadingHTTPServer):
    # Chromium opens parallel connections for local styles and fonts. A small
    # listen queue can reset those requests and leave the print partly unstyled.
    request_queue_size = socket.SOMAXCONN


@contextlib.contextmanager
def _site_server(root: Path) -> Iterator[str]:
    handler = functools.partial(SimpleHTTPRequestHandler, directory=str(root))
    with _ProofServer(("127.0.0.1", 0), handler) as server:
        server.daemon_threads = True
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            host, port = server.server_address
            yield f"http://{host}:{port}"
        finally:
            server.shutdown()
            thread.join(timeout=5)


def _verify_print_navigation(live_origin: str, static_origin: str) -> None:
    # Retain a reference to the old outlet across a real soft navigation to
    # detect generated state even after it has been detached from the document.
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            for origin, boosted in ((live_origin, True), (static_origin, False)):
                page = browser.new_page()
                page.set_default_timeout(10000)
                page.route("https://**/*", lambda route: route.abort())
                page.goto(origin + "/proof/pdf-stress/", wait_until="load")
                assert page.evaluate("Boolean(window.FuraDocs?.enhance)")
                _verify_scoped_print_styles(page)
                original = _begin_print_probe(page)
                page.evaluate("window.dispatchEvent(new Event('afterprint'))")
                assert _probe_state(page) == original, "cancel changed the authored DOM or theme"
                _begin_print_probe(page)
                link = page.locator('article a[href="/docs/"]').first
                if boosted:
                    page.evaluate("""(() => {
                        window.printProbe.article.setAttribute("data-print-probe", "");
                        function recordPrintRequest(event) {
                            const detail = event.detail || {};
                            const request = (detail.ctx && detail.ctx.request) || {};
                            const headers = detail.headers || request.headers || {};
                            const path = detail.path || request.path || request.action || "";
                            if (path === '/docs/' || String(path).endsWith('/docs/')) {
                                window.printProbe.request = headers['HX-Request'] || headers['hx-request'];
                            }
                        }
                        document.addEventListener('htmx:configRequest', recordPrintRequest);
                        document.addEventListener('htmx:config:request', recordPrintRequest);
                    })()""")
                    link.evaluate("a => { setTimeout(() => a.click(), 0); }")
                    page.locator("article[data-print-probe]").wait_for(state="detached")
                    assert page.evaluate("!window.printProbe.article.isConnected")
                    assert page.evaluate("window.printProbe.request") == "true"
                    assert _probe_state(page) == original, "boosted navigation retained print state"
                else:
                    # Static delivery also works with an ordinary document navigation.
                    page.evaluate("""addEventListener('pagehide', () => {
                        const {article, link} = window.printProbe;
                        sessionStorage.setItem('printedPageExit', JSON.stringify({
                            theme: document.documentElement.dataset.theme, href: link.getAttribute('href'),
                            label: link.textContent, footer: article.querySelectorAll('[data-fura-print-notes]').length
                        }));
                    }, {once: true})""")
                    destination = link.evaluate("a => a.href")
                    assert destination == origin + "/docs/"
                    page.goto(destination, wait_until="domcontentloaded")
                    assert page.url == destination
                    assert page.evaluate(
                        "JSON.parse(sessionStorage.getItem('printedPageExit'))"
                    ) == (original), "full navigation retained print state in the original document"
                    assert page.evaluate("typeof window.printProbe === 'undefined'")
                    assert page.locator("[data-fura-print-notes]").count() == 0
                page.close()
        finally:
            browser.close()


def _verify_scoped_print_styles(page: Page) -> None:
    # Third-party themes can use normal semantic elements inside publications.
    # Exercise those against the actual bundled stylesheet and enhancements.
    page.locator("#page-content").evaluate("""root => {
        const sample = document.createElement('article');
        sample.id = 'proof-theme-extension';
        sample.innerHTML = `
          <header>Authored introduction</header><nav>Authored contents</nav>
          <ul><li>First item</li></ul><ol><li>Numbered item</li></ol>
          <table><tbody><tr><td>Data</td></tr></tbody></table>
          <footer>Authored credits</footer>
          <a href="https://example.org/print">https://example.org/print</a>
          <a id="repeat-print-link" href="https://example.org/print?gclid=fixture"><em>https://example.org/print?gclid=fixture</em></a>
          <div role="tabpanel" hidden><a href="https://hidden.example/inactive">FURAPRIVATETAB429</a></div>
          <div role="menu" hidden><a href="https://hidden.example/menu">FURAPRIVATEMENU429</a></div>
          <details><summary>Optional detail</summary><a href="https://hidden.example/closed">FURAPRIVATECLOSED429</a></details>
          <details open><summary>Expanded detail</summary><span>Open text</span></details>
          <fura-doc-tabs><div class="fura-tab-panels">
            <section class="fura-tab-panel">Public tab one</section>
            <section class="fura-tab-panel" hidden>PUBLICSECONDTAB429
              <a href="https://example.org/tab?utm_source=proof">Tab link</a>
              <strong class="fura-tab-panel__label" hidden><a href="https://example.org/label?gclid=proof">Label</a></strong>
              <span hidden><a href="https://hidden.example/nested">FURAPRIVATENESTED429</a></span>
            </section>
          </div></fura-doc-tabs>`;
        (root.querySelector('article.prose') || root).append(sample);
    }""")
    # Start with ordinary screen media to exercise Chromium's native beforeprint timing.
    native = PdfReader(io.BytesIO(page.pdf(format="Letter")))
    text = "".join(sheet.extract_text() for sheet in native.pages)
    destinations = {
        annotation.get_object().get("/A", {}).get("/URI")
        for sheet in native.pages
        for annotation in sheet.get("/Annots", [])
    }
    for url in ("https://example.org/tab", "https://example.org/label"):
        assert url in text and url in destinations, "inactive tab lost its clean linked destination"
    assert not any(
        url
        and (
            url.startswith("https://hidden.example/")
            or "utm_source=proof" in url
            or "gclid=proof" in url
        )
        for url in destinations
    )
    assert "FURAPRIVATE" not in text
    assert page.locator("[data-fura-print-notes]").count() == 0, "native afterprint left a footer"
    page.emulate_media(media="print")
    samples = page.locator("#proof-theme-extension")
    for selector in ("header", "footer", "nav", "ul", "ol", "table", "details[open] span"):
        assert samples.locator(selector).is_visible(), f"print hid authored {selector}"
    for selector in ("ul", "ol", "table"):
        assert samples.locator(selector).evaluate("e => getComputedStyle(e).breakInside") == "auto"
    page.evaluate("window.dispatchEvent(new Event('beforeprint'))")
    assert page.locator('[data-fura-print-notes] a[href*="hidden.example"]').count() == 0
    assert samples.locator('[role="tabpanel"] a').is_hidden()
    assert samples.locator('[role="menu"] a').is_hidden()
    assert samples.locator("details:not([open]) a").is_hidden()
    pdf = PdfReader(io.BytesIO(page.pdf(format="Letter")))
    printed = "".join(sheet.extract_text() for sheet in pdf.pages)
    assert "PUBLICSECONDTAB429" in printed
    assert "FURAPRIVATE" not in printed, "a hidden control or disclosure entered the PDF"
    assert printed.count("https://example.org/print") == 1
    repeat = samples.locator("#repeat-print-link")
    assert repeat.locator("em").inner_text() == "https://example.org/print?gclid=fixture"
    assert repeat.get_attribute("href") == "https://example.org/print?gclid=fixture"
    page.evaluate("window.dispatchEvent(new Event('afterprint'))")
    samples.evaluate("e => e.remove()")
    page.emulate_media(media="screen")


def _probe_state(page: Page) -> dict[str, Any]:
    return page.evaluate("""() => {
        const {article, link} = window.printProbe;
        return {theme: document.documentElement.dataset.theme,
                href: link.getAttribute('href'), label: link.textContent,
                footer: article.querySelectorAll('[data-fura-print-notes]').length};
    }""")


def _begin_print_probe(page: Page) -> dict[str, Any]:
    page.evaluate("""() => {
        const article = document.querySelector('#page-root article.prose');
        const link = article.querySelector('a[href*="utm_source="]');
        window.printProbe = {article, link};
        document.documentElement.dataset.theme = 'oled';
    }""")
    original = _probe_state(page)
    page.evaluate("""() => {
        window.dispatchEvent(new Event('beforeprint'));
        window.dispatchEvent(new Event('beforeprint'));
    }""")
    notes = page.locator("[data-fura-print-notes]")
    assert notes.count() == 1, "re-entrant printing must generate one publication footer"
    assert notes.locator("strong").inner_text() == page.title()
    assert notes.locator('a[href="https://example.com/reference"]').count() == 1
    assert notes.locator('a[href="https://example.com/already-visible"]').count() == 0
    assert "utm_" not in _probe_state(page)["href"]
    return original


@contextlib.contextmanager
def _live_server(app_root: Path, output: Path) -> Iterator[str]:
    with socket.socket() as port_probe:
        port_probe.bind(("127.0.0.1", 0))
        port = port_probe.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    env = dict(os.environ, FURA_APP_ROOT=str(app_root), FURA_BASE_URL=origin)
    env.pop("FURA_FROZEN_DIR", None)
    with (output / "live-server.log").open("w", encoding="utf-8") as log:
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "furatena.cli.main",
                "--app-root",
                str(app_root),
                "serve",
                # Match pages-build.sh so guide embeds resolve their OpenAPI operations.
                "--author",
                "--workers",
                "1",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
            ],
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError(
                        f"live PDF proof server exited with {process.returncode}; see {log.name}"
                    )
                try:
                    with urllib.request.urlopen(
                        origin + "/proof/pdf-stress/", timeout=2
                    ) as response:
                        if response.status == 200:
                            break
                except OSError, urllib.error.URLError:
                    time.sleep(0.2)
            else:
                raise TimeoutError(f"live PDF proof server did not start; see {log.name}")
            yield origin
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def _load_baseline(path: Path) -> Mapping[str, Any]:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _summary(payload: Mapping[str, Any]) -> str:
    outcome = payload["outcome"]
    lines = [
        "# PDF proof summary",
        "",
        f"Status: {'pass' if outcome['ok'] else 'fail'}",
        "",
        "| Head | Scope | Fixture | Profile | Pages | Tagged | Outline | Links | Diagnostics |",
        "|---|---|---|---|---:|---:|---:|---:|---:|",
    ]
    for record in payload["records"]:
        lines.append(
            "| {head} | {scope} | {fixture} | {profile} | {pages} | {tagged} | {outline} | {links} | {diagnostics} |".format(
                head=record["head"],
                scope=record["scope"],
                fixture=record.get("fixture", "PDF corpus"),
                profile=record.get("profile", "default"),
                pages=record["page_count"],
                tagged="yes" if record["tagged"] else "no",
                outline=record["outline_count"],
                links=record["annotation_count"],
                diagnostics=len(record["diagnostics"]),
            )
        )
    lines.extend(
        [
            "",
            f"Blocking regressions: {len(outcome['blocking'])}",
            f"Known native-renderer gaps: {len(outcome['known_gaps'])}",
            "",
        ]
    )
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
