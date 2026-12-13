<!-- generated from .stewards/manifest.toml — edit the manifest, not this file -->

# Steward: templates

Owns: code: `src/furatena/catalog/_templates/` · tests: `tests/test_chirp_docs_template_stack.py`, `tests/test_chirp_docs_views.py`, `tests/test_kida_component_seams.py` · docs: `docs/THEMING.md`, `docs/VIEWS.md`
- Built-in templates preserve Kida component seams, view models, and response-shape contracts. — `uv run pytest tests/test_builtin_layouts.py tests/test_kida_component_seams.py tests/test_chirp_docs_theming.py tests/test_chirp_docs_template_stack.py tests/test_theme_lint.py tests/test_theme_pack.py tests/test_theme_preset.py -q`
- Template variables come from typed render contexts; missing values fail with actionable diagnostics.
- Full pages, fragments, static output, and theme overrides preserve semantic markup and required assets.
