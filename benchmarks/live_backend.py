"""Measure first and repeated in-process HTTP reads of a live local catalog."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import platform
import statistics
import tempfile
from pathlib import Path
from time import perf_counter

from chirp.testing import TestClient

from furatena.catalog.benchmarks import assert_free_threading, generate_synthetic_corpus
from furatena.catalog.docs_app import DocsApp
from furatena.catalog.runtime import ServeConfig, ServeMode


async def measure(root: Path, pages: int, repeats: int) -> None:
    if repeats < 1:
        raise ValueError("repeats must be positive")
    generate_synthetic_corpus(root, page_count=pages)
    config = root / "docs.yaml"
    config.write_text(
        "site:\n  name: Benchmark\ntheme:\n  id: furatena\n"
        "mounts:\n  - id: bench\n    default: true\n    content_root: content\n"
    )
    docs = DocsApp.from_paths(
        config,
        repo_root=root,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
        workers=1,
    )
    client = TestClient(docs.create_app())
    print(platform.platform(), platform.python_version(), len(docs.catalog.nodes), repeats)
    await client.get("/robots.txt")
    paths = (
        "/catalog.json",
        "/catalog/query.json?tag=benchmark",
        "/search.json",
        "/search.json?q=documentation",
        "/structure.json",
        "/llms-full.txt",
    )
    expected: dict[str, bytes] = {}
    first: dict[str, float] = {}
    samples: dict[str, list[float]] = {path: [] for path in paths}
    rounds = []
    for index in range(repeats + 1):
        total = 0.0
        for path in paths:
            start = perf_counter()
            response = await client.get(path)
            elapsed = (perf_counter() - start) * 1000
            assert response.status == 200 and isinstance(response.body, bytes), path
            if not index:
                expected[path] = response.body
                first[path] = elapsed
                if path.startswith("/search.json?"):
                    assert json.loads(response.body)["results"]
                if path in {"/search.json", "/catalog.json"}:
                    assert json.loads(response.body)["page_count"] == pages
            else:
                assert response.body == expected[path], path
                samples[path].append(elapsed)
                total += elapsed
        if index:
            rounds.append(total)
    for path, body in expected.items():
        print(
            path,
            len(body),
            hashlib.sha256(body).hexdigest()[:16],
            f"first {first[path]:.3f} ms, warm median {statistics.median(samples[path]):.3f} ms",
        )
    print(f"Warm round median {statistics.median(rounds):.3f} ms")

    # Different inputs force new rankings even after the index is warm.
    distinct = []
    for index in range(repeats):
        term = f"page-{index % pages:05d}-{index}"
        start = perf_counter()
        response = await client.get(f"/search.json?q={term}")
        distinct.append((perf_counter() - start) * 1000)
        assert response.status == 200 and json.loads(response.text)["query"] == term
    print(f"Distinct search median {statistics.median(distinct):.3f} ms")


if __name__ == "__main__":
    assert_free_threading()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages", type=int, default=1000)
    parser.add_argument("--repeats", type=int, default=21)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        asyncio.run(measure(Path(directory).resolve(), args.pages, args.repeats))
