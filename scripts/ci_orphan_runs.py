"""Find empty, stranded GitHub Actions runs. Only a scheduled second pass deletes."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

REPO = "lbliii/furatena"
WARN_AFTER = timedelta(hours=6)
DELETE_AFTER = timedelta(days=14)
MAX_DELETIONS = 10
EVIDENCE_ERRORS = (KeyError, TypeError, ValueError, subprocess.SubprocessError)


def api(path: str, *, delete: bool = False, pages: bool = False) -> Any:
    command = ["gh", "api", f"repos/{REPO}/{path}"]
    if pages:
        command.extend(["--paginate", "--slurp"])
    if delete:
        command.extend(["--method", "DELETE"])
    result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=60)
    return None if delete else json.loads(result.stdout)


def queued_ids() -> list[int]:
    # Snapshot the entire list before deleting anything so pages cannot shift under us.
    pages = api("actions/runs?status=queued&per_page=100", pages=True)
    if not pages or pages[0]["total_count"] >= 1000:
        raise RuntimeError("Incomplete queue or GitHub search limit reached. Review manually.")
    ids = {run["id"] for page in pages for run in page["workflow_runs"]}
    if len(ids) < pages[0]["total_count"]:
        raise RuntimeError("Incomplete queue. Retry the scan.")
    return sorted(ids)


def empty(path: str, collection: str) -> bool:
    result = api(path)
    return result["total_count"] == 0 and result[collection] == []


def inspect_run(run_id: int, now: datetime) -> str:
    """Missing evidence or a concurrent state change must never authorize deletion."""
    if type(run_id) is not int or run_id <= 0:
        raise ValueError("Invalid run ID")
    path = f"actions/runs/{run_id}"
    run = api(path)
    if (
        run["id"] != run_id
        or run["status"] != "queued"
        or run["conclusion"] is not None
        or run["run_attempt"] != 1
        or run["repository"]["full_name"] != REPO
    ):
        return "protected"
    suite = run["check_suite_id"]
    if type(suite) is not int or suite <= 0:
        return "protected"
    if not empty(f"{path}/jobs?filter=all&per_page=1", "jobs"):
        return "protected"
    if not empty(f"{path}/artifacts?per_page=1", "artifacts"):
        return "protected"
    checks = api(f"check-suites/{suite}")
    if (
        checks["status"] != "queued"
        or checks["conclusion"] is not None
        or checks["head_sha"] != run["head_sha"]
        or checks["app"]["slug"] != "github-actions"
    ):
        return "protected"
    if not empty(f"check-suites/{suite}/check-runs?filter=all&per_page=1", "check_runs"):
        return "protected"
    if api(f"{path}/pending_deployments") != [] or api(f"{path}/approvals") != []:
        return "protected"

    created = datetime.fromisoformat(run["created_at"])
    updated = datetime.fromisoformat(run["updated_at"])
    if not created <= updated <= now:
        return "protected"
    if now - updated < WARN_AFTER:
        return "observing"
    if now - created <= DELETE_AFTER or now - updated < timedelta(days=1):
        return "stalled"

    # Check again after the evidence requests, immediately before any DELETE.
    current = api(path)
    for field in (
        "id",
        "created_at",
        "head_sha",
        "check_suite_id",
        "status",
        "conclusion",
        "run_attempt",
        "updated_at",
    ):
        if current[field] != run[field]:
            return "protected"
    return "eligible"


def report(message: str) -> None:
    print(message)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as stream:
            print(message, file=stream)
            print(file=stream)


def process(ids: list[int], *, apply: bool, now: datetime) -> list[int]:
    if apply and len(ids) > MAX_DELETIONS:
        raise ValueError("Too many deletion candidates")
    eligible = []
    failures = 0
    for run_id in ids:
        try:
            status = inspect_run(run_id, now)
            if status == "eligible":
                if apply:
                    api(f"actions/runs/{run_id}", delete=True)
                    status = "deleted"
                else:
                    eligible.append(run_id)
        except EVIDENCE_ERRORS as error:
            detail = ""
            if isinstance(error, subprocess.CalledProcessError) and error.stderr:
                first_line = " ".join(error.stderr.strip().splitlines()[:1])[:160]
                if first_line:
                    detail = f": {first_line}"
            status = f"API or evidence error ({type(error).__name__}{detail})"
            failures += 1
        if status != "protected":
            link = f"https://github.com/{REPO}/actions/runs/{run_id}"
            report(f"- [{run_id}]({link}) — {status}")
            if status in {"stalled", "eligible"}:
                print(f"::warning::Empty queued run {run_id} is {status}. {link}")
    report(f"Inspected {len(ids)} runs. Errors: {failures}.")
    if failures:
        raise RuntimeError("Incomplete Actions evidence or unsuccessful cleanup")
    return eligible[:MAX_DELETIONS]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply", action="store_true", help="Recheck the scheduled scan's candidates"
    )
    args = parser.parse_args()
    if args.apply:
        if (
            os.environ.get("GITHUB_EVENT_NAME") != "schedule"
            or os.environ.get("GITHUB_REF") != "refs/heads/main"
            or os.environ.get("GITHUB_REPOSITORY") != REPO
        ):
            parser.error("Deletion requires the scheduled workflow on main")
        ids = json.loads(os.environ["CANDIDATES"])
        if not isinstance(ids, list) or not all(type(i) is int and i > 0 for i in ids):
            parser.error("Invalid candidate list")
        process(ids, apply=True, now=datetime.now(UTC))
    else:
        candidates = process(queued_ids(), apply=False, now=datetime.now(UTC))
        if output := os.environ.get("GITHUB_OUTPUT"):
            with Path(output).open("a", encoding="utf-8") as stream:
                print(f"candidates={json.dumps(candidates)}", file=stream)


if __name__ == "__main__":
    main()
