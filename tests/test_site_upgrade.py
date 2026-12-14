"""Adoption, update policy, preview and rollback through the public CLI."""

from __future__ import annotations

import io
import json
import subprocess
import tomllib
from pathlib import Path

import pytest
import yaml

from furatena.catalog import site_upgrade as upgrade
from furatena.cli.contracts import CommandResult
from furatena.cli.main import run_command


@pytest.fixture
def site(tmp_path: Path) -> Path:
    root = tmp_path / "manual"
    run_command(["init", str(root)])
    (root / "pyproject.toml").write_text(
        "# 'furatena==1.4.2' is a comment\n[project]\nname = 'docs'\nversion = '1.4.2'\n"
        "dependencies = ['unrelated==1.4.2', 'furatena==1.4.2'] # preserve\n"
    )
    return root


def cli(site: Path, *args: str) -> CommandResult:
    result = run_command(["--app-root", str(site), "upgrade", *args, "--json"])
    assert result is not None
    return result


def test_enable_is_offline_and_additive(site: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(upgrade, "releases", lambda: pytest.fail("unexpected index request"))
    before = {f: f.read_bytes() for f in site.rglob("*") if f.is_file()}
    assert cli(site, "--scheduled").data["action"] == "pinned"
    assert cli(site, "--prepare-pr").data["action"] == "pinned"
    enabled = cli(site, "--enable")
    assert enabled.ok and enabled.data["policy"] == "automatic"
    assert set(enabled.data["files"]) == {upgrade.POLICY, upgrade.WORKFLOW}
    assert cli(site, "--enable").data["files"] == []
    assert cli(site, "--enable", "review").data["files"] == [upgrade.POLICY]
    assert cli(site, "--disable").ok
    assert cli(site, "--prepare-pr").data["action"] == "pinned"
    assert all(f.read_bytes() == value for f, value in before.items())


def test_starter_workflow_matches_retrofit(site: Path, tmp_path: Path) -> None:
    new = tmp_path / "new"
    run_command(["init", str(new), "--updates", "review"])
    assert cli(site, "--enable", "review").ok
    for name in (upgrade.POLICY, upgrade.WORKFLOW):
        assert (site / name).read_bytes() == (new / name).read_bytes()
    source = (new / upgrade.WORKFLOW).read_text()
    doc = yaml.load(source, Loader=yaml.BaseLoader)
    assert set(doc["on"]) == {"schedule", "workflow_dispatch"}
    assert doc["permissions"] == {"contents": "read"}
    preview = doc["jobs"]["preview"]
    assert "secrets." not in str(preview)
    assert "persist-credentials" in str(preview)
    assert "preview.invalid" in str(preview)
    propose = doc["jobs"]["propose"]
    assert propose["needs"] == "preview"
    assert propose["permissions"] == {"pull-requests": "write", "contents": "write"}
    assert "git add -f -- pyproject.toml uv.lock" in source
    assert "--match-head-commit" in source and '"$CAN_MERGE" == true' in source
    assert "pull_request_target" not in source
    for job in (preview, propose):
        for step in job["steps"]:
            if "run" in step:
                subprocess.run(["bash", "-n"], input=step["run"], text=True, check=True)


@pytest.mark.parametrize("unsafe", ["custom", "symlink"])
def test_enable_cannot_replace_an_existing_workflow(
    site: Path, unsafe: str, tmp_path: Path
) -> None:
    workflow = site / upgrade.WORKFLOW
    if unsafe == "custom":
        workflow.write_text("my workflow")
    else:
        workflow.symlink_to(tmp_path / "elsewhere")
    assert not cli(site, "--enable").ok
    assert not (site / upgrade.POLICY).exists()
    assert not (tmp_path / "elsewhere").exists()
    if unsafe == "custom":
        assert workflow.read_text() == "my workflow"


@pytest.mark.parametrize(
    "dep",
    [
        "furatena>=1",
        "furatena @ git+https://example.org/pkg",
        "furatena==2.0.0rc1",
        "furatena==1.0.0', 'furatena==2.0.0",
    ],
)
def test_no_ambiguous_dependency_edits(site: Path, dep: str) -> None:
    project = site / "pyproject.toml"
    changed = project.read_text().replace("furatena==1.4.2", dep)
    project.write_text(changed)
    result = cli(site, "--enable")
    assert not result.ok and result.diagnostics
    assert project.read_text() == changed and not (site / upgrade.WORKFLOW).exists()


def test_pypi_resolution(site: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    wheel = {"packagetype": "bdist_wheel"}
    body = json.dumps(
        {
            "releases": {
                "1.4.2": [wheel],
                "1.4.3": [dict(wheel, yanked=True)],
                "1.4.10": [wheel],
                "1.4.9": [wheel],
                "1.4.11rc1": [wheel],
                "1.4.12": [],
                "1.4.13": [{"packagetype": "sdist"}],
                "1.5.0": [wheel],
                "2.0.0": [wheel],
            }
        }
    )
    monkeypatch.setattr(upgrade.urllib.request, "urlopen", lambda url, timeout: io.StringIO(body))
    result = cli(site)
    assert result.data["target"] == "1.4.10" and result.data["latest"] == "2.0.0"
    assert result.data["change"] == "patch" and result.data["action"] == "review"
    assert not (site / "uv.lock").exists()


def test_index_failure_leaves_pin_alone(site: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(url, timeout):
        raise TimeoutError("sensitive upstream details")

    monkeypatch.setattr(upgrade.urllib.request, "urlopen", fail)
    result = cli(site, "--apply")
    assert not result.ok and "PyPI" in result.summary and "sensitive" not in result.summary
    assert not (site / "uv.lock").exists()


def test_scheduled_review_and_breaking_changes(site: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert cli(site, "--enable", "review", "--local").ok
    monkeypatch.setattr(upgrade, "releases", lambda: ["1.4.3"])
    assert cli(site, "--scheduled").data["action"] == "review"
    assert not (site / upgrade.WORKFLOW).exists()
    assert cli(site, "--enable", "--local").ok
    monkeypatch.setattr(upgrade, "releases", lambda: ["1.5.0", "2.0.0"])
    assert cli(site, "--scheduled").data["action"] == "review"
    monkeypatch.setattr(upgrade, "releases", lambda: ["2.0.0"])
    assert not cli(site, "--apply").ok
    assert cli(site, "--scheduled").data["change"] == "major"
    assert not cli(site, "--scheduled", "--to", "2.0.0").ok
    assert not (site / "uv.lock").exists()


def test_custom_theme_forces_review(site: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert cli(site, "--enable", "--local").ok
    override = site / "theme/styles.css"
    override.write_text(".custom {color: red}")
    monkeypatch.setattr(upgrade, "releases", lambda: ["1.4.3"])
    result = cli(site, "--scheduled")
    assert result.data["overrides"] == ["theme/styles.css"]
    assert result.data["action"] == "review" and not result.data.get("applied")
    blocked = cli(site, "--apply")
    assert not blocked.ok and "theme/styles.css" in blocked.summary
    assert "--to 1.4.3" in blocked.summary
    assert override.read_text() == ".custom {color: red}"


@pytest.fixture
def runner(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    calls = []

    def simulate(cmd, root, env, step):
        calls.append(step)
        assert env["PYTHON_GIL"] == "0"
        if step == "uv lock":
            (root / "uv.lock").write_text("new lock")
        if step == "fura --version":
            return "Furatena 1.4.3"
        if step == "fura export --fresh":
            assert cmd[-1] == "--fresh"
            for directory in ("public", "frozen"):
                output = Path(cmd[cmd.index("--app-root") + 1]) / directory
                output.mkdir()
                (output / "catalog.json").write_text("new")
        return ""

    monkeypatch.setattr(upgrade, "_run", simulate)
    monkeypatch.setattr(upgrade, "releases", lambda: ["1.4.3"])
    return calls


def test_automatic_patch_exact_pin_lock_and_outputs(site: Path, runner: list[str]) -> None:
    project = site / "pyproject.toml"
    old = project.read_text()
    assert cli(site, "--enable", "--local").ok
    assert cli(site, "--prepare-pr").data["action"] == "pinned"
    assert cli(site, "--scheduled").data["applied"]
    assert runner == ["uv lock", "fura --version", "fura check", "fura export --fresh"]
    assert project.read_text() == old.replace(", 'furatena==1.4.2'", ", 'furatena==1.4.3'")
    assert (site / "uv.lock").read_text() == "new lock"
    assert (site / "public/catalog.json").read_text() == "new"
    assert (site / "frozen/catalog.json").read_text() == "new"
    assert cli(site, "--scheduled").data["action"] == "current"


def test_prepare_pr_uses_review_policy(site: Path, runner: list[str]) -> None:
    cli(site, "--enable", "review")
    assert cli(site, "--scheduled").data["action"] == "pinned"
    result = cli(site, "--prepare-pr")
    assert result.data["action"] == "review" and result.data["applied"]


def test_failed_candidate_does_not_replace_project(site: Path, runner: list[str]) -> None:
    original = (site / "pyproject.toml").read_text()
    result = cli(site, "--apply", "--to", "1.5.0")
    assert not result.ok and "resolved" in result.summary
    assert (site / "pyproject.toml").read_text() == original and not (site / "uv.lock").exists()
    assert not (site / ".docs-cache/upgrade-running").exists()


def test_unknown_output_is_preserved(site: Path, runner: list[str]) -> None:
    (site / "public").mkdir()
    (site / "public/manual").write_text("do not replace")
    assert not cli(site, "--apply").ok
    assert (site / "public/manual").read_text() == "do not replace" and not runner


@pytest.mark.parametrize("healthy", [True, False])
def test_managed_rollout(
    site: Path, runner: list[str], monkeypatch: pytest.MonkeyPatch, healthy: bool
) -> None:
    project = site / "pyproject.toml"
    before = project.read_bytes()
    (site / "uv.lock").write_text("old lock")
    for name, marker in (("public", "export.manifest.json"), ("frozen", "freeze.manifest.json")):
        (site / name).mkdir()
        (site / name / marker).write_text("{}")
        (site / name / "catalog.json").write_text("old")
    hook = site / "rollout"
    hook.write_text("#!/bin/sh\nexit 0\n")
    hook.chmod(0o755)
    events: list[tuple[str, str]] = []
    simulated = upgrade._run

    def deploy(cmd, root, env, step):
        if cmd[0] != str(hook):
            return simulated(cmd, root, env, step)
        expected = env["FURA_EXPECTED_VERSION"]
        assert (
            f"furatena=={expected}" in tomllib.loads(project.read_text())["project"]["dependencies"]
        )
        events.append((cmd[1], expected))
        if not healthy and cmd[1] == "health" and expected == "1.4.3":
            raise upgrade.CatalogConfigError("unhealthy")
        return ""

    monkeypatch.setattr(upgrade, "_run", deploy)
    result = cli(site, "--apply", "--rollout", str(hook))
    assert result.ok == healthy
    if healthy:
        assert events[-2:] == [("deploy", "1.4.3"), ("health", "1.4.3")]
    else:
        assert events[-2:] == [("rollback", "1.4.2"), ("health", "1.4.2")]
        assert project.read_bytes() == before
        assert (site / "uv.lock").read_text() == "old lock"
        for name in ("public", "frozen"):
            assert (site / name / "catalog.json").read_text() == "old"
