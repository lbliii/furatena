# Replay the self-hosted htmx 4.0.2 candidate

Furatena serves **htmx 2.0.10 by default**. A candidate operator can select `FURA_HTMX_PREVIEW=4.0.2` on a matched Chirp build. The latest published Chirp at the time of this evaluation, 0.10.3, rejects that pin when it compiles its managed htmx policy. The production lock's 0.9.0 does too. Keep the selector unset on those releases. The previous `4.0.0-beta5` selector remains available for reproducing the historical evaluation.

## Exact stack

| Component | Candidate |
| --- | --- |
| Chirp | Public commit `89db6d1c5240145f0fb4403830d7a4f8943c187c`, built as a wheel with distribution metadata `0.10.0` |
| Kida | `kida-templates==0.12.0` |
| Pounce | `bengal-pounce==0.9.3` |
| Milo | `milo-cli==0.4.3` |
| UI compatibility | `chirp-ui==0.11.4` |
| Browser proof | Free-threaded CPython 3.14, Playwright 1.61.0, Chromium 149.0.7827.55 |

The candidate wheel and the published `bengal-chirp==0.10.0` have different code. The replay builds the exact Git commit in a temporary directory, installs that wheel and checks the environment with `uv pip check`. Furatena's production lock retains its existing dependency versions. [Upstream Chirp commit](https://github.com/lbliii/chirp/commit/89db6d1c5240145f0fb4403830d7a4f8943c187c)

All four shipped scripts are the exact files from the npm release `htmx.org@4.0.2`. They are served under `/docs-vendor/` with `-4.0.2.min.js` in the filename.

| Role | npm archive path | SHA-256 |
| --- | --- | --- |
| Core | `dist/htmx.min.js` | `fd25ba3fe5e44768756f23862a6daa4f928192199a121e825e882e719bc8aabd` |
| Compatibility | `dist/ext/htmx-2-compat.min.js` | `e98eff067af00002b0cd8b37c73e42f8d6a7266df3d3aa4c2874234430db2bf6` |
| SSE | `dist/ext/hx-sse.min.js` | `650d88a96a017a50ca0e16ffcf8663ca9ebd12a7e2e73ab22086540e5924ce5f` |
| Preload | `dist/ext/hx-preload.min.js` | `6526defdf2cafd6a6b9f09fe39136e7af7611d103f05cc7068489ef83993f244` |

## Moving the opt-in to public packages

On December 5, 2026, the same Furatena replay passed with a wheel built from Chirp main at `aadb39438bc45ed81aa4efa32950e5951cf7504c`. Chromium ran the 4.0.2 browser cases, and both the Furatena wheel and source distribution completed the installed workflow. The source-built Chirp wheel still identified itself as 0.10.0. [Tested Chirp revision](https://github.com/lbliii/chirp/commit/aadb39438bc45ed81aa4efa32950e5951cf7504c)

For a public opt-in, verify the versioned Chirp release wheel against Furatena, publish it, and replay from the public index. Furatena currently accepts `bengal-chirp>=0.9.0,<0.11.0`; a release in the 0.11 series needs a tested range update. Update the Furatena lock and release the Furatena package containing the self-hosted 4.0.2 assets. The default remains 2.0.10 throughout this opt-in step.

## Reproduce

Run `bash scripts/check_htmx4_candidate.sh` from a committed checkout with Git and uv. The script fetches the pinned upstream commit, installs the matched Chromium build, and exercises the checked-out commit in temporary environments. Its wheel and sdist tests each install a clean site, run the live server, freeze the catalog, export under `/handbook`, and compare the served and exported bytes with the package files. The source checkout can supply an existing `PLAYWRIGHT_BROWSERS_PATH` to reuse the browser installation.

The browser requests a full document when a boosted link uses `hx-select`, then swaps the selected region. The URL, title, heading and current sidebar link agree after hover, click and Back. A search form with a local target requests a partial response. Search responses vary on htmx transport, request type and target. Script requests stay on the site's origin and the nonce CSP permits the document's inline runtime. [htmx request types](https://four.htmx.org/reference/headers/HX-Request-Type/)

Studio keeps a dirty draft, its revision, selection and focus through one subscription and one invalidation reload. Chromium checks missing-token rejection, a stale-revision conflict and a repeated save preserving the concurrent update, inline validation of an empty draft, a successful CSRF-protected save and stream teardown on navigation. The same profile checks a packaged vanilla layout with JavaScript disabled, a local view override, and exclusion of draft and private content from public projections.

## Rollback and promotion

Unset `FURA_HTMX_PREVIEW`, restart Furatena, and replay the [htmx 2.0.10 control](HTMX2_ROLLBACK.md). Keep this control available throughout the opt-in period and through the first verified default release. Reassess removal only after a published Chirp release supports the pin, the complete matrix passes on published wheels, and the pinned downstream canary has exercised the same Furatena revision. The current release decision remains with the upstream GA gate. The historical beta report and its observed failures remain available. [Chirp release gate](https://github.com/lbliii/chirp/issues/551) · [Consumer canary](https://github.com/lbliii/chirp/issues/500) · [Candidate harness](https://github.com/lbliii/chirp/issues/1049) · [Historical beta5 results](HTMX4_PREVIEW.md)
