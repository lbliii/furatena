"""Declarative per-page optional browser asset registry and manifest."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from html import escape
from types import MappingProxyType
from typing import Any

PAGE_ASSET_MANIFEST_PATH = "docs-assets/page-manifest.json"
PAGE_ASSET_MANIFEST_URL = "/" + PAGE_ASSET_MANIFEST_PATH


def _detect_mermaid_node(node: Any, _context: Mapping[str, Any]) -> bool:
    content_ir = getattr(node, "content_ir", None)
    features = getattr(content_ir, "features", ())
    if "mermaid" in features:
        return True
    html = str(getattr(node, "html", "") or "")
    return 'class="mermaid"' in html or "mermaid-wrapper" in html


def _detect_mermaid_html(html: str) -> bool:
    return 'class="mermaid"' in html or "mermaid-wrapper" in html


def _detect_reference_cli_node(_node: Any, context: Mapping[str, Any]) -> bool:
    return context.get("reference_layout") == "cli"


def _detect_reference_cli_html(html: str) -> bool:
    return 'data-reference-layout="cli"' in html


def _detect_reference_python_node(_node: Any, context: Mapping[str, Any]) -> bool:
    return context.get("reference_layout") == "python"


def _detect_reference_python_html(html: str) -> bool:
    return 'data-reference-layout="python"' in html


@dataclass(frozen=True, slots=True)
class OptionalAssetSpec:
    """One optional runtime feature and the browser assets it requires."""

    feature: str
    scripts: tuple[str, ...] = ()
    styles: tuple[str, ...] = ()
    vendor_files: tuple[str, ...] = ()
    detect_node: Callable[[Any, Mapping[str, Any]], bool] = lambda _n, _c: False
    detect_html: Callable[[str], bool] = lambda _h: False

    @property
    def all_urls(self) -> frozenset[str]:
        return frozenset((*self.scripts, *self.styles, *self.vendor_files))


# Declare every optional browser asset once with its feature detector.
# Templates and exporters consume this registry instead of hardcoded lists.
OPTIONAL_ASSETS: tuple[OptionalAssetSpec, ...] = (
    OptionalAssetSpec(
        feature="mermaid",
        scripts=("/docs-theme/local/js/fura-mermaid.js",),
        vendor_files=("/docs-vendor/mermaid.min.js",),
        detect_node=_detect_mermaid_node,
        detect_html=_detect_mermaid_html,
    ),
    OptionalAssetSpec(
        feature="reference_cli",
        scripts=("/docs-theme/local/js/reference-cli.js",),
        detect_node=_detect_reference_cli_node,
        detect_html=_detect_reference_cli_html,
    ),
    OptionalAssetSpec(
        feature="reference_python",
        scripts=("/docs-theme/local/js/reference-python.js",),
        detect_node=_detect_reference_python_node,
        detect_html=_detect_reference_python_html,
    ),
)

OPTIONAL_ASSETS_BY_FEATURE: Mapping[str, OptionalAssetSpec] = MappingProxyType(
    {spec.feature: spec for spec in OPTIONAL_ASSETS}
)
OPTIONAL_ASSET_URLS: frozenset[str] = frozenset(
    url for spec in OPTIONAL_ASSETS for url in spec.all_urls
)
OPTIONAL_VENDOR_URLS: frozenset[str] = frozenset(
    url for spec in OPTIONAL_ASSETS for url in spec.vendor_files
)


@dataclass(frozen=True, slots=True)
class PageAssetRecord:
    """Resolved optional features and browser assets for one rendered page."""

    url: str
    features: tuple[str, ...] = ()
    scripts: tuple[str, ...] = ()
    styles: tuple[str, ...] = ()
    vendor_files: tuple[str, ...] = ()

    @property
    def all_urls(self) -> frozenset[str]:
        return frozenset((*self.scripts, *self.styles, *self.vendor_files))

    def to_dict(self, *, asset_release: Any = None) -> dict[str, Any]:
        def _version(url: str) -> str:
            return asset_release.url(url) if asset_release is not None else url

        return {
            "features": list(self.features),
            "scripts": [_version(url) for url in self.scripts],
            "styles": [_version(url) for url in self.styles],
            "vendor": [_version(url) for url in self.vendor_files],
        }


@dataclass(frozen=True, slots=True)
class PageAssetManifest:
    """Deterministic per-page asset manifest shared by live serve and exports."""

    release: str
    pages: Mapping[str, PageAssetRecord]
    assets: Mapping[str, str]
    used_optional_urls: frozenset[str]

    @property
    def used_features(self) -> tuple[str, ...]:
        found = {feature for record in self.pages.values() for feature in record.features}
        return tuple(spec.feature for spec in OPTIONAL_ASSETS if spec.feature in found)

    @property
    def unused_optional_urls(self) -> frozenset[str]:
        return OPTIONAL_ASSET_URLS - self.used_optional_urls

    def should_export_asset(self, url: str) -> bool:
        """Return True unless *url* is an optional asset unused by every page."""
        return url not in OPTIONAL_ASSET_URLS or url in self.used_optional_urls

    def to_dict(self, *, asset_release: Any = None) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "release": self.release,
            "used_features": list(self.used_features),
            "assets": dict(sorted(self.assets.items())),
            "pages": {
                url: self.pages[url].to_dict(asset_release=asset_release)
                for url in sorted(self.pages)
            },
        }

    def to_json(self, *, asset_release: Any = None) -> str:
        return (
            json.dumps(self.to_dict(asset_release=asset_release), indent=2, sort_keys=True) + "\n"
        )


def frozen_body_html(catalog: Any, node: Any) -> str:
    """Return the lazily loaded body of a frozen local *node*, or "" for any other node.

    Frozen catalog nodes carry no inline body or content IR. Remote shard bodies are
    deliberately not resolved here: loading them can fetch presentation artifacts and
    would tie page rendering to the remote generation that happens to be active.
    """
    inline = str(getattr(node, "body_html", "") or getattr(node, "html", "") or "")
    if inline or not getattr(node, "html_path", None):
        return inline
    shards = getattr(catalog, "_shards", None)
    shard = shards.get(getattr(node, "mount", "")) if isinstance(shards, Mapping) else catalog
    if shard is None or getattr(shard, "_frozen_pages_dir", None) is None:
        return ""
    if getattr(shard, "_remote_presentation_cache", None) is not None:
        return ""
    return str(shard.resolve_body_html(node) or "")


def detect_node_features(
    node: Any,
    context: Mapping[str, Any] | None = None,
    *,
    body_html: str | None = None,
    specs: tuple[OptionalAssetSpec, ...] = OPTIONAL_ASSETS,
) -> tuple[str, ...]:
    """Return the declared optional features required by *node* and its render *context*.

    Frozen catalog nodes carry no inline body or content IR, so callers pass the
    resolved ``body_html`` to keep live, frozen, and exported pages in agreement.
    """
    ctx = context or {}
    body = body_html or ""
    return tuple(
        spec.feature
        for spec in specs
        if spec.detect_node(node, ctx) or (body and spec.detect_html(body))
    )


def detect_html_features(
    html: str,
    *,
    specs: tuple[OptionalAssetSpec, ...] = OPTIONAL_ASSETS,
) -> tuple[str, ...]:
    """Return the declared optional features present in rendered *html*."""
    if not html:
        return ()
    return tuple(spec.feature for spec in specs if spec.detect_html(html))


def record_for_features(
    url: str,
    features: Iterable[str],
    *,
    specs: tuple[OptionalAssetSpec, ...] = OPTIONAL_ASSETS,
) -> PageAssetRecord:
    """Resolve a deterministic ``PageAssetRecord`` from declared *features*."""
    active = frozenset(features)
    ordered_features: list[str] = []
    scripts: list[str] = []
    styles: list[str] = []
    vendor_files: list[str] = []
    for spec in specs:
        if spec.feature not in active:
            continue
        ordered_features.append(spec.feature)
        for url_item in spec.scripts:
            if url_item not in scripts:
                scripts.append(url_item)
        for url_item in spec.styles:
            if url_item not in styles:
                styles.append(url_item)
        for url_item in spec.vendor_files:
            if url_item not in vendor_files:
                vendor_files.append(url_item)
    return PageAssetRecord(
        url=url,
        features=tuple(ordered_features),
        scripts=tuple(scripts),
        styles=tuple(styles),
        vendor_files=tuple(vendor_files),
    )


def build_page_asset_manifest(
    records: Iterable[PageAssetRecord],
    *,
    asset_release: Any = None,
) -> PageAssetManifest:
    """Aggregate per-page records into one immutable, deterministic manifest."""
    by_url: dict[str, PageAssetRecord] = {}
    for record in records:
        existing = by_url.get(record.url)
        if existing is None:
            by_url[record.url] = record
        else:
            merged = frozenset(existing.features) | frozenset(record.features)
            by_url[record.url] = record_for_features(record.url, merged)

    used: set[str] = set()
    for record in by_url.values():
        used.update(record.all_urls)

    def _version(url: str) -> str:
        return asset_release.url(url) if asset_release is not None else url

    assets = {url: _version(url) for url in sorted(used)}
    release_id = getattr(asset_release, "identity", "") if asset_release is not None else ""
    return PageAssetManifest(
        release=release_id,
        pages=MappingProxyType(dict(sorted(by_url.items()))),
        assets=MappingProxyType(assets),
        used_optional_urls=frozenset(used),
    )


def page_optional_assets_markup(record: PageAssetRecord | None) -> str:
    """Return an inert ``<template>`` carrying optional page assets for htmx swaps."""
    if record is None or (not record.scripts and not record.styles):
        return ""
    parts = [f'<link rel="stylesheet" href="{escape(href, quote=True)}">' for href in record.styles]
    parts.extend(
        f'<script src="{escape(src, quote=True)}" defer></script>' for src in record.scripts
    )
    return f"<template data-fura-page-assets>{''.join(parts)}</template>"
