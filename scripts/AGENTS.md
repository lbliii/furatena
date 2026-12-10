<!-- generated from .stewards/manifest.toml — edit the manifest, not this file -->

# Steward: scripts

Owns: code: `scripts/` · tests: `tests/test_ty_diagnostic_ratchet.py`, `tests/test_core_coverage_policy.py`, `tests/test_verify_live_artifacts.py` · docs: `docs/CI.md`, `docs/PERFORMANCE.md`
- Typing, coverage, and live-artifact verification scripts preserve failure-sensitive ratchets. — `uv run pytest tests/test_ty_diagnostic_ratchet.py tests/test_core_coverage_policy.py tests/test_verify_live_artifacts.py -q`
- Scripts fail closed on contract drift, name the file or surface to fix, and avoid hidden network, credential, or destructive side effects.
- Baselines and generated outputs have explicit check/update modes; update modes never run accidentally in CI.
- Private cross-package imports and private sibling-package imports stay inside scripts/internal_import_baseline.json and scripts/dependency_import_baseline.json.
