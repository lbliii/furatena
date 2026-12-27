"""Measure first and distinct search requests on an existing frozen docs site."""

from __future__ import annotations

import asyncio
import hashlib
import json
import platform
import statistics
from pathlib import Path
from time import perf_counter

from chirp.testing import TestClient

from furatena.catalog.benchmarks import assert_free_threading
from furatena.catalog.docs_app import DocsApp
from furatena.catalog.runtime import ServeConfig, ServeMode

_QUERIES = (
    "installation",
    "autodoc",
    "navigation",
    "deployment",
    "quickstart",
    "sitemap",
    "middleware",
    "catalog",
    "editions",
    "markdown",
    "permissions",
    "search index",
    "static export",
    "page metadata",
    "missingresultxyz",
    "AccessPolicy",
    "furatena.catalog",
    "versioned guides",
    "author mode",
    "team roles",
    "remote shards",
)


async def measure(root: Path) -> None:
    app = root / "app"
    frozen = app / "frozen"
    if not (frozen / "catalog.json").is_file():
        raise RuntimeError("Build the catalog with fura build --catalog-only before measuring.")
    docs = DocsApp.from_paths(
        app / "docs.yaml",
        repo_root=root,
        autodoc=False,
        workers=1,
        serve=ServeConfig(ServeMode.PREVIEW, frozen, True, False),
    )
    client = TestClient(docs.create_app())
    await client.get("/readyz")
    print(platform.platform(), platform.python_version(), len(docs.catalog.nodes), "pages")
    for route in ("/search.json", "/search/semantic"):
        times = []
        results = []
        for query in _QUERIES:
            start = perf_counter()
            response = await client.get(route, query={"q": query})
            times.append((perf_counter() - start) * 1000)
            assert response.status == 200, route
            data = json.loads(response.text)
            assert data["query"] == query
            results.append([(hit["node_id"], hit["score"]) for hit in data["results"]])
        assert results[0]
        digest = hashlib.sha256(json.dumps(results).encode()).hexdigest()[:16]
        print(
            route,
            f"first {times[0]:.3f} ms, distinct median {statistics.median(times[1:]):.3f} ms",
            digest,
            flush=True,
        )


if __name__ == "__main__":
    assert_free_threading()
    asyncio.run(measure(Path.cwd()))
