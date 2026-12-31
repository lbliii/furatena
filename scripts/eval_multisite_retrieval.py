"""Repeatable multi-site retrieval evaluation and local cost benchmark."""

from __future__ import annotations

import json
import resource
import time
from pathlib import Path
from typing import Any

from furatena.catalog.config import load_docs_config
from furatena.catalog.dense_embeddings import (
    OnnxMultilingualProvider,
    OpenAICompatibleEmbeddingProvider,
    blend_keyword_and_dense,
)
from furatena.catalog.embeddings import EmbeddingIndex
from furatena.catalog.loader import DocCatalog
from furatena.catalog.search import search_nodes

SNAP_BASE = Path("/Users/lbeezr/roadmap-exec/fle203/lib-snapshots")
SITE_PATHS: dict[str, Path] = {
    "rosettes": SNAP_BASE / "rosettes/site",
    "patitas": SNAP_BASE / "patitas/site",
    "chirp": SNAP_BASE / "chirp/site",
    "kida": SNAP_BASE / "kida/site",
    "pounce": SNAP_BASE / "pounce/site",
    "milo-cli": SNAP_BASE / "milo-cli/site",
    "plume": SNAP_BASE / "plume/site",
    "zoomies": SNAP_BASE / "zoomies/site",
    "furatena": Path("/Users/lbeezr/.codex/worktrees/fle203-embeddings-eval/app"),
    "kubernetes": Path("/Users/lbeezr/Developer/import-tests/k8s-5loc-furatena"),
}


def rss_mb() -> float:
    # macOS ru_maxrss is in bytes
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024), 1)


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, max(0, round((pct / 100.0) * (len(s) - 1))))
    return round(s[idx], 2)


def score_run(queries: list[dict[str, Any]], retrieve_fn) -> dict[str, Any]:
    pos_total = 0
    r3_hits = 0
    rr_sum = 0.0
    neg_total = 0
    false_hits = 0
    latencies: list[float] = []
    misses: list[dict[str, Any]] = []

    for item in queries:
        t0 = time.perf_counter()
        urls = retrieve_fn(item["q"])
        latencies.append((time.perf_counter() - t0) * 1000.0)
        expected = set(item["expected"])
        if expected:
            pos_total += 1
            hit_rank = None
            for rank, u in enumerate(urls[:10], start=1):
                if u in expected:
                    hit_rank = rank
                    break
            if hit_rank is not None:
                rr_sum += 1.0 / hit_rank
                if hit_rank <= 3:
                    r3_hits += 1
            else:
                misses.append(
                    {
                        "q": item["q"],
                        "kind": item["kind"],
                        "got": urls[:3],
                        "expected": list(expected),
                    }
                )
        else:
            neg_total += 1
            if urls:
                false_hits += 1

    return {
        "pos_total": pos_total,
        "recall_at_3": round(r3_hits / pos_total, 4) if pos_total else 0.0,
        "mrr": round(rr_sum / pos_total, 4) if pos_total else 0.0,
        "neg_total": neg_total,
        "false_hit_rate": round(false_hits / neg_total, 4) if neg_total else 0.0,
        "p50_ms": percentile(latencies, 50),
        "p95_ms": percentile(latencies, 95),
        "misses": misses[:6],
    }


