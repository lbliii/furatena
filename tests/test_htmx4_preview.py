"""Contracts for the htmx rollback control and opt-in 4.x pins."""

from __future__ import annotations

import asyncio
import hashlib
import os
from pathlib import Path

import pytest
from chirp import Response
from chirp.testing import TestClient

from furatena.catalog.docs_app import DocsApp
from furatena.catalog.links import shell_link_attrs
from furatena.catalog.vendor_paths import (
    HTMX2_VERSION,
    HTMX4_PREVIEW_FILES,
    HTMX4_PREVIEW_VERSION,
    HTMX4_STABLE_VERSION,
    VENDOR_FILES,
    resolve_htmx_preview,
    vendor_dir,
)

REPO = Path(__file__).resolve().parents[1]
APP_ROOT = REPO / "app"
_HTMX4_ROLES = ("core", "compat", "sse", "preload")
_HTMX4_STABLE_SHA256 = {
    "core": "fd25ba3fe5e44768756f23862a6daa4f928192199a121e825e882e719bc8aabd",
    "compat": "e98eff067af00002b0cd8b37c73e42f8d6a7266df3d3aa4c2874234430db2bf6",
    "sse": "650d88a96a017a50ca0e16ffcf8663ca9ebd12a7e2e73ab22086540e5924ce5f",
    "preload": "6526defdf2cafd6a6b9f09fe39136e7af7611d103f05cc7068489ef83993f244",
}
_CANDIDATE_ENV = "FURA_TEST_HTMX4_CANDIDATE"


def _versioned_htmx_files(version: str) -> dict[str, str]:
    """Core, compat, SSE, and preload names for one exact htmx 4 pin."""
    return {
        "core": f"htmx-{version}.min.js",
        "compat": f"htmx-2-compat-{version}.min.js",
        "sse": f"hx-sse-{version}.min.js",
        "preload": f"hx-preload-{version}.min.js",
    }


def _assert_varies_on_htmx_request(response: Response) -> None:
    vary = response.header("Vary")
    assert isinstance(vary, str)
    fields = {part.strip() for part in vary.split(",")}
    assert "HX-Request" in fields
    assert "HX-Request-Type" in fields


