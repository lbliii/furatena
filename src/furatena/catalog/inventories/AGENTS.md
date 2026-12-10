<!-- generated from .stewards/manifest.toml — edit the manifest, not this file -->

# Steward: inventories

Owns: code: `src/furatena/catalog/inventories/` · tests: `tests/test_chirp_docs_link_and_inventory_contracts.py`, `tests/test_docs_inventory.py` · docs: `docs/DCP.md`
- Inventory import, export, link, and documentation inventory contracts remain compatible. — `uv run pytest tests/test_chirp_docs_link_and_inventory_contracts.py tests/test_docs_inventory.py -q`
- Inventory identity, targets, anchors, versions, serialization, and cache invalidation remain stable and diagnosable.
- Private or untrusted inventory data never becomes a public cross-reference by accident.
