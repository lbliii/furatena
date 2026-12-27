# Reader (anonymous static export)

An anonymous reader browses a static Furatena export across desktop, mobile, light, dark, and no-JS modes, expanding navigation sections and switching between documentation and Python API pages.

## Sub-features

- `reader-matrix` renders every page across the modes in `scripts/verify/visual_matrix.json` and exercises the responsive layouts on either side of each reader breakpoint.
- Interaction screenshots include touch and keyboard navigation, search, page actions, copy feedback, expanded code, editing and API controls.
- `reader-section-toggles` expands and collapses sidebar sections on `/docs/`.
- `reader-sidebar-nav` navigates from Quickstart to Installation via the sidebar.
- `reader-mobile-drawer` opens the mobile navigation drawer on narrow viewports.
- `reader-card-switcher` switches interactive tabs/sections on `/docs/authoring/directives/`.
- `reader-htmx-api-nav` navigates between Python API module pages (`/api/furatena/catalog/access/` -> `/api/furatena/catalog/activation/`) with short module labels intact.

## How to get to it (user POV)

- Open any exported HTML route in a browser (with or without JavaScript enabled, light or dark color scheme, desktop or mobile viewport).
- Use the left sidebar, mobile drawer button, section toggles, search modal, and interactive directive controls.

## Driving it with scripts/verify/visual_diff.py

Preconditions:

- Clean git state or committed changes on the branch under test; `origin/main` fetched.
- `uv sync --group dev` and Playwright Chromium installed.

- **Run full matrix and interactions.** Run `PYTHON_GIL=0 make verify-visual BASE=origin/main HEAD=HEAD VERIFY_OUT=.verify-artifacts/visual-diff/run`. The harness builds both refs in temp worktrees, serves them on threaded HTTP servers, captures every configured case, pixel-diffs each pair, writes `REPORT.md` and `pairs/*.png`, and exits `0` on zero unexpected diffs and zero console errors.
- **Run targeted subset while iterating.** Run `PYTHON_GIL=0 .venv/bin/python scripts/verify/visual_diff.py --base origin/main --head HEAD --filter api-module --output .verify-artifacts/visual-diff/api`. Only matching cells execute.
- **Proof.** Inspect `.verify-artifacts/visual-diff/run/REPORT.md` and every PNG under `pairs/`. Confirm `Failed: 0` (or classify every diff as BLOCKER vs COSMETIC).

## Gotchas

- Never serve static exports with single-threaded `python -m http.server` — concurrent CSS/JS/`/_nav/` requests drop and cause false-positive visual diffs.
- Large sections (>40 links, e.g. `/docs/operations/consume-agent-outputs/`) intentionally use a shared `/_nav/` fragment and fall back to a flat list when JS is off; treat that no-JS flat list as expected per the approved nav design.
- Always wait for `aside.dataset.furaNavLoaded === aside.getAttribute('data-fura-nav-src')` before capturing JS-enabled pages.
- Headless Firefox fails locally on macOS; always use Playwright Chromium.
