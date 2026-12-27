"""Explicit installed-wheel lane. Fetch only the pinned public inputs, never a branch tip."""

from __future__ import annotations

import io
import json
import os
import subprocess
import tarfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

import pytest
from playwright.sync_api import Browser, Page, Route, expect, sync_playwright

from furatena import __version__
from furatena.catalog.theme_audit import check_code_blocks
from scripts.reader_baselines import (
    DEFAULT,
    Pin,
    load,
    previous_snapshot_skip,
    record_skip,
    site_pack_bounds,
)
from scripts.reader_journey import verify_journey
from scripts.reader_upgrade import Publishers, compare_exports, digest, install, shard
from scripts.release import parse_semver
from scripts.rollout_candidate import migrate_site

MANIFEST = Path(os.environ.get("FURA_READER_MANIFEST", DEFAULT)).resolve()
SNAPSHOTS = load(MANIFEST)
SNAPSHOT = os.environ.get("FURA_READER_SNAPSHOT", "current")
SITES = SNAPSHOTS[SNAPSHOT]
PINS = {name: pin.revision for name, pin in SITES.items()}

# Archived consumers are available for explicit legacy checks only.
ARCHIVED = {"chirp-ui": "4a619ed736ebe88580ab0ceb902ad57564ec56cc"}
if os.environ.get("FURA_INCLUDE_ARCHIVED_READERS") == "1":
    PINS = {**PINS, **ARCHIVED}


@pytest.fixture(scope="session")
def installed(
    tmp_path_factory: pytest.TempPathFactory,
) -> Callable[[bytes | None, Pin | None], Publishers]:
    root = tmp_path_factory.mktemp("publisher")
    if source := os.environ.get("FURA_READER_WHEEL_DIR"):
        dist = Path(source).resolve()
    else:
        dist = root
        subprocess.run(["uv", "build", "--wheel", "--no-sources", "--out-dir", root], check=True)
    (wheel,) = dist.glob("furatena-*.whl")
    cache: dict[tuple[bytes | None, str | None, str | None], Publishers] = {}

    def environments(lock: bytes | None, pin: Pin | None) -> Publishers:
        key = (lock, pin.version if pin else None, pin.wheel_sha256 if pin else None)
        if key not in cache:
            cache[key] = install(root / str(len(cache)), lock, wheel, pin)
        return cache[key]

    return environments


def _source(name: str, root: Path) -> bytes:
    if local := os.environ.get("FURA_LIBRARY_REPOS"):
        repo = Path(local).resolve() / name
        assert (repo / ".git").exists(), f"Missing pinned checkout for {name}"
    else:
        repo = root / "repo"
        subprocess.run(["git", "init", "--bare", repo], check=True)
        subprocess.run(
            [
                "git",
                "fetch",
                "--no-tags",
                "--depth=1",
                f"https://github.com/lbliii/{name}.git",
                PINS[name],
            ],
            cwd=repo,
            check=True,
        )
    return subprocess.check_output(
        ["git", "archive", PINS[name], "site", "src", "pyproject.toml"], cwd=repo
    )


def _build_args(released_version: str | None) -> list[str]:
    """Furatena 0.7 replaced export --fresh with build --full."""
    if released_version and tuple(map(int, released_version.split("."))) < (0, 7, 0):
        return ["export", "--fresh"]
    return ["build", "--full"]


def _export(name: str, root: Path, archive: bytes, python: Path, *, released: bool = False) -> Path:
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(root, filter="data")
    site = root / "site"
    if not released:
        # The rollout candidate is the deployed site after the target version's
        # configuration migrations, the same rewrite the library rollout commits.
        migrate_site(python, site)
    public = root / "output/public"
    command = [
        python,
        "-I",
        "-c",
        "import furatena,sys,pathlib; from furatena.cli.main import main; "
        "assert pathlib.Path(furatena.__file__).resolve().is_relative_to(sys.prefix); "
        "raise SystemExit(main())",
        "--app-root",
        str(site),
        *_build_args(SITES[name].version if released else None),
        "--base-path",
        f"/{name}",
        "--base-url",
        f"https://lbliii.github.io/{name}",
    ]
    if name in {"kida", "patitas"}:
        command.append("--release-feed")
    subprocess.run(
        command,
        check=True,
        cwd=root,
        env={**os.environ, "FURA_OUTPUT_ROOT": str(public.parent)},
    )
    return public


