<!-- generated from .stewards/manifest.toml — edit the manifest, not this file -->

# Agent Constitution — Furatena

Ordinary work: this map plus the scoped map on the path you change.
Do not open `.stewards/PROTOCOL.md` or `.stewards/manifest.toml` unless the task is an explicit review/audit or steward-network maintenance.

## Commands

- `make preflight` checks format, ruff, import boundaries, the internal-import ratchet, and `make ty-ratchet`. It does not run tests.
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
- Explicit review only: `.stewards/PROTOCOL.md`.
