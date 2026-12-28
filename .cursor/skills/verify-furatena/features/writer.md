# Writer / author (local preview and authoring)

A documentation writer runs `fura serve` locally to edit Markdown and directives with near-instant live reload, reviews drafts in the local author UI, imports Hugo sites, and fixes `fura check` diagnostics.

## Sub-features

- `writer-diagnostics` runs `fura --app-root app check --content-only --warnings-as-errors` for actionable file-linked errors.
- `writer-live-preview` launches `fura serve` on loopback and reflects Markdown edits quickly ("must feel instant").
- `writer-author-ui` serves author-only routes (`/docs/_author/dashboard`, `/docs/_author/studio`, `/docs/_author/page.json`, `/docs/_author/events`).
- `writer-directives` renders Furatena directives (callouts, tabs, cards, code blocks) on `/docs/authoring/directives/`.
- `writer-hugo-import` imports Hugo content via `fura migrate` without losing front matter or structure.

## How to get to it (user POV)

- Run `fura --app-root app serve` and open the loopback URL in a browser.
- Open `/docs/_author/dashboard` or `/docs/_author/studio` from the local author chrome.
- Run `fura --app-root app check` or `fura migrate` in a terminal.

## Driving it with fura CLI and Playwright/curl

Preconditions:

- Port `8785` is free; port `8140` is untouched.
- `.venv/bin/fura` is installed with `PYTHON_GIL=0`.

- **Run diagnostics.** Run `PYTHON_GIL=0 .venv/bin/fura --app-root app check --content-only --warnings-as-errors`. Expect exit code `0`.
- **Start live preview.** Run `PYTHON_GIL=0 .venv/bin/fura --app-root app serve --host 127.0.0.1 --port 8785 > .verify-artifacts/writer/serve.log 2>&1 & echo $!`. Wait until `curl -sf http://127.0.0.1:8785/readyz` returns HTTP 200.
- **Verify author-only UI.** Fetch `/docs/_author/dashboard`, `/docs/_author/studio?slug=docs/get-started/quickstart`, and `/docs/_author/page.json?slug=docs/get-started/quickstart`. Expect HTTP 200 on each and non-empty HTML/JSON.
- **Measure warm fetch & edit-to-render latency.** Time `curl -sf -o /dev/null -w '%{time_total}' http://127.0.0.1:8785/docs/get-started/quickstart/` (expect < 0.1s), or run `PYTHON_GIL=0 .venv/bin/python scripts/benchmark_author_preview.py`.
- **Verify directives page.** Load `http://127.0.0.1:8785/docs/authoring/directives/` in Playwright Chromium; expect HTTP 200, 0 console/page errors, and visible callout/card elements.
- **Proof & cleanup.** Save status codes, timing, and screenshot to `.verify-artifacts/writer/<run-id>/`, then `kill "$SERVER_PID"`.

## Gotchas

- Hybrid serve mode was removed in PR #847; do not expect or test a hybrid serve flag.
- On large multi-locale corpora (e.g. 5-locale k8s), synchronous validation during page render can dominate edit latency — see `docs/design/author-preview-latency.md`.
- Never mutate tracked content files without restoring them immediately after an edit-reload test.
- Live `fura serve` opens a persistent SSE stream (`/docs/_author/events`), so Playwright must wait for `load` + `document.fonts.ready` rather than `networkidle`.
- Under `PYTHON_GIL=0` (free-threaded CPython 3.14t), use `playwright.async_api.async_playwright` rather than `sync_playwright` (which can hang).
