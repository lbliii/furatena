<!-- generated from .stewards/manifest.toml — edit the manifest, not this file -->

# Steward: roles

Owns: code: `src/furatena/catalog/roles/` · tests: `tests/test_chirp_docs_directives.py`, `tests/test_chirp_docs_reference_resolution.py` · docs: `docs/AUTHORING.md`
- Inline role and cross-reference behavior remains covered with directive and resolver contracts. — `uv run pytest tests/test_chirp_docs_directives.py tests/test_chirp_docs_list_table.py -q`
- Role registration, target parsing, display text, unresolved behavior, escaping, and link extraction move together.
- Roles do not smuggle trusted HTML or skip the central reference resolver.
