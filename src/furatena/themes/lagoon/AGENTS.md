<!-- generated from .stewards/manifest.toml — edit the manifest, not this file -->

# Steward: lagoon

Owns: code: `src/furatena/themes/lagoon/` · tests: `tests/test_chirp_docs_theming.py`, `tests/test_catalog_packaging.py` · docs: `docs/THEMING.md`
- Lagoon remains a packaged, discoverable theme with tested catalog compatibility. — `uv run pytest tests/test_builtin_layouts.py tests/test_kida_component_seams.py tests/test_chirp_docs_theming.py tests/test_chirp_docs_template_stack.py tests/test_theme_lint.py tests/test_theme_pack.py tests/test_theme_preset.py -q`
- JavaScript enhancement remains progressive; navigation, search, TOC, and theme selection work from semantic HTML first.
- Package-data changes move with entry-point metadata, asset audits, and isolated distribution smoke.