def _serve(page: Page, public: Path, name: str) -> None:
    def handle(route: Route) -> None:
        url = urlsplit(route.request.url)
        prefix = f"/{name}/"
        if url.netloc != "reader.test" or not url.path.startswith(prefix):
            route.abort()
            return
        path = public / unquote(url.path.removeprefix(prefix))
        if path.is_dir():
            path /= "index.html"
        if not path.resolve().is_relative_to(public.resolve()):
            route.abort()
        elif path.is_file():
            route.fulfill(path=path)
        elif route.request.resource_type == "document" and (public / "404.html").is_file():
            route.fulfill(status=404, path=public / "404.html")
        else:
            route.fulfill(status=404, body="")

    page.route("**/*", handle)


def title_size(width: int, *, deployed_version: str | None) -> int:
    """Use the Pages publisher pin for live sites, even when main still has the same version."""
    if deployed_version is not None:
        release = parse_semver(deployed_version)
        if release < (0, 8, 5):
            return {1440: 54, 1024: 43, 390: 35, 320: 35}[width]
        if release <= (0, 8, 6):
            return {1440: 46, 1024: 36, 390: 32, 320: 32}[width]
    return {1440: 34, 1024: 34, 390: 29, 320: 29}[width]


def _measure(
    page: Page,
    width: int,
    *,
    require_backlinks: bool,
    python_index: bool,
    baseline: bool,
    view: dict[str, Any],
    image: Path | None,
    deployed_version: str | None,
) -> None:
    trigger = page.locator('[data-fura-part="page-actions-trigger"]')
    menu = page.locator('[data-fura-part="page-actions-menu"]')
    if baseline:
        trigger = page.locator(".chirp-theme-page-actions__trigger")
        menu = page.locator(".chirp-theme-page-actions__menu")
    else:
        check_code_blocks(page)
    trigger.press("Enter")
    expect(menu).to_be_visible()
    values = page.evaluate(
        """baseline => {
        const part = id => document.querySelector('[data-fura-part="'+id+'"]');
        const rect = el => el.getBoundingClientRect();
        const article = rect(document.querySelector('.docs-content'));
        const title = baseline ? document.querySelector('#main h1') : part('article-title');
        const heading = rect(title);
        const menu = baseline ? document.querySelector('.chirp-theme-page-actions__menu') : part('page-actions-menu');
        const bounds = rect(menu);
        const links = [...document.querySelectorAll(baseline ? '.docs-footer a' : '[data-fura-part="backlinks"] a')];
        const ref = document.body.appendChild(document.createElement('div'));
        ref.style.cssText = 'color:var(--accent);background:var(--paper)';
        const accent = getComputedStyle(ref).color, paper = getComputedStyle(ref).backgroundColor;
        ref.style.color = 'var(--ink)';
        const ink = getComputedStyle(ref).color;
        ref.remove();
        return {
            title: title.textContent.trim(), fragment: title.id,
            width: Math.round(article.width),
            titleSize: Math.round(parseFloat(getComputedStyle(title).fontSize)),
            aligned: Math.abs(article.left-heading.left)<1 && Math.abs(article.width-heading.width)<1,
            metadataAligned: !baseline && (() => {
                const header = part('article-header');
                const info = header.querySelector('.fura-hero__metadata');
                if (info?.offsetWidth && Math.abs(article.left - rect(info).left) >= 1) return false;
                const details = menu.querySelector('[data-reader-byline]');
                if (!details) return !!info?.offsetWidth;
                const box = rect(details);
                return box.width > 0 && box.left >= bounds.left && box.right <= bounds.right;
            })(),
            overflow: document.documentElement.scrollWidth-innerWidth,
            menu: getComputedStyle(menu).backgroundColor, paper,
            label: getComputedStyle(menu.querySelector('button')).color, ink,
            bounded: bounds.left>=-0.1 && bounds.right<=innerWidth+.1 && bounds.top>=-.1 &&
                bounds.bottom<=innerHeight+.1 && bounds.height>0,
            links: links.map(a => getComputedStyle(a).color), accent,
        };
    }""",
        baseline,
    )
    phase = "released" if baseline else "candidate"
    view[phase] = values
    if image:
        page.screenshot(path=image, animations="disabled")
    if baseline:
        page.keyboard.press("Escape")
        expect(menu).to_be_hidden()
        return
    if "released" in view:
        old = view["released"]
        view["changed"] = [key for key in values if old[key] != values[key]]
        assert values["title"] == old["title"]
        assert values["fragment"] == old["fragment"]
        assert len(values["links"]) == len(old["links"])
    # Generated directories use the wider symbol browser, without a byline.
    if python_index:
        # Vanilla uses a fluid rail (19.5vw). Independent skins retain the
        # shared 208px sidebar. Both indexes fill the remaining column.
        vanilla = page.locator('meta[name="furatena:presentation-skin"][content^="vanilla@"]')
        expected_width = {1440: 1066 if vanilla.count() else 1138, 390: 374}[width]
    else:
        expected_width = {1440: 690, 1024: 725, 390: 351, 320: 288}[width]
        assert values["metadataAligned"], values
    assert values["width"] == pytest.approx(expected_width, abs=1)
    expected_size = title_size(width, deployed_version=deployed_version)
    assert values["titleSize"] == expected_size, (
        f"{page.url} at {width}px ({deployed_version or 'candidate'}): "
        f"expected {expected_size}px title, got {values['titleSize']}px"
    )
    assert values["aligned"] and values["overflow"] == 0, values
    assert values["bounded"] and values["menu"] == values["paper"], values
    assert values["paper"] != "rgba(0, 0, 0, 0)"
    assert values["label"] == values["ink"] != values["paper"], values
    if require_backlinks:
        assert values["links"], "The selected documentation page must exercise Linked from"
    assert all(color == values["accent"] for color in values["links"]), values
    page.keyboard.press("Escape")
    expect(menu).to_be_hidden()
    expect(trigger).to_be_focused()


