<!-- generated from .stewards/manifest.toml — edit the manifest, not this file -->

# Steward: fixtures

Owns: code: `src/furatena/catalog/fixtures/` · tests: `tests/test_preview_fixtures.py`, `tests/test_publication_fixtures.py`, `tests/test_validation_snapshots.py` · docs: `docs/DCP.md`, `docs/PUBLICATION_WORKFLOW.md`
- Preview and publication fixtures remain schema-valid and sensitivity-tested. — `uv run pytest tests/test_preview_fixtures.py tests/test_publication_fixtures.py tests/test_validation_snapshots.py -q`
- Fixture changes prove validation sensitivity and never replace production-path assertions with snapshot blessing.
- New versions preserve explicit compatibility and migration expectations.
