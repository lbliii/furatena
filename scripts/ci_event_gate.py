#!/usr/bin/env python3
"""Verify every primary CI job against the exact plan emitted by the fast job."""

from __future__ import annotations

import json
import os
import sys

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


def main() -> int:
    try:
        verify(json.loads(os.environ["CI_JOB_RESULTS"]))
    except (KeyError, TypeError, ValueError) as error:
        print(f"Furatena CI gate failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
