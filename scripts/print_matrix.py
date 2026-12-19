"""Print representative live and static publications and compare their evidence."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from playwright.sync_api import Page, expect, sync_playwright
from pypdf import PdfReader

from furatena.catalog.pdf_proof import inspect_pdf

GRAYSCALE_CSS = (
    "@layer tokens { html.pdf-proof-grayscale, html.pdf-proof-grayscale body { "
    "background: white !important; } "
    "html.pdf-proof-grayscale *, html.pdf-proof-grayscale *::before, "
    "html.pdf-proof-grayscale *::after { color: #222 !important; "
    "border-color: #999 !important; background-color: transparent !important; "
    "background-image: none !important; "
    "box-shadow: none !important; text-shadow: none !important; } "
    "html.pdf-proof-grayscale pre, html.pdf-proof-grayscale code, "
    "html.pdf-proof-grayscale :is(th, td, table) { background: #eee !important; } "
    "html.pdf-proof-grayscale :is(img, svg, canvas) { filter: grayscale(1) !important; } }"
)

ROUTES = {
    "operations": "/docs/reference/integrator-operations/",
    "long-code": "/proof/pdf-stress/",
    "directives": "/docs/authoring/directives/",
    "marketing": "/shared/",
    "cli-reference": "/docs/reference/cli/",
}
DIRECTIVES_REQUEST = "GET /search.json?q=installation"
PROFILES = (
    ("letter-color-dark", "Letter", True, "dark"),
    ("a4-no-background-oled", "A4", False, "oled"),
    ("letter-grayscale", "Letter", True, "light"),
)


def _compact(text: str) -> str:
    return "".join(text.split()).replace("\u00ad", "")


def browser_matrix(
    live_origin: str, static_origin: str, output: Path, source_revision: str
) -> list[dict[str, Any]]:
    records = []
    live_content = {}
    with sync_playwright() as api:
        browser = api.chromium.launch()
        try:
            for scope, origin in (("live", live_origin), ("static", static_origin)):
                page = browser.new_page(viewport={"width": 650, "height": 970})
                page.set_default_timeout(15000)
                page.route("https://**/*", lambda route: route.abort())
                # Serve the proof-only stylesheet on the fixture origin. Use the
                # publication's actual CSP, including its restriction on inline CSS.
                proof_css = origin.rstrip("/") + "/__print-proof.css"
                page.route(
                    proof_css,
                    lambda route: route.fulfill(content_type="text/css", body=GRAYSCALE_CSS),
                )
                for name, path in ROUTES.items():
                    response = page.goto(origin + path, wait_until="load")
                    if not response or response.status != 200:
                        raise RuntimeError(f"{scope} fixture unavailable: {path}")
                    page.evaluate("document.fonts.ready")
                    page.add_style_tag(url=proof_css)
                    _wait_for_fixture(page, name)
                    for profile in PROFILES:
                        record = _print_fixture(page, output, scope, name, path, profile)
                        record.update(source_revision=source_revision, browser=browser.version)
                        key = (name, profile[0])
                        if scope == "live":
                            live_content[key] = record["authored_text_sha256"]
                        elif live_content[key] != record["authored_text_sha256"]:
                            record["diagnostics"].append(
                                {
                                    "rule": "print.head-parity",
                                    "message": f"Live source and frozen export differ for {path}",
                                }
                            )
                        records.append(record)
                page.close()
        finally:
            browser.close()
    return records


def _wait_for_fixture(page: Page, name: str) -> None:
    if name != "directives":
        return
    # The API embed starts as a method and path. Its browser enhancement
    # adds the authored query, sometimes after load. Compare the same
    # reader state, not a hydrated preview against its fallback.
    preview = page.locator('.fura-request[data-operation-id="searchDocuments"] [data-preview]')
    expect(preview).to_have_text(DIRECTIVES_REQUEST, timeout=15_000)


def _print_fixture(
    page: Page,
    output: Path,
    scope: str,
    name: str,
    path: str,
    profile_options: tuple[str, str, bool, str],
) -> dict[str, Any]:
    profile, paper, background, theme = profile_options
    page.emulate_media(media="print", color_scheme="dark" if theme != "light" else "light")
    page.evaluate("theme => { document.documentElement.dataset.theme=theme; }", theme)
    page.evaluate(
        "gray => document.documentElement.classList.toggle('pdf-proof-grayscale', gray)",
        profile == "letter-grayscale",
    )
    # Hash authored content before the generated source footer adds its deployment URL.
    body = page.evaluate("""() => {
        const root = document.querySelector('#page-root article.prose') || document.querySelector('#page-content');
        return (root.querySelector('.docs-content') || root).innerText;
    }""")
    page.evaluate("dispatchEvent(new Event('beforeprint'))")
    evidence = page.evaluate("""() => {
        const root = document.querySelector('#page-root article.prose') || document.querySelector('#page-content');
        const notes = document.querySelector('[data-fura-print-notes]');
        const tables = Array.from(root.querySelectorAll('table'));
        const gutter = tables[0]?.querySelector('tbody td');
        const color = (e, prop) => getComputedStyle(e)[prop];
        const luminance = rgb => {
            const values = rgb.match(/[0-9.]+/g).slice(0, 3).map(x => {
                const channel = Number(x) / 255;
                return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
            });
            return 0.2126 * values[0] + 0.7152 * values[1] + 0.0722 * values[2];
        };
        const contrast = e => {
            const a = luminance(color(e, 'color'));
            const b = luminance(color(e, 'backgroundColor'));
            return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
        };
        const right = root.getBoundingClientRect().right;
        return {headings:[...root.querySelectorAll('h1,h2,h3')].filter(e=>e.checkVisibility()).map(e=>e.innerText.trim()).filter(Boolean),
          canonical:notes?.querySelector('a')?.href,title:notes?.querySelector('strong')?.textContent,
          sources:[...notes.querySelectorAll('ol a')].map(a=>a.href),
          tables:tables.length,overflow:tables.filter(e=>e.getBoundingClientRect().right>right+1 || e.scrollWidth>e.clientWidth+2).length,
          gutter: gutter && {ink: color(gutter, 'color'), fill: color(gutter, 'backgroundColor'), contrast: contrast(gutter)},
          paper:getComputedStyle(document.body).backgroundColor};
    }""")
    out_dir = output / "matrix" / scope / profile
    out_dir.mkdir(parents=True, exist_ok=True)
    pdf = out_dir / f"{name}.pdf"
    page.pdf(
        path=str(pdf),
        format=paper,
        print_background=background,
        tagged=True,
        outline=True,
    )
    record = inspect_pdf(
        pdf,
        raster_dir=out_dir / name,
        require_tagged=True,
        require_outline=True,
        require_annotations=True,
    )
    reader = PdfReader(pdf)
    pages = [p.extract_text() or "" for p in reader.pages]
    extracted = _compact(" ".join(pages)).lower()
    diagnostics = record["diagnostics"]

    def check(condition: bool, rule: str, detail: str) -> None:
        if not condition:
            diagnostics.append({"rule": rule, "message": detail})

    check(
        bool(evidence["headings"]),
        "print.content",
        "no authored headings in fixture",
    )
    heading_matches = [h for h in evidence["headings"] if _compact(h).lower() in extracted]
    check(
        len(heading_matches) == len(evidence["headings"]),
        "print.searchable",
        f"missing searchable headings: {set(evidence['headings']) - set(heading_matches)}",
    )
    check(
        urlsplit(evidence["canonical"]).path == path
        and _compact(evidence["canonical"]).lower() in extracted,
        "print.provenance",
        "missing canonical source in physical PDF",
    )
    check(
        evidence["canonical"] in record["annotation_urls"],
        "print.canonical-link",
        "printed canonical must be clickable",
    )
    check(
        evidence["paper"] in {"rgb(255, 255, 255)", "white"},
        "print.paper",
        str(evidence["paper"]),
    )
    check(
        not evidence["overflow"],
        "print.table-overflow",
        f"{evidence['overflow']} clipped tables",
    )
    if name == "operations":
        check(
            evidence["tables"] == 10,
            "print.table-count",
            str(evidence["tables"]),
        )
        gutter = evidence["gutter"] or {}
        check(
            gutter.get("contrast", 0) >= 4.5 and gutter.get("fill") != "rgba(0, 0, 0, 0)",
            "print.table-gutter",
            f"Expected a legible first column on paper, found {gutter}",
        )
    if name == "directives":
        check(
            _compact(DIRECTIVES_REQUEST).lower() in extracted,
            "print.directive-example",
            "missing the authored search query in the physical PDF",
        )
    if name == "long-code":
        for url in (
            "https://example.com/reference",
            "https://example.com/already-visible",
        ):
            check(
                extracted.count(url) == 1 and url in record["annotation_urls"],
                "print.unique-external",
                url,
            )
        check(
            "abcdefghijklmnopqrstuvwxyz0123456789_end" in extracted,
            "print.code",
            "missing end of long identifier",
        )
    check(
        page.locator("[data-fura-print-notes]").count() == 0
        and page.locator("html").get_attribute("data-theme") == theme,
        "print.lifecycle",
        "print DOM or theme did not recover",
    )
    content_hash = hashlib.sha256(" ".join(body.split()).encode()).hexdigest()
    w, h = [
        float(v)
        for v in (
            reader.pages[0].mediabox.width,
            reader.pages[0].mediabox.height,
        )
    ]
    expected = (612, 792) if paper == "Letter" else (595, 842)
    check(
        abs(expected[0] - w) < 2 and abs(expected[1] - h) < 2,
        "print.paper-size",
        str([w, h]),
    )
    record.update(
        head="browser",
        scope=scope,
        profile=profile,
        fixture=name,
        route=path,
        paper_points=[w, h],
        publication=evidence,
        authored_text_sha256=content_hash,
    )
    return record
