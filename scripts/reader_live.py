"""Check a deployed library against the exact Pages archive and the shared reader contract."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import tarfile
import time
import zipfile
from pathlib import Path
from typing import Any

from playwright.sync_api import Browser, expect, sync_playwright

from furatena.catalog.theme_audit import _reader, _scenes, check_code_blocks
from furatena.settings import GitHubActions, Settings
from scripts.migrated_readers import BACKLINK_SLUGS, _backlink_route, _measure
from scripts.reader_baselines import LIBRARIES, fetch
from scripts.reader_journey import verify_journey
from scripts.reader_rollout import summary

SCENES = {
    "chirp": "fura-edition",
    "kida": "fura-fit",
    "milo-cli": "milo-console",
    "patitas": "fura-fold",
    "pounce": "pounce-trace",
    "rosettes": "fura-press",
}


def expected_files(name: str, archive: Path) -> tuple[dict[str, str], str]:
    """Read only regular files in the deployment. Never extract downstream archives."""
    routes = ["", "docs/", "docs/get-started/"]
    if name != "zoomies":
        routes.append("api/")
    paths = {route + "index.html": route for route in routes}
    for asset in (
        "404.html",
        "docs-theme/generated/theme-preset.css",
        "docs-theme/local/js/fura-static-search.js",
    ):
        paths[asset] = asset
    if name == "zoomies":
        paths["docs-theme/local/styles.css"] = "docs-theme/local/styles.css"
    manifest = "docs-assets/manifest.json"
    # The catalog can appear after its pages in the streaming archive.
    candidates = {slug + "/index.html" for slug in BACKLINK_SLUGS}
    files: dict[str, bytes] = {}
    with (
        zipfile.ZipFile(archive) as outer,
        outer.open("artifact.tar") as stream,
        tarfile.open(fileobj=stream, mode="r|") as tar,
    ):
        for member in tar:
            key = member.name.removeprefix("./")
            if re.fullmatch(r"docs-presentation/[a-z0-9-]+/styles/product\.css", key):
                paths[key] = key
            if (
                key not in paths
                and key not in candidates
                and key not in {manifest, "catalog.json"}
                and not re.fullmatch(r"docs-assets/theme\.[a-f0-9]+\.css", key)
            ):
                continue
            if key in files or not member.isfile() or member.size > 32_000_000:
                raise ValueError(f"{name}: invalid Pages member {key}")
            content = tar.extractfile(member)
            if content is None:
                raise ValueError(f"{name}: missing {key}")
            files[key] = content.read()
    backlink_route = _backlink_route(json.loads(files["catalog.json"])["pages"])
    if backlink_route not in routes:
        routes.append(backlink_route)
        paths[backlink_route + "index.html"] = backlink_route
    theme = "docs-assets/" + json.loads(files[manifest])["theme_css"]
    if not re.fullmatch(r"docs-assets/theme\.[a-f0-9]+\.css", theme):
        raise ValueError(f"{name}: invalid theme path")
    if any(
        theme.encode() not in files[key]
        for key, route in paths.items()
        if route in routes and route
    ):
        raise ValueError(f"{name}: unexpected reader stylesheet")
    paths[theme] = theme
    digests = {route: hashlib.sha256(files[key]).hexdigest() for key, route in paths.items()}
    return digests, backlink_route


def wait_for_pages(base: str, expected: dict[str, str]) -> None:
    for attempt in range(10):
        try:
            stale = [
                path
                for path, sha in expected.items()
                if hashlib.sha256(fetch(base + path)).hexdigest() != sha
            ]
        except OSError, TimeoutError:
            if attempt == 9:
                raise
        else:
            if not stale:
                return
            if attempt == 9:
                raise ValueError(f"{base}: content differs from deployed artifact at {stale}")
        time.sleep(15)


def exercise(browser: Browser, name: str, base: str, out: Path, report: dict[str, Any]) -> None:
    errors: list[str] = []
    page = browser.new_page(reduced_motion="reduce", viewport={"width": 1440, "height": 865})
    page.set_default_timeout(12000)
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on(
        "response",
        lambda r: (
            errors.append(f"{r.status} {r.url}")
            if r.status >= 400
            and r.request.resource_type in {"document", "script", "stylesheet", "font"}
            else None
        ),
    )
    try:
        for path in report["files"]:
            if path.endswith((".css", ".js", ".html")):
                continue
            url = base + path
            response = page.goto(url, timeout=40000)
            if (
                not response
                or not response.ok
                or page.url != url
                or hashlib.sha256(response.body()).hexdigest() != report["files"][path]
            ):
                raise ValueError(f"{url}: browser did not receive the deployed page")
            page.evaluate("document.fonts.ready")
            if not path:
                check_code_blocks(page)
                if name != "zoomies":
                    _scenes(page, 2880, expected=SCENES[name])
                page.emulate_media(reduced_motion="reduce")
                continue
            expect(page.locator('link[rel="canonical"]')).to_have_attribute("href", url)
            expect(page.locator("#main h1:visible")).to_have_count(1)
            expect(page.locator('[data-fura-part="article-title"]')).to_be_visible()
            if path == "api/":
                if page.locator('[data-reference-layout="python"]').count():
                    expect(page.locator(".fura-jump input")).to_be_visible()
                continue
            page.add_style_tag(
                content="*,*::before,*::after{transition:none!important;animation:none!important}"
            )
            for width in (1440, 390):
                page.set_viewport_size({"width": width, "height": 900 if width == 1440 else 740})
                for mode in ("light", "dark"):
                    page.emulate_media(color_scheme=mode)
                    page.evaluate("document.fonts.ready")
                    page.evaluate(
                        "new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))"
                    )
                    _measure(
                        page,
                        width,
                        require_backlinks=path == report["backlink_route"],
                        python_index=False,
                        baseline=False,
                        deployed_version=report["version"],
                        view=report["views"].setdefault(f"{path} {width} {mode}", {}),
                        image=out / f"{width}-{mode}.png" if path == "docs/" else None,
                    )
            if path == "docs/get-started/":
                _reader(page)
        if errors:
            raise ValueError(f"{name}: browser errors {errors[:4]}")
    except Exception:
        page.screenshot(path=out / "failure.png")
        raise
    finally:
        page.close()


def verify(name: str, out: Path) -> None:
    report = json.loads((out / "deployment.json").read_bytes())
    if report["library"] != name:
        raise ValueError("Mismatched deployment")
    base = f"https://lbliii.github.io/{name}/"
    report.update(passed=False, url=base, views={})
    try:
        report["files"], report["backlink_route"] = expected_files(name, out / "pages.zip")
        wait_for_pages(base, report["files"])
        with sync_playwright() as pw:
            for engine in (pw.chromium, pw.webkit):
                browser = engine.launch()
                try:
                    report[engine.name] = browser.version
                    verify_journey(name, browser, base, out, report, files=report["files"])
                    if engine.name == "chromium":
                        exercise(browser, name, base, out, report)
                finally:
                    browser.close()
        report["passed"] = True
    finally:
        (out / "verification.json").write_text(json.dumps(report, indent=2) + "\n")


def check_all(inputs: Path, mode: str, version: str, github: GitHubActions) -> None:
    errors: list[Exception] = []
    for name in LIBRARIES:
        out = inputs / f"pages-input-{name}"
        try:
            if not (out / "deployment.json").is_file():
                if mode == "draft":
                    summary(
                        f"**{name}** awaiting deployment. No live check claimed.",
                        github.step_summary,
                    )
                    continue
                raise ValueError(f"{name}: missing deployment evidence")
            record = json.loads((out / "deployment.json").read_bytes())
            if record["version"] != version or record["library"] != name:
                raise ValueError("Unexpected release or site")
            if record.get("baseline_only") and github.scheduled:
                summary(
                    f"**{name}** deployment unchanged outside the live check window. Verified pins and CI only.",
                    github.step_summary,
                )
                continue
            verify(name, out)
            summary(
                f"**[{name}](https://lbliii.github.io/{name}/docs/)** verified {version} with [Pages]({record['run']}).",
                github.step_summary,
            )
        except Exception as exc:
            summary(
                f"**{name}** live verification failed. See the job log and saved comparisons.",
                github.step_summary,
            )
            exc.add_note(name)
            errors.append(exc)
    if errors:
        raise ExceptionGroup("Deployed library checks failed", errors)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--mode", choices=("merge", "verify", "draft"), required=True)
    parser.add_argument("--version", required=True)
    args = parser.parse_args()
    check_all(args.inputs, args.mode, args.version, Settings.load().github)
