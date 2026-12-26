#!/usr/bin/env python3
"""Verify every primary CI job against the exact plan emitted by the fast job."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from ci_event_plan import ALWAYS, PRIMARY


def verify(needs: dict) -> None:
    if not isinstance(needs, dict) or set(needs) != set(PRIMARY):
        raise ValueError(
            "The stable CI gate requires results for all planned jobs, including the read-only PDF and image proofs."
        )
    fast = needs["fast"]
    if not isinstance(fast, dict) or fast.get("result") != "success":
        raise ValueError("The fast job must succeed before its CI plan can be accepted.")
    plan = json.loads(fast["outputs"]["plan"])
    if not isinstance(plan, dict) or set(plan) != set(PRIMARY):
        raise ValueError("The fast job must declare a decision for every primary lane.")
    if any(type(value) is not bool for value in plan.values()) or not all(
        plan[lane] for lane in ALWAYS
    ):
        raise ValueError("The CI plan must contain booleans and require every mandatory lane.")

    errors = []
    for lane, selected in plan.items():
        expected = "success" if selected else "skipped"
        job = needs[lane]
        observed = job.get("result") if isinstance(job, dict) else None
        if observed != expected:
            errors.append(f"{lane} expected {expected}, got {observed!r}")
    if errors:
        raise ValueError(
            "The primary CI job results differ from the event plan. " + ", ".join(errors)
        )


def verify_current_pr(event: dict, current: dict) -> None:
    """Even a completely successful draft plan can be stale by the time it finishes."""
    planned = event["pull_request"]
    if (
        current["state"] != "open"
        or current["number"] != event["number"]
        or type(current["draft"]) is not bool
        or current["draft"] is not planned["draft"]
        or current["base"]["ref"] != planned["base"]["ref"]
        or current["base"]["sha"] != planned["base"]["sha"]
        or current["head"]["sha"] != planned["head"]["sha"]
    ):
        raise ValueError(
            "The PR no longer matches the planned draft state, target branch or commits. "
            "Use a fresh run for the current PR instead of rerunning the stale event."
        )


def main() -> int:
    try:
        verify(json.loads(os.environ["CI_JOB_RESULTS"]))
        if os.environ["GITHUB_EVENT_NAME"] == "pull_request":
            event_path = Path(os.environ["GITHUB_EVENT_PATH"])
            snapshot_path = Path(os.environ["RUNNER_TEMP"]) / "current-pr.json"
            verify_current_pr(
                json.loads(event_path.read_bytes()), json.loads(snapshot_path.read_bytes())
            )
            print("The CI plan matches the current PR draft status, base and head.")
    except (KeyError, OSError, TypeError, ValueError) as error:
        print(f"Furatena CI gate failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