def test_preview_selector_accepts_exact_pins(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FURA_HTMX_PREVIEW", raising=False)
    assert resolve_htmx_preview() is None

    monkeypatch.setenv("FURA_HTMX_PREVIEW", HTMX4_PREVIEW_VERSION)
    assert resolve_htmx_preview() == HTMX4_PREVIEW_VERSION == "4.0.0-beta5"

    monkeypatch.setenv("FURA_HTMX_PREVIEW", HTMX4_STABLE_VERSION)
    assert resolve_htmx_preview() == HTMX4_STABLE_VERSION == "4.0.2"


def test_preview_selector_rejects_unpinned_versions(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FURA_HTMX_PREVIEW", "4.0.0-latest")

    with pytest.raises(ValueError) as exc_info:
        resolve_htmx_preview()

    message = str(exc_info.value)
    assert HTMX4_PREVIEW_VERSION in message
    assert HTMX4_STABLE_VERSION in message


def test_vendor_manifest_keeps_rollback_and_stable_files() -> None:
    preview = _versioned_htmx_files(HTMX4_PREVIEW_VERSION)
    stable = _versioned_htmx_files(HTMX4_STABLE_VERSION)
    assert tuple(preview[role] for role in _HTMX4_ROLES) == HTMX4_PREVIEW_FILES
    for name in ("htmx.min.js", "htmx-ext-sse.js", "htmx-ext-preload.js"):
        assert name in VENDOR_FILES
    for name in (*preview.values(), *stable.values()):
        assert VENDOR_FILES.count(name) == 1


def test_stable_htmx4_package_files_match_pinned_hashes() -> None:
    root = Path(vendor_dir())
    for role, name in _versioned_htmx_files(HTMX4_STABLE_VERSION).items():
        digest = hashlib.sha256((root / name).read_bytes()).hexdigest()
        assert digest == _HTMX4_STABLE_SHA256[role]


def test_preview_links_use_htmx4_preload_attribute() -> None:
    attrs = shell_link_attrs("/docs/guide/", htmx4=True)

    assert attrs["hx-preload"] == "mouseover"
    assert "preload" not in attrs


def test_preview_selects_only_the_pinned_bundle(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FURA_HTMX_PREVIEW", HTMX4_PREVIEW_VERSION)
    docs = DocsApp.from_paths(APP_ROOT / "docs.yaml", repo_root=REPO, autodoc=False)
    client = TestClient(docs.create_app())

    async def _fetch() -> tuple[str, int]:
        page = await client.get("/")
        asset = await client.get(f"/docs-vendor/htmx-{HTMX4_PREVIEW_VERSION}.min.js")
        return page.text, asset.status

    html, asset_status = asyncio.run(_fetch())

    assert asset_status == 200
    assert f"/docs-vendor/htmx-{HTMX4_PREVIEW_VERSION}.min.js" in html
    assert f"/docs-vendor/htmx-2-compat-{HTMX4_PREVIEW_VERSION}.min.js" in html
    assert f"/docs-vendor/hx-sse-{HTMX4_PREVIEW_VERSION}.min.js" in html
    assert f"/docs-vendor/hx-preload-{HTMX4_PREVIEW_VERSION}.min.js" in html
    assert f'data-fura-htmx-preview="{HTMX4_PREVIEW_VERSION}"' in html
    assert "/docs-vendor/htmx.min.js" not in html
    assert "/docs-vendor/htmx-ext-sse.js" not in html
    assert '<body hx-ext="preload"' not in html
    assert 'hx-preload="mouseover"' in html


def test_stable_legacy_core_serves_pinned_assets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FURA_HTMX_PREVIEW", raising=False)
    docs = DocsApp.from_paths(APP_ROOT / "docs.yaml", repo_root=REPO, autodoc=False)
    client = TestClient(docs.create_app())
    assets = {
        "htmx.min.js?v=2.0.10": "71ea67185bfa8c98c39d31717c6fce5d852370fcdfd129db4543774d3145c0de",
        "htmx-ext-sse.js?v=2.2.4": "3b5992a541619babefc4c169505af474df5c3039da51e59b96ccf9241ecd61d2",
        "htmx-ext-preload.js?v=2.1.2": "7504ccd4c10e44b0aed3d62f30156e8a0abc7b9f18f3980f0fad58b465563466",
    }

    async def check() -> None:
        page = await client.get("/")
        assert page.status == 200
        assert docs.app.config.htmx_version == HTMX2_VERSION == "2.0.10"
        assert page.text.count('data-chirp="htmx"') == 1
        assert f'data-chirp-htmx-version="{HTMX2_VERSION}"' in page.text
        assert "data-fura-htmx-preview=" not in page.text
        for name, sha256 in assets.items():
            path = "/docs-vendor/" + name
            assert page.text.count(f'src="{path}"') == 1
            asset = await client.get(path)
            assert asset.status == 200
            assert asset.header("Cache-Control") == "public, max-age=31536000, immutable"
            assert hashlib.sha256(asset.body).hexdigest() == sha256

    asyncio.run(check())


@pytest.mark.skipif(
    os.environ.get(_CANDIDATE_ENV) != "1",
    reason="htmx 4.0.2 live integration runs only when FURA_TEST_HTMX4_CANDIDATE=1",
)
def test_htmx4_stable_candidate_serves_pin_and_request_shapes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FURA_HTMX_PREVIEW", HTMX4_STABLE_VERSION)
    docs = DocsApp.from_paths(APP_ROOT / "docs.yaml", repo_root=REPO, autodoc=False)
    client = TestClient(docs.create_app())
    files = _versioned_htmx_files(HTMX4_STABLE_VERSION)
    packaged = {name: (Path(vendor_dir()) / name).read_bytes() for name in files.values()}
    policy = (
        '{"noSwap":[204,304,"5xx"],"defaultTimeout":60000,"compat":{"swapErrorResponseCodes":true}}'
    )

    async def check() -> None:
        page = await client.get("/docs/get-started/")
        assert page.status == 200
        assert docs.app.config.htmx_version == HTMX4_STABLE_VERSION == "4.0.2"
        html = page.text
        assert f'data-chirp-htmx-version="{HTMX4_STABLE_VERSION}"' in html
        assert 'data-chirp-htmx-role="core"' in html
        assert f'data-fura-htmx-preview="{HTMX4_STABLE_VERSION}"' in html
        assert 'name="htmx-config"' in html
        assert "noSwap" in html
        assert "defaultTimeout" in html
        assert "swapErrorResponseCodes" in html
        assert policy.replace('"', "&quot;") in html
        assert html.count('data-chirp="htmx"') == 1
        assert "/docs-vendor/htmx.min.js" not in html
        for role, name in files.items():
            path = f"/docs-vendor/{name}"
            assert html.count(f'src="{path}"') == 1
            asset = await client.get(path)
            assert asset.status == 200
            assert asset.body == packaged[name]
            assert hashlib.sha256(asset.body).hexdigest() == _HTMX4_STABLE_SHA256[role]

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
        assert len(full.text.strip()) > 200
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
        assert "docs" in partial.text
        for name in files.values():
            assert f"/docs-vendor/{name}" not in partial.text
        _assert_varies_on_htmx_request(partial)

    asyncio.run(check())