@dataclass
class Library:
    name: str
    released: Path | None
    candidate: Path
    report: Path
    provenance: dict[str, str]


@pytest.fixture(
    scope="module", params=shard(tuple(PINS), os.environ.get("FURA_READER_SHARD", "1/1"))
)
def library(
    request: pytest.FixtureRequest,
    tmp_path_factory: pytest.TempPathFactory,
    installed: Callable[[bytes | None, Pin | None], Publishers],
) -> Library:
    name = str(request.param)
    root = tmp_path_factory.mktemp(name)
    archive = _source(name, root)
    lock = None
    if name not in ARCHIVED:
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            stream = tar.extractfile("site/publisher.txt")
            assert stream is not None
            lock = stream.read()
        if digest(lock) != SITES[name].lock_sha256:
            raise ValueError(f"{name}: site/publisher.txt does not match {PINS[name]}")
    report = Path(os.environ.get("FURA_READER_REPORT_DIR", root / "reports")) / name
    if reason := previous_snapshot_skip(SNAPSHOT, name, site_pack_bounds(archive), __version__):
        record_skip(reason, report)
        pytest.skip(reason)
    publishers = installed(lock, SITES.get(name))
    released = None
    if publishers.released:
        released = _export(name, root / "released", archive, publishers.released, released=True)
    candidate = _export(name, root / "candidate", archive, publishers.candidate)
    report.mkdir(parents=True, exist_ok=True)
    provenance = dict(
        publishers.provenance,
        snapshot=SNAPSHOT,
        library=name,
        revision=PINS[name],
        source_sha256=digest(archive),
    )
    return Library(name, released, candidate, report, provenance)


def test_upgrade(library: Library) -> None:
    if library.name in ARCHIVED:
        return
    assert library.released is not None
    result: dict[str, Any] = {**library.provenance, "passed": False}
    try:
        result["compared"] = compare_exports(
            library.released, library.candidate, version=library.provenance["released"]
        )
        result["passed"] = True
    finally:
        (library.report / "exports.json").write_text(json.dumps(result, indent=2))


@pytest.mark.parametrize("engine", os.environ.get("FURA_READER_BROWSERS", "chromium").split(","))
def test_migrated_reader(library: Library, engine: str) -> None:
    with sync_playwright() as playwright:
        browser = getattr(playwright, engine).launch(timeout=20000)
        report: dict[str, Any] = {
            **library.provenance,
            "engine": engine,
            "version": browser.version,
            "views": {},
            "passed": False,
        }
        try:
            if library.released:
                _check_site(library, library.released, browser, report, baseline=True)
            _check_site(library, library.candidate, browser, report, baseline=False)
            # The original historical replay predates Zoomies adopting Vanilla.
            if (
                library.name not in ARCHIVED
                and SNAPSHOT == "current"
                and DEFAULT.with_name("reader-baselines-legacy.json") != MANIFEST
            ):
                verify_journey(
                    library.name,
                    browser,
                    f"https://reader.test/{library.name}/",
                    library.report,
                    report,
                    serve=lambda page: _serve(page, library.candidate, library.name),
                )
            report["passed"] = True
        finally:
            (library.report / f"{engine}.json").write_text(json.dumps(report, indent=2))
            browser.close()


