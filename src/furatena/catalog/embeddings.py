"""Lightweight semantic index over documentation chunks."""

from __future__ import annotations

import hashlib
import heapq
import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import Any

from furatena.catalog.chunks import DocChunk, chunk_catalog_nodes

_WORD_RE = re.compile(r"\w+")


@dataclass(frozen=True, slots=True)
class SemanticHit:
    chunk: DocChunk
    score: float


class EmbeddingIndex:
    """Deterministic bag-of-words index with cosine similarity (no ML deps)."""

    def __init__(
        self,
        chunks: tuple[DocChunk, ...],
        *,
        provider: dict[str, Any] | None = None,
    ) -> None:
        self.chunks = chunks
        self.provider = dict(provider or _local_provider_metadata())
        self._chunk_map = {chunk.chunk_id: chunk for chunk in chunks}
        self._postings: dict[str, dict[int, float]] = {}
        self._norms: list[float] = []
        self._idf: dict[str, float] = {}
        self._build_lock = Lock()

    def _ensure_vectors(self) -> None:
        # Serialization, fingerprinting and chunk lookup require no scoring.
        # Publish the complete table once, even on free-threaded Python.
        with self._build_lock:
            if self.chunks and not self._norms:
                self._build()

    def _build(self) -> None:
        # Each chunk contributes once per distinct term to document frequency.
        counts = [self._chunk_counts(chunk) for chunk in self.chunks]
        doc_count = max(len(counts), 1)
        df: Counter[str] = Counter()
        for terms in counts:
            df.update(terms.keys())
        self._idf = {
            term: math.log((doc_count + 1) / (freq + 1)) + 1.0 for term, freq in df.items()
        }
        # Store weights once, by term. A query only visits matching chunks.
        postings: dict[str, dict[int, float]] = {term: {} for term in df}
        norms: list[float] = []
        for index, terms in enumerate(counts):
            vector = self._tfidf(terms)
            norms.append(self._norm(vector))
            for term, weight in vector.items():
                postings[term][index] = weight
        self._postings = postings
        self._norms = norms

    @staticmethod
    def _tokens(text: str) -> list[str]:
        return [t.lower() for t in _WORD_RE.findall(text) if len(t) > 2]

    def _chunk_counts(self, chunk: DocChunk) -> Counter[str]:
        return Counter(self._tokens(chunk.text + " " + chunk.title + " " + chunk.heading))

    def _tfidf(self, counts: Counter[str]) -> dict[str, float]:
        total = sum(counts.values()) or 1
        vector: dict[str, float] = {}
        for term, count in counts.items():
            vector[term] = (count / total) * self._idf.get(term, 1.0)
        return vector

    @staticmethod
    def _norm(vector: dict[str, float]) -> float:
        return math.sqrt(sum(value * value for value in vector.values()))

    def _rank(
        self,
        vector: dict[str, float],
        norm: float,
        *,
        limit: int,
        mount: str | None,
        edition: str | None,
        exclude: int | None = None,
    ) -> list[SemanticHit]:
        if not norm or limit == 0:
            return []
        # Preserve sum()'s compensated floating-point accumulation. Terms
        # absent from the corpus still contribute to the query norm.
        products: dict[int, list[float]] = {}
        for term, weight in vector.items():
            for i, value in self._postings.get(term, {}).items():
                products.setdefault(i, []).append(weight * value)

        def candidates():
            for i, values in products.items():
                chunk = self.chunks[i]
                if i == exclude or (mount is not None and chunk.mount != mount):
                    continue
                if edition is not None and chunk.edition != edition:
                    continue
                # Nonempty postings always have a positive document norm.
                score = sum(values) / (norm * self._norms[i])
                yield -score, chunk.title.lower(), i

        # The source ordinal preserves the previous stable sort on exact ties.
        best = heapq.nsmallest(limit, candidates()) if limit > 0 else sorted(candidates())[:limit]
        return [SemanticHit(chunk=self.chunks[i], score=-score) for score, _, i in best]

    def search(
        self,
        query: str,
        *,
        limit: int = 12,
        mount: str | None = None,
        edition: str | None = None,
    ) -> list[SemanticHit]:
        self._ensure_vectors()
        query_vec = self._tfidf(Counter(self._tokens(query)))
        return self._rank(
            query_vec, self._norm(query_vec), limit=limit, mount=mount, edition=edition
        )

    def get_chunk(self, chunk_id: str) -> DocChunk | None:
        return self._chunk_map.get(chunk_id)

    def similar(self, chunk_id: str, *, limit: int = 6) -> list[SemanticHit]:
        try:
            index = next(i for i, chunk in enumerate(self.chunks) if chunk.chunk_id == chunk_id)
        except StopIteration:
            return []
        self._ensure_vectors()
        source = self.chunks[index]
        vector = self._tfidf(self._chunk_counts(source))
        return self._rank(
            vector,
            self._norms[index],
            limit=limit,
            mount=source.mount,
            edition=source.edition,
            exclude=index,
        )

    def to_json(self) -> dict[str, Any]:
        return {
            "schema_version": 2,
            "version": 2,
            "backend": "tfidf",
            "provider": dict(self.provider),
            "provenance": {
                "interface_version": 1,
                "index_fingerprint": self.fingerprint(),
                "chunk_count": len(self.chunks),
            },
            "chunk_count": len(self.chunks),
            "chunks": [
                {
                    "chunk_id": chunk.chunk_id,
                    "node_id": chunk.node_id,
                    "url": chunk.url,
                    "title": chunk.title,
                    "heading": chunk.heading,
                    "text": chunk.text,
                    "mount": chunk.mount,
                    "edition": chunk.edition,
                }
                for chunk in self.chunks
            ],
        }

    @classmethod
    def from_json(cls, payload: dict[str, Any]) -> EmbeddingIndex:
        chunks = tuple(
            DocChunk(
                chunk_id=item["chunk_id"],
                node_id=item["node_id"],
                url=item["url"],
                title=item["title"],
                heading=item["heading"],
                text=item["text"],
                mount=item.get("mount", "chirp"),
                edition=item.get("edition", "latest"),
            )
            for item in payload.get("chunks", [])
            if isinstance(item, dict)
        )
        provider = payload.get("provider")
        return cls(chunks, provider=provider if isinstance(provider, dict) else None)

    @classmethod
    def from_nodes(
        cls,
        nodes: list[Any],
        *,
        documents: dict[str, Any] | None = None,
    ) -> EmbeddingIndex:
        return cls(chunk_catalog_nodes(nodes, documents=documents))

    def write(self, path: Path) -> None:
        path.write_text(json.dumps(self.to_json(), indent=2) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> EmbeddingIndex | None:
        if not path.is_file():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        return cls.from_json(payload)

    def fingerprint(self) -> str:
        """Return a stable content fingerprint for compatibility diagnostics."""
        digest = hashlib.sha256()
        for chunk in self.chunks:
            digest.update(
                "\0".join(
                    (
                        chunk.chunk_id,
                        chunk.node_id,
                        chunk.url,
                        chunk.title,
                        chunk.heading,
                        chunk.text,
                        chunk.mount,
                        chunk.edition,
                    )
                ).encode("utf-8")
            )
            digest.update(b"\n")
        return digest.hexdigest()

    def with_provider(self, provider: dict[str, Any]) -> EmbeddingIndex:
        """Return an equivalent index carrying explicit provider provenance."""
        return EmbeddingIndex(self.chunks, provider=provider)


def _local_provider_metadata() -> dict[str, Any]:
    return {
        "interface_version": 1,
        "id": "furatena-local-tfidf",
        "version": "1",
        "kind": "local",
        "model": "tfidf",
        "deterministic": True,
        "external": False,
    }
