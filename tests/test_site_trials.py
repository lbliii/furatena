"""Check field trial decision boundaries without collecting real support tickets."""

import json
import runpy
from pathlib import Path

import pytest

module = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "scripts" / "compare_site_trials.py")
)
score = module["score"]
rehearsal = module["rehearsal"]


def test_synthetic_cannot_approve_and_threshold_is_inclusive():
    questions, plan, runs = rehearsal()
    baseline = score(questions, plan, runs)
    assert baseline["evidence_gate"] and not baseline["advance"]
    assert baseline["outcomes"]["candidate"]["evidence_at_three"] == 27
    plan["synthetic"] = False
    assert score(questions, plan, runs)["advance"]
    runs["candidate"]["case-1"]["rank"] = 4
    assert not score(questions, plan, runs)["evidence_gate"]


@pytest.mark.parametrize("flag", ["silent_switch", "disclosure", "broken_permalink"])
def test_safety_overrides_and_private_details_never_exported(flag):
    questions, plan, runs = rehearsal()
    plan["synthetic"] = False
    runs["candidate"]["case-1"].update({flag: True, "answer_ref": "private evidence"})
    report = score(questions, plan, runs)
    assert not report["advance"] and "private evidence" not in json.dumps(report)


def test_unavailable_is_not_refusal_and_teams_need_measured_gain():
    questions, plan, runs = rehearsal()
    plan["synthetic"] = False
    plan["teams"]["a"] = {"metric": "staff_minutes", "minimum": 16}
    assert not score(questions, plan, runs)["teams"][0]["advance"]
    runs["candidate"]["case-7"]["evidence"] = "unavailable"
    report = score(questions, plan, runs)
    assert report["paired"] == 29 and not report["advance"]
    assert report["outcomes"]["candidate"]["missing"] == 1


def test_collect_cannot_invent_human_evidence(tmp_path):
    questions, plan, _ = rehearsal()
    question = questions[0]
    item = {**question, "checks": {"agent": {"abstained": True}, "search": {"status": "failed"}}}
    for side in ("candidate", "current"):
        (tmp_path / f"{side}.json").write_text(json.dumps({"data": {"site_cases": [item]}}))
    pairs = module["collect"](questions, tmp_path)
    assert pairs["current"][question["id"]]["task_completed"] is None
    assert score(questions, plan, pairs)["paired"] == 0
    question["edition"] = "changed"
    with pytest.raises(ValueError, match="Case changed"):
        module["collect"](questions, tmp_path)
