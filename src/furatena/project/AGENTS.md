<!-- generated from .stewards/manifest.toml — edit the manifest, not this file -->

# Steward: project

Owns: code: `src/furatena/project/` · tests: `tests/test_project_model.py`, `tests/test_starter_repositories.py` · docs: `README.md`, `content/furatena/docs/get-started/`
- The scaffolded Pages workflow and the quickstart are generated from the project model, and fura refuses to start without free-threaded Python. — `uv run pytest tests/test_project_model.py tests/test_starter_repositories.py -q`
- User-facing commands come from the project model; guarded docs and templates hold generated command blocks instead of hand-written commands.
- Deploy targets own their workflow files, and generated workflows deploy as well as build.