def _check_homepage(page: Page, name: str) -> None:
    """Exercise the Plume Motion controls shipped by the updated presentation packs."""
    response = page.goto(f"https://reader.test/{name}/")
    assert response and response.ok
    if name == "milo-cli":
        page.locator(".dial").press("ArrowRight")
        expect(page.locator("#signal")).to_contain_text("HELLO, ADA!")
        timeline = ".rack"
    else:
        page.locator("#elapsed").fill("500")
        page.locator('[data-mode="buffer"]').click()
        expect(page.locator("#first span")).to_have_text("waiting")
        page.locator('[data-mode="stream"]').click()
        expect(page.locator("#first span")).to_have_text("0.00 s")
        timeline = "[data-plume-timeline]"
    page.wait_for_function(
        "selector => !!window.PlumeMotion?.getTimeline(document.querySelector(selector))",
        arg=timeline,
    )


BACKLINK_SLUGS = ("docs", "docs/get-started", "docs/get-started/installation")


def _backlink_route(pages: list[dict[str, Any]]) -> str:
    """Choose a real backlink fixture from the released graph, shared by both runs."""
    linked = {page["slug"] for page in pages if page.get("backlinks")}
    for slug in BACKLINK_SLUGS:
        if slug in linked:
            return slug + "/"
    raise AssertionError("Expected a documentation entry point with incoming links.")


def _check_site(
    library: Library, public: Path, browser: Browser, report: dict[str, Any], *, baseline: bool
) -> None:
    name = library.name
    routes = ["docs/", "docs/get-started/"]
    catalog = json.loads(((library.released or public) / "catalog.json").read_bytes())
    backlink_route = _backlink_route(catalog["pages"])
    if backlink_route not in routes:
        routes.append(backlink_route)
    generated_index = False
    if name != "zoomies":
        routes.append("api/")
        generated_index = any(
            entry["slug"] == "api" and entry["source_path"] == "autodoc:python:index"
            for entry in catalog["pages"]
        )
    page = browser.new_page(reduced_motion="reduce", service_workers="block")
    page.set_default_timeout(8000)
    page.add_init_script("""document.addEventListener('DOMContentLoaded', () => {
        const style = document.createElement('style');
        style.textContent = '*,*::before,*::after {transition:none!important;animation:none!important}';
        document.head.append(style);
    })""")
    _serve(page, public, name)
    try:
        motion = name in {"milo-cli", "pounce"}
        if motion:
            _check_homepage(page, name)
        for slug in routes:
            response = page.goto(f"https://reader.test/{name}/{slug}")
            assert response and response.ok, slug
            if motion:
                expect(
                    page.locator('script[src*="/plume-motion.js"], link[href*="/plume-motion.css"]')
                ).to_have_count(0)
            python_index = slug == "api/" and generated_index
            if not baseline:
                expect(page.locator('[data-fura-part="article-title"]')).to_be_visible()
                if python_index:
                    expect(
                        page.locator('[data-reference-layout="python"] .fura-jump input')
                    ).to_be_visible()
            titles = page.locator("#main h1:visible").all_inner_texts()
            if baseline and len(titles) == 2:
                # Older section indexes rendered both the authored heading
                # and the catalog label. Verify both against the released
                # source. The candidate must retain only the authored heading.
                entry = next(p for p in catalog["pages"] if p["slug"] == slug.rstrip("/"))
                first = entry["toc"][0]
                assert first["depth"] == 1 and first["text"] != entry["title"]
                assert titles == [first["text"], entry["title"]]
                assert page.locator('[data-chirp-theme-surface="doc-list"]').count() == 1
            else:
                assert len(titles) == 1, (slug, titles)
            # Check the live backlink component at every breakpoint, even
            # when a library moved all incoming links off the Docs index.
            widths = [1440, 1024, 390, 320] if slug in {"docs/", backlink_route} else [1440, 390]
            for width in widths:
                page.set_viewport_size({"width": width, "height": 900 if width > 400 else 740})
                for scheme in ("light", "dark"):
                    page.emulate_media(color_scheme=scheme)
                    page.evaluate("document.fonts.ready")
                    page.evaluate(
                        "new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))"
                    )
                    try:
                        key = f"{slug} {width} {scheme}"
                        view = report["views"].setdefault(key, {})
                        image = None
                        if slug == "docs/" and width in (390, 1440):
                            phase = "released" if baseline else "candidate"
                            image = (
                                library.report / f"{report['engine']}-{width}-{scheme}-{phase}.png"
                            )
                        _measure(
                            page,
                            width,
                            require_backlinks=slug == backlink_route,
                            python_index=python_index,
                            baseline=baseline,
                            deployed_version=None,
                            view=view,
                            image=image,
                        )
                    except (AssertionError, ValueError) as exc:
                        raise AssertionError(
                            f"{name}/{slug} at {width}px in system {scheme}: {exc}"
                        ) from exc
    finally:
        page.close()
