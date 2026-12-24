# Agent consumer (machine-readable docs and MCP)

An AI coding or retrieval agent consumes Furatena documentation through `/llms.txt`, `/llms-full.txt`, per-page `/*.md` exports, JSON manifests (`/routes.json`, `/catalog.json`, `/tools.json`, `/search.json`), retrieval endpoints, and the MCP server.

## Sub-features

- `agent-llms` serves `/llms.txt`, `/llms-full.txt`, and per-mount `/llms/{mount_file}`.
- `agent-markdown` serves clean Markdown at `/index.md`, `/docs.md`, and per-page `.md` routes.
- `agent-manifests` serves `/routes.json`, `/catalog.json`, `/tools.json`, `/structure.json`, `/surface.json`, and `/search.json`.
- `agent-contracts` validates agent-facing contracts via `fura check --agent-only --json`.
- `agent-retrieval-evals` runs deterministic retrieval fixtures via `fura evals --category prose_docs --no-autodoc --json` and `/catalog/retrieve`.

## How to get to it (user POV)

- Fetch `/llms.txt`, `/routes.json`, `/tools.json`, or `/*.md` over HTTP from a live or static deployment.
- Connect an MCP client to `fura mcp` or run `fura recipes --json`.

## Driving it with fura CLI and curl

Preconditions:

- `.venv/bin/fura` installed with `PYTHON_GIL=0`, and either a static export served on a threaded server or `fura serve` on `127.0.0.1:8785`.

- **Run agent contract check.** Run `PYTHON_GIL=0 .venv/bin/fura --app-root app check --agent-only --json`. Expect exit code `0` and zero contract errors.
- **Run built-in retrieval evals.** Run `PYTHON_GIL=0 .venv/bin/fura --app-root app evals --category prose_docs --no-autodoc --json`. Expect exit code `0` and nonzero cases.
- **Verify HTTP/static artifacts.** Fetch `/llms.txt`, `/llms-full.txt`, `/index.md`, `/docs.md`, `/routes.json`, `/catalog.json`, and `/tools.json`. Expect HTTP 200 and non-empty valid text/JSON.
- **Verify CI agent lane.** Run `PYTHON_GIL=0 make ci-agent`. Expect exit code `0`.
- **Proof & cleanup.** Save JSON outputs and HTTP status summaries to `.verify-artifacts/agent/<run-id>/`.

## Gotchas

- `fura check --agent-only` validates contracts, not search ranking quality; run `fura evals` or `make retrieval-benchmark` for retrieval quality.
- Do not confuse this repo's development verify skill (`.cursor/skills/verify-furatena/`) with the end-user content-check Stop hook plugin (`plugins/furatena-verify/`).
