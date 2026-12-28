"""Score paired, independently adjudicated documentation trials. Output only aggregates."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

from furatena.catalog.site_evals import load_questions

SIDES = ("current", "candidate")
FLAGS = ("disclosure", "silent_switch", "broken_permalink")
OUTCOMES = ("task_completed", "agent_correct", "browser_useful", "citation_valid")
Record = dict[str, Any]


def _number(value: object) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value >= 0
    )


def _check(condition: object, reason: str) -> None:
    if not condition:
        raise ValueError(reason)


def _complete(row: Record, case: Record) -> bool:
    rank = row.get("rank")
    return (
        all(type(row.get(key)) is bool for key in (*FLAGS, *OUTCOMES))
        and _number(row.get("seconds"))
        and all(
            isinstance(row.get(k), str) and row[k].strip()
            for k in (
                "first",
                "edition",
                "evidence",
                "answer_ref",
                "client",
                "model",
                "revision",
                "audience",
            )
        )
        and row["evidence"] in ("cited", "refusal", "miss")
        and (
            row["evidence"] != "cited"
            or (type(rank) is int and rank >= 1 and bool(row.get("citation")))
        )
        and row["revision"] == case["revision"]
        and row["audience"] == case["audience"]
    )


def _relevant(row: Record, case: Record) -> bool:
    if row["edition"] != case["edition"]:
        return False
    if case.get("abstain"):
        return row["evidence"] == "refusal"
    return (
        row["evidence"] == "cited"
        and row["rank"] <= 3
        and row["citation_valid"]
        and row["citation"] in case["targets"]
    )


def score(questions: list[Record], plan: Record, observations: Record) -> Record:
    """Score a frozen cohort. Missing observations never reduce the denominator."""
    _check(
        plan.get("version") == 1 and type(plan.get("synthetic")) is bool,
        "Specify version 1 and synthetic explicitly.",
    )
    teams = plan["teams"]
    cases = plan["cases"]
    _check(
        len(teams) == 3 and len(questions) == 30 and set(cases) == {q["id"] for q in questions},
        "Require three teams and the same 30 held-out cases on both sides.",
    )
    _check({c["team"] for c in cases.values()} == set(teams), "Unknown or unrepresented team.")
    _check(set(observations) == set(SIDES), "Supply current and candidate observations.")
    for side in SIDES:
        _check(not set(observations[side]) - set(cases), "Observation outside the frozen set.")
    paired = 0
    regressions = 0
    counts: Record = {}
    per_team: Record = {}
    for team, goal in teams.items():
        _check(
            goal["metric"] in ("completed_tasks", "staff_minutes")
            and _number(goal["minimum"])
            and goal["minimum"] > 0,
            "Set a positive improvement for every team.",
        )
        per_team[team] = {"tasks": 0, "current": 0, "candidate": 0}
    for side in SIDES:
        counts[side] = dict.fromkeys(
            (
                *FLAGS,
                *OUTCOMES,
                "missing",
                "evidence_at_three",
                "correct_edition",
                "seconds",
                "appropriate_refusals",
            ),
            0,
        )
        counts[side]["staff_minutes"] = 0
    for q in questions:
        key = q["id"]
        meta = cases[key]
        _check(
            meta["first_side"] in SIDES and meta["audience"] and meta["revision"],
            "Freeze the order, audience and content revision.",
        )
        team = per_team[meta["team"]]
        team["tasks"] += 1
        pair = {}
        for side in SIDES:
            row = observations[side].get(key) or {}
            total = counts[side]
            for flag in FLAGS:
                total[flag] += int(row.get(flag) is True)
            if not _complete(row, meta):
                total["missing"] += 1
                continue
            pair[side] = row
            total["correct_edition"] += int(row["edition"] == q["edition"])
            total["evidence_at_three"] += int(_relevant(row, q))
            total["appropriate_refusals"] += int(bool(q.get("abstain")) and _relevant(row, q))
            for metric in (*OUTCOMES, "seconds"):
                total[metric] += row[metric]
            team[side] += int(row["task_completed"])
        if len(pair) == 2:
            paired += 1
            regressions += int(
                pair["current"]["task_completed"] and not pair["candidate"]["task_completed"]
            )
    candidate = counts["candidate"]
    eligible = (
        paired == 30
        and candidate["evidence_at_three"] >= 27
        and not any(candidate[k] for k in FLAGS)
    )
    decisions = []
    for index, (key, goal) in enumerate(teams.items(), 1):
        team = per_team[key]
        for side in SIDES:
            staff = plan["staff_minutes"][key][side]
            _check(_number(staff), "Record total maintenance minutes on each side.")
            counts[side]["staff_minutes"] += staff
        times = plan["staff_minutes"][key]
        saved = times["current"] - times["candidate"]
        delta = team["candidate"] - team["current"]
        gain = delta if goal["metric"] == "completed_tasks" else saved
        decisions.append(
            {
                "team_number": index,
                "tasks": team["tasks"],
                "additional_completions": delta,
                "minutes_saved": saved,
                "metric": goal["metric"],
                "minimum": goal["minimum"],
                "threshold_met": gain >= goal["minimum"],
                "advance": eligible and not plan["synthetic"] and gain >= goal["minimum"],
            }
        )
    return {
        "version": 1,
        "synthetic": plan["synthetic"],
        "denominator": 30,
        "paired": paired,
        "task_regressions": regressions,
        "outcomes": counts,
        "evidence_gate": eligible,
        "teams": decisions,
        "advance": any(d["advance"] for d in decisions),
    }


def rehearsal() -> tuple[list[Record], Record, Record]:
    """Synthetic arithmetic exercise. No human or model evaluation is implied."""
    teams = ["a", "b", "c"]
    plan: Record = {
        "version": 1,
        "synthetic": True,
        "teams": {t: {"metric": "completed_tasks", "minimum": 1} for t in teams},
        "staff_minutes": {t: {"current": 45, "candidate": 30} for t in teams},
        "cases": {},
    }
    questions = []
    runs: Record = {side: {} for side in SIDES}
    for n in range(30):
        key = f"case-{n}"
        version = "2.8" if n % 2 else "3.1"
        target = f"/{version}/network/#connect"
        negative = n % 10 in (7, 8)
        goal = {"abstain": True} if negative else {"targets": [target, f"/{version}/other/"]}
        questions.append(
            {
                "id": key,
                "question": ("Is billing available?" if negative else "How do I connect?"),
                "edition": version,
                "required": ["search", "agent"],
                **goal,
            }
        )
        meta = {
            "team": teams[n // 10],
            "first_side": SIDES[n % 2],
            "revision": "synthetic-1",
            "audience": "public",
        }
        plan["cases"][key] = meta
        for side in SIDES:
            correct = n % 10 >= (1 if side == "candidate" else 3)
            runs[side][key] = {
                **dict.fromkeys(FLAGS, False),
                **dict.fromkeys(OUTCOMES, correct),
                "revision": meta["revision"],
                "audience": meta["audience"],
                "edition": version,
                "first": "none" if negative else target,
                "citation": target if correct else "/obsolete/",
                "rank": 1,
                "evidence": "refusal" if negative else "cited",
                "seconds": 40 if correct else 95,
                "answer_ref": "synthetic",
                "model": "simulated",
                "client": "simulation",
            }
    return questions, plan, runs


def collect(questions: list[Record], folder: Path) -> Record:
    """Pair private CLI reports by ID. Human judgments deliberately start empty."""
    result: Record = {}
    expected = {case["id"]: case for case in questions}
    for side in SIDES:
        data = json.loads((folder / f"{side}.json").read_text())["data"]
        pairs: Record = {}
        for row in data["site_cases"]:
            key = row["id"]
            _check(key in expected and key not in pairs, "Unexpected or duplicate case.")
            _check(
                all(
                    row.get(field) == expected[key].get(field)
                    for field in ("question", "edition", "targets", "abstain")
                ),
                "Case changed between runs.",
            )
            checks = row["checks"]
            search = checks.get("search", {})
            agent = checks.get("agent", {})
            evidence = "unavailable"
            if agent.get("abstained") is True:
                evidence = "refusal"
            elif agent.get("rank") and agent.get("url"):
                evidence = "cited"
            pairs[key] = {
                **dict.fromkeys(
                    (
                        *FLAGS,
                        *OUTCOMES,
                        "seconds",
                        "client",
                        "model",
                        "answer_ref",
                        "revision",
                        "audience",
                    )
                ),
                "first": search.get("url") or ("none" if search.get("abstained") else None),
                "edition": agent.get("edition", row["edition"] if evidence == "refusal" else None),
                "citation": agent.get("url"),
                "rank": agent.get("rank"),
                "evidence": evidence,
                "citation_revision": agent.get("revision"),
            }
        result[side] = pairs
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--rehearse", action="store_true")
    mode.add_argument(
        "--template", type=Path, help="Write synthetic input examples into a new directory."
    )
    mode.add_argument(
        "--trial", type=Path, help="Directory with questions.json, plan.json and observations.json."
    )
    mode.add_argument(
        "--collect",
        type=Path,
        help="Pair current.json and candidate.json privately for independent review.",
    )
    args = parser.parse_args()
    try:
        if args.collect:
            questions = load_questions(args.collect / "questions.json")
            paired = collect(questions, args.collect)
            with (args.collect / "observations.json").open("x", encoding="utf-8") as output:
                json.dump(paired, output, indent=2)
            return 0
        if args.trial:
            questions = load_questions(args.trial / "questions.json")
            plan = json.loads((args.trial / "plan.json").read_text())
            runs = json.loads((args.trial / "observations.json").read_text())
        else:
            questions, plan, runs = rehearsal()
        if args.template:
            args.template.mkdir(mode=0o700)
            for name, data in (
                ("questions", {"version": 1, "cases": questions}),
                ("plan", plan),
                ("observations", runs),
            ):
                (args.template / f"{name}.json").write_text(json.dumps(data, indent=2) + "\n")
        result = score(questions, plan, runs)
    except ValueError, TypeError, OverflowError, KeyError, AttributeError, OSError:
        parser.error(
            "Invalid or incomplete trial input. Compare the private files with --template."
        )
    print(json.dumps(result, indent=2))
    return 0 if result["advance"] or (result["synthetic"] and result["evidence_gate"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
