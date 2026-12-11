<!-- generated from .stewards/manifest.toml — edit the manifest, not this file -->

# Steward: benchmarks

Owns: code: `benchmarks/` · tests: `tests/test_benchmark_harness.py`, `tests/test_author_benchmark_harness.py`, `tests/test_retrieval_benchmarks.py` · docs: `docs/PERFORMANCE.md`, `docs/AGENT_SCORE.md`
- Catalog, author-runtime, and retrieval benchmark harnesses return reproducible report shapes. — `uv run pytest tests/test_benchmark_harness.py tests/test_author_benchmark_harness.py tests/test_retrieval_benchmarks.py -q`
- Benchmark changes state environment, corpus, warmup, sample count, metric units, and comparison baseline.
- Threshold or baseline updates require measured evidence and must not hide correctness failures.
