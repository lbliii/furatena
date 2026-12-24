---
name: verify-furatena-admin
description: Verify Furatena from the Admin/operator persona (docs.yaml configuration, /docs/_author/settings, sessions and auth/RBAC, /healthz and /readyz, Railway template, and private image).
---

# Verify Furatena — Admin / Operator Persona

Verifies configuration, operator health/control endpoints, session/auth boundaries, and deployment packaging.

## Deterministic checks (pass/fail gate)

1. **Configuration & route contract:**
   ```sh
   PYTHON_GIL=0 .venv/bin/fura --app-root app check
   ```
2. **Operator endpoints (against local server on port 8785):**
   - `GET /healthz` -> HTTP 200
   - `GET /readyz` -> HTTP 200
   - `GET /_fura/content/status` -> HTTP 200
   - `GET /deployment-profiles.json` -> HTTP 200, valid JSON
   - `GET /catalog/operational-status.json` -> HTTP 200, valid JSON
   - `GET /catalog/source-health.json` -> HTTP 200, valid JSON
3. **Brand/standards settings & visibility safety:**
   - `GET /docs/_author/settings` (when `brand: true` or `standards: true` in `app/docs.yaml`) -> accessible to loopback admin, blocked on untrusted remote without session auth.
   - Public safety suite: `make ci-public-safety`.
4. **Deployment artifacts (when Dockerfile / railway.toml / packaging changed):**
   - `scripts/verify-unprivileged-image.sh` (container build & non-root check).
   - `scripts/verify_template_spec.py` (Railway template conformance).

## Advisory critique rubric (report only, not a gate)

- **No-SSH diagnosability:** can an operator diagnose a broken mount or stale catalog solely from `/healthz`, `/readyz`, and `/catalog/operational-status.json`?
- **Safe defaults:** are remote mutation and private-content boundaries fail-closed without surprising config traps?
- **Upgrade clarity:** do config errors in `docs.yaml` name the exact key and schema expectation?

See feature map: [`../features/admin.md`](../features/admin.md).
