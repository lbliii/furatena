<!-- generated from .stewards/manifest.toml — edit the manifest, not this file -->

# Steward: github

Owns: code: `.github/workflows/` · tests: `tests/test_ci_lanes.py`, `tests/test_release_publishing.py` · docs: `docs/CI.md`, `docs/RELEASING.md`, `docs/PR_PREVIEW_SECURITY.md`
- Documented CI and release workflows retain required jobs, permissions, and publishing gates. — `uv run pytest tests/test_ci_lanes.py tests/test_release_publishing.py -q`
- Workflow jobs call repository-owned commands, pin permissions deliberately, and isolate untrusted code from credentials and publishing identities.
- Pages and release gates, artifact retention, OIDC provenance, tag validation, and concurrency behavior move with `docs/CI.md` and `docs/RELEASING.md`.
