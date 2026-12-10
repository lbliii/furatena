<!-- generated from .stewards/manifest.toml — edit the manifest, not this file -->

# Steward: app

Owns: code: `app/run`, `app/export`, `app/preview`, `app/templates/`, `app/theme/`, `app/locales/` · tests: `tests/test_chirp_docs_runtime.py`, `tests/test_chirp_docs_response_conformance.py` · docs: `docs/APP-README.md`, `docs/RAILWAY.md`
- The live application preserves catalog runtime, render-context, and response-conformance behavior. — `uv run pytest tests/test_chirp_docs_runtime.py tests/test_render_context.py tests/test_chirp_docs_response_conformance.py -q`
- `app/content/`, `app/templates/`, `app/theme/`, and runtime scripts are source; generated cache, preview, frozen, and public trees are not.
- Live and exported routes use the same catalog identity, visibility, base-path, asset, and response contracts.
