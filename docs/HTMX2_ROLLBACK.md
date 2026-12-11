# Replay the htmx 2 rollback control

Set `FURA_HTMX_PREVIEW=2.0.10` and restart Furatena. The legacy docs shell serves one local core and loads SSE and preload from the same origin. Live and exported markup includes the package version in each script URL, so browsers with older immutable assets fetch the selected version. Unset the variable to return to the htmx 4.0.2 default.

| npm release | Upstream file | File under `/docs-vendor/` | SHA-256 |
| --- | --- | --- | --- |
| htmx.org 2.0.10 | `dist/htmx.min.js` | `htmx.min.js` | `71ea67185bfa8c98c39d31717c6fce5d852370fcdfd129db4543774d3145c0de` |
| htmx-ext-sse 2.2.4 | `sse.js` | `htmx-ext-sse.js` | `3b5992a541619babefc4c169505af474df5c3039da51e59b96ccf9241ecd61d2` |
| htmx-ext-preload 2.1.2 | `preload.js` | `htmx-ext-preload.js` | `7504ccd4c10e44b0aed3d62f30156e8a0abc7b9f18f3980f0fad58b465563466` |

To check the bytes independently in a clean checkout, download the pinned releases and compare their contents directly.

```sh
artifacts=$(mktemp -d)
vendor=src/furatena/catalog/vendor
npm pack --ignore-scripts --pack-destination "$artifacts" \
  htmx.org@2.0.10 htmx-ext-sse@2.2.4 htmx-ext-preload@2.1.2
tar -xOf "$artifacts/htmx.org-2.0.10.tgz" package/dist/htmx.min.js | cmp - "$vendor/htmx.min.js"
tar -xOf "$artifacts/htmx-ext-sse-2.2.4.tgz" package/sse.js | cmp - "$vendor/htmx-ext-sse.js"
tar -xOf "$artifacts/htmx-ext-preload-2.1.2.tgz" package/preload.js | cmp - "$vendor/htmx-ext-preload.js"
```

Run the following from the checkout root with free-threaded CPython 3.14 and the committed `uv.lock`. The browser proof used CPython 3.14.8t, Playwright 1.61.0 and its Chromium 149.0.7827.55. The CI flag makes a missing browser fail the run.

```sh
export FURA_HTMX_PREVIEW=2.0.10
export PYTHON_GIL=0
uv sync --frozen --group dev
uv run --frozen playwright install chromium
uv export --frozen --no-dev --no-emit-project --output-file "$artifacts/constraints.txt"
uv build --no-sources --out-dir "$artifacts/dist"
UV_CONSTRAINT="$artifacts/constraints.txt" uv run --frozen python scripts/check_distributions.py --dist-dir "$artifacts/dist"
uv run --frozen pytest tests/test_htmx4_preview.py::test_stable_legacy_core_serves_pinned_assets -q
CI=1 uv run --frozen pytest tests/test_author_sse_browser.py -q -k \
  'test_author_sse_updates_preview_without_polling or test_hover_preloads_boosted_link_and_click_uses_cached_response or test_legacy_hover_timer_cannot_cancel_an_inflight_click or test_legacy_studio_preserves_unsaved_source_on_invalidation or test_legacy_studio_refresh_handles_custom_forms_and_sibling_panels'
```

The serving check compares the declared version with the script tag and the downloaded bytes. The installed wheel and sdist each serve the three scripts live and copy them into the freeze bundle and static export. Chromium checks a plain author-page GET, cached boosted navigation, a click overlapping speculative preload, and one invalidation while editing actual Studio source. A dirty draft keeps its text, selection, focus and original source revision while its preview refreshes. Custom forms with a missing revision or a standalone textarea retain their original editing controls. Clean editors and outer sidebar and table-of-contents panels receive updated content.

The historical beta5 report records the previous browser behavior. The stable 4.x migration has its own acceptance criteria. [Beta5 report](HTMX4_PREVIEW.md) · [Stable candidate](https://github.com/lbliii/furatena/issues/626)
