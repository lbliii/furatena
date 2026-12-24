---
name: verify-furatena-admin
description: Verify Furatena from the Admin/operator persona (docs.yaml configuration, /docs/_author/settings, sessions and auth/RBAC, /healthz and /readyz, Railway template, and private image).
---

# Verify Furatena — Admin / Operator Persona

Verifies configuration, operator health/control endpoints, session/auth boundaries, and deployment packaging.

## Deterministic checks (pass/fail gate)

Start a dedicated live server first (never port `8140`, the owner's live preview) and record its PID:

```sh
PYTHON_GIL=0 .venv/bin/fura --app-root app serve --host 127.0.0.1 --port 8775 &
SERVER_PID=$!
curl -sf http://127.0.0.1:8775/readyz
```

Then run the helper, which performs every check below and writes `summary.json` and `SUMMARY.md`:

```sh
PYTHON_GIL=0 .venv/bin/python scripts/verify/persona_checks.py --persona admin \
  --live-url http://127.0.0.1:8775 --run-suites --output .verify-artifacts/admin/<run-id>
```

1. **Configuration & route contract:** `PYTHON_GIL=0 .venv/bin/fura --app-root app check` exits `0`.
2. **Operator endpoints (live server):**
   - `GET /healthz` -> HTTP 200, JSON
   - `GET /readyz` -> HTTP 200, JSON
   - `GET /deployment-profiles.json` -> HTTP 200, valid JSON
   - `GET /catalog/operational-status.json` -> HTTP 200, valid JSON
   - `GET /catalog/source-health.json` -> HTTP 200, valid JSON
   - `GET /_fura/content/status` -> HTTP **404** on a normal local `fura serve`. Only managed-content deployments (`FURA_CONTENT_REPOSITORY` set) expose it, where it returns 200. Check it only against such a deployment.
3. **Brand/standards settings & visibility safety:**
   - `GET /docs/_author/settings` (when `brand: true` or `standards: true` in `app/docs.yaml`) -> HTTP 200 for the loopback admin. The HTML shell says "Loading site settings…"; confirm the Brand kit UI renders with Playwright Chromium (`async_playwright`, wait for `load`, not `networkidle`).
   - `POST /docs/_author/settings` without a CSRF token -> HTTP 403.
   - Remote/anonymous denial and role boundaries: `tests/test_site_settings.py` (the helper runs it with `--run-suites`).
   - Public safety suite: `make ci-public-safety`.
4. **Deployment artifacts (when Dockerfile / railway.toml / packaging changed):**
   - `scripts/verify_template_spec.py` (Railway template conformance) -> exit 0, `"ok": true`.
   - `scripts/verify-unprivileged-image.sh IMAGE@sha256:DIGEST` needs a Docker daemon and a published image digest. Report it skipped/unproven when either is missing.

Stop only the server you started: `kill "$SERVER_PID"`.

## Advisory critique rubric (report only, not a gate)

- **No-SSH diagnosability:** can an operator diagnose a broken mount or stale catalog solely from `/healthz`, `/readyz`, and `/catalog/operational-status.json`?
- **Safe defaults:** are remote mutation and private-content boundaries fail-closed without surprising config traps?
- **Upgrade clarity:** do config errors in `docs.yaml` name the exact key and schema expectation? Probe with a copy of the repo layout (a copy of `app/` alone breaks `../data` and `../content` paths).

See feature map: [`../features/admin.md`](../features/admin.md).
