<!-- generated from .stewards/manifest.toml — edit the manifest, not this file -->

# Steward: themes

Owns: code: `src/furatena/themes/` · tests: `tests/test_theme_pack.py`, `tests/test_theme_preset.py`, `tests/test_theme_lint.py` · docs: `docs/THEMING.md`
- Theme packs, presets, lint, package paths, and catalog rendering contracts remain synchronized. — `uv run pytest tests/test_builtin_layouts.py tests/test_kida_component_seams.py tests/test_chirp_docs_theming.py tests/test_chirp_docs_template_stack.py tests/test_theme_lint.py tests/test_theme_pack.py tests/test_theme_preset.py -q`
- Theme packs declare stable identity and assets; missing, colliding, or unsafe paths fail before rendering.
- Default and optional themes share semantic view contracts even when their presentation differs.
