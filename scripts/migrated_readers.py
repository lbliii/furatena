"""Explicit installed-wheel lane. Fetch only the pinned public inputs, never a branch tip."""

from __future__ import annotations

import io
import os
import subprocess
import sys
import tarfile
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest
from playwright.sync_api import Browser, Page, Route, expect, sync_playwright

PINS = {
    "chirp": "4b0537b38ecb90d9f64bdc1bfc10607cdc4066fe",
    "kida": "89a1fa2fdcca8c2d7769ca6a514e22e2b60084fa",
    "milo-cli": "d3f4988e3f326563bb9707f6a1aaca440f2577a0",
    "patitas": "28bfd000844d94c2adf7f719b92762064d6546cb",
    "pounce": "36e0e9288465c2664aa1c124c47f7fb609a2b6d2",
    "rosettes": "6ca57050c9175604b5bcecdc1560b291a9dd89e2",
    "zoomies": "dfa4986b93107bc27e12b53de91f230d5068ec4b",
}

# Archived consumers are available for explicit legacy checks only.
ARCHIVED = {"chirp-ui": "4a619ed736ebe88580ab0ceb902ad57564ec56cc"}
if os.environ.get("FURA_INCLUDE_ARCHIVED_READERS") == "1":
    PINS = {**PINS, **ARCHIVED}


@pytest.fixture(scope="session")
def installed(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("publisher")
    if source := os.environ.get("FURA_READER_WHEEL_DIR"):
        dist = Path(source).resolve()
    else:
        dist = root
        subprocess.run(["uv", "build", "--wheel", "--no-sources", "--out-dir", root], check=True)
    (wheel,) = dist.glob("furatena-*.whl")
    target = root / "installed"
    subprocess.run(["uv", "pip", "install", "--no-deps", "--target", target, wheel], check=True)
    assert (target / "furatena/catalog/schemas/reader-contract.json").is_file()
    return target


def _export(name: str, root: Path, installed: Path) -> Path:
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
    archive = subprocess.check_output(
        ["git", "archive", PINS[name], "site", "src", "pyproject.toml"], cwd=repo
    )
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(root, filter="data")
    site = root / "site"
    if name not in ARCHIVED:
        assert (site / "publisher.txt").is_file()
    public = root / "output/public"
    command = [
        sys.executable,
        "-P",
        "-c",
        "import furatena,os,pathlib; from furatena.cli.main import main; "
        "assert pathlib.Path(furatena.__file__).is_relative_to(os.environ['PYTHONPATH']); "
        "raise SystemExit(main())",
        "--app-root",
        str(site),
        "export",
        "--fresh",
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
        env={**os.environ, "PYTHONPATH": str(installed), "FURA_OUTPUT_ROOT": str(public.parent)},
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
        if not path.resolve().is_relative_to(public.resolve()) or not path.is_file():
            route.fulfill(status=404, body="")
        else:
            route.fulfill(path=path)

    page.route("**/*", handle)


def _measure(page: Page, width: int, *, require_backlinks: bool) -> None:
    trigger = page.locator('[data-fura-part="page-actions-trigger"]')
    menu = page.locator('[data-fura-part="page-actions-menu"]')
    trigger.press("Enter")
    expect(menu).to_be_visible()
    values = page.evaluate("""() => {
        const part = id => document.querySelector('[data-fura-part="'+id+'"]');
        const rect = el => el.getBoundingClientRect();
        const article = rect(document.querySelector('.docs-content'));
        const title = part('article-title'), heading = rect(title);
        const menu = part('page-actions-menu'), bounds = rect(menu);
        const links = [...document.querySelectorAll('[data-fura-part="backlinks"] a')];
        const ref = document.body.appendChild(document.createElement('div'));
        ref.style.cssText = 'color:var(--accent);background:var(--paper)';
        const accent = getComputedStyle(ref).color, paper = getComputedStyle(ref).backgroundColor;
        ref.style.color = 'var(--ink)';
        const ink = getComputedStyle(ref).color;
        ref.remove();
        return {
            width: Math.round(article.width),
            titleSize: Math.round(parseFloat(getComputedStyle(title).fontSize)),
            aligned: Math.abs(article.left-heading.left)<1 && Math.abs(article.width-heading.width)<1 &&
                Math.abs(article.left-rect(part('article-header').querySelector('.fura-hero__metadata')).left)<1,
            overflow: document.documentElement.scrollWidth-innerWidth,
            menu: getComputedStyle(menu).backgroundColor, paper,
            label: getComputedStyle(menu.querySelector('button')).color, ink,
            bounded: bounds.left>=-0.1 && bounds.right<=innerWidth+.1 && bounds.top>=-.1 &&
                bounds.bottom<=innerHeight+.1 && bounds.height>0,
            links: links.map(a => getComputedStyle(a).color), accent,
        };
    }""")
    assert values["width"] == pytest.approx(
        {1440: 690, 1024: 661, 390: 351, 320: 288}[width], abs=1
    )
    assert values["titleSize"] == {1440: 54, 1024: 43, 390: 35, 320: 35}[width]
    assert values["aligned"] and values["overflow"] == 0, values
    assert values["bounded"] and values["menu"] == values["paper"], values
    assert values["paper"] != "rgba(0, 0, 0, 0)"
    assert values["label"] == values["ink"] != values["paper"], values
    if require_backlinks:
        assert values["links"], "The Docs index must exercise Linked from"
    assert all(color == values["accent"] for color in values["links"]), values
    page.keyboard.press("Escape")
    expect(menu).to_be_hidden()
    expect(trigger).to_be_focused()


@pytest.fixture(scope="module", params=tuple(PINS))
def library(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory, installed: Path
) -> tuple[str, Path]:
    name = str(request.param)
    return name, _export(name, tmp_path_factory.mktemp(name), installed)


@pytest.mark.parametrize("engine", os.environ.get("FURA_READER_BROWSERS", "chromium").split(","))
def test_migrated_reader(library: tuple[str, Path], engine: str) -> None:
    name, public = library
    with sync_playwright() as playwright:
        browser = getattr(playwright, engine).launch(timeout=20000)
        try:
            _check_site(name, public, browser)
        finally:
            browser.close()


def _check_site(name: str, public: Path, browser: Browser) -> None:
    routes = ["docs/", "docs/get-started/"]
    if name != "zoomies":
        routes.append("api/")
    page = browser.new_page(reduced_motion="reduce")
    page.set_default_timeout(8000)
    page.add_init_script("""document.addEventListener('DOMContentLoaded', () => {
        const style = document.createElement('style');
        style.textContent = '*,*::before,*::after {transition:none!important;animation:none!important}';
        document.head.append(style);
    })""")
    _serve(page, public, name)
    try:
        for slug in routes:
            response = page.goto(f"https://reader.test/{name}/{slug}")
            assert response and response.ok, slug
            expect(page.locator('[data-fura-part="article-title"]')).to_be_visible()
            assert page.locator("#main h1:visible").count() == 1, slug
            for width in [1440, 1024, 390, 320] if slug == "docs/" else [1440, 390]:
                page.set_viewport_size({"width": width, "height": 900 if width > 400 else 740})
                for scheme in ("light", "dark"):
                    page.emulate_media(color_scheme=scheme)
                    page.evaluate("document.fonts.ready")
                    page.evaluate(
                        "new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))"
                    )
                    try:
                        _measure(page, width, require_backlinks=slug == "docs/")
                    except AssertionError as exc:
                        raise AssertionError(
                            f"{name}/{slug} at {width}px in system {scheme}: {exc}"
                        ) from exc
    finally:
        page.close()
