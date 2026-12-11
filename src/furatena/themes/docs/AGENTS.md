<!-- generated from .stewards/manifest.toml — edit the manifest, not this file -->

# Steward: docs_layout

Owns: code: `src/furatena/themes/docs/` · tests: `tests/test_builtin_layouts.py` · docs: `docs/PRESENTATION_PACKS.md`, `src/furatena/themes/docs/README.md`
- The packaged docs layout owns every supported view and remains synchronized with the proven application templates. — `uv run pytest tests/test_builtin_layouts.py tests/test_kida_component_seams.py tests/test_chirp_docs_theming.py tests/test_chirp_docs_template_stack.py tests/test_theme_lint.py tests/test_theme_pack.py tests/test_theme_preset.py -q`
- Every supported view kind resolves without site-owned templates while preserving full and fragment response hooks.
- Application template changes move with the packaged extraction and its byte-for-byte drift proof.
