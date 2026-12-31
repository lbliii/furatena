"""Versioned local and external embedding-provider contracts."""

from __future__ import annotations

from dataclasses import replace
from typing import Any, cast

import pytest

from furatena.catalog.embedding_providers import (
    DEFAULT_EMBEDDING_PROVIDER,
    EmbeddingProviderError,
    EmbeddingProviderMetadata,
    ExternalEmbeddingProvider,
    LocalTfidfProvider,
    build_embedding_index,
)
from furatena.catalog.embeddings import EmbeddingIndex
from furatena.catalog.models import DocNode


def _node() -> DocNode:
    return DocNode(
        url="/docs/search/",
        slug="docs/search",
        title="Search",
        description="Search provider contracts",
        layout="doc",
        weight=1,
        section="docs",
        tags=frozenset({"search"}),
        body_md="# Search\n\nDeterministic local retrieval.",
        body_html="<h1>Search</h1><p>Deterministic local retrieval.</p>",
        toc=(),
        source_path="docs/search.md",
        body_text="Search Deterministic local retrieval.",
    )


def test_local_provider_is_default_and_exports_versioned_provenance() -> None:
    index = build_embedding_index([_node()])
    payload = index.to_json()

    assert DEFAULT_EMBEDDING_PROVIDER.metadata.id == "furatena-local-tfidf"
    assert payload["schema_version"] == 2
    assert payload["provider"] == {
        "interface_version": 1,
        "id": "furatena-local-tfidf",
        "version": "1",
        "kind": "local",
        "model": "tfidf",
        "deterministic": True,
        "external": False,
    }
    assert payload["provenance"]["chunk_count"] == len(index.chunks) >= 1
    assert len(payload["provenance"]["index_fingerprint"]) == 64
    assert index.search("deterministic", limit=1)[0].chunk.node_id == _node().node_id


def test_external_provider_uses_same_index_and_metadata_contract() -> None:
    metadata = EmbeddingProviderMetadata(
        id="example-vectors",
        version="2026-07",
        kind="external",
        model="example-embed-1",
        deterministic=False,
        external=True,
    )
    provider = ExternalEmbeddingProvider(
        metadata,
        lambda nodes, documents: EmbeddingIndex.from_nodes(nodes, documents=dict(documents or {})),
    )

    index = build_embedding_index([_node()], provider=provider)

    assert index.to_json()["provider"] == metadata.to_dict()
    assert index.search("retrieval", limit=1)


def test_external_provider_failures_are_structured_and_classified() -> None:
    metadata = EmbeddingProviderMetadata(
        id="unavailable-vectors",
        version="1",
        kind="external",
        model="remote",
        deterministic=False,
        external=True,
    )

    def fail(nodes, documents):
        raise TimeoutError("provider timed out")

    provider = ExternalEmbeddingProvider(metadata, fail)

    with pytest.raises(EmbeddingProviderError) as raised:
        build_embedding_index([_node()], provider=provider)

    assert raised.value.to_dict() == {
        "type": "EmbeddingProviderError",
        "provider_id": "unavailable-vectors",
        "stage": "index",
        "code": "provider_unavailable",
        "retryable": True,
        "message": "provider timed out",
    }


def test_external_query_failures_share_the_structured_failure_contract() -> None:
    metadata = EmbeddingProviderMetadata(
        id="query-vectors",
        version="1",
        kind="external",
        model="remote",
        deterministic=False,
        external=True,
    )

    class FailingIndex:
        chunks = ()

        def search(self, query, *, limit=12, mount=None, edition=None):
            raise ConnectionError("query transport failed")

        def get_chunk(self, chunk_id):
            return None

        def similar(self, chunk_id, *, limit=6):
            return []

        def to_json(self):
            return {"schema_version": 2}

    provider = ExternalEmbeddingProvider(metadata, lambda nodes, documents: FailingIndex())
    index = build_embedding_index([_node()], provider=provider)

    with pytest.raises(EmbeddingProviderError) as raised:
        index.search("failure")

    assert raised.value.stage == "query"
    assert raised.value.code == "provider_query_failed"
    assert raised.value.retryable is True
    assert index.to_json()["provider"] == metadata.to_dict()


