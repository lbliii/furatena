<!-- generated from .stewards/manifest.toml — edit the manifest, not this file -->

# Steward: furatena_theme

Owns: code: `src/furatena/themes/furatena/` · tests: `tests/test_chirp_docs_theming.py`, `tests/test_chirp_docs_template_stack.py` · docs: `docs/THEMING.md`, `src/furatena/themes/furatena/assets/css/CSS_SCOPING_RULES.md`
- The primary theme remains compatible with semantic catalog templates and full/fragment rendering. — `uv run pytest tests/test_builtin_layouts.py tests/test_kida_component_seams.py tests/test_chirp_docs_theming.py tests/test_chirp_docs_template_stack.py tests/test_theme_lint.py tests/test_theme_pack.py tests/test_theme_preset.py -q`
- CSS remains scoped to documented theme boundaries and does not depend on accidental generated markup.
- Icons, contrast, focus, reduced motion, responsive navigation, print/PDF behavior, and dark mode move with visual changes.
