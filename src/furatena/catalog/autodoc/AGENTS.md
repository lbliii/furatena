<!-- generated from .stewards/manifest.toml — edit the manifest, not this file -->

# Steward: autodoc

Owns: code: `src/furatena/catalog/autodoc/` · tests: `tests/test_chirp_contract_inventory.py`, `tests/test_docs_reference.py` · docs: `docs/AUTHORING.md`
- Autodoc inventory and generated reference behavior remains covered through supported source contracts. — `uv run pytest tests/test_chirp_contract_inventory.py tests/test_docs_reference.py -q`
- Extraction never imports arbitrary project code when static analysis can answer safely.
- Generated members preserve stable identity, signatures, ordering, provenance, and actionable unsupported-shape diagnostics.
