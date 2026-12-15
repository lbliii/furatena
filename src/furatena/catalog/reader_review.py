"""Compare an installed Docs fixture to the same guide rendered by a selected site."""

from __future__ import annotations

import base64
import hashlib
from html import escape
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from furatena.catalog.presentation_pack import PresentationRecord
from furatena.catalog.reader_contract import reader_contract

_REPAIRS = {
    "link": "Use --accent for Linked from.",
    "menu": "Use an opaque --paper surface for Actions.",
    "label": "Use --ink on the menu surface.",
    "outline": "Keep the keyboard focus indicator visible on Actions.",
    "focus": "Return focus to the Actions trigger on Escape.",
    "bounded": "Keep the open Actions menu inside the viewport.",
    "width": "Remove local grid overrides or select a structural skin.",
    "titleSize": "Restore the Docs title scale or select a structural skin.",
    "titleHeight": "Check the heading font, line height and wrapping.",
    "aligned": "Align the article title with its reading column.",
    "fragment": "Preserve the source heading ID on the article title.",
    "titleCount": "Render the matching title once in the article header.",
    "overflow": "Keep horizontal scrolling inside the overflowing block.",
}


# Read actual component styles, including popovers in the top layer. Reading a
# custom property alone misses later declarations and unresolved color aliases.
_MEASURE = """() => {
  const part = name => document.querySelector('[data-fura-part="'+name+'"]');
  const rect = el => el.getBoundingClientRect();
  const style = el => getComputedStyle(el);
  const title = part('article-title'), header = part('article-header');
  const content = document.querySelector('.docs-content');
  const menu = part('page-actions-menu'), footer = part('backlinks');
  const link = footer.querySelector('a'), item = menu.querySelector('button');
  const probe = document.body.appendChild(document.createElement('div'));
  probe.style.cssText='color:var(--accent);background:var(--paper)';
  const accent = style(probe).color, paper = style(probe).backgroundColor;
  probe.style.color = 'var(--ink)';
  const ink = style(probe).color;
  probe.remove();
  const box = rect(menu);
  return {
    width: Math.round(rect(content).width),
    aligned: Math.abs(rect(title).left-rect(content).left)<1 &&
      Math.abs(rect(header).width-rect(content).width)<1,
    titleSize: parseFloat(style(title).fontSize),
    titleHeight: Math.round(rect(title).height),
    titleCount: document.querySelectorAll('#main h1').length,
    fragment: title.id,
    overflow: document.documentElement.scrollWidth > innerWidth,
    bounded: box.width>0 && box.height>0 && box.top>=-.1 && box.left>=-.1 &&
      box.right<=innerWidth+.1 && box.bottom<=innerHeight+.1,
    accent, paper, ink, link: style(link).color, menu: style(menu).backgroundColor,
    label: style(item).color,
  };
}"""


def _capture(browser: Any, root: Path, width: int, mode: str) -> tuple[dict[str, Any], str]:
    root = root.resolve()
    page = browser.new_page(
        viewport={"width": width, "height": 844 if width < 500 else 960},
        reduced_motion="reduce",
        color_scheme="light" if mode in ("light", "oled") else "dark",
        service_workers="block",
    )
    page.set_default_timeout(4000)

    def serve(route: Any) -> None:
        url = urlsplit(route.request.url)
        path = (root / unquote(url.path).lstrip("/")).resolve()
        if url.netloc != "fixture.test" or not path.is_relative_to(root) or not path.is_file():
            route.abort()
            return
        route.fulfill(
            path=path,
            headers={
                "Content-Security-Policy": "default-src 'none'; style-src 'self' 'unsafe-inline'; font-src 'self' data:; img-src 'self' data:"
            },
        )

    try:
        page.route("**/*", serve)
        page.goto("https://fixture.test/reader-check/index.html")
        page.add_style_tag(
            content="*,*::before,*::after{transition:none!important;animation:none!important}"
        )
        page.evaluate(
            "mode=>document.documentElement.dataset.theme=mode",
            "oled" if mode == "oled" else "system",
        )
        page.evaluate("document.fonts.ready")
        parts = [
            name
            for key, part in reader_contract()["parts"].items()
            for name in (key, *part["children"])
        ]
        missing = [
            part for part in parts if page.locator(f'[data-fura-part="{part}"]').count() != 1
        ]
        if missing:
            raise ValueError(
                "Restore the guide's unique data-fura-part hooks for " + ", ".join(missing)
            )
        trigger = page.locator('[data-fura-part="page-actions-trigger"]')
        trigger.press("Enter")
        menu = page.locator('[data-fura-part="page-actions-menu"]')
        menu.wait_for(state="visible")
        measured = page.evaluate(_MEASURE)
        image = base64.b64encode(page.screenshot(animations="disabled")).decode("ascii")
        page.keyboard.press("Escape")
        menu.wait_for(state="hidden")
        measured["focus"] = trigger.evaluate("el=>el===document.activeElement")
        measured["outline"] = trigger.evaluate("""el => {
          const style = getComputedStyle(el);
          return style.outlineStyle !== 'none' && parseFloat(style.outlineWidth) > 0;
        }""")
        return measured, image
    finally:
        page.close()


def _rgb(code: str) -> str:
    return "rgb(" + ", ".join(map(str, bytes.fromhex(code[1:]))) + ")"


