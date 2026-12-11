<!-- generated from .stewards/manifest.toml — edit the manifest, not this file -->

# Steward: references

Owns: code: `src/furatena/catalog/references/` · tests: `tests/test_chirp_docs_reference_resolution.py` · docs: `docs/ROUTES.md`, `docs/DCP.md`
- Reference resolution preserves local, mounted, inventory, ambiguity, and missing-target behavior. — `uv run pytest tests/test_chirp_docs_reference_resolution.py -q`
- Resolution order, ambiguity, missing-target diagnostics, version context, and base paths are explicit contracts.
- A resolved link retains enough provenance to audit which source and inventory supplied it.
