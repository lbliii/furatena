#!/usr/bin/env python3
"""Probe the live docs service and emit one machine-readable SLO receipt."""

from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
META_PARSE_ERRORS = (OSError, UnicodeDecodeError, json.JSONDecodeError)
ARTIFACT_VERIFIER_ERRORS = (OSError, RuntimeError, UnicodeDecodeError)
ARTIFACT_RESULT_FIELDS = (
    "page_count",
    "query_page_count",
    "search_page_count",
    "semantic_chunk_count",
    "llms_index_bytes",
    "llms_full_bytes",
)


def _request(origin: str, path: str, *, timeout: float) -> tuple[int, bytes, float]:
    request = urllib.request.Request(
        f"{origin.rstrip('/')}{path}",
        headers={"Accept-Encoding": "identity", "User-Agent": "furatena-slo/1"},
    )
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read()
            status = int(response.status)
    except urllib.error.HTTPError as exc:
        body = exc.read()
        status = int(exc.code)
    elapsed = (time.perf_counter() - started) * 1000
    return status, body, elapsed


def _percentile(values: list[float], quantile: float) -> float:
    if not values:
        return math.inf
    ordered = sorted(values)
    rank = max(0, math.ceil(quantile * len(ordered)) - 1)
    return ordered[rank]


def _normalize_artifact_result(value: Any) -> dict[str, int | str] | None:
    if not isinstance(value, dict):
        return None
    result: dict[str, int | str] = {}
    for field in ARTIFACT_RESULT_FIELDS:
        field_value = value.get(field)
        if type(field_value) is not int or field_value < 0:
            return None
        result[field] = field_value
    digest = value.get("catalog_sha256")
    if isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest):
        result["catalog_sha256"] = digest
    return result


def _identity_alerts(
    objectives: dict[str, Any], build: dict[str, Any], artifact: dict[str, Any]
) -> list[tuple[str, str, str]]:
    """Choose required evidence from operator policy, never the probed response."""
    profile = objectives.get("identity_profile")
    if (
        profile is None
        and objectives.get("private_image_identity")
        and objectives.get("managed_content_identity")
    ):
        profile = "private-image-managed"
    content = build.get("content")
    content = content if isinstance(content, dict) else {}
    alerts = []
    if profile == "railway-git-embedded":
        receipt = build.get("railway")
        commit = build.get("git_sha")
        valid_commit = isinstance(commit, str) and re.fullmatch("[0-9a-f]{40}", commit)
        if not (
            build.get("distribution") == "source"
            and valid_commit
            and isinstance(receipt, dict)
            and receipt.get("build_commit") == commit == receipt.get("deployment_commit")
        ):
            alerts.append(
                (
                    "image_identity",
                    "The baked Git revision and Railway deployment commit are missing or disagree",
                    "Compare the selected Railway commit to the build receipt and redeploy the intended Git revision.",
                )
            )
        digest = artifact.get("catalog_sha256")
        if not (
            valid_commit
            and content.get("status") == "embedded"
            and content.get("generation") is None
            and content.get("resolved_ref") == commit
            and digest
            and content.get("catalog_sha256") == digest
        ):
            alerts.append(
                (
                    "content_identity",
                    "The served catalog does not match the embedded build receipt",
                    "Check the catalog download and deploy the app and frozen docs together from the intended commit.",
                )
            )
    elif profile == "private-image-managed":
        image = build.get("image")
        if not (
            build.get("distribution") == "private-image"
            and isinstance(image, dict)
            and re.fullmatch("sha256:[0-9a-f]{64}", str(image.get("digest")))
        ):
            alerts.append(
                (
                    "image_identity",
                    "/meta.json does not prove an exact private-image digest",
                    "Select a promoted private-image digest and set the matching runtime identity variables before redeploying.",
                )
            )
        if not (
            content.get("status") == "active"
            and isinstance(content.get("generation"), str)
            and content["generation"].strip()
            and re.fullmatch("[0-9a-f]{40}", str(content.get("resolved_ref")))
        ):
            alerts.append(
                (
                    "content_identity",
                    "/meta.json does not prove an active managed-content generation",
                    "Restore the last known good managed-content generation or repair and retry the content refresh.",
                )
            )
    else:
        alerts.append(
            (
                "identity_policy",
                "Unknown deployment identity profile",
                "Restore the reviewed identity profile in the monitor policy.",
            )
        )
    return alerts


