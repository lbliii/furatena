<!-- generated from .stewards/manifest.toml — edit the manifest, not this file -->

# Steward: evals

Owns: code: `src/furatena/catalog/eval_datasets/` · tests: `tests/test_retrieval_dataset.py`, `tests/test_retrieval_conformance.py`, `tests/test_afdocs_score_lane.py` · docs: `docs/AGENT_SCORE.md`
- Versioned retrieval datasets, known answers, thresholds, and score-lane behavior remain executable. — `uv run pytest tests/test_retrieval_dataset.py tests/test_retrieval_conformance.py tests/test_afdocs_score_lane.py -q`
- Known answers, thresholds, scoring semantics, dataset version, and benchmark reports change together.
- Threshold changes require measured evidence; do not weaken a gate to bless a regression.
