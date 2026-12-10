<!-- generated from .stewards/manifest.toml — edit the manifest, not this file -->

# Steward: migrations

Owns: code: `src/furatena/catalog/migrate/` · tests: `tests/test_chirp_docs_mdx_migration.py`, `tests/test_migration_playbooks.py` · docs: `docs/MIGRATION_PILOTS.md`, `docs/COMPATIBILITY.md`
- MDX migration and migration playbooks retain deterministic analysis and remediation coverage. — `uv run pytest tests/test_chirp_docs_mdx_migration.py tests/test_migration_playbooks.py -q`
- Reports distinguish safe automatic rewrites, review-required remediation, unsupported constructs, and unchanged content.
- Migration output preserves source locations and offers a rollback or dry-run story before any mutation.
