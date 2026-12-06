#!/usr/bin/env python3
"""Resolve the exact primary CI job plan for a GitHub Pages workflow event."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from classify_ci_paths import classify_paths, parse_name_status

PRIMARY = (
    "fast",
    "contract",
    "public-safety",
    "coverage",
    "export",
    "browser",
    "agent",
    "release",
    "pdf",
    "image",
)
ALWAYS = frozenset(("fast", "contract", "public-safety"))
PR_ACTIONS = ("opened", "synchronize", "reopened", "ready_for_review", "converted_to_draft")


def _git(repo: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(repo), *args])


def _commit(repo: Path, value: object, field: str) -> str:
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{40}", value):
        raise ValueError(f"The CI event field {field!r} requires a full hexadecimal commit SHA.")
    if _git(repo, "cat-file", "-t", value).strip() != b"commit":
        raise ValueError(f"The CI event field {field!r} must identify an available Git commit.")
    return value


def _candidate(repo: Path, value: object, sha: str) -> str:
    head = _commit(repo, value, "candidate")
    if head != sha or _git(repo, "rev-parse", "HEAD").decode().strip() != head:
        raise ValueError(
            "The event candidate must match both GITHUB_SHA and the checked-out commit."
        )
    return head


def _diff(repo: Path, base: str, head: str) -> list[str]:
    return parse_name_status(
        _git(
            repo,
            "diff",
            "--name-status",
            "-z",
            "--find-renames",
            "--find-copies-harder",
            base,
            head,
            "--",
        )
    )


def _merge_group(repo: Path, base: str, head: str) -> dict[str, bool]:
    ancestry = subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", base, head])
    if ancestry.returncode == 1:
        raise ValueError("The merge-group base must be an ancestor of the exact candidate.")
    ancestry.check_returncode()
    commits = (
        _git(repo, "rev-list", "--first-parent", "--reverse", f"{base}..{head}")
        .decode()
        .splitlines()
    )
    if commits:
        parents = _git(repo, "rev-list", "--parents", "-n", "1", commits[0]).decode().split()
        if len(parents) < 2 or parents[1] != base:
            # The group cannot be decomposed from its base along the first-parent chain.
            return classify_paths((), force_all=True)
    paths = set()
    previous = base
    for commit in commits:
        paths.update(_diff(repo, previous, commit))
        previous = commit
    return classify_paths(paths)


def build_plan(event_name: str, payload: dict, sha: str, ref: str, repo: Path) -> dict[str, bool]:
    if not isinstance(payload, dict):
        raise ValueError("The CI event payload must be a JSON object before planning.")
    draft = False
    if event_name in {"schedule", "workflow_dispatch"}:
        _candidate(repo, sha, sha)
        impacts = classify_paths((), force_all=True)
    elif event_name == "pull_request":
        pr = payload["pull_request"]
        draft = pr["draft"]
        if type(draft) is not bool:
            raise ValueError(
                "The pull-request payload must provide an explicit boolean draft status."
            )
        base = _commit(repo, pr["base"]["sha"], "pull_request.base.sha")
        head = _commit(repo, pr["head"]["sha"], "pull_request.head.sha")
        impacts = classify_paths(_diff(repo, base, head))
    elif event_name == "push":
        if ref != "refs/heads/main":
            raise ValueError("The Pages push event requires the exact main branch reference.")
        head = _candidate(repo, payload["after"], sha)
        before = payload["before"]
        if before == "0" * 40:
            impacts = classify_paths((), force_all=True)
        else:
            impacts = classify_paths(_diff(repo, _commit(repo, before, "push.before"), head))
    elif event_name == "merge_group":
        group = payload["merge_group"]
        base = _commit(repo, group["base_sha"], "merge_group.base_sha")
        head = _candidate(repo, group["head_sha"], sha)
        impacts = _merge_group(repo, base, head)
    else:
        raise ValueError(f"The Pages planner has no validation policy for event {event_name!r}.")
    if event_name == "push":
        # The separate protected main workflow builds and proves the publishable image digest.
        impacts["image"] = False
    elif event_name == "pull_request":
        base_repo = pr["base"].get("repo") or {}
        head_repo = pr["head"].get("repo") or {}
        base_name = base_repo.get("full_name")
        impacts["image"] = bool(
            impacts["image"] and base_name and base_name == head_repo.get("full_name")
        )
    return {lane: lane in ALWAYS or (not draft and impacts[lane]) for lane in PRIMARY}


def _log_plan(event: str, payload: dict, sha: str, plan: dict[str, bool]) -> None:
    if event == "pull_request":
        pr = payload["pull_request"]
        action = payload.get("action")
        receipt = {
            "action": action if action in PR_ACTIONS else None,
            "draft": pr["draft"],
            "base_sha": pr["base"]["sha"],
            "head_sha": pr["head"]["sha"],
        }
        if re.fullmatch("[0-9a-f]{40}", sha):
            receipt["github_merge_sha"] = sha
    elif event == "push":
        receipt = {"before_sha": payload["before"], "after_sha": payload["after"]}
    else:
        return
    receipt["event"] = event
    receipt["selected_lanes"] = sorted(lane for lane in PRIMARY if plan[lane])
    print("Furatena CI plan " + json.dumps(receipt, separators=(",", ":")))


def main() -> int:
    env = os.environ
    try:
        payload = json.loads(Path(env["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
        event, sha = env["GITHUB_EVENT_NAME"], env["GITHUB_SHA"]
        plan = build_plan(event, payload, sha, env["GITHUB_REF"], Path.cwd())
        with Path(env["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as out:
            out.write("plan=" + json.dumps(plan, separators=(",", ":")) + "\n")
        _log_plan(event, payload, sha, plan)
    except (OSError, ValueError, TypeError, KeyError, subprocess.CalledProcessError) as error:
        print(
            f"Could not plan Furatena CI for {env.get('GITHUB_EVENT_NAME')!r}: {error}",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
