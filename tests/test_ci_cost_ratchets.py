"""Check the fan-out budgets and runner-occupancy accounting used by CI operators."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

SCRIPTS = str(Path(__file__).resolve().parents[1] / "scripts")
sys.path.insert(0, SCRIPTS)
import ci_runner_usage as usage
import classify_ci_paths as impact

sys.path.remove(SCRIPTS)


def job(name="fast", seconds=12, runner="runner-1", conclusion="success", job_id=1):
    return {
        "id": job_id,
        "name": name,
        "runner_name": runner,
        "status": "completed",
        "conclusion": conclusion,
        "started_at": "2026-01-01T00:00:00Z",
        "completed_at": f"2026-01-01T00:00:{seconds:02}Z",
    }


def test_retry_charges_partial_failures_but_deduplicates_carried_job_rows():
    first = [job(), job(job_id=2), job("browser", 20, conclusion="cancelled")]
    rerun = [
        job(job_id=3) | {"started_at": "2025-12-31T19:00:00-05:00"},
        job(job_id=4),
        job("browser", 14, conclusion="failure"),
    ]
    rerun += [job("release", 0), job("preview", runner=None), job("image", conclusion="skipped")]
    metrics = usage.summarize_attempts([first, rerun])
    assert metrics["runner_seconds"] == 58
    assert sorted(metrics["durations"]) == [0, 12, 12, 14, 20]
    assert metrics["unassigned_jobs"] == 1
    assert usage.summarize_runs([metrics, usage.summarize_attempts([[]])]) == {
        "job_rows": 9,
        "workflow_occupancy": {
            "count": 2,
            "total_seconds": 58,
            "p50_seconds": 0,
            "p95_seconds": 58,
        },
        "job_occupancy": {"count": 5, "total_seconds": 58, "p50_seconds": 12, "p95_seconds": 20},
        "zero_runner_runs": 1,
        "unassigned_jobs": 1,
    }


@pytest.mark.parametrize(
    "bad",
    [
        {"started_at": None},
        {"completed_at": "2025-12-31T23:59:59Z"},
        {"started_at": "2026-01-01T00:00:00"},
        {"status": "queued"},
    ],
)
def test_incomplete_or_invalid_allocations_are_never_zero_filled(bad):
    with pytest.raises(ValueError):
        usage.summarize_attempts([[job() | bad]])


def test_all_attempts_and_pages_are_checked(monkeypatch):
    paths = []

    def fake(endpoint, *, paginate):
        assert paginate
        paths.append(endpoint)
        return [
            {"total_count": 2, "jobs": [job()]},
            {"total_count": 2, "jobs": [job("agent", job_id=2)]},
        ]

    monkeypatch.setattr(usage, "gh", fake)
    metrics = usage.read_run(
        "owner/repo",
        {
            "id": 3,
            "status": "completed",
            "run_attempt": 2,
            "event": "push",
            "path": "main.yml",
            "head_sha": "abc",
        },
    )
    assert len(paths) == 2 and "/attempts/1/" in paths[0] and "/attempts/2/" in paths[1]
    assert metrics["runner_seconds"] == 24
    monkeypatch.setattr(usage, "gh", lambda *a, **k: [{"total_count": 1001, "workflow_runs": []}])
    with pytest.raises(ValueError, match="incomplete"):
        usage.window("owner/repo", "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z")


def test_comparison_weights_cost_by_the_baseline_workload_mix():
    cohorts = {
        "scope": "all ready PR workflows, classified by path",
        "baseline": {"docs": [[1, 2], [3]], "code": [[4]]},
        "candidate": {"docs": [[5]], "code": [[6], [7]]},
    }
    times = [100, 10, 90, 300, 40, 100, 140]

    def lookup(i):
        return {
            "workflow": str(i),
            "event": "pull_request_target" if i == 2 else "pull_request",
            "head_sha": str(1 if i == 2 else i),
            "runner_seconds": times[i - 1],
            "durations": [20, 80] if i == 1 else [times[i - 1]],
        }

    result = usage.compare(cohorts, lookup)
    assert result["baseline_runner_seconds"] == 500
    assert result["candidate_seconds_at_baseline_mix"] == 200
    assert result["reduction_percent_at_baseline_mix"] == 60
    assert result["meets_60_percent_target"] is True
    assert result["candidate"]["code"]["revision_occupancy"]["p95_seconds"] == 140
    assert result["baseline"]["docs"]["job_occupancy"] == {
        "count": 4,
        "total_seconds": 200,
        "p50_seconds": 20,
        "p95_seconds": 90,
    }


@pytest.mark.parametrize(("second_candidate", "meets_target"), [(40_008, False), (40_000, True)])
def test_exact_target_applies_before_percentage_rounding(second_candidate, meets_target):
    # Candidate mean 40,004 produces 59.996%; 40,000 produces exactly 60%.
    seconds = {1: 100_000, 2: 40_000, 3: second_candidate}

    def lookup(run_id):
        return {
            "event": "pull_request",
            "workflow": "docs",
            "head_sha": str(run_id),
            "runner_seconds": seconds[run_id],
            "durations": [seconds[run_id]],
        }

    spec = {
        "scope": "matched docs edits",
        "baseline": {"docs": [[1]]},
        "candidate": {"docs": [[2], [3]]},
    }
    result = usage.compare(spec, lookup)
    assert result["reduction_percent_at_baseline_mix"] == 60.0
    assert result["meets_60_percent_target"] is meets_target


@pytest.mark.parametrize(
    ("candidate", "overrides", "message"),
    [
        ({"different": [[2]]}, {}, "same nonempty workload cohorts"),
        ({"code": [[1]]}, {}, "exactly one sample"),
        ({"code": [[2, 3]]}, {3: {"head_sha": "other"}}, "share a head SHA"),
        ({"code": [[2, 3]]}, {3: {"event": "push"}}, "same event family"),
        ({"code": [[2]]}, {2: {"event": "push"}}, "event types must match"),
        ({"code": [[2, 3]]}, {3: {"workflow": "workflow-2"}}, "one run per workflow"),
    ],
)
def test_incomparable_groups_rejected(candidate, overrides, message):
    def lookup(i):
        return {
            "workflow": f"workflow-{i}",
            "event": "pull_request",
            "head_sha": "candidate" if i > 1 else "baseline",
            "runner_seconds": 10,
            "durations": [10],
        } | overrides.get(i, {})

    with pytest.raises(ValueError, match=message):
        usage.compare(
            {"scope": "same workloads", "baseline": {"code": [[1]]}, "candidate": candidate}, lookup
        )


@pytest.mark.parametrize(
    ("paths", "cap", "extra_owners"),
    [
        ([".github/AGENTS.md", "docs/CI.md"], 3, set()),
        (
            ["content/furatena/docs/index.md"],
            9,
            {"export", "agent", "pdf", "image", "preview", "browser"},
        ),
        (
            ["src/furatena/themes/docs/views/doc.html"],
            9,
            {"export", "browser", "release", "pdf", "image", "preview"},
        ),
        (["scripts/check_distributions.py"], 4, {"release"}),
        (["scripts/verify-unprivileged-image.sh"], 4, {"image"}),
        (["tests/test_mcp_catalog_search_app_browser.py"], 4, {"browser"}),
        (["tests/test_fura_cli_standalone.py"], 4, {"agent"}),
        (["src/furatena/catalog/agent_lint.py"], 6, {"release", "image", "agent"}),
        # A rename between independently owned test areas reaches both owners.
        (
            ["tests/test_mcp_catalog_search_app_browser.py", "tests/test_fura_cli_standalone.py"],
            5,
            {"browser", "agent"},
        ),
        # A deleted catalog module and an unknown destination both retain full proof.
        (
            ["src/furatena/catalog/graph.py"],
            11,
            {"agent", "coverage", "browser", "release", "export", "preview", "pdf", "image"},
        ),
        (
            ["docs/CI.md", "new-subsystem/routing.py"],
            11,
            {"agent", "coverage", "browser", "release", "export", "preview", "pdf", "image"},
        ),
        (
            [".github/workflows/preview-report.yml"],
            11,
            {"agent", "coverage", "browser", "release", "export", "preview", "pdf", "image"},
        ),
    ],
)
def test_representative_change_has_its_proof_within_budget(paths, cap, extra_owners):
    selected = {name for name, required in impact.classify_paths(paths).items() if required}
    assert {"fast", "contract", "public-safety"} | extra_owners <= selected
    assert len(selected) <= cap, f"{paths} reached {sorted(selected)}; budget {cap}"
