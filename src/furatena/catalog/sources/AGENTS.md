<!-- generated from .stewards/manifest.toml — edit the manifest, not this file -->

# Steward: sources

Owns: code: `src/furatena/catalog/sources/` · tests: `tests/test_chirp_docs_sources.py`, `tests/test_chirp_docs_ast_roundtrip.py`, `tests/test_git_edition_discovery.py` · docs: `docs/DUAL_IR.md`, `docs/AUTHORING.md`, `docs/EDITIONS.md`
- Supported source formats preserve normalized structure, provenance, round-trip meaning, and deterministic discovery. — `uv run pytest tests/test_chirp_docs_sources.py tests/test_chirp_docs_ast_roundtrip.py -q`
- Adapters preserve locations, front matter, links, structure, provenance, and unsupported syntax diagnostics.
- Scanner identity, ignore rules, symlink behavior, ordering, and incremental fingerprints remain deterministic and tenant-safe.
