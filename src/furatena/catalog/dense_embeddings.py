"""Optional local CPU ONNX and OpenAI-compatible dense embeddings with snapshot storage."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from furatena.catalog.chunks import DocChunk
from furatena.catalog.embedding_providers import (
    EmbeddingProviderError,
    EmbeddingProviderMetadata,
)
from furatena.catalog.embeddings import EmbeddingIndex, SemanticHit
from furatena.catalog.models import DocNode
from furatena.catalog.search import SearchHit, search_nodes

SNAPSHOT_SCHEMA_VERSION = 1
_DOTTED_SYMBOL_RE = re.compile(r"\b[a-zA-Z_]\w*(?:\.[a-zA-Z_]\w*)+\b")


@dataclass(frozen=True, slots=True)
class ModelSpec:
    """Metadata for a redistributable open multilingual ONNX embedding model."""

    name: str
    repo_id: str
    onnx_filename: str
    tokenizer_filename: str
    dimensions: int
    license: str
    query_prefix: str
    passage_prefix: str
    default_min_score: float
    max_length: int = 256


SUPPORTED_ONNX_MODELS: dict[str, ModelSpec] = {
    "paraphrase-multilingual-MiniLM-L12-v2": ModelSpec(
        name="paraphrase-multilingual-MiniLM-L12-v2",
        repo_id="Xenova/paraphrase-multilingual-MiniLM-L12-v2",
        onnx_filename="onnx/model_quantized.onnx",
        tokenizer_filename="tokenizer.json",
        dimensions=384,
        license="Apache-2.0",
        query_prefix="",
        passage_prefix="",
        default_min_score=0.45,
    ),
    "multilingual-e5-small": ModelSpec(
        name="multilingual-e5-small",
        repo_id="Xenova/multilingual-e5-small",
        onnx_filename="onnx/model_quantized.onnx",
        tokenizer_filename="tokenizer.json",
        dimensions=384,
        license="MIT",
        query_prefix="query: ",
        passage_prefix="passage: ",
        default_min_score=0.855,
    ),
}

DEFAULT_ONNX_MODEL = "paraphrase-multilingual-MiniLM-L12-v2"


@dataclass(frozen=True, slots=True)
class DenseSnapshotMetadata:
    """Versioned metadata stored alongside dense vectors in a release snapshot."""

    schema_version: int
    provider_id: str
    model_id: str
    dimensions: int
    quantization: str
    chunk_count: int
    fingerprint: str
    vectors_sha256: str
    license: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "provider_id": self.provider_id,
            "model_id": self.model_id,
            "dimensions": self.dimensions,
            "quantization": self.quantization,
            "chunk_count": self.chunk_count,
            "fingerprint": self.fingerprint,
            "vectors_sha256": self.vectors_sha256,
            "license": self.license,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DenseSnapshotMetadata:
        return cls(
            schema_version=int(data["schema_version"]),
            provider_id=str(data["provider_id"]),
            model_id=str(data["model_id"]),
            dimensions=int(data["dimensions"]),
            quantization=str(data["quantization"]),
            chunk_count=int(data["chunk_count"]),
            fingerprint=str(data["fingerprint"]),
            vectors_sha256=str(data["vectors_sha256"]),
            license=str(data.get("license", "")),
        )


def _chunk_fingerprint(chunks: Sequence[DocChunk]) -> str:
    digest = hashlib.sha256()
    for chunk in chunks:
        digest.update(
            "\0".join(
                (chunk.chunk_id, chunk.node_id, chunk.url, chunk.title, chunk.heading, chunk.text)
            ).encode("utf-8")
        )
        digest.update(b"\n")
    return digest.hexdigest()


def _normalize_rows(matrix: Any) -> Any:
    import numpy as np

    arr = np.asarray(matrix, dtype=np.float32)
    if arr.ndim == 1:
        arr = arr.reshape(1, -1)
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    return arr / np.clip(norms, 1e-12, None)


class DenseVectorIndex:
    """In-memory and snapshot-backed dense vector index implementing EmbeddingSearchIndex."""

    def __init__(
        self,
        chunks: Sequence[DocChunk],
        vectors: Any,
        *,
        provider: EmbeddingProviderMetadata,
        encode_query: Callable[[str], Any],
        min_score: float = 0.38,
        license_name: str = "",
    ) -> None:
        self.chunks: tuple[DocChunk, ...] = tuple(chunks)
        self._vectors = _normalize_rows(vectors) if len(self.chunks) else None
        self.provider = provider
        self._encode_query = encode_query
        self.min_score = min_score
        self.license_name = license_name
        self._by_id = {c.chunk_id: i for i, c in enumerate(self.chunks)}
        self.dimensions = int(self._vectors.shape[1]) if self._vectors is not None else 0

    def fingerprint(self) -> str:
        return _chunk_fingerprint(self.chunks)

    def get_chunk(self, chunk_id: str) -> DocChunk | None:
        idx = self._by_id.get(chunk_id)
        return self.chunks[idx] if idx is not None else None

    def search(
        self,
        query: str,
        *,
        limit: int = 12,
        mount: str | None = None,
        edition: str | None = None,
        min_score: float | None = None,
    ) -> list[SemanticHit]:
        if not query.strip() or self._vectors is None or not len(self.chunks):
            return []
        import numpy as np

        cutoff = self.min_score if min_score is None else min_score
        qvec = _normalize_rows(self._encode_query(query))[0]
        scores = self._vectors @ qvec
        if limit <= 0:
            return []
        order = np.argsort(-scores)
        hits: list[SemanticHit] = []
        for idx in order:
            score = float(scores[int(idx)])
            if score < cutoff:
                break
            chunk = self.chunks[int(idx)]
            if mount and chunk.mount != mount:
                continue
            if edition and chunk.edition != edition:
                continue
            hits.append(SemanticHit(chunk=chunk, score=round(score, 6)))
            if len(hits) >= limit:
                break
        return hits

    def similar(self, chunk_id: str, *, limit: int = 6) -> list[SemanticHit]:
        idx = self._by_id.get(chunk_id)
        if idx is None or self._vectors is None:
            return []
        import numpy as np

        scores = self._vectors @ self._vectors[idx]
        order = np.argsort(-scores)
        hits: list[SemanticHit] = []
        for other in order:
            i = int(other)
            if i == idx:
                continue
            hits.append(SemanticHit(chunk=self.chunks[i], score=round(float(scores[i]), 6)))
            if len(hits) >= limit:
                break
        return hits

    def save_snapshot(self, directory: Path) -> DenseSnapshotMetadata:
        """Persist versioned float16 vectors + metadata alongside a release snapshot."""
        import numpy as np

        directory.mkdir(parents=True, exist_ok=True)
        vec_path = directory / "dense-embeddings.f16"
        meta_path = directory / "dense-embeddings.meta.json"
        raw = self._vectors.astype(np.float16).tobytes() if self._vectors is not None else b""
        vec_path.write_bytes(raw)
        meta = DenseSnapshotMetadata(
            schema_version=SNAPSHOT_SCHEMA_VERSION,
            provider_id=self.provider.id,
            model_id=self.provider.model,
            dimensions=self.dimensions,
            quantization="float16",
            chunk_count=len(self.chunks),
            fingerprint=self.fingerprint(),
            vectors_sha256=hashlib.sha256(raw).hexdigest(),
            license=self.license_name,
        )
        meta_path.write_text(json.dumps(meta.to_dict(), indent=2), encoding="utf-8")
        return meta

    @classmethod
    def load_snapshot(
        cls,
        directory: Path,
        chunks: Sequence[DocChunk],
        *,
        provider: EmbeddingProviderMetadata,
        encode_query: Callable[[str], Any],
        min_score: float = 0.38,
    ) -> DenseVectorIndex | None:
        """Load a versioned snapshot if schema, model, dimensions and fingerprint match."""
        import numpy as np

        meta_path = directory / "dense-embeddings.meta.json"
        vec_path = directory / "dense-embeddings.f16"
        if not meta_path.is_file() or not vec_path.is_file():
            return None
        try:
            meta = DenseSnapshotMetadata.from_dict(
                json.loads(meta_path.read_text(encoding="utf-8"))
            )
        except OSError, ValueError, KeyError, TypeError:
            return None
        if (
            meta.schema_version != SNAPSHOT_SCHEMA_VERSION
            or meta.model_id != provider.model
            or meta.chunk_count != len(chunks)
            or meta.fingerprint != _chunk_fingerprint(chunks)
        ):
            return None
        raw = vec_path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != meta.vectors_sha256:
            return None
        arr = np.frombuffer(raw, dtype=np.float16).astype(np.float32)
        if meta.chunk_count and meta.dimensions:
            if arr.size != meta.chunk_count * meta.dimensions:
                return None
            arr = arr.reshape(meta.chunk_count, meta.dimensions)
        return cls(
            chunks,
            arr,
            provider=provider,
            encode_query=encode_query,
            min_score=min_score,
            license_name=meta.license,
        )

    def to_json(self) -> dict[str, Any]:
        return {
            "schema_version": SNAPSHOT_SCHEMA_VERSION,
            "provider": self.provider.to_dict(),
            "dimensions": self.dimensions,
            "quantization": "float16",
            "min_score": self.min_score,
            "chunk_count": len(self.chunks),
            "fingerprint": self.fingerprint(),
        }


def _default_model_cache() -> Path:
    return Path(os.environ.get("FURATENA_MODEL_CACHE", str(Path.home() / ".cache/furatena/models")))


def _ensure_onnx_files(spec: ModelSpec, cache_dir: Path | None = None) -> tuple[Path, Path]:
    base = (cache_dir or _default_model_cache()) / spec.name
    model_path = base / spec.onnx_filename
    tok_path = base / spec.tokenizer_filename
    if model_path.is_file() and tok_path.is_file():
        return model_path, tok_path
    base.mkdir(parents=True, exist_ok=True)
    for rel, target in ((spec.onnx_filename, model_path), (spec.tokenizer_filename, tok_path)):
        if target.is_file():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        url = f"https://huggingface.co/{spec.repo_id}/resolve/main/{rel}"
        tmp = target.with_suffix(target.suffix + ".part")
        urllib.request.urlretrieve(url, tmp)
        tmp.replace(target)
    return model_path, tok_path


class OnnxMultilingualProvider:
    """Built-in CPU ONNX multilingual embedding provider (optional extra: furatena[embeddings])."""

    def __init__(
        self,
        model_name: str = DEFAULT_ONNX_MODEL,
        *,
        cache_dir: Path | None = None,
        min_score: float | None = None,
        batch_size: int = 32,
        intra_threads: int = 4,
    ) -> None:
        if model_name not in SUPPORTED_ONNX_MODELS:
            raise ValueError(
                f"Unsupported ONNX embedding model {model_name!r}; choose a supported built-in model."
            )
        self.spec = SUPPORTED_ONNX_MODELS[model_name]
        self.cache_dir = cache_dir
        self.min_score = self.spec.default_min_score if min_score is None else min_score
        self.batch_size = batch_size
        self.intra_threads = intra_threads
        self.metadata = EmbeddingProviderMetadata(
            id=f"furatena-onnx-{self.spec.name}",
            version="1",
            kind="local",
            model=self.spec.name,
            deterministic=True,
            external=False,
        )
        self._session: Any = None
        self._tokenizer: Any = None
        self._input_names: tuple[str, ...] = ()

    def _ensure_runtime(self) -> None:
        if self._session is not None:
            return
        try:
            import onnxruntime as ort
            from tokenizers import Tokenizer
        except ImportError as exc:
            raise EmbeddingProviderError(
                "Install optional extra 'furatena[embeddings]' (onnxruntime, tokenizers, numpy).",
                provider_id=self.metadata.id,
                stage="configure",
                code="missing_optional_extra",
                retryable=False,
            ) from exc
        model_path, tok_path = _ensure_onnx_files(self.spec, self.cache_dir)
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = self.intra_threads
        self._session = ort.InferenceSession(
            str(model_path), sess_options=opts, providers=["CPUExecutionProvider"]
        )
        self._input_names = tuple(i.name for i in self._session.get_inputs())
        tok = Tokenizer.from_file(str(tok_path))
        tok.enable_truncation(max_length=self.spec.max_length)
        tok.enable_padding(pad_id=0, pad_token="<pad>")
        self._tokenizer = tok

    def encode_texts(self, texts: Sequence[str], *, is_query: bool = False) -> Any:
        import numpy as np

        self._ensure_runtime()
        if not texts:
            return np.zeros((0, self.spec.dimensions), dtype=np.float32)
        prefix = self.spec.query_prefix if is_query else self.spec.passage_prefix
        prefixed = [prefix + t for t in texts] if prefix else list(texts)
        chunks_out = []
        for start in range(0, len(prefixed), self.batch_size):
            batch = prefixed[start : start + self.batch_size]
            encs = self._tokenizer.encode_batch(batch)
            ids = np.array([e.ids for e in encs], dtype=np.int64)
            mask = np.array([e.attention_mask for e in encs], dtype=np.int64)
            feeds: dict[str, Any] = {"input_ids": ids, "attention_mask": mask}
            if "token_type_ids" in self._input_names:
                feeds["token_type_ids"] = np.zeros_like(ids)
            out = self._session.run(None, feeds)[0]
            mask_f = mask[:, :, None].astype(np.float32)
            pooled = (out * mask_f).sum(axis=1) / np.clip(mask_f.sum(axis=1), 1e-9, None)
            chunks_out.append(_normalize_rows(pooled))
        return np.vstack(chunks_out)

    def build_index(
        self,
        nodes: list[DocNode],
        *,
        documents: Mapping[str, Any] | None = None,
        snapshot_dir: Path | None = None,
    ) -> DenseVectorIndex:
        base = EmbeddingIndex.from_nodes(
            nodes, documents=dict(documents) if documents is not None else None
        )
        chunks = base.chunks
        if snapshot_dir is not None:
            loaded = DenseVectorIndex.load_snapshot(
                snapshot_dir,
                chunks,
                provider=self.metadata,
                encode_query=lambda q: self.encode_texts([q], is_query=True)[0],
                min_score=self.min_score,
            )
            if loaded is not None:
                return loaded
        passages = [f"{c.title}\n{c.heading}\n{c.text[:900]}" for c in chunks]
        vectors = self.encode_texts(passages, is_query=False)
        index = DenseVectorIndex(
            chunks,
            vectors,
            provider=self.metadata,
            encode_query=lambda q: self.encode_texts([q], is_query=True)[0],
            min_score=self.min_score,
            license_name=self.spec.license,
        )
        if snapshot_dir is not None:
            index.save_snapshot(snapshot_dir)
        return index


class OpenAICompatibleEmbeddingProvider:
    """Bring-your-own OpenAI-compatible embedding provider (Ollama, OpenAI, etc.)."""

    def __init__(
        self,
        *,
        base_url: str = "http://127.0.0.1:11434/v1",
        model: str = "nomic-embed-text",
        api_key: str | None = None,
        min_score: float = 0.56,
        batch_size: int = 32,
        timeout: float = 60.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY", "")
        self.min_score = min_score
        self.batch_size = batch_size
        self.timeout = timeout
        self.metadata = EmbeddingProviderMetadata(
            id=f"openai-compat-{model}",
            version="1",
            kind="external",
            model=model,
            deterministic=False,
            external=True,
        )

    def encode_texts(self, texts: Sequence[str]) -> Any:
        import numpy as np

        if not texts:
            return np.zeros((0, 0), dtype=np.float32)
        vectors: list[list[float]] = []
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        for start in range(0, len(texts), self.batch_size):
            batch = list(texts[start : start + self.batch_size])
            req = urllib.request.Request(
                f"{self.base_url}/embeddings",
                data=json.dumps({"model": self.model, "input": batch}).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            items = sorted(payload["data"], key=lambda item: item["index"])
            vectors.extend(item["embedding"] for item in items)
        return _normalize_rows(np.asarray(vectors, dtype=np.float32))

    def build_index(
        self,
        nodes: list[DocNode],
        *,
        documents: Mapping[str, Any] | None = None,
        snapshot_dir: Path | None = None,
    ) -> DenseVectorIndex:
        base = EmbeddingIndex.from_nodes(
            nodes, documents=dict(documents) if documents is not None else None
        )
        chunks = base.chunks
        if snapshot_dir is not None:
            loaded = DenseVectorIndex.load_snapshot(
                snapshot_dir,
                chunks,
                provider=self.metadata,
                encode_query=lambda q: self.encode_texts([q])[0],
                min_score=self.min_score,
            )
            if loaded is not None:
                return loaded
        passages = [f"{c.title}\n{c.heading}\n{c.text[:900]}" for c in chunks]
        vectors = self.encode_texts(passages)
        index = DenseVectorIndex(
            chunks,
            vectors,
            provider=self.metadata,
            encode_query=lambda q: self.encode_texts([q])[0],
            min_score=self.min_score,
        )
        if snapshot_dir is not None:
            index.save_snapshot(snapshot_dir)
        return index


@dataclass(frozen=True, slots=True)
class BlendedHit:
    """Blended retrieval result combining keyword exactness with dense semantic recall."""

    node: DocNode
    score: float
    keyword_score: float
    dense_score: float
    source: str
    snippet: str = ""


def blend_keyword_and_dense(
    nodes: list[DocNode],
    dense_index: DenseVectorIndex,
    query: str,
    *,
    limit: int = 12,
    rrf_k: int = 60,
    dense_min_score: float | None = None,
    keyword_strong_score: float = 52.0,
) -> list[BlendedHit]:
    """Blend keyword search and dense vectors with RRF, exact-symbol priority, and confidence cutoff."""
    if not query.strip():
        return []
    cutoff = dense_index.min_score if dense_min_score is None else dense_min_score
    kw_hits: list[SearchHit] = search_nodes(nodes, query, limit=max(limit * 3, 24))
    raw_dense: list[SemanticHit] = dense_index.search(
        query, limit=max(limit * 6, 60), min_score=-1.0
    )
    strong_dense = [h for h in raw_dense if h.score >= cutoff]

    has_symbol = bool(_DOTTED_SYMBOL_RE.search(query))
    q_tokens = [t for t in re.findall(r"[\w\-]+", query.lower()) if len(t) >= 3]
    top_kw_score = kw_hits[0].score if kw_hits else 0.0
    top_kw_cov = 0.0
    if kw_hits and q_tokens:
        hay = f"{kw_hits[0].node.title} {kw_hits[0].node.description} {kw_hits[0].node.body_md[:2000]}".lower()
        top_kw_cov = sum(1 for t in set(q_tokens) if t in hay) / len(set(q_tokens))
    strong_kw = (
        top_kw_score >= keyword_strong_score and (len(q_tokens) <= 2 or top_kw_cov >= 0.45)
    ) or (has_symbol and top_kw_score >= 20.0)

    if not strong_dense and not strong_kw:
        return []

    by_url: dict[str, DocNode] = {n.url: n for n in nodes}
    kw_rank: dict[str, tuple[int, SearchHit]] = {}
    for rank, hit in enumerate(kw_hits, start=1):
        kw_rank.setdefault(hit.node.url, (rank, hit))

    dense_rank: dict[str, tuple[int, SemanticHit]] = {}
    for rank, hit in enumerate(strong_dense, start=1):
        dense_rank.setdefault(hit.chunk.url, (rank, hit))

    all_urls = set(kw_rank) | set(dense_rank)
    blended: list[BlendedHit] = []
    for url in all_urls:
        node = by_url.get(url)
        if node is None:
            continue
        k_entry = kw_rank.get(url)
        d_entry = dense_rank.get(url)
        k_score = k_entry[1].score if k_entry else 0.0
        d_score = d_entry[1].score if d_entry else 0.0

        if (
            d_entry is None
            and k_score < keyword_strong_score
            and not (has_symbol and k_score >= 20.0)
        ):
            continue

        rrf = 0.0
        if k_entry is not None:
            rrf += 1.0 / (rrf_k + k_entry[0])
        if d_entry is not None:
            rrf += 1.15 / (rrf_k + d_entry[0])
        if k_score >= 40.0 or (has_symbol and k_score >= 20.0):
            rrf += 0.03 * math.log1p(k_score)

        source = "both" if (k_entry and d_entry) else ("keyword" if k_entry else "dense")
        snippet = (
            k_entry[1].snippet if k_entry else (d_entry[1].chunk.text[:240] if d_entry else "")
        )
        blended.append(
            BlendedHit(
                node=node,
                score=round(rrf, 6),
                keyword_score=k_score,
                dense_score=d_score,
                source=source,
                snippet=snippet,
            )
        )

    blended.sort(key=lambda h: (-h.score, -h.dense_score, -h.keyword_score))
    return blended[:limit]
