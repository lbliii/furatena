"""Temporary cost measurement for the embeddings pull-request preview only."""

from __future__ import annotations

import contextlib
import json
import os
import resource
import subprocess
import sys
import tempfile
import time
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Any

RESULT = Path("/tmp/furatena-embeddings-benchmark.json")
INSTALL = Path("/opt/furatena-embeddings-install.json")
QUERIES = [
    "how do I control sidebar order and search scope",
    "how do authors review and publish edits",
    "link multiple documentation sources",
    "Furatena content profiles",
    "如何保存文档配置",
    "how to bake sourdough bread",
] * 3


def emit(path: Path, data: Any) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    tmp.replace(path)


def size(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def percentile(values: list[float], pct: int) -> float:
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, round(pct / 100 * (len(ordered) - 1)))], 2)


def worker(kind: str, root: Path) -> dict[str, Any]:
    from furatena.catalog.loader import DocCatalog
    from furatena.catalog.search import search_nodes

    snap = root / "snapshot"
    cache = root / "models"
    started = time.perf_counter()
    catalog = DocCatalog(Path("/app/content/furatena"), autodoc=False, workers=1)
    nodes = list(catalog.nodes)
    catalog_s = time.perf_counter() - started
    if not nodes:
        raise RuntimeError("The preview benchmark found no documentation pages to measure.")
    data: dict[str, Any] = {"pages": len(nodes), "catalog_build_s": round(catalog_s, 3)}

    if kind == "keyword":
        from furatena.catalog.embeddings import EmbeddingIndex

        started = time.perf_counter()
        tfidf = EmbeddingIndex.from_nodes(nodes)
        tfidf.search(QUERIES[0], limit=10)
        data["tfidf_build_s"] = round(time.perf_counter() - started, 3)
        data["chunks"] = len(tfidf.chunks)

        def run(q: str) -> Any:
            return search_nodes(nodes, q, limit=10)

    else:
        from furatena.catalog.dense_embeddings import (
            DEFAULT_ONNX_MODEL,
            SUPPORTED_ONNX_MODELS,
            OnnxMultilingualProvider,
            _ensure_onnx_files,
            blend_keyword_and_dense,
        )

        if kind == "build":
            started = time.perf_counter()
            _ensure_onnx_files(SUPPORTED_ONNX_MODELS[DEFAULT_ONNX_MODEL], cache)
            data["model_download_s"] = round(time.perf_counter() - started, 3)
            started = time.perf_counter()
            _ensure_onnx_files(SUPPORTED_ONNX_MODELS[DEFAULT_ONNX_MODEL], cache)
            data["cached_model_lookup_ms"] = round((time.perf_counter() - started) * 1000, 3)
        provider = OnnxMultilingualProvider(DEFAULT_ONNX_MODEL, cache_dir=cache)
        started = time.perf_counter()
        if kind != "build" and not (snap / "dense-embeddings.meta.json").is_file():
            raise RuntimeError("The preview embeddings snapshot is missing before querying it.")
        index = provider.build_index(nodes, snapshot_dir=snap)
        elapsed = time.perf_counter() - started
        if kind == "build":
            data["embedding_build_s"] = round(elapsed, 3)
            data["overhead_pct"] = round(elapsed / max(catalog_s, 0.001) * 100, 1)
            data["chunks"] = len(index.chunks)
            data["snapshot_bytes"] = size(snap)
            data["model_cache_bytes"] = size(cache)
            data["model"] = DEFAULT_ONNX_MODEL
            data["peak_rss_mib"] = round(
                resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1
            )
            return data
        data["snapshot_load_s"] = round(elapsed, 3)
        started = time.perf_counter()
        index.search(QUERIES[0], limit=20)
        data["cold_query_ms"] = round((time.perf_counter() - started) * 1000, 2)

        if kind == "model":

            def run(q: str) -> Any:
                return index.search(q, limit=20)

        else:

            def run(q: str) -> Any:
                return blend_keyword_and_dense(nodes, index, q, limit=10)

    search: Callable[[str], Any] = run
    search(QUERIES[0])
    latencies = []
    for q in QUERIES:
        started = time.perf_counter()
        search(q)
        latencies.append((time.perf_counter() - started) * 1000)
    data["p50_ms"] = percentile(latencies, 50)
    data["p95_ms"] = percentile(latencies, 95)
    data["queries"] = len(QUERIES)
    data["peak_rss_mib"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
    data["gil_enabled"] = sys._is_gil_enabled()
    return data


def install() -> None:
    env_path = Path("/opt/venv")
    before = size(env_path)
    started = time.perf_counter()
    proc = subprocess.run(
        [
            "uv",
            "sync",
            "--locked",
            "--no-dev",
            "--python",
            "3.14t",
            "--extra",
            "woff2",
            "--extra",
            "embeddings",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    elapsed = time.perf_counter() - started
    print(proc.stdout, end="", flush=True)
    print(proc.stderr, end="", file=sys.stderr, flush=True)
    after = size(env_path)
    data: dict[str, Any] = {
        "environment_before_bytes": before,
        "environment_after_bytes": after,
        "added_environment_bytes": after - before,
        "install_seconds": round(elapsed, 3),
    }
    if proc.returncode:
        # Keep the preview available so the failed measurement can report its cause.
        categories = [
            marker
            for marker in (
                "No solution found",
                "Building",
                "lockfile",
                "Permission denied",
                "network",
                "No space left",
                "Failed to download",
                "Failed to build",
            )
            if marker.lower() in proc.stderr.lower()
        ]
        data["error"] = "installation failed"
        data["exit_code"] = proc.returncode
        data["error_categories"] = categories
    emit(INSTALL, data)
    INSTALL.chmod(0o644)


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "install":
        install()
        return
    if len(sys.argv) > 2:
        with contextlib.redirect_stdout(sys.stderr):
            result = worker(sys.argv[1], Path(sys.argv[2]))
        print(json.dumps(result), flush=True)
        return

    if (
        os.environ.get("FURA_PR_PREVIEW") != "1"
        or os.environ.get("FURA_PREVIEW_PR_NUMBER") != "1020"
    ):
        return
    out: dict[str, Any] = {
        "state": "running",
        "revision": os.environ.get("FURA_PREVIEW_SHA", ""),
        "cpu_count": os.cpu_count(),
    }
    if INSTALL.is_file():
        out["install"] = json.loads(INSTALL.read_text(encoding="utf-8"))
    emit(RESULT, out)
    if isinstance(out.get("install"), dict) and out["install"].get("error"):
        out["state"] = "failed"
        out["error"] = "InstallationError"
        emit(RESULT, out)
        return
    time.sleep(15)
    try:
        with tempfile.TemporaryDirectory(prefix="furatena-embeddings-") as td:
            for kind in ("keyword", "build", "model", "blend"):
                out["phase"] = kind
                emit(RESULT, out)
                proc = subprocess.run(
                    [sys.executable, str(Path(__file__).resolve()), kind, td],
                    capture_output=True,
                    text=True,
                    timeout=600,
                    check=False,
                )
                if proc.returncode:
                    print(proc.stderr[-6000:], file=sys.stderr, flush=True)
                    if proc.stderr.strip():
                        out["error_detail"] = (
                            proc.stderr.strip().splitlines()[-1].split(":")[0][:100]
                        )
                    raise RuntimeError(f"{kind} measurement exited with status {proc.returncode}.")
                out[kind] = json.loads(proc.stdout.strip().splitlines()[-1])
        out["state"] = "complete"
        out.pop("phase", None)
    except Exception as exc:
        out["state"] = "failed"
        out["error"] = type(exc).__name__
        traceback.print_exc()
    emit(RESULT, out)
    print("FURATENA_EMBEDDINGS_BENCHMARK " + json.dumps(out), flush=True)


if __name__ == "__main__":
    main()
