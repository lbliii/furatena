<!-- generated from .stewards/manifest.toml — edit the manifest, not this file -->

# Steward: cli

Owns: code: `src/furatena/cli/*.py` · tests: `tests/test_cli_entrypoint_smoke.py`, `tests/test_fura_cli_standalone.py` · docs: `README.md`, `docs/CLI_CONTRACT.md`
- The fura entry point remains importable, scriptable, and runnable outside the checkout. — `uv run pytest tests/test_cli_entrypoint_smoke.py tests/test_fura_cli_standalone.py -q`
- CLI imports remain cheap and command modules own their flags and handlers without eager-loading unrelated capabilities.
- Human and machine output preserve stdout/stderr separation, stable fields, actionable recovery, and no secret leakage.
