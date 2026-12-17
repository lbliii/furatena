"""Contracts for the single self-hosted htmx 4.0.2 runtime and vendor exports."""

from __future__ import annotations

import asyncio
import hashlib
import os
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

from chirp import Response
from chirp.testing import TestClient

from furatena.catalog.docs_app import DocsApp
from furatena.catalog.links import shell_link_attrs
from furatena.catalog.vendor_paths import HTMX_FILES, HTMX_VERSION, VENDOR_FILES, vendor_dir

REPO = Path(__file__).resolve().parents[1]
APP_ROOT = REPO / "app"
_HTMX_SHA256 = {
    "htmx-4.0.2.min.js": "fd25ba3fe5e44768756f23862a6daa4f928192199a121e825e882e719bc8aabd",
    "hx-sse-4.0.2.min.js": "650d88a96a017a50ca0e16ffcf8663ca9ebd12a7e2e73ab22086540e5924ce5f",
    "hx-preload-4.0.2.min.js": "6526defdf2cafd6a6b9f09fe39136e7af7611d103f05cc7068489ef83993f244",
}
_HTMX_BUILD = re.compile(r"^(?:htmx|hx-)[^/]*\.js$")
_SCRIPT_SRC = re.compile(r"<script\b[^>]*\bsrc=\"([^\"]+)\"", re.I)
# htmx 2 event names and attributes that only the removed compatibility extension understood.
_HTMX2_EVENT = re.compile(
    r"[\"']htmx:(?:before|after)?(?:Request|Swap|Settle|CleanupElement)[\"']"
    r"|[\"']htmx:(?:historyRestore|configRequest|responseError)[\"']"
)
_HTMX2_ATTR = re.compile(r"\shx-ext=|\bpreload=\"mouseover\"|hx-disabled-elt")


def _assert_varies_on_htmx_request(response: Response) -> None:
    vary = response.header("Vary")
    assert isinstance(vary, str)
    fields = {part.strip() for part in vary.split(",")}
    assert "HX-Request" in fields
    assert "HX-Request-Type" in fields


def test_package_ships_only_the_pinned_htmx_build() -> None:
    root = Path(vendor_dir())
    shipped = sorted(path.name for path in root.iterdir() if _HTMX_BUILD.match(path.name))
    assert shipped == sorted(HTMX_FILES)
    assert sorted(path.name for path in root.iterdir()) == sorted(VENDOR_FILES)
    for name, digest in _HTMX_SHA256.items():
        assert hashlib.sha256((root / name).read_bytes()).hexdigest() == digest


def test_links_use_htmx4_preload_attribute() -> None:
    attrs = shell_link_attrs("/docs/guide/")

    assert attrs["hx-preload"] == "mouseover"
    assert "preload" not in attrs


def test_pages_load_only_htmx_4_0_2(monkeypatch) -> None:
    # A stale selector must not bring back a removed build.
    monkeypatch.setenv("FURA_HTMX_PREVIEW", "2.0.10")
    docs = DocsApp.from_paths(APP_ROOT / "docs.yaml", repo_root=REPO, autodoc=False)
    client = TestClient(docs.create_app())
    packaged = {name: (Path(vendor_dir()) / name).read_bytes() for name in HTMX_FILES}

    async def check() -> None:
        page = await client.get("/docs/get-started/")
        assert page.status == 200
        assert docs.app.config.htmx_version == HTMX_VERSION == "4.0.2"
        html = page.text
        assert html.count('data-chirp="htmx"') == 1
        assert 'name="htmx-config"' in html
        assert "compat" not in html.partition('name="htmx-config"')[2].partition(">")[0]
        vendor_scripts = [
            src.partition("?")[0] for src in _SCRIPT_SRC.findall(html) if "/docs-vendor/" in src
        ]
        assert vendor_scripts == [f"/docs-vendor/{name}" for name in HTMX_FILES]
        for name in HTMX_FILES:
            asset = await client.get(f"/docs-vendor/{name}")
            assert asset.status == 200
            assert asset.body == packaged[name]
        for removed in ("htmx.min.js", "htmx-ext-sse.js", "htmx-2-compat-4.0.2.min.js"):
            assert (await client.get(f"/docs-vendor/{removed}")).status == 404

        full = await client.get(
            "/docs/get-started/",
            headers={
                "Accept": "text/html",
                "HX-Boosted": "true",
                "HX-Request": "true",
                "HX-Request-Type": "full",
                "HX-Target": "main#main",
            },
        )
        assert full.status == 200
        assert 'id="page-root"' in full.text
        assert 'id="main"' in full.text
        _assert_varies_on_htmx_request(full)

        partial = await client.get(
            "/search?q=docs",
            headers={
                "Accept": "text/html",
                "HX-Request": "true",
                "HX-Request-Type": "partial",
                "HX-Target": "div#search-results-panel",
            },
        )
        assert partial.status == 200
        assert 'id="search-results-panel"' in partial.text
        _assert_varies_on_htmx_request(partial)

    asyncio.run(check())


