# Verify the self-hosted htmx 4.0.2 runtime

Furatena serves **htmx 4.0.2 by default**, including the self-hosted `hx-preload`
extension. [Chirp 0.11.1](https://github.com/lbliii/chirp/releases/tag/v0.11.1)
or a later 0.11 patch release accepts this pin. Leave `FURA_HTMX_PREVIEW` unset,
or set it to `4.0.2`, to use that bundle. Set `FURA_HTMX_PREVIEW=2.0.10` to roll
back for this release. The `4.0.0-beta5` selector remains available for
reproducing the historical evaluation.

## Shipped assets

All four shipped scripts are the exact files from the npm release `htmx.org@4.0.2`. They are served under `/docs-vendor/` with `-4.0.2.min.js` in the filename.

| Role | npm archive path | SHA-256 |
| --- | --- | --- |
| Core | `dist/htmx.min.js` | `fd25ba3fe5e44768756f23862a6daa4f928192199a121e825e882e719bc8aabd` |
| Compatibility | `dist/ext/htmx-2-compat.min.js` | `e98eff067af00002b0cd8b37c73e42f8d6a7266df3d3aa4c2874234430db2bf6` |
| SSE | `dist/ext/hx-sse.min.js` | `650d88a96a017a50ca0e16ffcf8663ca9ebd12a7e2e73ab22086540e5924ce5f` |
| Preload | `dist/ext/hx-preload.min.js` | `6526defdf2cafd6a6b9f09fe39136e7af7611d103f05cc7068489ef83993f244` |

## Reproduce

Run `bash scripts/check_htmx4_candidate.sh` from a committed checkout with Git and uv. The script exercises the checked-out commit with the PyPI releases in its `uv.lock` and installs the Chromium build selected by the locked Playwright version. Its wheel and sdist checks each install a clean site, request a document and assets through the installed ASGI app in process, then run the CLI to freeze the catalog and export under `/handbook`. They compare the served and exported assets with the package files. The Chromium tests start a separate HTTP server. Set `PLAYWRIGHT_BROWSERS_PATH` to reuse a local Chromium installation for the locked Playwright version. To run just the browser tests for both htmx 4 pins, use `make ci-browser-htmx4-preview`.

The browser requests a full document when a boosted link uses `hx-select`, then swaps the selected region. The URL, title, heading and current sidebar link agree after hover, click and Back. A search form with a local target requests a partial response. Search responses vary on htmx transport, request type and target. Script requests stay on the site's origin and the nonce CSP permits the document's inline runtime. [htmx request types](https://four.htmx.org/reference/headers/HX-Request-Type/)

Studio keeps a dirty draft, its revision, selection and focus through one subscription and one invalidation reload. Chromium checks missing-token rejection, a stale-revision conflict and a repeated save preserving the concurrent update, inline validation of an empty draft, a successful CSRF-protected save and stream teardown on navigation. The same profile checks a packaged vanilla layout with JavaScript disabled, a local view override, and exclusion of draft and private content from public projections.

## Rollback and promotion

Set `FURA_HTMX_PREVIEW=2.0.10`, restart Furatena, and replay the [htmx 2.0.10 control](HTMX2_ROLLBACK.md). Keep that rollback available through this release. The historical beta report and its observed failures remain available. [Consumer canary](https://github.com/lbliii/chirp/issues/500) · [Candidate harness](https://github.com/lbliii/chirp/issues/1049) · [Historical beta5 results](HTMX4_PREVIEW.md) · [Promotion](https://github.com/lbliii/furatena/issues/321)
