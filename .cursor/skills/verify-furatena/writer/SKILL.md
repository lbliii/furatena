---
name: verify-furatena-writer
description: Verify Furatena from the Writer/author persona (local fura serve live preview, edit-to-render latency, /docs/_author/* UI, directives, Hugo import, and writer diagnostics).
---

# Verify Furatena — Writer / Author Persona

Verifies the local authoring loop, live preview latency, signed-in/local authoring UI, directives, Hugo importer, and writer-facing diagnostics.

## Deterministic checks (pass/fail gate)

1. **Writer diagnostics (CLI):**
   ```sh
   PYTHON_GIL=0 .venv/bin/fura --app-root app check --content-only --warnings-as-errors
   ```
   Expect exit code `0` and zero errors.
2. **Local live preview launch & doctor:**
   ```sh
   PYTHON_GIL=0 .venv/bin/fura --app-root app serve --host 127.0.0.1 --port 8785 &
   SERVER_PID=$!
   # Wait for /readyz == 200
   curl -sf http://127.0.0.1:8785/readyz
   ```
3. **Authoring UI surfaces (loopback author mode):**
   For Studio changes, apply the [Studio interaction targets](../../../../docs/DESIGN.md#studio-interaction-targets).
   Compare a new draft with an existing page at 320px, 390px and desktop width.
   Capture the relevant states and confirm the file contents before and after each action.
   Use `make design-watch` while editing the toolbar. Before committing, run `make preflight`
   for the [local design checks](../../../../docs/CI.md#local-design-checks).
   Run the Studio checks selected for pull requests with
   `uv run pytest tests/test_author_sse_browser.py -m "browser and browser_smoke" -q`.

   - `GET /docs/_author/dashboard` -> HTTP 200, renders author dashboard chrome.
   - `GET /docs/_author/studio?slug=docs/get-started/quickstart` -> HTTP 200, renders studio workspace.
   - `GET /docs/_author/page.json?slug=docs/get-started/quickstart` -> HTTP 200, valid JSON status.
   - `GET /docs/authoring/directives/` -> HTTP 200, renders callouts, tabs, and cards without console errors.
4. **Edit-to-render latency budget ("must feel instant"):**
   - Measure warm page fetch and edit-to-SSE/reload latency on a disposable copy of a doc page (restore file immediately after).
   - Target budget: warm page fetch < 100ms; edit-to-render <= 1.0s on the repo corpus (see `docs/design/author-preview-latency.md` and `scripts/benchmark_author_preview.py`).
5. **Hugo importer check:**
   - Run `PYTHON_GIL=0 .venv/bin/pytest tests/test_hugo_migration.py -q` or dry-run `fura migrate` against a fixture Hugo site.
6. **Cleanup:** `kill "$SERVER_PID"` (never by process name). Preserve evidence in `.verify-artifacts/writer/<run-id>/`.

## Advisory critique rubric (report only, not a gate)

- **Responsiveness:** does saving a Markdown file feel instant, or is there perceptible lag or flash?
- **Diagnostic actionability:** do `fura check` messages point to the exact file, line, and fix without internal jargon?
- **Author chrome ergonomics:** are author-only controls (`/docs/_author/dashboard`, `/docs/_author/studio`) clearly separated from reader chrome?
- **Import friction:** does Hugo import surface unsupported shortcodes and untranslated home pages clearly?

See feature map: [`../features/writer.md`](../features/writer.md).
