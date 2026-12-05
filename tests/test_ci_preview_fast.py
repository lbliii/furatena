"""A preview controller requires successful fast validation on its exact PR revision."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/ci_preview_fast.py"
SPEC = importlib.util.spec_from_file_location("ci_preview_fast", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
PROOF = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PROOF)

REPO = "example/docs"
SHA = "a" * 40


@pytest.fixture
def api():
    pr = {
        "state": "open",
        "draft": False,
        "user": {"type": "User"},
        "head": {"repo": {"full_name": REPO}, "sha": SHA},
    }
    run = {
        "path": ".github/workflows/pages.yml",
        "event": "pull_request",
        "id": 21,
        "head_sha": SHA,
        "head_repository": {"full_name": REPO},
        "run_number": 10,
        "run_attempt": 2,
        "pull_requests": [{"number": 4, "head": {"sha": SHA}}],
        "status": "in_progress",
    }
    job = {
        "name": "Fast lint and unit checks",
        "run_id": 21,
        "run_attempt": 2,
        "head_sha": SHA,
        "status": "completed",
        "conclusion": "success",
    }
    responses = {
        f"repos/{REPO}/pulls/4": [pr],
        f"repos/{REPO}/actions/workflows/pages.yml/runs?event=pull_request&head_sha={SHA}&per_page=100": [
            {"workflow_runs": [{**run, "id": 12, "run_number": 9}]},
            {"workflow_runs": [run]},
        ],
        f"repos/{REPO}/actions/runs/21/attempts/2/jobs?per_page=100": [
            {"jobs": []},
            {"jobs": [job]},
        ],
    }
    return pr, run, job, responses


def test_preview_uses_latest_matching_pr_attempt_across_all_pages(api) -> None:
    _, _, _, responses = api
    assert PROOF.fast_result(REPO, "4", SHA, responses.__getitem__) == "success"


@pytest.mark.parametrize(
    "update",
    [
        {"state": "closed"},
        {"draft": True},
        {"user": {"type": "Bot"}},
        {"head": {"repo": None, "sha": SHA}},
        {"head": {"repo": {"full_name": REPO}, "sha": "b" * 40}},
    ],
)
def test_changed_or_ineligible_pr_cannot_use_an_existing_green_run(api, update) -> None:
    pr, _, _, responses = api
    pr.update(update)
    with pytest.raises(ValueError, match="no longer eligible"):
        PROOF.fast_result(REPO, "4", SHA, responses.__getitem__)


@pytest.mark.parametrize(
    "update,expected",
    [
        ({"status": "queued", "conclusion": None}, "pending"),
        ({"conclusion": "failure"}, "failure"),
        ({"conclusion": "skipped"}, "skipped"),
        ({"conclusion": "cancelled"}, "cancelled"),
    ],
)
def test_only_a_successful_fast_job_can_start_the_controller(api, update, expected) -> None:
    _, _, job, responses = api
    job.update(update)
    assert PROOF.fast_result(REPO, "4", SHA, responses.__getitem__) == expected


@pytest.mark.parametrize(
    "field,value", [("head_sha", "b" * 40), ("run_id", 12), ("run_attempt", 1)]
)
def test_stale_or_mismatched_fast_job_is_rejected(api, field, value) -> None:
    _, _, job, responses = api
    job[field] = value
    with pytest.raises(ValueError, match="did not match"):
        PROOF.fast_result(REPO, "4", SHA, responses.__getitem__)


def test_missing_or_wrongly_named_job_fails_when_the_run_finishes(api) -> None:
    _, run, job, responses = api
    job["name"] = "A different workflow job"
    assert PROOF.fast_result(REPO, "4", SHA, responses.__getitem__) == "pending"
    run["status"] = "completed"
    assert PROOF.fast_result(REPO, "4", SHA, responses.__getitem__) == "failure"
