"""Compare stack sites with the Pages contract plus observed site-specific findings."""

import json
import sys
from pathlib import Path

BASELINE = Path(__file__).resolve().parents[1] / "config/afdocs-baseline.json"
RANK = {"pass": 0, "warn": 1, "fail": 2, "skip": 3}


def regressions(site: str, report: dict) -> list[str]:
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    if report["specUrl"] != baseline["spec_url"]:
        return ["Agent docs specification changed"]
    expected = baseline["channels"]["static"]["checks"]
    if site in {"chirp", "milo-cli", "patitas", "pounce", "rosettes"}:
        expected["content-start-position"] = "warn"
    if site == "plume":
        expected["llms-txt-directive-html"] = "warn"
    if site in {"pounce", "zoomies"}:
        expected["llms-txt-coverage"] = "fail"
    elif site in {"chirp", "kida", "milo-cli", "patitas", "plume"}:
        expected["llms-txt-coverage"] = "warn"

    actual = {item["id"]: item["status"] for item in report["results"]}
    if actual.keys() != expected.keys():
        return [f"Changed afdocs checks: {sorted(actual.keys() ^ expected.keys())}"]
    return [
        f"{name} regressed from {status} to {actual[name]}"
        for name, status in expected.items()
        if RANK.get(actual[name], 4) > RANK[status]
    ]


if __name__ == "__main__":
    issues = regressions(sys.argv[1], json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")))
    if issues:
        raise SystemExit("\n".join(issues))
