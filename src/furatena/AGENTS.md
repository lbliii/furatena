<!-- generated from .stewards/manifest.toml — edit the manifest, not this file -->

# Steward: package

Owns: code: `src/furatena/*.py`, `pyproject.toml`, `uv.lock` · tests: `tests/test_catalog_packaging.py`, `tests/test_release_publishing.py` · docs: `README.md`, `docs/RELEASING.md`
- Installed distributions expose the declared package, fura entry point, typing and package data without checkout leakage. — `make ci-release`
- `pyproject.toml`, `uv.lock`, package data, `fura` entry point, README commands, and isolated install smoke move together.
- Optional source formats stay optional and local co-development overrides never enter committed project metadata.
