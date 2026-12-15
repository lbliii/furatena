"""Measure GitHub Actions runner occupancy from read-only workflow and job records."""

from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
from collections import Counter
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path


def timestamp(value: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError("Each recorded timestamp must be a timezone-aware ISO date string.")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Each recorded timestamp must include an explicit timezone offset.")
    return parsed


def nearest_rank(values: list[int], q: int) -> int | None:
    if not 1 <= q <= 100:
        raise ValueError("Choose a percentile between one and one hundred inclusive.")
    return sorted(values)[math.ceil(len(values) * q / 100) - 1] if values else None


def gh(endpoint: str, *, paginate: bool = False) -> dict | list:
    options = ["--paginate", "--slurp"] if paginate else []
    result = subprocess.run(
        ["gh", "api", "--method", "GET", *options, endpoint],
        check=True,
        stdout=subprocess.PIPE,
        text=True,
        timeout=120,
    )
    return json.loads(result.stdout)


def fetch_pages(endpoint: str, key: str) -> list[dict]:
    pages = gh(endpoint, paginate=True)
    if not isinstance(pages, list) or not pages:
        raise ValueError("GitHub returned no pagination envelope for the requested observation.")
    count = pages[0]["total_count"]
    if type(count) is not int or count < 0:
        raise ValueError("GitHub returned an invalid result count for the requested observation.")
    rows = []
    for page in pages:
        if page["total_count"] != count or not isinstance(page[key], list):
            raise ValueError(
                "GitHub changed the results during pagination; retry a closed observation window."
            )
        rows.extend(page[key])
    if len(rows) != count or len({row["id"] for row in rows}) != count:
        raise ValueError("The returned pages are incomplete; retry a narrower observation window.")
    return rows


def summarize_attempts(attempts: list[list[dict]]) -> dict:
    durations = []
    unassigned = 0
    previous = Counter()
    for jobs in attempts:
        executions = Counter()
        for job in jobs:
            if job["conclusion"] == "skipped":
                continue
            if not job["runner_name"]:
                unassigned += 1
                continue
            if job["status"] != "completed":
                raise ValueError(
                    "Wait for all allocated job records to finish before measuring occupancy."
                )
            start, end = job["started_at"], job["completed_at"]
            if not start or not end:
                raise ValueError("An allocated runner is missing a start or completion timestamp.")
            start_time, end_time = timestamp(start), timestamp(end)
            elapsed = (end_time - start_time).total_seconds()
            if elapsed < 0 or not elapsed.is_integer():
                raise ValueError(
                    "An allocated job has invalid whole-second start and completion timestamps."
                )
            executions[(job["name"], job["runner_name"], start_time, end_time, int(elapsed))] += 1
        # A retry can repeat completed siblings with new job IDs.
        for execution in (executions - previous).elements():
            durations.append(execution[-1])
        previous |= executions
    return {
        "runner_seconds": sum(durations),
        "durations": durations,
        "unassigned_jobs": unassigned,
        "job_rows": sum(map(len, attempts)),
    }


def read_run(repo: str, run: dict) -> dict:
    run_id, last = run["id"], run["run_attempt"]
    if any(type(n) is not int or n < 1 for n in (run_id, last)) or run["status"] != "completed":
        raise ValueError("Every selected workflow run must have completed all recorded attempts.")
    attempts = [
        fetch_pages(f"repos/{repo}/actions/runs/{run_id}/attempts/{i}/jobs?per_page=100", "jobs")
        for i in range(1, last + 1)
    ]
    return {
        "id": run_id,
        "head_sha": run["head_sha"],
        "event": run["event"],
        "workflow": run["path"],
        **summarize_attempts(attempts),
    }


def distribution(values: list[int]) -> dict:
    return {
        "count": len(values),
        "total_seconds": sum(values),
        "p50_seconds": nearest_rank(values, 50),
        "p95_seconds": nearest_rank(values, 95),
    }


def window(repo: str, start: str, end: str) -> dict:
    begin, finish = timestamp(start), timestamp(end)
    if finish < begin:
        raise ValueError("Choose an end timestamp at or after the observation start.")
    bounds = "..".join(t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") for t in (begin, finish))
    runs = fetch_pages(f"repos/{repo}/actions/runs?created={bounds}&per_page=100", "workflow_runs")
    if not runs:
        raise ValueError("There were no recorded workflow runs inside this observation window.")
    records = [read_run(repo, run) for run in runs]
    result = summarize_runs(records)
    return {"repository": repo, "created_utc": bounds, **result}


def summarize_runs(records: list[dict]) -> dict:
    return {
        "job_rows": sum(row["job_rows"] for row in records),
        "workflow_occupancy": distribution([row["runner_seconds"] for row in records]),
        "job_occupancy": distribution(
            [duration for row in records for duration in row["durations"]]
        ),
        "zero_runner_runs": sum(not row["durations"] for row in records),
        "unassigned_jobs": sum(row["unassigned_jobs"] for row in records),
    }


def measure_side(groups: dict, lookup, used: set[int]) -> tuple[dict, dict]:
    result = {}
    events = {}
    for cohort, samples in groups.items():
        if (
            not isinstance(cohort, str)
            or not cohort.strip()
            or not isinstance(samples, list)
            or not samples
        ):
            raise ValueError("Give every named workload cohort at least one revision sample.")
        revisions = []
        job_seconds = []
        event_types = set()
        for ids in samples:
            if (
                not isinstance(ids, list)
                or not ids
                or any(type(i) is not int or i < 1 for i in ids)
            ):
                raise ValueError(
                    "List the numeric workflow run IDs for each comparable revision sample."
                )
            if len(set(ids)) != len(ids) or used.intersection(ids):
                raise ValueError("Each selected workflow run must belong to exactly one sample.")
            used.update(ids)
            rows = [lookup(run_id) for run_id in ids]
            if len({row["workflow"] for row in rows}) != len(rows):
                raise ValueError(
                    "A revision sample can contain only one run per workflow authority."
                )
            heads = {r["head_sha"] for r in rows}
            if len(heads) != 1:
                raise ValueError("All workflow runs in one revision sample must share a head SHA.")
            primary_event = rows[0]["event"]
            sibling_events = {primary_event}
            if primary_event == "pull_request":
                sibling_events.add("pull_request_target")
            if any(row["event"] not in sibling_events for row in rows):
                raise ValueError("The selected workflow runs must belong to the same event family.")
            event_types.add(primary_event)
            revisions.append(sum(r["runner_seconds"] for r in rows))
            for row in rows:
                job_seconds.extend(row["durations"])
        if len(event_types) != 1:
            raise ValueError("Each workload cohort must share one primary GitHub event type.")
        events[cohort] = event_types.pop()
        result[cohort] = {
            "revision_occupancy": distribution(revisions),
            "job_occupancy": distribution(job_seconds),
            "run_groups": samples,
        }
    return result, events


def compare(spec: dict, lookup) -> dict:
    if not isinstance(spec, dict) or set(spec) != {"scope", "baseline", "candidate"}:
        raise ValueError("Supply a comparison scope and separate baseline and candidate cohorts.")
    scope = spec["scope"]
    if not isinstance(scope, str) or not scope.strip():
        raise ValueError(
            "Describe the matched workload, workflow authorities, and observation boundaries."
        )
    baseline, candidate = spec["baseline"], spec["candidate"]
    if (
        not isinstance(baseline, dict)
        or not isinstance(candidate, dict)
        or not baseline
        or baseline.keys() != candidate.keys()
    ):
        raise ValueError(
            "Baseline and candidate observations must cover the same nonempty workload cohorts."
        )
    used = set()
    before, bevents = measure_side(baseline, lookup, used)
    after, aevents = measure_side(candidate, lookup, used)
    if bevents != aevents:
        raise ValueError("Primary GitHub event types must match across each comparable cohort.")
    original = sum(r["revision_occupancy"]["total_seconds"] for r in before.values())
    if not original:
        raise ValueError("The comparison requires positive allocated runner time in its baseline.")
    weighted = Fraction(0)
    for cohort, row in before.items():
        late = after[cohort]["revision_occupancy"]
        weighted += (
            Fraction(late["total_seconds"], late["count"]) * row["revision_occupancy"]["count"]
        )
    reduction_percent = 100 * (1 - weighted / original)
    return {
        "scope": scope,
        "baseline": before,
        "candidate": after,
        "baseline_runner_seconds": original,
        "candidate_seconds_at_baseline_mix": float(round(weighted, 2)),
        "reduction_percent_at_baseline_mix": float(round(reduction_percent, 2)),
        "meets_60_percent_target": reduction_percent >= 60,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default="lbliii/furatena", help="GitHub owner/repository")
    commands = parser.add_subparsers(dest="command", required=True)
    capture = commands.add_parser(
        "window",
        help="Summarize allocated jobs and workflow runs created inside a closed UTC interval.",
    )
    capture.add_argument("start")
    capture.add_argument("end")
    comp = commands.add_parser(
        "compare", help="Compare matched cohorts of explicitly enumerated revision samples."
    )
    comp.add_argument("spec", type=Path)
    args = parser.parse_args(argv)
    try:
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", args.repo) or any(
            s in {".", ".."} for s in args.repo.split("/")
        ):
            raise ValueError("Provide a GitHub repository in the ordinary owner/repository form.")
        if args.command == "window":
            result = window(args.repo, args.start, args.end)
        else:
            spec = json.loads(args.spec.read_text(encoding="utf-8"))

            def lookup(run_id: int) -> dict:
                metadata = gh(f"repos/{args.repo}/actions/runs/{run_id}")
                return read_run(args.repo, metadata)

            result = {"repository": args.repo, **compare(spec, lookup)}
        print(json.dumps(result, indent=2))
    except (KeyError, OSError, TypeError, ValueError, subprocess.SubprocessError) as error:
        print(f"Could not measure CI runner occupancy: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
