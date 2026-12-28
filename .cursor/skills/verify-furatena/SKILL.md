---
name: verify-furatena
description: End-to-end verification of Furatena across all four user personas (Reader, Writer/author, Admin/operator, Agent consumer). Use before merging any change to rendering, navigation, authoring, CLI/build, importers, operations, or agent surfaces.
---

# Verify Furatena

Project-local verification skill for Furatena, organized by persona on top of a shared verification harness. Each persona has two layers:

1. **Deterministic pass/fail checks:** visual pixel diffs, real browser/CLI flows, latency budgets, and contract assertions.
2. **Advisory critique rubric:** what that persona would find confusing, slow, or broken, reported as commentary — never a silent merge blocker.

## Persona skills (nested)

Load the persona skill matching the surface you changed (or all affected personas):

- **Reader (anonymous static export):** [`reader/SKILL.md`](reader/SKILL.md) — visual-diff matrix (`make verify-visual`) across the configured pages, modes and interactions.
- **Writer / author (local preview & authoring):** [`writer/SKILL.md`](writer/SKILL.md) — `fura serve` live preview, edit-to-render latency, `/docs/_author/*` UI, directives, Hugo import, and writer diagnostics.
- **Admin / operator (config, auth, deploy):** [`admin/SKILL.md`](admin/SKILL.md) — `docs.yaml`, `/docs/_author/settings`, sessions/RBAC, `/healthz`/`/readyz`, Railway template, and private image.
- **Agent consumer (machine surfaces):** [`agent/SKILL.md`](agent/SKILL.md) — `/llms.txt`, `/llms-full.txt`, `/*.md`, `/routes.json`, `/catalog.json`, `/tools.json`, `fura mcp`, `fura check --agent-only --json`, and `fura evals`.

Feature map index: [`features/README.md`](features/README.md).

## Check the intended interaction

For each UI change apply [the design review](../../../docs/DESIGN.md#review-each-ui-change)
before editing and again during verification. Give the independent reviewer the actual task,
the governing rule, a working reference and evidence from the affected live surface.
Ask them to identify what the control does and which effects require confirmation.
A conflict with a documented requirement blocks handoff even when the baseline has it too.
Static reader screenshots alone cannot verify an author interaction.

## Merge bar and standing QA rule

- **BLOCKER (holds merge):** broken or missing page (HTTP 4xx/5xx except intentional 404), dead internal link, broken or unusable navigation/sidebar/drawer, uncaught JS or console error, content loss or truncated/mangled labels, visibility leak, or a clear functional/visual regression against `origin/main`.
- **COSMETIC (file follow-up, do not hold merge):** minor spacing, sub-pixel font kerning, or pre-existing visual differences already present on `origin/main`.
- **Standing rule (rendering changes):** for any change that affects how pages render or look (templates, CSS, nav, directives, importers, static export), run a **separate visual QA agent** that steps through the diff report and screenshots critically before merging. Never summarize screenshots as "looks right."

## Launch

- **Environment:** CPython 3.14t with `PYTHON_GIL=0`, dependencies installed via `uv sync --group dev`. Use Playwright **Chromium** (headless Firefox fails locally on macOS).
- **Static export (Reader):** `make verify-visual BASE=origin/main HEAD=HEAD` builds both refs in isolated temporary worktrees and serves them with `ThreadingHTTPServer` on free loopback ports.
- **Live server (Writer / Admin / Agent):**
  ```sh
  PYTHON_GIL=0 .venv/bin/fura --app-root app serve --host 127.0.0.1 --port 8785
  ```
  Ready when `curl -sf http://127.0.0.1:8785/readyz` returns HTTP 200.
- **Isolation:** never touch port `8140` (owner's live preview) or kill servers by process name. Always use dedicated ports (`8775`, `8776`, `8785`, `8786`, or ephemeral `0`) and record the PID you started.

## Doctor

Run before driving any live instance:

```sh
curl -sf http://127.0.0.1:8785/healthz && curl -sf http://127.0.0.1:8785/readyz
git rev-parse --short HEAD
```

Confirm: process is alive, port is owned by your PID (`lsof -i :8785`), `/readyz` returns 200, and HEAD matches the commit under test.

## Drive

- **Reader visual diff:** `make verify-visual BASE=origin/main HEAD=HEAD VERIFY_OUT=.verify-artifacts/visual-diff/<run-id>`
- **Writer / Admin / Agent flows:** follow the exact commands and selectors in the corresponding persona skill and `features/<persona>.md`.

## Evidence

- Store proof artifacts under `.verify-artifacts/<persona>/<run-id>/` (gitignored).
- Proof standards: exercise the real user path (real browser or real CLI), capture both action and resulting state, verify side effects alongside visible UI, and never delete proof artifacts during cleanup.

## Cleanup

- Stop only the PID you started: `kill "$SERVER_PID"`. Never run `pkill fura` or `pkill python`.
- `scripts/verify/visual_diff.py` automatically removes its temporary git worktrees and shuts down its threaded servers in a `finally` block while preserving `--output` (`REPORT.md`, `report.json`, `pairs/`, `raw/`).

## Helpers

- `scripts/verify/visual_diff.py` — executable visual-diff harness. Invoke via `make verify-visual` or `PYTHON_GIL=0 .venv/bin/python scripts/verify/visual_diff.py --base origin/main --head HEAD --output .verify-artifacts/visual-diff/latest`.
- `scripts/verify/visual_matrix.json` — defines the pages, viewports, modes and interaction steps for visual comparisons.
- `scripts/benchmark_author_preview.py` — author live-preview latency benchmark.
- `scripts/verify/persona_checks.py` — deterministic Admin/operator and Agent consumer checks (CLI, live and static HTTP surfaces, MCP stdio). Invoke with `--persona admin|agent|all`; see `admin/SKILL.md` and `agent/SKILL.md`.

## Maintenance loop

Run `/maintain-verification-skill` periodically to keep the feature map and matrix aligned with new routes, directives, CLI commands, and personas.
