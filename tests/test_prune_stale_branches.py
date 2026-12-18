"""Tests for scripts/prune_stale_branches.py."""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
import prune_stale_branches as prune

sys.path.remove(str(REPO / "scripts"))


def test_classify_and_select_protects_main_open_and_no_pr_branches() -> None:
    remote = [
        ("main", "2026-12-17"),
        ("auto-upgrade/upstream-stack", "2026-12-17"),
        ("release/0.7.0", "2026-12-17"),
        ("codex/abandoned", "2026-12-10"),
        ("prototype/plume", "2026-12-12"),
    ]
    pulls = [
        {
            "number": 832,
            "state": "open",
            "merged_at": None,
            "head": {"ref": "auto-upgrade/upstream-stack"},
        },
        {
            "number": 856,
            "state": "closed",
            "merged_at": "2026-12-17T22:50:00Z",
            "head": {"ref": "release/0.7.0"},
        },
        {"number": 720, "state": "closed", "merged_at": None, "head": {"ref": "codex/abandoned"}},
    ]

    classified = prune.classify_branches(remote, pulls)
    by_name = {c.name: c for c in classified}
    assert "main" not in by_name
    assert by_name["auto-upgrade/upstream-stack"].category == "open_pr"
    assert by_name["release/0.7.0"].category == "merged_pr"
    assert by_name["codex/abandoned"].category == "closed_unmerged_pr"
    assert by_name["prototype/plume"].category == "no_pr"

    merged_only = prune.select_prunable(classified, include_closed=False)
    assert [c.name for c in merged_only] == ["release/0.7.0"]

    with_closed = prune.select_prunable(classified, include_closed=True)
    assert [c.name for c in with_closed] == ["release/0.7.0", "codex/abandoned"]
