"""Audit the queue without contacting GitHub or writing to a real workflow."""

from __future__ import annotations

import ast
import importlib.util
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/ci_orphan_runs.py"
NOW = datetime(2026, 12, 28, tzinfo=UTC)
OLD = (NOW - timedelta(days=15)).isoformat()
BASE = "actions/runs/123"


@pytest.fixture
def module(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    for key in ("GITHUB_OUTPUT", "GITHUB_STEP_SUMMARY"):
        monkeypatch.delenv(key, raising=False)
    spec = importlib.util.spec_from_file_location("ci_orphan_runs", SCRIPT)
    assert spec and spec.loader
    target = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(target)
    return target


@pytest.fixture
def queue(module, monkeypatch):
    data = {
        BASE: {
            "id": 123,
            "repository": {"full_name": module.REPO},
            "run_attempt": 1,
            "status": "queued",
            "conclusion": None,
            "check_suite_id": 456,
            "head_sha": "a" * 40,
            "created_at": OLD,
            "updated_at": OLD,
        },
        f"{BASE}/jobs?filter=all&per_page=1": {"total_count": 0, "jobs": []},
        f"{BASE}/artifacts?per_page=1": {"total_count": 0, "artifacts": []},
        "check-suites/456": {
            "status": "queued",
            "conclusion": None,
            "head_sha": "a" * 40,
            "app": {"slug": "github-actions"},
        },
        "check-suites/456/check-runs?filter=all&per_page=1": {"total_count": 0, "check_runs": []},
        f"{BASE}/pending_deployments": [],
        f"{BASE}/approvals": [],
        "deleted": [],
    }

    def api(path, *, delete=False):
        if delete:
            data["deleted"].append(path)
            return None
        return data[path]

    monkeypatch.setattr(module, "api", api)
    return data


def test_scan_is_read_only_and_cleanup_rechecks(module, queue):
    candidates = module.process([123], apply=False, now=NOW)
    assert candidates == [123] and queue["deleted"] == []
    queue[BASE]["status"] = "completed"
    module.process(candidates, apply=True, now=NOW)
    assert queue["deleted"] == []


def test_only_scheduled_main_can_delete(module, queue, monkeypatch):
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--apply"])
    monkeypatch.setenv("CANDIDATES", "[123]")
    monkeypatch.setenv("GITHUB_REPOSITORY", module.REPO)
    monkeypatch.setenv("GITHUB_REF", "refs/heads/main")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")
    with pytest.raises(SystemExit):
        module.main()
    monkeypatch.setenv("GITHUB_EVENT_NAME", "schedule")
    monkeypatch.setenv("GITHUB_REF", "refs/heads/feature")
    with pytest.raises(SystemExit):
        module.main()
    assert not queue["deleted"]
    monkeypatch.setenv("GITHUB_REF", "refs/heads/main")
    queue[BASE]["created_at"] = queue[BASE]["updated_at"] = "2000-01-01T00:00:00Z"
    module.main()
    assert queue["deleted"] == [BASE]


@pytest.mark.parametrize(
    ("age", "idle", "expected"),
    [
        (1, 1, "observing"),
        (6, 6, "stalled"),
        (336, 336, "stalled"),
        (337, 23, "stalled"),
        (337, 24, "eligible"),
    ],
)
def test_observation_and_deletion_thresholds(module, queue, age, idle, expected):
    queue[BASE].update(
        created_at=(NOW - timedelta(hours=age)).isoformat(),
        updated_at=(NOW - timedelta(hours=idle)).isoformat(),
    )
    assert module.inspect_run(123, NOW) == expected


@pytest.mark.parametrize(
    "changes",
    [
        {"run_attempt": 2},
        {"status": "in_progress"},
        {"status": "waiting"},
        {"status": "pending"},
        {"status": "completed"},
        {"conclusion": "cancelled"},
        {"check_suite_id": None},
        {"repository": {"full_name": "another/repo"}},
        {"id": 124},
    ],
)
def test_protected_statuses(module, queue, changes):
    queue[BASE].update(changes)
    module.process([123], apply=True, now=NOW)
    assert not queue["deleted"]


@pytest.mark.parametrize(
    ("path", "response"),
    [
        (f"{BASE}/jobs?filter=all&per_page=1", {"total_count": 1, "jobs": []}),
        (f"{BASE}/artifacts?per_page=1", {"total_count": 1, "artifacts": [{}]}),
        (
            "check-suites/456/check-runs?filter=all&per_page=1",
            {"total_count": 0, "check_runs": [{}]},
        ),
        ("check-suites/456", {"status": "in_progress"}),
        (f"{BASE}/pending_deployments", [{}]),
        (f"{BASE}/approvals", [{}]),
    ],
)
def test_existing_evidence_protects_run(module, queue, path, response):
    queue[path] = response
    module.process([123], apply=True, now=NOW)
    assert not queue["deleted"]


def test_missing_evidence_and_api_errors_fail_closed(module, queue, monkeypatch):
    del queue[f"{BASE}/artifacts?per_page=1"]
    with pytest.raises(RuntimeError):
        module.process([123], apply=True, now=NOW)

    def unavailable(*args, **kwargs):
        raise subprocess.CalledProcessError(1, "gh")

    monkeypatch.setattr(module, "api", unavailable)
    with pytest.raises(RuntimeError):
        module.process([123], apply=True, now=NOW)
    assert not queue["deleted"]


def test_race_before_delete(module, queue, monkeypatch):
    original = module.api
    reads = 0

    def api(path, **kwargs):
        nonlocal reads
        if path == BASE and not kwargs.get("delete"):
            reads += 1
            if reads == 2:
                return queue[BASE] | {"run_attempt": 2}
        return original(path, **kwargs)

    monkeypatch.setattr(module, "api", api)
    module.process([123], apply=True, now=NOW)
    assert reads == 2 and not queue["deleted"]


def test_pagination_and_limits(module, monkeypatch):
    response = [{"total_count": 2, "workflow_runs": [{"id": i}]} for i in (21, 11)]

    def api(path, *, pages):
        assert path == "actions/runs?status=queued&per_page=100" and pages
        return response

    monkeypatch.setattr(module, "api", api)
    assert module.queued_ids() == [11, 21]
    response.pop()
    with pytest.raises(RuntimeError):
        module.queued_ids()
    response[0]["total_count"] = 1000
    with pytest.raises(RuntimeError):
        module.queued_ids()
    with pytest.raises(ValueError):
        module.process(list(range(11)), apply=True, now=NOW)


def test_job_boundaries_and_hosted_python():
    ast.parse(SCRIPT.read_text(), feature_version=(3, 12))
    workflow = yaml.safe_load((ROOT / ".github/workflows/orphan-runs.yml").read_text())
    assert set(workflow.get("on") or workflow[True]) == {"schedule", "workflow_dispatch"}
    assert workflow["permissions"] == {}
    scan, cleanup = workflow["jobs"]["scan"], workflow["jobs"]["cleanup"]
    assert scan["permissions"] == {"actions": "read", "checks": "read", "contents": "read"}
    assert cleanup["permissions"] == scan["permissions"] | {"actions": "write"}
    assert cleanup["needs"] == "scan"
    assert "github.event_name == 'schedule'" in cleanup["if"]
    assert "needs.scan.outputs.candidates" in cleanup["if"]
    for job in (scan, cleanup):
        assert "github.ref == 'refs/heads/main'" in job["if"]
        assert job["steps"][0]["with"]["persist-credentials"] is False
