#!/usr/bin/env python3
"""Audit and optionally prune stale remote branches (dry-run by default)."""

from __future__ import annotations

import argparse
import json
import subprocess
from dataclasses import asdict, dataclass

PROTECTED_BRANCHES = frozenset({"main", "HEAD"})


@dataclass(frozen=True, slots=True)
class BranchCandidate:
    name: str
    last_commit_date: str
    category: str  # open_pr | merged_pr | closed_unmerged_pr | no_pr
    pr_numbers: tuple[int, ...]


def classify_branches(
    remote_branches: list[tuple[str, str]],
    pulls: list[dict[str, object]],
) -> list[BranchCandidate]:
    by_head: dict[str, list[dict[str, object]]] = {}
    for pr in pulls:
        head = pr.get("head")
        if isinstance(head, dict) and isinstance(head.get("ref"), str):
            by_head.setdefault(head["ref"], []).append(pr)

    results: list[BranchCandidate] = []
    for name, date in remote_branches:
        if name in PROTECTED_BRANCHES:
            continue
        prs = by_head.get(name, [])
        open_nums = tuple(int(p["number"]) for p in prs if p.get("state") == "open")
        merged_nums = tuple(int(p["number"]) for p in prs if p.get("merged_at") is not None)
        all_nums = tuple(int(p["number"]) for p in prs)
        if open_nums:
            category = "open_pr"
            nums = open_nums
        elif merged_nums:
            category = "merged_pr"
            nums = merged_nums
        elif all_nums:
            category = "closed_unmerged_pr"
            nums = all_nums
        else:
            category = "no_pr"
            nums = ()
        results.append(
            BranchCandidate(name=name, last_commit_date=date, category=category, pr_numbers=nums)
        )
    return results


def select_prunable(
    candidates: list[BranchCandidate],
    *,
    include_closed: bool = False,
) -> list[BranchCandidate]:
    allowed = {"merged_pr"}
    if include_closed:
        allowed.add("closed_unmerged_pr")
    return [c for c in candidates if c.category in allowed]


def _fetch_remote_branches() -> list[tuple[str, str]]:
    out = subprocess.check_output(
        [
            "git",
            "for-each-ref",
            "--sort=-committerdate",
            "--format=%(refname:short)\t%(committerdate:short)",
            "refs/remotes/origin/",
        ],
        text=True,
    )
    rows: list[tuple[str, str]] = []
    for line in out.strip().splitlines():
        if not line:
            continue
        ref, date = line.split("\t", 1)
        if ref in ("origin", "origin/HEAD"):
            continue
        rows.append((ref.removeprefix("origin/"), date))
    return rows


def _fetch_pulls(repo: str) -> list[dict[str, object]]:
    raw = subprocess.check_output(
        ["gh", "api", "--paginate", f"repos/{repo}/pulls?state=all&per_page=100"],
        text=True,
    )
    pulls: list[dict[str, object]] = []
    decoder = json.JSONDecoder()
    pos = 0
    while pos < len(raw):
        while pos < len(raw) and raw[pos].isspace():
            pos += 1
        if pos >= len(raw):
            break
        chunk, pos = decoder.raw_decode(raw, pos)
        pulls.extend(chunk)
    return pulls


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default="lbliii/furatena", help="GitHub owner/repo")
    parser.add_argument(
        "--include-closed",
        action="store_true",
        help="Include branches from closed unmerged PRs alongside merged PR branches",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Actually delete selected remote branches (default is dry-run)",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    args = parser.parse_args(argv)

    candidates = classify_branches(_fetch_remote_branches(), _fetch_pulls(args.repo))
    to_delete = select_prunable(candidates, include_closed=args.include_closed)

    if args.json:
        payload = {
            "apply": args.apply,
            "total_remote_branches": len(candidates),
            "selected_for_deletion": [asdict(c) for c in to_delete],
            "kept": [asdict(c) for c in candidates if c not in to_delete],
        }
        print(json.dumps(payload, indent=2))
    else:
        mode = "APPLY" if args.apply else "DRY-RUN"
        print(
            f"[{mode}] {len(to_delete)} of {len(candidates)} remote branches selected for pruning."
        )
        for item in to_delete[:20]:
            print(f"  - {item.name} ({item.last_commit_date}, {item.category})")
        if len(to_delete) > 20:
            print(f"  ... and {len(to_delete) - 20} more")

    if not args.apply:
        return 0

    for item in to_delete:
        subprocess.run(["git", "push", "origin", "--delete", item.name], check=True)
    print(f"Deleted {len(to_delete)} remote branch(es).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
