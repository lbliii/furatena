<!-- generated from .stewards/manifest.toml — edit the manifest, not this file -->

# Steward: schemas

Owns: code: `src/furatena/catalog/schemas/` · tests: `tests/test_capability_schemas.py`, `tests/test_preview_schemas.py`, `tests/test_publication_schemas.py` · docs: `docs/DCP.md`, `docs/PUBLICATION_WORKFLOW.md`
- Shipped schemas reject drift and remain synchronized with serialized contract snapshots. — `uv run pytest tests/test_capability_schemas.py tests/test_preview_schemas.py tests/test_publication_schemas.py tests/test_validation_snapshots.py -q`
- Schema changes classify compatibility and move with validators, example payloads, snapshots, and migration notes.
- Do not loosen required fields or additional-property policy merely to accept an implementation regression.
