<!-- generated from .stewards/manifest.toml — edit the manifest, not this file -->

# Agent Constitution — Furatena

Ordinary work: this map plus the scoped map on the path you change.
Do not open `.stewards/PROTOCOL.md` or `.stewards/manifest.toml` unless the task is an explicit review/audit or steward-network maintenance.

## Commands

- Before editing for a new task, run `sh .stewards/start-worktree.sh UNIQUE-TOPIC` with a new lowercase name. Work only in the returned checkout. Stop if fetching fails. Keep the primary checkout on `main`, with no task edits, commits or branch switches.
- A worktree created for this task by the client qualifies only after `git fetch origin main` succeeds and you verify it is linked, clean and at `origin/main`. Continue an existing task in its own worktree. Preserve other agents' checkouts.
- For each UI increment, apply [the design review](docs/DESIGN.md#review-each-ui-change) before editing and before handoff. Identify the user action, the applicable rule and a reference control. Verify the result and side effects in the live UI. Studio saves private drafts automatically and keeps Review separate.
- Use `make design-watch` while editing Studio controls or `make design-lint` for a single check. Run `make preflight` before committing. It includes `make design-check` (one Chromium layout and autosave test), format, Ruff, import boundaries and the ty ratchet.
- `make ci-fast` is the fast lane. Later lanes include `make ci-contract`, `make ci-export`, and `make ci-release`. `make test` is the full suite.
- `uv run python .stewards/project.py --check` and `uv run python .stewards/verify.py --coverage`.

## Gotchas

- Use free-threaded CPython 3.14 with `PYTHON_GIL=0` and install development dependencies through `uv sync --group dev`.
- Add `changelog.d/ISSUE.TYPE.md` for user-, operator-, security-, or documentation-visible changes.
- Generated output under `app/public/`, `app/frozen/`, `app/.preview/`, `pdf-proof/`, `build/`, and `dist/` is not product source.
- Public, draft, private, protected, and archived visibility is a cross-surface contract, not a template preference.
- Do not add noqa, type-ignore, or baseline increases merely to pass a gate.

## Pointers

- Nested maps are generated from `.stewards/manifest.toml`. Pillars, search policy, and stop-and-ask stay there.
- Start at `docs/contributor-factory.md`. Lanes: `docs/CI.md`. Dual IR: `docs/DUAL_IR.md`.
- Principles: `docs/PRODUCT.md`, `docs/DESIGN.md`, `SECURITY.md`. Verify skills: `.cursor/skills/verify-furatena/SKILL.md` (Codex symlink at `.agents/skills/verify-furatena`).
- Explicit review only: `.stewards/PROTOCOL.md`.