def test_incompatible_index_and_interface_versions_fail_closed() -> None:
    external = EmbeddingProviderMetadata(
        id="bad-vectors",
        version="1",
        kind="external",
        model="bad",
        deterministic=False,
        external=True,
    )
    provider = ExternalEmbeddingProvider(
        external,
        lambda nodes, documents: cast(Any, object()),
    )
    with pytest.raises(EmbeddingProviderError, match="incompatible search index") as incompatible:
        build_embedding_index([_node()], provider=provider)
    assert incompatible.value.retryable is False

    unsupported = LocalTfidfProvider(
        metadata=replace(DEFAULT_EMBEDDING_PROVIDER.metadata, interface_version=2)
    )
    with pytest.raises(EmbeddingProviderError, match="unsupported embedding provider interface"):
        build_embedding_index([_node()], provider=unsupported)


def test_legacy_index_payload_loads_with_local_provider_provenance() -> None:
    current = EmbeddingIndex.from_nodes([_node()]).to_json()
    legacy = {key: value for key, value in current.items() if key not in {"provider", "provenance"}}
    legacy["version"] = 1
    legacy.pop("schema_version", None)

    loaded = EmbeddingIndex.from_json(legacy)

    assert loaded.to_json()["provider"]["id"] == "furatena-local-tfidf"
    assert loaded.fingerprint() == EmbeddingIndex.from_nodes([_node()]).fingerprint()


def test_serializing_chunks_skips_scoring_and_concurrent_queries_share_vectors() -> None:
    from concurrent.futures import ThreadPoolExecutor
    from unittest.mock import patch

    with patch.object(EmbeddingIndex, "_build", side_effect=AssertionError):
        payload = build_embedding_index([_node()]).to_json()
        index = EmbeddingIndex.from_json(payload)
        assert index.to_json() == payload
        chunk_id = index.chunks[0].chunk_id
        assert index.get_chunk(chunk_id)

    with patch.object(index, "_build", wraps=index._build) as build:
        with ThreadPoolExecutor(max_workers=4) as pool:
            queries = [pool.submit(index.search, "deterministic") for _ in range(8)]
            results = [query.result() for query in queries]
        assert results[0] and all(hits == results[0] for hits in results)
        index.similar(chunk_id)
        build.assert_called_once()
    assert index.to_json() == payload
    assert EmbeddingIndex.from_json(payload).similar(chunk_id) == index.similar(chunk_id)


def test_scoring_reuses_chunk_norms_and_preserves_cosine_weights(monkeypatch) -> None:
    import math

    from furatena.catalog.chunks import DocChunk

    def chunk(key: str, text: str) -> DocChunk:
        return DocChunk(key, key, "/", "", "", text, "docs", "latest")

    index = EmbeddingIndex(
        (
            chunk("both", "blue blue green"),
            chunk("one", "blue"),
            chunk("empty", ""),
            chunk("unrelated", "yellow"),
        )
    )
    norm = index._norm
    calls = []

    def counted(vector):
        calls.append(len(vector))
        return norm(vector)

    monkeypatch.setattr(index, "_norm", counted)
    exact, partial = index.search("blue")
    assert exact.chunk.chunk_id == "one"
    assert exact.score == pytest.approx(1)
    blue = 1 + math.log(5 / 3)
    green = 1 + math.log(5 / 2)
    assert partial.score == pytest.approx(2 * blue / math.hypot(2 * blue, green))
    assert len(calls) == len(index.chunks) + 1
    assert index.search("blue", mount="other") == []
    assert index.search("blue", edition="old") == []
    assert index.search("unknown") == []
    assert index.similar("one") == [partial]
    assert index.similar("empty") == []
    assert len(calls) == len(index.chunks) + 4


