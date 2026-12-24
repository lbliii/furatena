# Admin / operator (configuration, auth, and deploy)

An administrator configures `app/docs.yaml`, manages brand/standards settings and session/RBAC boundaries, monitors live health without SSH, and deploys via the Railway template or private container image.

## Sub-features

- `admin-config` validates `app/docs.yaml`, mounts, rewrites, and theme config via `fura check`.
- `admin-health` exposes `/healthz`, `/readyz`, `/deployment-profiles.json`, `/catalog/operational-status.json`, and `/catalog/source-health.json`. `/_fura/content/status` exists only on managed-content deployments (`FURA_CONTENT_REPOSITORY` set) and returns 404 on a normal local `fura serve`.
- `admin-settings-auth` serves `/docs/_author/settings` to loopback/authenticated admins while blocking unauthorized remote mutations.
- `admin-visibility` enforces public/draft/private/protected/archived visibility across all surfaces (`make ci-public-safety`).
- `admin-deploy` validates `Dockerfile` unprivileged runtime and `railway.toml` template conformance.

## How to get to it (user POV)

- Edit `app/docs.yaml` and run `fura --app-root app check`.
- Visit `/docs/_author/settings` on loopback or an authenticated deployment.
- Poll `/healthz`, `/readyz`, and `/catalog/operational-status.json` from monitoring or Railway health checks.

## Driving it with fura CLI, curl, and repo verification scripts

Preconditions:

- Local server running on `http://127.0.0.1:8775` (for HTTP checks) and `uv sync --group dev`.

- **Run the whole persona.** `PYTHON_GIL=0 .venv/bin/python scripts/verify/persona_checks.py --persona admin --live-url http://127.0.0.1:8775 --run-suites --output .verify-artifacts/admin/<run-id>`. Expect exit code `0` and no `fail` rows in `SUMMARY.md`.
- **Validate config.** Run `PYTHON_GIL=0 .venv/bin/fura --app-root app check`. Expect exit code `0`.
- **Check operator endpoints.** Run `curl -sf http://127.0.0.1:8775/healthz`, `/readyz`, `/deployment-profiles.json`, `/catalog/operational-status.json`, and `/catalog/source-health.json`. Expect HTTP 200 and valid JSON on JSON endpoints. `/_fura/content/status` returns 404 unless the server is a managed-content deployment.
- **Check settings.** `GET /docs/_author/settings` returns 200 on loopback; the Brand kit UI renders only after JavaScript runs, so confirm it in Playwright Chromium. `POST` without a CSRF token returns 403. Session and role boundaries are covered by `tests/test_site_settings.py`.
- **Check visibility & auth safety.** Run `PYTHON_GIL=0 make ci-public-safety`. Expect all projection-safety tests to pass.
- **Check deploy specs.** Run `PYTHON_GIL=0 .venv/bin/python scripts/verify_template_spec.py` (and `sh scripts/verify-unprivileged-image.sh IMAGE@sha256:DIGEST` when Docker and a published digest are available).
- **Proof & cleanup.** Save command outputs to `.verify-artifacts/admin/<run-id>/` and stop any started server by PID.

## Gotchas

- Loopback `fura serve` grants local administrator identity by default — never bind it to `0.0.0.0` on a shared network.
- `/docs/_author/settings` requires `brand: true` or `standards: true` in `docs.yaml`.
- Unset `FURA_CONTENT_*`, `FURA_PLATFORM_ROOT`, `FURA_RUNTIME_STATE_ROOT`, `FURA_OUTPUT_ROOT`, and `FURA_FROZEN_DIR` before running checks; leftover managed-content variables make `fura check` and the settings tests fail. The helper strips them itself.
- Container image checks require a local Docker daemon; mark them skipped/unproven if Docker is not running.
