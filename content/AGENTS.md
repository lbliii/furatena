<!-- generated from .stewards/manifest.toml — edit the manifest, not this file -->

# Steward: content

Owns: code: `content/` · tests: `tests/test_chirp_docs_content_lint.py`, `tests/test_docs_journeys.py`, `tests/test_visibility_audit.py` · docs: `content/`
- Published source content retains valid IR, content lint, visibility, and documented user journeys. — `uv run pytest tests/test_chirp_docs_content_ir.py tests/test_chirp_docs_content_lint.py tests/test_docs_journeys.py -q`
- Front matter, links, directives, navigation, audience, edition, and visibility agree with catalog policy and source-backed behavior.
- Docs distinguish shipped behavior, compatibility promises, pilots, roadmap, and generated reference material.