def test_shell_sources_use_native_htmx4_events_and_attributes() -> None:
    # plume-motion.js is copied verbatim from the pinned plume-pages package, which
    # still carries inert htmx 2 listeners beside its htmx 4 ones.
    generated = {REPO / "src/furatena/catalog/browser_assets/js/plume-motion.js"}
    roots = [REPO / "src" / "furatena", REPO / "app" / "theme", REPO / "app" / "site_templates"]
    offenders: list[str] = []
    for root in roots:
        for path in [*root.rglob("*.html"), *root.rglob("*.js"), *root.rglob("*.plume")]:
            if "vendor" in path.relative_to(root).parts or path in generated:
                continue
            text = path.read_text(encoding="utf-8")
            for pattern in (_HTMX2_EVENT, _HTMX2_ATTR):
                for match in pattern.finditer(text):
                    offenders.append(f"{path.relative_to(REPO)}: {match.group(0).strip()}")
    assert offenders == []


def _fura(*args: str, cwd: Path) -> None:
    env = {**os.environ, "PYTHON_GIL": "0"}
    subprocess.run(
        [str(Path(sys.executable).with_name("fura")), *args],
        cwd=cwd,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )


def test_starter_export_ships_one_htmx_build_and_no_duplicate_vendor_assets(
    tmp_path: Path,
) -> None:
    app = tmp_path / "starter"
    _fura("init", str(app), "--name", "Guard", cwd=tmp_path)
    _fura("freeze", cwd=app)
    _fura("export", cwd=app)
    public = app / "public"

    vendor_files = [
        path
        for path in public.rglob("*")
        if path.is_file() and any("vendor" in part for part in path.relative_to(public).parts[:-1])
    ]
    htmx_builds = sorted(
        path.relative_to(public).as_posix()
        for path in vendor_files
        if path.name.startswith("htmx") and "compat" not in path.name
    )
    assert htmx_builds == ["docs-vendor/htmx-4.0.2.min.js"]
    assert not [path for path in vendor_files if "compat" in path.name]

    by_digest: dict[str, list[str]] = defaultdict(list)
    for path in vendor_files:
        by_digest[hashlib.sha256(path.read_bytes()).hexdigest()].append(
            path.relative_to(public).as_posix()
        )
    duplicates = [sorted(paths) for paths in by_digest.values() if len(paths) > 1]
    assert duplicates == []
    assert not (public / "docs-assets" / "vendor").exists()
    assert not (app / "frozen" / "assets" / "vendor").exists()

    for page in public.rglob("*.html"):
        scripts = [
            src.partition("?")[0]
            for src in _SCRIPT_SRC.findall(page.read_text(encoding="utf-8"))
            if _HTMX_BUILD.match(src.rpartition("/")[2].partition("?")[0])
        ]
        assert len(scripts) == len(set(scripts)), page
        assert all("4.0.2" in src for src in scripts), (page, scripts)
