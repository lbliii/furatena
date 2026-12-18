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


def _script(name: str, directory: Path = ROOT / "scripts") -> Any:
    spec = spec_from_file_location(name, directory / f"{name}.py")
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


@pytest.mark.parametrize(
    "invalid",
    [
        '{"products":{"a":{"a":"latest"},"a":{"a":"old"}}}',
        '{"products":{"a":{"a":"latest"}},"families":{"x":["missing"]}}',
        '{"products":{"a":{"a":"latest"}},"groups":{"x":["x"]}}',
        '{"products":{"a":{"a":"latest"}},"collections":{"a":["a"]}}',
        '{"products":{"a":{"a":""}}}',
        '{"products":{"a":{"a":"latest"}},"groups":{"x":[]}}',
    ],
)
def test_malformed_search_plans_fail_closed(tmp_path: Path, invalid: str) -> None:
    from furatena.catalog.federated_scopes import load_search_scopes

    plan = tmp_path / "search-scopes.json"
    plan.write_text(invalid)
    with pytest.raises(ValueError, match="search-scopes"):
        load_search_scopes(plan)


def test_bengal_search_plan_is_portable_and_opt_in(tmp_path: Path) -> None:
    import asyncio
    from urllib.parse import urlsplit

    import yaml
    from chirp.testing import TestClient

    from furatena.catalog.docs_app import DocsApp
    from furatena.catalog.mcp import FuraMCPServer

    pilot = ROOT / "config/pilots/bengal"
    assert not (ROOT / "app/search-scopes.json").exists()
    config = {"mounts": yaml.safe_load((pilot / "docs.yaml").read_text())["mounts"]}
    for mount in config["mounts"]:
        name = mount["id"]
        assert mount.pop("source")["repo"] == f"https://github.com/lbliii/{name}.git"
        mount["content_root"] = name
        root = tmp_path / name
        root.mkdir()
        (root / "intro.md").write_text(
            f"---\ntitle: {name.title()} introduction\n---\n\nLearn about {name} here."
        )
    (tmp_path / "docs.yaml").write_text("theme:\n  use: vanilla\n" + yaml.safe_dump(config))
    (tmp_path / "search-scopes.json").write_bytes((pilot / "search-scopes.json").read_bytes())
    docs = DocsApp.from_paths(tmp_path / "docs.yaml", repo_root=tmp_path, autodoc=False)
    server = FuraMCPServer(docs)

    async def run() -> None:
        async with TestClient(docs.create_app()) as client:
            for scope, expected in {
                "plume": {"plume"},
                "web-runtime": {"chirp", "pounce"},
                "content-tools": {"patitas", "rosettes"},
                "build-a-site": {"chirp", "patitas", "rosettes", "plume"},
                "bengal-stack": {"chirp", "patitas", "rosettes", "plume", "pounce"},
            }.items():
                result = server.call_tool(
                    "semantic_search", {"query": "introduction", "scope": scope}
                )["structuredContent"]
                response = await client.get(f"/search/semantic?q=introduction&scope={scope}")
                body = json.loads(response.text)
                assert body["filters"] == result["filters"]
                assert body["coverage"] == result["coverage"]
                assert [r["node_id"] for r in body["results"]] == [
                    r["node_id"] for r in result["results"]
                ]
                assert {r["mount"] for r in body["results"]} == expected
                page = await client.get(f"/search?q=introduction&scope={scope}")
                cards = page.text.split('class="search-product-card__title">')[1:]
                assert [part.split('href="', 1)[1].split('"', 1)[0] for part in cards] == [
                    urlsplit(r["url"]).path for r in body["results"]
                ]
            reader = await client.get("/search?q=introduction&scope=web-runtime&global=1")
            assert reader.status == 200
            assert 'name="scope" value="web-runtime"' in reader.text
            assert "scope=web-runtime&amp;mount=chirp" in reader.text
            assert "/pounce/intro/" in reader.text
            assert 'href="/plume/intro/"' not in reader.text.split('name="scope"', 1)[-1]
            blank = await client.get("/search?scope=web-runtime")
            assert 'href="/plume/intro/"' not in blank.text.split('name="scope"', 1)[-1]
            original = await client.get("/search/semantic?q=introduction")
            assert "coverage" not in json.loads(original.text)
            assert "scope" not in json.loads(original.text)["filters"]

    asyncio.run(run())


def test_bengal_release_pins_are_exact_and_isolated(tmp_path: Path) -> None:
    import yaml

    release = _script("release", ROOT / "config/pilots/bengal")

    pinned = release.load_pins(release.HERE / "pins.json")
    release.prepare(tmp_path, pinned)
    app = yaml.safe_load((tmp_path / "docs.yaml").read_text())
    views = yaml.safe_load((tmp_path / "docs.yaml").read_text())["views"]
    assert views["home"] == views["doc"]
    landing, *libraries = app["mounts"]
    assert landing["default"] and not any(m["default"] for m in libraries)
    assert {m["id"]: m["source"]["ref"] for m in libraries} == pinned
    assert release.load_pins(tmp_path / "pins.json") == pinned
    home = (tmp_path / "landing/_index.md").read_text()
    assert all(pin in home for pin in pinned.values())
    assert "scope=bengal-stack" in home
    tracks = yaml.safe_load((release.HERE / "docs.yaml").read_text())["mounts"]
    for library in tracks:
        source = library["source"]
        repo = source["repo"].removesuffix(".git")
        assert f"{repo}/edit/{source['ref']}/{source['path']}/" in home
    for invalid in ({}, pinned | {"plume": "master"}, pinned | {"other": "d" * 40}):
        path = tmp_path / "invalid.json"
        path.write_text(json.dumps(invalid))
        with pytest.raises(ValueError, match="full Git commits"):
            release.load_pins(path)
    path.write_text('{"chirp":"first","chirp":"last"}')
    with pytest.raises(ValueError, match="exactly one"):
        release.load_pins(path)


def test_bengal_refresh_preserves_other_owners_and_holds_failed_builds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    release = _script("release", ROOT / "config/pilots/bengal")

    previous = release.load_pins(release.HERE / "pins.json")
    git = Mock(return_value=subprocess.CompletedProcess([], 0, "a" * 40 + "\trefs/heads/master\n"))
    monkeypatch.setattr(release.subprocess, "run", git)
    candidate = release.resolve_heads(previous, ["plume", "plume"])
    assert candidate == previous | {"plume": "a" * 40}
    assert candidate["plume"] != previous["plume"]
    assert git.call_count == 1
    git.return_value.stdout = "b" * 40 + "\trefs/heads/main\n"
    with pytest.raises(ValueError, match="upstream branch"):
        release.resolve_heads(previous, ["plume"])
    git.side_effect = subprocess.CalledProcessError(1, "git")
    with pytest.raises(subprocess.CalledProcessError):
        release.resolve_heads(previous, ["plume"])
    active = tmp_path / "active"
    active.mkdir()
    (active / "index.md").write_text("known good")
    with pytest.raises(ValueError, match="new output"):
        release.build(active, candidate)
    git.side_effect = subprocess.CalledProcessError(1, "fura")
    with pytest.raises(subprocess.CalledProcessError):
        release.build(tmp_path / "candidate", candidate)
    assert list(tmp_path.iterdir()) == [active]
    assert (active / "index.md").read_text() == "known good"
