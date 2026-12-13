"""Check the evidence an agent can actually fetch via the local, public MCP tools."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from furatena.catalog.docs_app import DocsApp
from furatena.catalog.mcp import FuraMCPServer
from furatena.catalog.retrieval_dataset import (
    KnownAnswerCase,
    RetrievalTarget,
    load_known_answer_dataset,
    validate_dataset_against_catalog,
    verify_dataset_provenance,
)

ROOT = Path(__file__).resolve().parents[1]
CORPUS = "furatena-dogfood"


def _citations(node: dict[str, Any], target: RetrievalTarget) -> list[str]:
    chunks = {chunk["chunk_id"]: chunk["url"] for chunk in node["chunks"] if chunk["text"].strip()}
    if not target.sections:
        return [target.url] if chunks else []
    citations = []
    for anchor in target.sections:
        url = chunks.get(f"{target.node_id}#{anchor}", "")
        path, _, fragment = url.partition("#")
        if path.rstrip("/") != target.url.rstrip("/") or anchor != fragment:
            return []
        citations.append(url)
    return citations


def check_case(server: FuraMCPServer, case: KnownAnswerCase, mount: str) -> dict[str, Any]:
    args = {"query": case.query, "mount": mount, "edition": "latest", "limit": 3}
    hits = server.call_tool("semantic_search", args)["structuredContent"]["results"]
    report = {"case": case.id, "query": case.query, "results": [h["url"] for h in hits]}
    if any(h["edition"] != "latest" or h["mount"] != mount for h in hits):
        return {**report, "failure": "wrong scope"}
    if case.result_policy == "no_results":
        return {**report, "failure": "unexpected results"} if hits else report
    if case.result_policy != "any_target":
        raise ValueError(f"Review the unsupported evidence policy for case {case.id}.")
    targets = {t.node_id: t for t in (*case.targets, *case.acceptable_alternatives)}
    failure = "missing target in top three"
    for rank, hit in enumerate(hits, 1):
        target = targets.get(hit["node_id"])
        if target is None:
            continue
        node = server.call_tool("retrieve_node", {"node_id": target.node_id})["structuredContent"]
        if (
            hit["url"] != target.url
            or not hit["provenance"]
            or any(node[k] != hit[k] for k in ("node_id", "url", "mount", "edition"))
        ):
            failure = "inconsistent identity or missing provenance"
            continue
        citations = _citations(node, target)
        if citations:
            return {**report, "rank": rank, "citations": citations}
        failure = "missing passage or citation"
    return {**report, "failure": failure, "expected": [t.url for t in targets.values()]}


def main() -> int:
    dataset = load_known_answer_dataset()
    docs = DocsApp.from_paths(
        ROOT / "app/docs.yaml",
        repo_root=ROOT,
        autodoc_config=ROOT / "config/autodoc.yaml",
        autodoc=True,
    )
    findings = (
        *verify_dataset_provenance(dataset, repo_root=ROOT),
        *validate_dataset_against_catalog(dataset, docs.catalog, corpus_id=CORPUS),
    )
    if findings:
        raise SystemExit(
            "Fix the evaluation corpus before interpreting results. " + " ".join(findings)
        )
    server = FuraMCPServer(docs)
    corpus = dataset.corpus(CORPUS)
    results = [
        check_case(server, case, corpus.mount)
        for case in dataset.cases
        if case.corpus == CORPUS and case.access == "public" and "mcp" in case.surfaces
    ]
    if not results:
        raise SystemExit("Restore public MCP questions before running the evidence check.")
    failed = [row["case"] for row in results if "failure" in row]
    print(
        json.dumps(
            {
                "scope": "Local public MCP retrieval, latest, top three. No generated answers.",
                "dataset": dataset.dataset_id,
                "version": dataset.version,
                "revision": corpus.revision,
                "failures": failed,
                "cases": results,
            },
            indent=2,
        )
    )
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
