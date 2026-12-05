"""Contracts for the htmx rollback control and opt-in beta preview."""

from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path

import pytest
from chirp.testing import TestClient

from furatena.catalog.docs_app import DocsApp
from furatena.catalog.links import shell_link_attrs
from furatena.catalog.vendor_paths import (
    HTMX2_VERSION,
    HTMX4_PREVIEW_VERSION,
    resolve_htmx_preview,
)

REPO = Path(__file__).resolve().parents[1]
APP_ROOT = REPO / "app"


def test_preview_selector_rejects_unpinned_versions(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FURA_HTMX_PREVIEW", "4.0.0-latest")

    with pytest.raises(ValueError, match=HTMX4_PREVIEW_VERSION):
        resolve_htmx_preview()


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
