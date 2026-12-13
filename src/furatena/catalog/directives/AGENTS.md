<!-- generated from .stewards/manifest.toml — edit the manifest, not this file -->

# Steward: directives

Owns: code: `src/furatena/catalog/directives/` · tests: `tests/test_chirp_docs_directives.py`, `tests/test_chirp_docs_list_table.py`, `tests/test_safe_html_boundaries.py` · docs: `docs/AUTHORING.md`, `docs/SAFE_HTML_BOUNDARIES.md`
- Supported directives and list tables retain parsed, rendered, linked, and malformed-input coverage. — `uv run pytest tests/test_chirp_docs_directives.py tests/test_chirp_docs_list_table.py -q`
- Directive registration, parsing, node shape, HTML output, link extraction, errors, docs, and tests move together.
- Includes remain bounded and provenance-aware; raw HTML and embeds never bypass trust or visibility policy.