def test_postings_filter_before_cutoff_and_keep_source_order_on_ties() -> None:
    from furatena.catalog.chunks import DocChunk

    def chunk(key: str, mount: str, edition: str, title: str) -> DocChunk:
        return DocChunk(key, key, "/", title, "", "blue green", mount, edition)

    chunks = (
        chunk("other", "beta", "current", "aaa"),
        chunk("legacy", "alpha", "old", "aaa"),
        chunk("z", "alpha", "current", "Guide"),
        chunk("a", "alpha", "current", "GUIDE"),
        chunk("b", "alpha", "current", "Guide"),
    )
    index = EmbeddingIndex(chunks)
    hits = index.search("green blue green missing", mount="alpha", edition="current", limit=2)
    assert [hit.chunk for hit in hits] == list(chunks[2:4])
    assert hits[0].score == hits[1].score
    assert (
        hits[0].score < index.search("green blue green", mount="alpha", edition="current")[0].score
    )
    assert [hit.chunk for hit in index.similar("z", limit=1)] == [chunks[3]]
    assert index.search("green", limit=0) == []
    assert index.search("green", limit=-1) == index.search("green")[:-1]
    assert EmbeddingIndex(()).search("green") == []


def test_frozen_scoring_matches_queries_and_related_passages_without_building(tmp_path) -> None:
    from unittest.mock import patch

    from furatena.catalog.chunks import DocChunk

    index = EmbeddingIndex(
        tuple(
            DocChunk(str(i), str(i), "/", "Guide", "", text, "docs", "latest")
            for i, text in enumerate(("café green green", "café 工作负载", "green", ""))
        )
    )
    path = tmp_path / "semantic.json"
    index.write(path)
    index.write_scoring(path.with_suffix(".tfidf"))
    with patch.object(EmbeddingIndex, "_build", side_effect=AssertionError):
        loaded = EmbeddingIndex.load(path)
        assert loaded is not None
        for query in ("café green green absent", "工作负载", "absent"):
            assert loaded.search(query, mount="docs") == index.search(query, mount="docs")
        assert loaded.similar("0") == index.similar("0")
        assert loaded.to_json() == index.to_json()


@pytest.mark.parametrize("fault", ["missing", "truncated", "damaged", "stale"])
def test_unusable_frozen_scoring_rebuilds_from_current_chunks(tmp_path, fault) -> None:
    index = EmbeddingIndex.from_nodes([_node()])
    path = tmp_path / "semantic.json"
    cache = path.with_suffix(".tfidf")
    index.write(path)
    if fault == "stale":
        EmbeddingIndex(()).write_scoring(cache)
    elif fault != "missing":
        index.write_scoring(cache)
        raw = cache.read_bytes()
        cache.write_bytes(raw[:5] if fault == "truncated" else raw[:-1] + bytes([raw[-1] ^ 1]))
    loaded = EmbeddingIndex.load(path)
    assert loaded is not None
    assert loaded.search("deterministic") == index.search("deterministic")


def test_author_scoring_reuses_only_current_text_and_handles_unwritable_cache(tmp_path) -> None:
    import os
    from unittest.mock import patch

    original = EmbeddingIndex.from_nodes([_node()])
    original.prepare_author_scoring(tmp_path)
    path = tmp_path / "author.tfidf"
    assert path.is_file()
    if os.name == "posix":
        assert path.stat().st_mode & 0o077 == 0
    with patch.object(EmbeddingIndex, "_build", side_effect=AssertionError):
        same = EmbeddingIndex(original.chunks)
        same.prepare_author_scoring(tmp_path)
        assert same.search("retrieval") == original.search("retrieval")

    changed = EmbeddingIndex((replace(original.chunks[0], text="different passage"),))
    changed.prepare_author_scoring(tmp_path)
    assert changed.search("different")
    assert not changed.search("retrieval")
    unavailable = EmbeddingIndex(original.chunks)
    unavailable.prepare_author_scoring(path)
    assert unavailable.search("retrieval") == original.search("retrieval")
