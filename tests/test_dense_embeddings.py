"""Tests for optional dense embeddings, versioned snapshots, and RRF blending."""

from __future__ import annotations

from pathlib import Path

import pytest

from furatena.catalog.chunks import DocChunk
from furatena.catalog.dense_embeddings import (
    SNAPSHOT_SCHEMA_VERSION,
    SUPPORTED_ONNX_MODELS,
    DenseVectorIndex,
    blend_keyword_and_dense,
)
from furatena.catalog.embedding_providers import EmbeddingProviderMetadata
from furatena.catalog.models import DocNode

np = pytest.importorskip("numpy")


def _sample_nodes() -> list[DocNode]:
    return [
        DocNode(
            url="/docs/middleware/",
            slug="middleware",
            title="Middleware Pipeline",
            description="Wrap request handlers with before and after hooks.",
            layout="docs",
            weight=10,
            section="docs",
            tags=frozenset({"middleware"}),
            body_md="Configure middleware with app.add_middleware(AuthMiddleware).",
            body_html="<p>Configure middleware with app.add_middleware(AuthMiddleware).</p>",
            toc=(),
            source_path="content/docs/middleware.md",
            mount="app",
            edition="latest",
        ),
        DocNode(
            url="/docs/caching/",
            slug="caching",
            title="Response Caching",
            description="Cache rendered HTML fragments.",
            layout="docs",
            weight=20,
            section="docs",
            tags=frozenset({"caching"}),
            body_md="Set Cache-Control headers for static and fragment responses.",
            body_html="<p>Set Cache-Control headers for static and fragment responses.</p>",
            toc=(),
            source_path="content/docs/caching.md",
            mount="app",
            edition="latest",
        ),
    ]


def test_supported_models_have_permissive_licenses() -> None:
    assert SUPPORTED_ONNX_MODELS["multilingual-e5-small"].license == "MIT"
    assert SUPPORTED_ONNX_MODELS["paraphrase-multilingual-MiniLM-L12-v2"].license == "Apache-2.0"


def test_dense_snapshot_round_trip_and_cutoff(tmp_path: Path) -> None:
    nodes = _sample_nodes()
    chunks = [
        DocChunk(
            chunk_id=f"{n.slug}#0",
            node_id=n.slug,
            url=n.url,
            title=n.title,
            heading=n.title,
            text=n.body_md,
            mount=n.mount,
            edition=n.edition,
        )
        for n in nodes
    ]
    meta = EmbeddingProviderMetadata(
        id="test-dense",
        version="1",
        kind="local",
        model="toy-4d",
        deterministic=True,
        external=False,
    )
    vecs = np.array([[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0]], dtype=np.float32)

    def encode(q: str):
        if "middleware" in q.lower() or "hook" in q.lower():
            return np.array([0.98, 0.02, 0.0, 0.0], dtype=np.float32)
        if "sourdough" in q.lower():
            return np.array([0.0, 0.0, 1.0, 0.0], dtype=np.float32)
        return np.array([0.0, 0.99, 0.0, 0.0], dtype=np.float32)

    idx = DenseVectorIndex(
        chunks, vecs, provider=meta, encode_query=encode, min_score=0.5, license_name="Apache-2.0"
    )
    snap = idx.save_snapshot(tmp_path)
    assert snap.schema_version == SNAPSHOT_SCHEMA_VERSION
    assert snap.dimensions == 4
    assert snap.quantization == "float16"

    loaded = DenseVectorIndex.load_snapshot(
        tmp_path, chunks, provider=meta, encode_query=encode, min_score=0.5
    )
    assert loaded is not None
    assert loaded.search("how do I add a request hook?")[0].chunk.url == "/docs/middleware/"
    assert loaded.search("how to bake sourdough bread") == []

    hits = blend_keyword_and_dense(nodes, loaded, "app.add_middleware")
    assert hits and hits[0].node.url == "/docs/middleware/"
    assert blend_keyword_and_dense(nodes, loaded, "how to bake sourdough bread") == []
