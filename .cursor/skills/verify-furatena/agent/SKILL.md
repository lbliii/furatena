---
name: verify-furatena-agent
description: Verify Furatena from the Agent consumer persona (llms.txt, llms-full.txt, markdown exports, routes.json, catalog.json, tools.json, openapi.json, MCP server, fura check --agent-only, and retrieval evals).
---

# Verify Furatena — Agent Consumer Persona

Verifies every machine-readable surface Furatena serves to coding and retrieval agents.

## Deterministic checks (pass/fail gate)

Start a dedicated live server on port `8775` (never `8140`) as described in the Admin skill. To also check the static export:

```sh
PYTHON_GIL=0 .venv/bin/fura --app-root app build --full /tmp/furatena-agent-export
.venv/bin/python -c "import http.server,functools; http.server.ThreadingHTTPServer(('127.0.0.1',8776), functools.partial(http.server.SimpleHTTPRequestHandler, directory='/tmp/furatena-agent-export')).serve_forever()" &
STATIC_PID=$!
```

Then run the helper, which performs every check below against the live server (and the static export when `--static-url` is given):

```sh
PYTHON_GIL=0 .venv/bin/python scripts/verify/persona_checks.py --persona agent \
  --live-url http://127.0.0.1:8775 --static-url http://127.0.0.1:8776 --run-suites \
  --output .verify-artifacts/agent/<run-id>
```

1. **Agent contract & MCP check:** `PYTHON_GIL=0 .venv/bin/fura --app-root app check --agent-only --json` exits `0` with `"ok": true` and `agent_error_count` 0.
2. **Built-in retrieval evals:** `PYTHON_GIL=0 .venv/bin/fura --app-root app evals --category prose_docs --no-autodoc --json` exits `0` with nonzero `case_count` and `fail_count` 0.
3. **HTTP / static agent endpoints (live server and static export):**
   - `GET /llms.txt`, `/llms-full.txt`, `/llms/furatena.txt`, `/llms/shared.txt` -> HTTP 200, non-empty
   - `GET /index.md`, `/docs.md`, and a per-page route such as `/docs/get-started/installation.md` -> HTTP 200, clean Markdown (starts with a heading, no HTML chrome)
   - `GET /routes.json`, `/catalog.json`, `/tools.json`, `/structure.json`, `/surface.json`, `/search.json`, `/semantic.json` -> HTTP 200, valid JSON
   - `GET /reference-data/openapi.json` -> HTTP 200, OpenAPI JSON with `openapi` and `paths` (`/openapi.json` is not a route)
   - Every internal link in `/llms.txt`, the mount indexes, and the `tools.json` `*_url` fields resolves with HTTP 200. Do not scan `/llms-full.txt` for links: it is the full corpus and includes code samples and lint examples that intentionally point at starter or missing pages.
4. **Live-only query endpoints:**
   - `GET /catalog/retrieve?id=<node_id>` (for example `id=furatena:latest:docs/get-started/installation`) -> HTTP 200 with `node_id` and `chunks`. `retrieve` takes a node `id`, not a search query `q`; `?q=` returns 400 `missing node id`.
   - `GET /search/semantic?q=quickstart` -> HTTP 200 with nonzero `count`.
   - Both return 404 from a static export, which ships files only.
5. **MCP server over stdio:** `fura --app-root app mcp` answers `initialize`, `tools/list` (includes `semantic_search` and `retrieve_node`), `tools/call semantic_search` for "quickstart", and `resources/read fura://catalog/nodes`.
6. **Agent-score workflow parity:** `make ci-agent`.

Stop only the servers you started, by PID.

## Advisory critique rubric (report only, not a gate)

- **Token efficiency:** is `/llms.txt` concise and well-structured, or bloated with boilerplate?
- **Markdown cleanliness:** do `/*.md` exports preserve headings, code fences, and links without raw HTML or directive syntax noise?
- **Discovery:** can a cold agent discover every tool and route from `/llms.txt`, `/tools.json`, and `/routes.json` without guessing URLs?

See feature map: [`../features/agent.md`](../features/agent.md).