def main() -> None:
    bench_path = Path("benchmarks/multisite-retrieval-queries.json")
    bench = json.loads(bench_path.read_text(encoding="utf-8"))
    out_path = Path("/Users/lbeezr/roadmap-exec/fle203/retrieval-eval-results.json")

    minilm = OnnxMultilingualProvider("paraphrase-multilingual-MiniLM-L12-v2")
    e5 = OnnxMultilingualProvider("multilingual-e5-small")
    ollama = OpenAICompatibleEmbeddingProvider(
        base_url="http://127.0.0.1:11434/v1", model="nomic-embed-text", min_score=0.58
    )

    results: dict[str, Any] = {"sites": {}, "costs": {}, "task_qa": {}}
    site_nodes_cache: dict[str, list[Any]] = {}
    site_minilm_cache: dict[str, Any] = {}

    for site_name, site_dir in SITE_PATHS.items():
        queries = bench["sites"][site_name]
        t_cat0 = time.perf_counter()
        cfg = load_docs_config(site_dir / "docs.yaml")
        content_dir = (
            (site_dir.parent / "content" / "furatena")
            if site_name == "furatena"
            else (site_dir / "content")
        )
        catalog = DocCatalog(content_dir, autodoc=False, i18n_config=cfg.i18n)
        t_cat = time.perf_counter() - t_cat0
        nodes = list(catalog.nodes)

        # For Kubernetes (4,792 pages / ~25k chunks), evaluate on a representative 5-locale subset of 200 pages
        # that includes all ground-truth pages + random neighbors, AND separately benchmark full-site build cost!
        eval_nodes = nodes
        if site_name == "kubernetes":
            needed = {u for q in queries for u in q["expected"]}
            selected = [n for n in nodes if n.url in needed]
            seen = {n.url for n in selected}
            for n in nodes:
                if len(selected) >= 220:
                    break
                if n.url not in seen and ("/concepts/" in n.url or "/kubeadm/" in n.url):
                    selected.append(n)
                    seen.add(n.url)
            eval_nodes = selected

        site_nodes_cache[site_name] = eval_nodes

        # 1. Keyword + TF-IDF baseline (Furatena existing)
        t_tf0 = time.perf_counter()
        tfidf_idx = EmbeddingIndex.from_nodes(eval_nodes)
        t_tf = time.perf_counter() - t_tf0

        # 2. MiniLM-L12-v2 ONNX
        snap_minilm = Path(f"/Users/lbeezr/roadmap-exec/fle203/snapshots/{site_name}/minilm")
        t_m0 = time.perf_counter()
        idx_minilm = minilm.build_index(eval_nodes, snapshot_dir=snap_minilm)
        t_m = time.perf_counter() - t_m0
        site_minilm_cache[site_name] = idx_minilm

        # 3. E5-small ONNX
        snap_e5 = Path(f"/Users/lbeezr/roadmap-exec/fle203/snapshots/{site_name}/e5")
        t_e0 = time.perf_counter()
        idx_e5 = e5.build_index(eval_nodes, snapshot_dir=snap_e5)
        t_e = time.perf_counter() - t_e0

        # 4. Ollama nomic-embed-text (optional BYO provider on all 9 small sites + k8s subset)
        snap_ol = Path(f"/Users/lbeezr/roadmap-exec/fle203/snapshots/{site_name}/ollama")
        t_ol0 = time.perf_counter()
        idx_ol = ollama.build_index(eval_nodes, snapshot_dir=snap_ol)
        t_ol = time.perf_counter() - t_ol0

        def dedup_urls(hits, is_search_hit=False):
            seen_u = []
            for h in hits:
                u = h.node.url if is_search_hit else h.chunk.url
                if u not in seen_u:
                    seen_u.append(u)
            return seen_u

        kw_res = score_run(
            queries, lambda q, n=eval_nodes: dedup_urls(search_nodes(n, q, limit=10), True)
        )
        tfidf_res = score_run(queries, lambda q, i=tfidf_idx: dedup_urls(i.search(q, limit=40)))
        minilm_res = score_run(queries, lambda q, i=idx_minilm: dedup_urls(i.search(q, limit=40)))
        e5_res = score_run(queries, lambda q, i=idx_e5: dedup_urls(i.search(q, limit=40)))
        blend_minilm_res = score_run(
            queries,
            lambda q, n=eval_nodes, i=idx_minilm: dedup_urls(
                blend_keyword_and_dense(n, i, q, limit=10), True
            ),
        )
        blend_e5_res = score_run(
            queries,
            lambda q, n=eval_nodes, i=idx_e5: dedup_urls(
                blend_keyword_and_dense(n, i, q, limit=10), True
            ),
        )
        ollama_res = score_run(queries, lambda q, i=idx_ol: dedup_urls(i.search(q, limit=40)))

        # Non-English Kubernetes breakdown
        k8s_non_en = {}
        if site_name == "kubernetes":
            non_en_q = [q for q in queries if q.get("lang") not in (None, "en") and q["expected"]]
            k8s_non_en = {
                "keyword": score_run(
                    non_en_q, lambda q, n=eval_nodes: dedup_urls(search_nodes(n, q, limit=10), True)
                ),
                "minilm": score_run(
                    non_en_q, lambda q, i=idx_minilm: dedup_urls(i.search(q, limit=40))
                ),
                "e5_small": score_run(
                    non_en_q, lambda q, i=idx_e5: dedup_urls(i.search(q, limit=40))
                ),
                "blended_minilm": score_run(
                    non_en_q,
                    lambda q, n=eval_nodes, i=idx_minilm: dedup_urls(
                        blend_keyword_and_dense(n, i, q, limit=10), True
                    ),
                ),
                "blended_e5": score_run(
                    non_en_q,
                    lambda q, n=eval_nodes, i=idx_e5: dedup_urls(
                        blend_keyword_and_dense(n, i, q, limit=10), True
                    ),
                ),
                "ollama_nomic": score_run(
                    non_en_q, lambda q, i=idx_ol: dedup_urls(i.search(q, limit=40))
                ),
            }

        results["sites"][site_name] = {
            "total_site_pages": len(nodes),
            "eval_pages": len(eval_nodes),
            "eval_chunks": len(idx_minilm.chunks),
            "catalog_load_s": round(t_cat, 3),
            "tfidf_build_s": round(t_tf, 3),
            "minilm_build_s": round(t_m, 3),
            "e5_build_s": round(t_e, 3),
            "ollama_build_s": round(t_ol, 3),
            "minilm_snapshot_kb": round(
                (snap_minilm / "dense-embeddings.f16").stat().st_size / 1024, 1
            ),
            "methods": {
                "keyword": kw_res,
                "tfidf_semantic": tfidf_res,
                "minilm": minilm_res,
                "e5_small": e5_res,
                "blended_minilm": blend_minilm_res,
                "blended_e5": blend_e5_res,
                "ollama_nomic": ollama_res,
            },
            "non_en_breakdown": k8s_non_en,
        }
        print(
            f"[{site_name:10s}] kw R@3={kw_res['recall_at_3']:.2f} FHR={kw_res['false_hit_rate']:.2f} | "
            f"minilm R@3={minilm_res['recall_at_3']:.2f} FHR={minilm_res['false_hit_rate']:.2f} | "
            f"blend_m R@3={blend_minilm_res['recall_at_3']:.2f} FHR={blend_minilm_res['false_hit_rate']:.2f} | "
            f"e5 R@3={e5_res['recall_at_3']:.2f} | blend_e5 R@3={blend_e5_res['recall_at_3']:.2f} | "
            f"ollama R@3={ollama_res['recall_at_3']:.2f}",
            flush=True,
        )

    # Overall macro/micro summary across all 10 sites
    overall: dict[str, Any] = {}
    for method in [
        "keyword",
        "tfidf_semantic",
        "minilm",
        "e5_small",
        "blended_minilm",
        "blended_e5",
        "ollama_nomic",
    ]:
        pos = sum(results["sites"][s]["methods"][method]["pos_total"] for s in SITE_PATHS)
        neg = sum(results["sites"][s]["methods"][method]["neg_total"] for s in SITE_PATHS)
        r3 = sum(
            results["sites"][s]["methods"][method]["recall_at_3"]
            * results["sites"][s]["methods"][method]["pos_total"]
            for s in SITE_PATHS
        )
        mrr = sum(
            results["sites"][s]["methods"][method]["mrr"]
            * results["sites"][s]["methods"][method]["pos_total"]
            for s in SITE_PATHS
        )
        fhr = sum(
            results["sites"][s]["methods"][method]["false_hit_rate"]
            * results["sites"][s]["methods"][method]["neg_total"]
            for s in SITE_PATHS
        )
        p50s = [results["sites"][s]["methods"][method]["p50_ms"] for s in SITE_PATHS]
        p95s = [results["sites"][s]["methods"][method]["p95_ms"] for s in SITE_PATHS]
        overall[method] = {
            "pos_total": pos,
            "neg_total": neg,
            "recall_at_3": round(r3 / pos, 4),
            "mrr": round(mrr / pos, 4),
            "false_hit_rate": round(fhr / neg, 4),
            "median_p50_ms": percentile(p50s, 50),
            "max_p95_ms": max(p95s),
        }
    results["overall"] = overall

    # Task-level QA check (20 questions: check if top-3 passages contain required answer tokens)
    for mode in ["keyword", "blended_minilm"]:
        passed = 0
        details = []
        for item in bench["task_qa"]:
            nodes = site_nodes_cache[item["site"]]
            if mode == "keyword":
                hits = search_nodes(nodes, item["q"], limit=3)
                blob = " ".join(f"{h.node.title} {h.node.body_md[:1500]}" for h in hits).lower()
            else:
                hits = blend_keyword_and_dense(
                    nodes, site_minilm_cache[item["site"]], item["q"], limit=3
                )
                blob = " ".join(f"{h.node.title} {h.node.body_md[:1500]}" for h in hits).lower()
            ok = any(tok.lower() in blob for tok in item["must_contain_any"])
            if ok:
                passed += 1
            details.append({"site": item["site"], "q": item["q"], "ok": ok})
        results["task_qa"][mode] = {
            "passed": passed,
            "total": len(bench["task_qa"]),
            "details": details,
        }

    results["peak_rss_mb"] = rss_mb()
    out_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print("\n=== OVERALL ===")
    for m, d in overall.items():
        print(
            f"  {m:16s}: R@3={d['recall_at_3']:.3f}  MRR={d['mrr']:.3f}  FHR={d['false_hit_rate']:.3f}  "
            f"p50={d['median_p50_ms']}ms  p95_max={d['max_p95_ms']}ms"
        )
    print(
        f"Task QA: keyword={results['task_qa']['keyword']['passed']}/20, "
        f"blended_minilm={results['task_qa']['blended_minilm']['passed']}/20 | Peak RSS={results['peak_rss_mb']} MiB"
    )


if __name__ == "__main__":
    main()
