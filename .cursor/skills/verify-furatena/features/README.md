# Furatena verification map

This directory is the maintained source for verifying the user-facing behavior of Furatena, organized by persona. Read this index first, then load the matching persona skill and feature file.

## Baseline preconditions

- Python 3.14t with `PYTHON_GIL=0` and `uv sync --group dev`.
- Playwright Chromium installed (`uv run playwright install chromium`). Headless Firefox fails on macOS.
- Use dedicated ports (`8775`, `8776`, `8785`, `8786`, or ephemeral `0`). Never touch port `8140`.
- Store proof artifacts in `.verify-artifacts/<persona>/<run-id>/` (gitignored).
- Never drive an instance not started by this verification run.

## Driving conventions

- Prefer ARIA roles, accessible names, and `data-*` attributes over brittle DOM positions.
- Serve static exports with `http.server.ThreadingHTTPServer` (never single-threaded `python -m http.server`).
- Wait for `load`, `document.fonts.ready`, and `#docs-sidebar[data-fura-nav-src]` hydration (`aside.dataset.furaNavLoaded === src`) before screenshotting. Never wait for `networkidle`: it never settles while server-sent events or live reload are connected. Drive Playwright through `async_playwright`; the sync API hangs under free-threaded Python.
- Always clean up servers by PID and remove temp worktrees while preserving proof artifacts.

## Proof and skip reporting

- Record the persona, commit SHA, command, and artifact path with every proof.
- Report any skipped or unproven surface explicitly — never report an unproven persona as verified.
- Separate deterministic pass/fail findings (BLOCKER vs COSMETIC) from advisory critique notes.

## Feature entry contract

Each persona feature file starts with an H1 title and one-paragraph summary, followed by exactly four H2 sections:
1. `Sub-features`
2. `How to get to it (user POV)`
3. `Driving it with <harness>`
4. `Gotchas`

## Personas

- [Reader (anonymous static export)](./reader.md) — 16 page types x 5 modes + 5 interactive flows via `scripts/verify/visual_diff.py`.
- [Writer / author (local preview & authoring)](./writer.md) — `fura serve` latency, `/docs/_author/*` UI, directives, Hugo import, and `fura check` diagnostics.
- [Admin / operator (config, auth, deploy)](./admin.md) — `docs.yaml`, `/docs/_author/settings`, sessions/RBAC, health endpoints, Railway template, and private image.
- [Agent consumer (machine surfaces)](./agent.md) — `/llms.txt`, `/llms-full.txt`, `/*.md`, `/routes.json`, `/catalog.json`, `/tools.json`, MCP, and retrieval evals.
