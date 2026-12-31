"""Lightweight semantic index over documentation chunks."""

from __future__ import annotations

import hashlib
import heapq
import json
import math
import re
import struct
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import Any

from furatena.catalog.chunks import DocChunk, chunk_catalog_nodes

# Private frozen acceleration data, never part of the public semantic JSON.
# Integers and IEEE doubles are little-endian, independent of the build host.
_HEADER = struct.Struct("<8s32s32sI")
_MAGIC = b"FURATF01"
_POSTING = struct.Struct("<Id")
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
        self._postings: Mapping[str, memoryview | bytearray] = {}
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
        # Keep one spelling per term across the two passes. The old list of
        # Counters retained millions of duplicate token strings on large sites.
        vocabulary: dict[str, int] = {}
        frequencies: list[int] = []
        documents: list[tuple[list[int], tuple[int, ...]]] = []
        for chunk in self.chunks:
            counts = self._chunk_counts(chunk)
            terms = []
            for term in counts:
                slot = vocabulary.setdefault(term, len(vocabulary))
                if slot == len(frequencies):
                    frequencies.append(1)
                else:
                    frequencies[slot] += 1
                terms.append(slot)
            documents.append((terms, tuple(counts.values())))

        n = len(self.chunks)
        idf = [math.log((n + 1) / (freq + 1)) + 1.0 for freq in frequencies]
        postings = [bytearray() for _ in vocabulary]
        norms: list[float] = []
        for index, (slots, amounts) in enumerate(documents):
            total = sum(amounts) or 1
            weights = []
            for slot, amount in zip(slots, amounts, strict=True):
                weight = (amount / total) * idf[slot]
                postings[slot].extend(_POSTING.pack(index, weight))
                weights.append(weight)
            norms.append(self._norm(weights))
        del documents
        self._idf = dict(zip(vocabulary, idf, strict=True))
        self._postings = dict(zip(vocabulary, postings, strict=True))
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
    def _norm(weights: Iterable[float]) -> float:
        return math.sqrt(sum(value * value for value in weights))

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
            for i, value in _POSTING.iter_unpack(self._postings.get(term, b"")):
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
            query_vec, self._norm(query_vec.values()), limit=limit, mount=mount, edition=edition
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
        result = cls.from_json(json.loads(path.read_bytes()))
        result._load_scoring(path.with_suffix(".tfidf"))
        return result

    def prepare_author_scoring(self, state: Path) -> None:
        """Prepare the live source index before listening, without reading a frozen catalog."""
        from tempfile import TemporaryDirectory

        if not self.chunks or self._norms:
            return
        path = state / "author.tfidf"
        if path.is_file() and not path.is_symlink():
            self._load_scoring(path)
            if self._norms:
                return
        self._ensure_vectors()
        # Author terms can include drafts. Write privately and replace as a
        # unit so concurrent launches never observe a partial file.
        try:
            state.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(dir=state) as staging:
                pending = Path(staging) / path.name
                pending.touch(mode=0o600)
                self.write_scoring(pending)
                pending.replace(path)
        except OSError:
            # The derived cache is optional on read-only or full filesystems.
            return

    def write_scoring(self, path: Path) -> None:
        """Freeze exact scores so the first reader never tokenizes every passage."""
        self._ensure_vectors()
        sizes = {term: len(buf) // _POSTING.size for term, buf in self._postings.items()}
        terms = json.dumps(sizes, ensure_ascii=False, separators=(",", ":")).encode()
        digest = hashlib.sha256()
        with path.open("wb") as stream:
            stream.seek(_HEADER.size)
            for data in (terms, struct.pack(f"<{len(self._norms)}d", *self._norms)):
                digest.update(data)
                stream.write(data)
            for block in self._postings.values():
                stream.write(block)
                digest.update(block)
            stream.seek(0)
            stream.write(
                _HEADER.pack(_MAGIC, bytes.fromhex(self.fingerprint()), digest.digest(), len(terms))
            )

    def _load_scoring(self, path: Path) -> None:
        """Ignore absent, stale or damaged caches and retain the legacy lazy path."""
        try:
            raw = memoryview(path.read_bytes())
            magic, source, digest, size = _HEADER.unpack_from(raw)
            if magic != _MAGIC or source != bytes.fromhex(self.fingerprint()):
                return
            if hashlib.sha256(raw[_HEADER.size :]).digest() != digest:
                return
            start = _HEADER.size + size
            sizes = json.loads(bytes(raw[_HEADER.size : start]))
            if not isinstance(sizes, dict):
                return
            n = len(self.chunks)
            norms = struct.Struct(f"<{n}d")
            values = list(norms.unpack_from(raw, start))
            start += norms.size
            packed = {}
            idf = {}
            for term, count in sizes.items():
                if type(count) is not int or not 0 < count <= n:
                    return
                end = start + count * _POSTING.size
                packed[term] = raw[start:end]
                idf[term] = math.log((n + 1) / (count + 1)) + 1.0
                start = end
            if start != len(raw):
                return
        except OSError, ValueError, struct.error:
            return
        self._postings = packed
        self._idf = idf
        self._norms = values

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