def _expectations(
    record: PresentationRecord, reference: dict[str, Any], actual: dict[str, Any], mode: str
) -> dict[str, Any]:
    expected = {
        "titleCount": 1,
        "fragment": "reader-check",
        "overflow": False,
        "bounded": True,
        "focus": True,
        "outline": True,
        "link": actual["accent"],
        "menu": actual["paper"],
        "label": actual["ink"],
    }
    if record.skin is None or record.skin.id == "vanilla":
        expected.update(aligned=True, width=reference["width"], titleSize=reference["titleSize"])
    if variant := record.variant:
        colors = variant.describe()["colors"][mode]
        expected.update(
            accent=_rgb(colors["accent"]), paper=_rgb(colors["canvas"]), ink=_rgb(colors["ink"])
        )
        if variant.source != "brand" and record.skin and record.skin.id == "vanilla":
            expected["titleHeight"] = reference["titleHeight"]
    return expected


def review_reader(
    reference: Path, candidate: Path, record: PresentationRecord
) -> tuple[dict[str, Any], str]:
    """Capture isolated synthetic guides. Never execute site scripts or load remote assets."""
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError as exc:
        raise ValueError("Install Playwright and Chromium to run the site reader review.") from exc
    findings = []
    captures = []
    sections = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            version = browser.version
            try:
                for width in (390, 1024, 1440):
                    for mode in ("light", "dark", "oled"):
                        before, left = _capture(browser, reference, width, mode)
                        after, right = _capture(browser, candidate, width, mode)
                        expected = _expectations(record, before, after, mode)
                        errors = []
                        for field, value in expected.items():
                            if after[field] != value:
                                repair = _REPAIRS.get(
                                    field, "Check the selected palette and later CSS overrides."
                                )
                                findings.append(
                                    {
                                        "width": width,
                                        "mode": mode,
                                        "field": field,
                                        "repair": repair,
                                        "expected": value,
                                        "observed": after[field],
                                    }
                                )
                                errors.append(
                                    f"{field} expected {value}, observed {after[field]}. {repair}"
                                )
                        captures.append(
                            {"width": width, "mode": mode, "reference": before, "candidate": after}
                        )
                        status = escape(" · ".join(errors) or "Checks pass")
                        detail = escape(
                            f"Article {after['width']}px · Heading {after['titleSize']}px · Linked from {after['link']} · Actions {after['menu']}"
                        )
                        sections.append(
                            f'<section class="{"fail" if errors else "pass"}"><h2>{width}px · {mode}</h2><p>{status}</p><small>{detail}</small><div>'
                            f'<figure><figcaption>Docs baseline</figcaption><img alt="Docs guide" src="data:image/png;base64,{left}"></figure>'
                            f'<figure><figcaption>Site</figcaption><img alt="Site guide" src="data:image/png;base64,{right}"></figure></div></section>'
                        )
            finally:
                browser.close()
    except Error as exc:
        raise ValueError(
            "Reader review incomplete. Check Chromium and the guide's Actions control. "
            + str(exc).splitlines()[0]
        ) from exc
    html = (
        """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Reader review</title><style>body{font:16px system-ui;margin:3vw;background:#f6f7f5;color:#162c25}
div{display:flex;gap:2vw;margin-top:1.4em}figure{margin:0;width:46%}img{width:100%;max-width:100%;margin:1em 0}
.pass p{color:#006047}.fail p{color:#9d300b}small{font-variant-numeric:tabular-nums}
@media(max-width:660px){div{display:block}figure{width:100%}}
section{border-top:1px solid #ccc;margin-top:2em}figcaption{font-weight:bold}</style>
<h1>Reader review</h1><p>Same guide, viewport and appearance. Actions is open in both readers.</p>"""
        + "".join(sorted(sections, key=lambda section: 'class="pass"' in section))
        + "</html>"
    )

    def styles_digest(root: Path) -> str:
        digest = hashlib.sha256()
        for path in sorted(root.rglob("*.css")):
            digest.update(path.relative_to(root).as_posix().encode() + b"\0")
            digest.update(hashlib.sha256(path.read_bytes()).digest())
        return digest.hexdigest()

    report = {
        "styles": {"reference": styles_digest(reference), "candidate": styles_digest(candidate)},
        "schema_version": 1,
        "ok": not findings,
        "chromium": version,
        "presentation": record.to_dict(),
        "captures": captures,
        "findings": findings,
        "evidence_sha256": hashlib.sha256(html.encode()).hexdigest(),
    }
    return report, html


def same_review(saved: str, current: str) -> bool:
    """Allow only isolated Chromium raster rounding. Always compare all measurements."""
    import io
    import re

    from PIL import Image, ImageChops

    if saved == current:
        return True
    images = re.compile(r"data:image/png;base64,([A-Za-z0-9+/=]+)")
    if images.sub("", saved) != images.sub("", current):
        return False
    old, new = images.findall(saved), images.findall(current)
    if len(old) != len(new):
        return False
    for a, b in zip(old, new, strict=True):
        if a == b:
            continue
        try:
            with (
                Image.open(io.BytesIO(base64.b64decode(a, validate=True))) as left,
                Image.open(io.BytesIO(base64.b64decode(b, validate=True))) as right,
            ):
                if left.size != right.size or left.mode != right.mode or left.format != "PNG":
                    return False
                diff = ImageChops.difference(left, right)
                # Chromium composites a rounded focus outline with slightly
                # different coverage at the corners. CSS and computed values
                # must still match exactly in the accompanying JSON report.
                channels = diff.split()
                delta = channels[0]
                for channel in channels[1:]:
                    delta = ImageChops.lighter(delta, channel)
                histogram = delta.histogram()
                if sum(histogram[1:]) > 64 or any(histogram[49:]):
                    return False
        except OSError, ValueError, Image.DecompressionBombError:
            return False
    return True
