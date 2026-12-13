<!-- generated from .stewards/manifest.toml — edit the manifest, not this file -->

# Steward: catalog

Owns: code: `src/furatena/catalog/*.py` · tests: `tests/test_chirp_docs_catalog_surfaces.py`, `tests/test_chirp_docs_graph_structure.py`, `tests/test_chirp_docs_static_export.py` · docs: `docs/DUAL_IR.md`, `docs/DCP.md`, `docs/VIEWS.md`
- Catalog behavior remains coherent across live routes, generated references, response contracts, and static delivery. — `make ci-contract`
- Trace changed values from source through Content IR, graph/policy transforms, render context, and every reached output surface.
- Identity, visibility, base paths, provenance, incremental invalidation, and atomic publication remain deterministic.
- Flat catalog modules stay cohesive; do not create a new subsystem or configuration axis without an explicit boundary decision.
