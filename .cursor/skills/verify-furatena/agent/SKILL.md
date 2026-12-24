---
name: verify-furatena-agent
description: Verify Furatena from the Agent consumer persona (llms.txt, llms-full.txt, markdown exports, routes.json, catalog.json, tools.json, MCP server, fura check --agent-only, and retrieval evals).
---

# Verify Furatena — Agent Consumer Persona

Verifies every machine-readable surface Furatena serves to coding and retrieval agents.

## Deterministic checks (pass/fail gate)

1. **Agent contract & MCP check:**
   ```sh
   PYTHON_GIL=0 .venv/bin/fura --app-root app check --agent-only --json
   ```
   Expect exit code `0` and valid JSON report with zero contract errors.
2. **Built-in retrieval evals:**
   ```sh
   PYTHON_GIL=0 .venv/bin/fura --app-root app evals --category prose_docs --no-autodoc --json
   ```
   Expect nonzero case count and 0 failures.
3. **HTTP / static agent endpoints (against local server or static export):**
   - `GET /llms.txt` -> HTTP 200, non-empty Markdown index
   - `GET /llms-full.txt` -> HTTP 200, non-empty corpus
   - `GET /index.md` and `GET /docs.md` -> HTTP 200, clean Markdown (no HTML chrome leakage)
   - `GET /routes.json`, `GET /catalog.json`, `GET /tools.json`, `GET /search.json` -> HTTP 200, valid JSON
   - `GET /catalog/retrieve?q=quickstart` (live server) -> HTTP 200, non-empty ranked hits
4. **Agent-score workflow parity:** `make ci-agent`.

## Advisory critique rubric (report only, not a gate)

- **Token efficiency:** is `/llms.txt` concise and well-structured, or bloated with boilerplate?
- **Markdown cleanliness:** do `/*.md` exports preserve headings, code fences, and links without raw HTML or directive syntax noise?
- **Discovery:** can a cold agent discover every tool and route from `/llms.txt`, `/tools.json`, and `/routes.json` without guessing URLs?

See feature map: [`../features/agent.md`](../features/agent.md).