def evaluate_live_slo(
    config: dict[str, Any],
    *,
    requester=_request,
    artifact_verifier: Any | None = None,
) -> dict[str, Any]:
    """Collect point-in-time indicators and compare them with committed objectives."""
    origin = str(config["origin"]).rstrip("/")
    service = str(config.get("service") or "furatena-live")
    samples = int(config.get("samples") or 5)
    timeout = float(config.get("timeout_seconds") or 30)
    objectives = dict(config["objectives"])
    observations: dict[str, list[dict[str, Any]]] = {"ready": [], "home": []}
    failures: list[str] = []
    alerts: list[dict[str, str]] = []

    def fail(check: str, summary: str, remediation: str) -> None:
        failures.append(summary)
        alerts.append(
            {
                "check": check,
                "summary": summary,
                "remediation": remediation,
            }
        )

    for name, path in (("ready", "/readyz"), ("home", "/")):
        for _ in range(samples):
            try:
                status, body, elapsed = requester(origin, path, timeout=timeout)
                ok = status == 200 and bool(body)
                if name == "home":
                    ok = ok and b"<html" in body.lower()
                observations[name].append(
                    {
                        "status": status,
                        "bytes": len(body),
                        "milliseconds": round(elapsed, 3),
                        "ok": ok,
                    }
                )
            except OSError as exc:
                observations[name].append(
                    {"status": 0, "bytes": 0, "milliseconds": None, "ok": False, "error": str(exc)}
                )
    all_probes = [item for values in observations.values() for item in values]
    availability = 100 * sum(bool(item["ok"]) for item in all_probes) / len(all_probes)
    latencies = {
        name: [float(item["milliseconds"]) for item in values if item["milliseconds"] is not None]
        for name, values in observations.items()
    }
    ready_p95 = _percentile(latencies["ready"], 0.95)
    home_p95 = _percentile(latencies["home"], 0.95)
    if availability < float(objectives["probe_availability_percent"]):
        fail(
            "probe_availability",
            f"probe availability {availability:.3f}% is below {objectives['probe_availability_percent']}%",
            "Inspect readiness and representative HTML failures, then restore the last known good image or content generation.",
        )
    if ready_p95 > float(objectives["ready_p95_milliseconds"]):
        fail(
            "readiness_latency",
            f"ready p95 {ready_p95:.3f}ms exceeds {objectives['ready_p95_milliseconds']}ms",
            "Inspect Railway service metrics and deployment logs; roll back the responsible digest when latency follows an image change.",
        )
    if home_p95 > float(objectives["home_p95_milliseconds"]):
        fail(
            "html_latency",
            f"home p95 {home_p95:.3f}ms exceeds {objectives['home_p95_milliseconds']}ms",
            "Inspect Railway service metrics and the active content receipt, then restore the last known good image or content generation.",
        )

    surface_checks: dict[str, bool] = {}
    for check, path, expected_kind, expected_status, remediation in (
        (
            "health",
            "/healthz",
            "health",
            "healthy",
            "Inspect Railway deployment state and logs; restore the prior stable digest if the process is not healthy.",
        ),
        (
            "freshness",
            "/catalog/freshness.json",
            "freshness",
            str(objectives.get("freshness_status") or "fresh"),
            "Repair source synchronization or restore the last known good content generation, then refresh frozen artifacts.",
        ),
    ):
        try:
            status, body, _elapsed = requester(origin, path, timeout=timeout)
            payload = json.loads(body) if status == 200 else {}
            ok = (
                isinstance(payload, dict)
                and payload.get("kind") == expected_kind
                and payload.get("status") == expected_status
                and payload.get("ok") is True
            )
        except META_PARSE_ERRORS:
            ok = False
        surface_checks[check] = ok
        if not ok:
            fail(check, f"{check} contract failed", remediation)

    try:
        status, meta_body, _elapsed = requester(origin, "/meta.json", timeout=timeout)
        meta = json.loads(meta_body) if status == 200 else {}
    except META_PARSE_ERRORS:
        meta = {}
    build = meta.get("build") if isinstance(meta, dict) else None
    build = build if isinstance(build, dict) else {}
    if artifact_verifier is None:
        verifier_timeout = max(timeout * 6, 60)
        try:
            completed = subprocess.run(
                (
                    sys.executable,
                    str(ROOT / "scripts" / "verify-live-artifacts.py"),
                    origin,
                    "--timeout",
                    str(timeout),
                ),
                cwd=ROOT,
                check=False,
                capture_output=True,
                text=True,
                timeout=verifier_timeout,
            )
        except subprocess.TimeoutExpired:
            artifact = {
                "error": f"bulk-artifact verifier exceeded its {verifier_timeout:g}s timeout"
            }
            artifact_ok = False
        except OSError:
            artifact = {"error": "bulk-artifact verifier could not be started"}
            artifact_ok = False
        except UnicodeDecodeError:
            artifact = {"error": "bulk-artifact verifier returned unreadable output"}
            artifact_ok = False
        else:
            if completed.returncode != 0:
                artifact = {
                    "error": f"bulk-artifact verifier exited with status {completed.returncode}"
                }
                artifact_ok = False
            elif not isinstance(completed.stdout, str):
                artifact = {"error": "bulk-artifact verifier returned unreadable output"}
                artifact_ok = False
            else:
                try:
                    result = json.loads(completed.stdout)
                except json.JSONDecodeError:
                    artifact = {"error": "bulk-artifact verifier returned malformed JSON"}
                    artifact_ok = False
                else:
                    normalized_result = _normalize_artifact_result(result)
                    artifact_ok = normalized_result is not None
                    artifact = (
                        normalized_result
                        if artifact_ok
                        else {"error": "bulk-artifact verifier returned an invalid result shape"}
                    )
    else:
        try:
            result = artifact_verifier(origin, timeout=timeout)
            normalized_result = _normalize_artifact_result(result)
            artifact_ok = normalized_result is not None
            artifact = (
                normalized_result
                if artifact_ok
                else {"error": "bulk-artifact verifier returned an invalid result shape"}
            )
        except ARTIFACT_VERIFIER_ERRORS:
            artifact = {"error": "bulk-artifact verifier failed"}
            artifact_ok = False
    for alert in _identity_alerts(objectives, build, artifact):
        fail(*alert)
    artifact_integrity = 100.0 if artifact_ok else 0.0
    if artifact_integrity < float(objectives["artifact_integrity_percent"]):
        fail(
            "bulk_artifact_integrity",
            f"artifact integrity failed: {artifact.get('error', 'unknown error')}",
            "Restore the last known good content generation and rerun the complete bulk-artifact verifier.",
        )

    return {
        "schema_version": 1,
        "service": service,
        "origin": origin,
        "observed_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "ok": not failures,
        "indicators": {
            "probe_availability_percent": round(availability, 3),
            "ready_p95_milliseconds": round(ready_p95, 3),
            "home_p95_milliseconds": round(home_p95, 3),
            "artifact_integrity_percent": artifact_integrity,
        },
        "objectives": objectives,
        "service_level": config.get("service_level") or {},
        "observations": observations,
        "build": build,
        "artifact": artifact,
        "surface_checks": surface_checks,
        "failures": failures,
        "alerts": alerts,
        "latency_median_milliseconds": {
            name: round(statistics.median(values), 3) if values else None
            for name, values in latencies.items()
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "config" / "live-slo.json")
    parser.add_argument("--origin")
    parser.add_argument(
        "--identity-profile", choices=("railway-git-embedded", "private-image-managed")
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    if args.origin:
        config["origin"] = args.origin
    if args.identity_profile:
        config["objectives"]["identity_profile"] = args.identity_profile
    report = evaluate_live_slo(config)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, sort_keys=True))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
