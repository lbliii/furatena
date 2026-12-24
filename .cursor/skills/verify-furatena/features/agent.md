# Agent consumer (machine-readable docs and MCP)

An AI coding or retrieval agent consumes Furatena documentation through `/llms.txt`, `/llms-full.txt`, per-page `/*.md` exports, JSON manifests (`/routes.json`, `/catalog.json`, `/tools.json`, `/search.json`), `/reference-data/openapi.json`, retrieval endpoints, and the MCP server.

## Sub-features

- `agent-llms` serves `/llms.txt`, `/llms-full.txt`, and per-mount `/llms/{mount_file}`.
- `agent-markdown` serves clean Markdown at `/index.md`, `/docs.md`, and per-page `.md` routes.
- `agent-manifests` serves `/routes.json`, `/catalog.json`, `/tools.json`, `/structure.json`, `/surface.json`, `/search.json`, `/semantic.json`, and `/reference-data/openapi.json`.
- `agent-contracts` validates agent-facing contracts via `fura check --agent-only --json`.
- `agent-retrieval-evals` runs deterministic retrieval fixtures via `fura evals --category prose_docs --no-autodoc --json`, `/search/semantic?q=`, and `/catalog/retrieve?id=` (live server only).
- `agent-mcp` answers MCP JSON-RPC over stdio from `fura mcp`.

## How to get to it (user POV)

- Fetch `/llms.txt`, `/routes.json`, `/tools.json`, or `/*.md` over HTTP from a live or static deployment.
- Connect an MCP client to `fura mcp` or run `fura recipes --json`.

## Driving it with fura CLI and curl

Preconditions:

- `.venv/bin/fura` installed with `PYTHON_GIL=0`, and `fura serve` on `127.0.0.1:8775`; optionally a static export served on `127.0.0.1:8776` with `http.server.ThreadingHTTPServer`.

- **Run the whole persona.** `PYTHON_GIL=0 .venv/bin/python scripts/verify/persona_checks.py --persona agent --live-url http://127.0.0.1:8775 --static-url http://127.0.0.1:8776 --run-suites --output .verify-artifacts/agent/<run-id>`. Expect exit code `0` and no `fail` rows in `SUMMARY.md`.
- **Run agent contract check.** Run `PYTHON_GIL=0 .venv/bin/fura --app-root app check --agent-only --json`. Expect exit code `0` and zero contract errors.
- **Run built-in retrieval evals.** Run `PYTHON_GIL=0 .venv/bin/fura --app-root app evals --category prose_docs --no-autodoc --json`. Expect exit code `0` and nonzero cases.
- **Verify HTTP/static artifacts.** Fetch `/llms.txt`, `/llms-full.txt`, `/index.md`, `/docs.md`, `/routes.json`, `/catalog.json`, `/tools.json`, and `/reference-data/openapi.json`. Expect HTTP 200 and non-empty valid text/JSON.
- **Verify live retrieval.** Fetch `/search/semantic?q=quickstart` and `/catalog/retrieve?id=furatena:latest:docs/get-started/installation` from the live server. Expect HTTP 200 and hits.
- **Verify MCP.** Drive `fura --app-root app mcp` over stdio with `initialize`, `tools/list`, `tools/call`, and `resources/read`.
- **Verify CI agent lane.** Run `PYTHON_GIL=0 make ci-agent`. Expect exit code `0`.
- **Proof & cleanup.** Save JSON outputs and HTTP status summaries to `.verify-artifacts/agent/<run-id>/`.

## Gotchas

- `fura check --agent-only` validates contracts, not search ranking quality; run `fura evals` or `make retrieval-benchmark` for retrieval quality.
- `/catalog/retrieve` takes a node `id`; `?q=` returns 400 `missing node id`. Use `/search/semantic?q=` for query search.
- `/llms-full.txt` embeds code samples (`[code:...]` blocks) and lint examples with links to starter or missing pages; link checks over it report false failures.
- Do not confuse this repo's development verify skill (`.cursor/skills/verify-furatena/`) with the end-user content-check Stop hook plugin (`plugins/furatena-verify/`).
- On a busy host, live /search.json took 8-57 s per request and the server logged 500 when a client gave up at 60 s; the static export serves the same file in milliseconds. The helper allows 180 s per request.
