"""Measure local Mac mini build-time overhead, snapshot size, peak RSS, and query latency."""

from __future__ import annotations

import json
import resource
import sys
import tempfile
import time
from pathlib import Path

from furatena.catalog.config import load_docs_config
from furatena.catalog.dense_embeddings import OnnxMultilingualProvider, blend_keyword_and_dense
from furatena.catalog.loader import DocCatalog
from furatena.catalog.search import search_nodes


def rss_mb() -> float:
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024), 1)


def measure_build(
    site_name: str, site_dir: Path, model_name: str, sample_limit: int | None = None
) -> dict:
    cfg = load_docs_config(site_dir / "docs.yaml")
    t0 = time.perf_counter()
    cat = DocCatalog(site_dir / "content", autodoc=False, i18n_config=cfg.i18n)
    t_cat = time.perf_counter() - t0
    nodes = list(cat.nodes)
    total_pages = len(nodes)
    if sample_limit is not None:
        nodes = nodes[:sample_limit]
    provider = OnnxMultilingualProvider(model_name)
    with tempfile.TemporaryDirectory() as td:
        t1 = time.perf_counter()
        idx = provider.build_index(nodes, snapshot_dir=Path(td))
        t_emb = time.perf_counter() - t1
        snap_bytes = (Path(td) / "dense-embeddings.f16").stat().st_size
    peak_build_rss = rss_mb()

    # Query latency (warm, 30 queries)
    qs = [
        "how do I configure middleware",
        "how do I deploy pods with persistent storage",
        "ステートレスなアプリのレプリカを宣言的に更新",
        "如何安全地保存密码和令牌",
        "syntax highlighting terminal formatter",
    ] * 6
    kw_ms, dense_ms, blend_ms = [], [], []
    for q in qs:
        a = time.perf_counter()
        search_nodes(nodes, q, limit=10)
        kw_ms.append((time.perf_counter() - a) * 1000)
        a = time.perf_counter()
        idx.search(q, limit=20)
        dense_ms.append((time.perf_counter() - a) * 1000)
        a = time.perf_counter()
        blend_keyword_and_dense(nodes, idx, q, limit=10)
        blend_ms.append((time.perf_counter() - a) * 1000)

    def pct(xs, p):
        s = sorted(xs)
        return round(s[min(len(s) - 1, round(p / 100 * (len(s) - 1)))], 2)

    return {
        "site": site_name,
        "model": model_name,
        "total_site_pages": total_pages,
        "measured_pages": len(nodes),
        "chunks": len(idx.chunks),
        "catalog_build_s": round(t_cat, 3),
        "embed_build_s": round(t_emb, 3),
        "overhead_pct": round((t_emb / max(t_cat, 0.001)) * 100, 1),
        "ms_per_chunk": round((t_emb / max(len(idx.chunks), 1)) * 1000, 2),
        "snapshot_kb": round(snap_bytes / 1024, 1),
        "peak_rss_mb": peak_build_rss,
        "query_latency_ms": {
            "keyword_p50": pct(kw_ms, 50),
            "keyword_p95": pct(kw_ms, 95),
            "dense_p50": pct(dense_ms, 50),
            "dense_p95": pct(dense_ms, 95),
            "blend_p50": pct(blend_ms, 50),
            "blend_p95": pct(blend_ms, 95),
        },
    }


def main() -> None:
    mode = sys.argv[1]
    if mode == "rosettes":
        res = measure_build(
            "rosettes",
            Path("/Users/lbeezr/roadmap-exec/fle203/lib-snapshots/rosettes/site"),
            "paraphrase-multilingual-MiniLM-L12-v2",
        )
    elif mode == "k8s_500":
        res = measure_build(
            "kubernetes_500p",
            Path("/Users/lbeezr/Developer/import-tests/k8s-5loc-furatena"),
            "paraphrase-multilingual-MiniLM-L12-v2",
            sample_limit=500,
        )
    elif mode == "query_only_rosettes":
        # Fresh process: load snapshot from disk only (no build) to measure query-time peak RSS
        site_dir = Path("/Users/lbeezr/roadmap-exec/fle203/lib-snapshots/rosettes/site")
        cfg = load_docs_config(site_dir / "docs.yaml")
        cat = DocCatalog(site_dir / "content", autodoc=False, i18n_config=cfg.i18n)
        provider = OnnxMultilingualProvider("paraphrase-multilingual-MiniLM-L12-v2")
        idx = provider.build_index(
            list(cat.nodes),
            snapshot_dir=Path("/Users/lbeezr/roadmap-exec/fle203/snapshots/rosettes/minilm"),
        )
        for _ in range(10):
            blend_keyword_and_dense(list(cat.nodes), idx, "terminal syntax highlighting", limit=10)
        res = {"mode": "query_only_rosettes", "query_peak_rss_mb": rss_mb()}
    else:
        raise ValueError(mode)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
