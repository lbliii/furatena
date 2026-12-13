"""Exercises for the repository-only release preview and local MCP evidence check."""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest

from furatena.catalog.retrieval_dataset import load_known_answer_dataset

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "config/pilots/release-channels.json"


def _script(name: str) -> Any:
    spec = spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec and spec.loader
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


preview = _script("plan_release_channels").preview
check_case = _script("check_mcp_evidence").check_case


@pytest.fixture
def inventory() -> dict[str, Any]:
    return json.loads(SAMPLE.read_text())


def test_independent_defaults_and_compatible_evidence(inventory: dict[str, Any]) -> None:
    result = preview(inventory)
    assert inventory == json.loads(SAMPLE.read_text())
    products = result["products"]
    assert products["compute"]["context"] == {
        "compute": "compute@1212",
        "networking": "networking@3.1",
    }
    assert products["compute"]["failed_heads"] == {"nightly": "compute@1213"}
    assert products["robotics"]["context"] == {
        "robotics": "robotics@4.2",
        "networking": "networking@2.8",
    }
    assert result["retained"]["networking@2.8"] == ["required by robotics@4.2"]
    assert result["retained"]["networking@2.5"] == ["hold:LTS"]
    assert result["archive_review"] == ["compute@1210", "networking@2.7"]
    assert result["failed"] == ["compute@1213"]
    inventory["products"]["compute"]["latest"] = "dev"
    assert preview(inventory)["products"]["compute"]["latest"] == "compute@head-7"


def test_rolling_window_and_transitive_holds(inventory: dict[str, Any]) -> None:
    products = inventory["products"]
    end = datetime(2026, 12, 13, 6, tzinfo=UTC)
    products["compute"]["snapshots"] = {
        f"day-{n}": {
            "at": (end - timedelta(days=n)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "passed": True,
            "channel": "nightly",
        }
        for n in range(30)
    }
    old = products["compute"]["snapshots"]["day-29"]
    old.update(hold="rollback", requires={"robotics": "4.2"})
    products["robotics"]["snapshots"]["4.3"] = {
        "channel": "stable",
        "at": "2026-12-12T04:00:00Z",
        "passed": True,
    }
    plan = preview(inventory)
    assert plan["products"]["compute"]["context"] == {"compute": "compute@day-0"}
    assert plan["retained"]["robotics@4.2"] == ["required by compute@day-29"]
    assert "networking@2.8" in plan["retained"]
    assert {k for k in plan["retained"] if k.startswith("compute@")} == {
        "compute@day-0",
        "compute@day-1",
        "compute@day-29",
    }
    del old["hold"]
    assert {"robotics@4.2", "networking@2.8"} <= set(preview(inventory)["archive_review"])
    products["robotics"]["releases"] = 2
    assert "networking@2.8" in preview(inventory)["retained"]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("passed", False),
        ("passed", "true"),
        ("at", "2027-12-13T00:00:00Z"),
        ("at", "2026-12-13"),
        ("requires", {"networking": "unknown"}),
        ("requires", {"networking": "3.1"}),
        ("requires", {"robotics": "4.2"}),
        ("channel", "other"),
        ("holdd", "lts"),
    ],
)
def test_unsafe_inventory_fails_closed(inventory: dict[str, Any], field: str, value: Any) -> None:
    inventory["products"]["robotics"]["snapshots"]["4.2"][field] = value
    with pytest.raises(ValueError):
        preview(inventory)


def test_conflicting_and_failed_pins(inventory: dict[str, Any]) -> None:
    products = inventory["products"]
    products["compute"]["snapshots"]["1212"]["requires"]["robotics"] = "4.2"
    with pytest.raises(ValueError, match="conflicting"):
        preview(inventory)
    products["networking"]["snapshots"]["2.8"]["passed"] = False
    with pytest.raises(ValueError, match="failed or later"):
        preview(inventory)


def test_repeatable_cli_and_duplicate_rejection(tmp_path: Path) -> None:
    cmd = [sys.executable, str(ROOT / "scripts/plan_release_channels.py")]
    valid = subprocess.check_output([*cmd, SAMPLE])
    assert valid == subprocess.check_output([*cmd, SAMPLE])
    bad = tmp_path / "duplicate.json"
    bad.write_text(SAMPLE.read_text().replace('"releases": 2', '"releases": 1,"releases": 2'))
    result = subprocess.run([*cmd, bad], capture_output=True, check=False)
    assert result.returncode and not result.stdout and b"duplicate" in result.stderr


def test_evidence_requires_real_passages_and_consistent_scope() -> None:
    case = next(c for c in load_known_answer_dataset().cases if c.id == "navigate-installation")
    target = case.targets[0]
    hit = {
        "node_id": target.node_id,
        "mount": "furatena",
        "edition": "latest",
        "url": target.url,
        "provenance": {"path": target.source_path},
    }
    node = {
        **hit,
        "chunks": [
            {
                "url": f"{target.url}#{a}",
                "text": "instructions",
                "chunk_id": f"{target.node_id}#{a}",
            }
            for a in target.sections
        ],
    }
    server = Mock()

    def run() -> dict[str, Any]:
        server.call_tool.side_effect = [
            {"structuredContent": {"results": [hit]}},
            {"structuredContent": node},
        ]
        return check_case(server, case, "furatena")

    assert run()["citations"] == [c["url"] for c in node["chunks"]]
    node["chunks"][0]["text"] = " "
    assert "passage" in run()["failure"]
    node["url"] = "/wrong/"
    assert "identity" in run()["failure"]
    hit["edition"] = "stale"
    assert run()["failure"] == "wrong scope"


def test_no_answer_case_rejects_distractors() -> None:
    case = next(c for c in load_known_answer_dataset().cases if c.result_policy == "no_results")
    server = Mock()
    hits: list[dict[str, str]] = []
    server.call_tool.return_value = {"structuredContent": {"results": hits}}
    assert "failure" not in check_case(server, case, "furatena")
    hits.append({"url": "/unrelated/", "edition": "latest", "mount": "furatena"})
    assert check_case(server, case, "furatena")["failure"] == "unexpected results"


def test_collection_coverage_and_independent_pins(inventory: dict[str, Any]) -> None:
    inventory["collections"].update(empty=[], partial=["robotics", "absent", "robotics"])
    groups = preview(inventory)["collections"]
    assert groups["empty"]["sources"] == {}
    assert groups["partial"]["missing_products"] == ["absent"]
    assert groups["partial"]["complete_inventory"] is False
    assert groups["partial"]["sources"]["networking@2.8"] == ["robotics"]
    assert groups["field-support"]["sources"] == {
        "compute@1212": ["compute"],
        "robotics@4.2": ["robotics"],
        "networking@2.8": ["robotics"],
        "networking@3.1": ["compute"],
    }
    inventory["products"]["robotics"]["snapshots"]["4.2"]["at"] = "2026-11-05T00:00:00Z"
    inventory["products"]["robotics"]["snapshots"]["4.2"]["requires"]["networking"] = "3.1"
    sources = preview(inventory)["collections"]["field-support"]["sources"]
    assert sources["networking@3.1"] == ["compute", "robotics"]
    assert "networking@2.8" not in sources
