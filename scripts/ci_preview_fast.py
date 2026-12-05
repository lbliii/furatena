"""Verify the trusted Pages workflow's fast result before granting preview authority."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable

WORKFLOW = ".github/workflows/pages.yml"
JOB = "Fast lint and unit checks"


def github(endpoint: str) -> list[dict]:
    result = subprocess.run(
        ["gh", "api", "--paginate", "--slurp", endpoint], capture_output=True, text=True, check=True
    )
    return json.loads(result.stdout)


def fast_result(
    repo: str,
    number: str,
    sha: str,
    fetch: Callable[[str], list[dict]] = github,
) -> str:
    """Return pending, success, or a terminal failure for this PR revision."""
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or not re.fullmatch(r"[1-9][0-9]*", number):
        raise ValueError("Preview proof requires a repository and a positive PR number.")
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("Preview proof requires the full expected head SHA.")
    root = f"repos/{repo}"
    (pr,) = fetch(f"{root}/pulls/{number}")
    if (
        pr["state"] != "open"
        or pr["draft"] is not False
        or pr["user"]["type"] == "Bot"
        or pr["head"]["sha"] != sha
        or (pr["head"]["repo"] or {}).get("full_name") != repo
    ):
        raise ValueError("The preview PR is no longer eligible at the expected commit.")

    pages = fetch(
        f"{root}/actions/workflows/pages.yml/runs?event=pull_request&head_sha={sha}&per_page=100"
    )
    runs = (
        run
        for page in pages
        for run in page["workflow_runs"]
        if run["path"] == WORKFLOW
        and run["event"] == "pull_request"
        and run["head_sha"] == sha
        and run["head_repository"]["full_name"] == repo
        and any(
            pr_ref["number"] == int(number) and pr_ref["head"]["sha"] == sha
            for pr_ref in run["pull_requests"]
        )
    )
    latest = max(runs, key=lambda run: (run["run_number"], run["run_attempt"]), default=None)
    if latest is None:
        return "pending"

    run_id, attempt = latest["id"], latest["run_attempt"]
    jobs = fetch(f"{root}/actions/runs/{run_id}/attempts/{attempt}/jobs?per_page=100")
    matches = [job for page in jobs for job in page["jobs"] if job["name"] == JOB]
    if not matches:
        return "failure" if latest["status"] == "completed" else "pending"
    (job,) = matches
    if (job["head_sha"], job["run_id"], job["run_attempt"]) != (sha, run_id, attempt):
        raise ValueError("The fast job did not match the expected commit and workflow attempt.")
    return str(job["conclusion"]) if job["status"] == "completed" else "pending"


def main() -> int:
    deadline = time.monotonic() + 300
    try:
        while True:
            state = fast_result(
                os.environ["GITHUB_REPOSITORY"], os.environ["PR_NUMBER"], os.environ["EXPECTED_SHA"]
            )
            if state == "success":
                print("Verified the successful Pages fast job for the expected preview commit.")
                return 0
            if state != "pending" or time.monotonic() >= deadline:
                raise ValueError(f"Fast proof is {state!r}; the preview controller cannot start.")
            time.sleep(10)
    except (KeyError, TypeError, OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Preview fast proof failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
