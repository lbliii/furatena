"""Exercise the plugin's documented Stop protocol with an installed Fura CLI."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
PLUGIN = REPO / "plugins" / "furatena-verify"
SCRIPT = PLUGIN / "hooks" / "verify.py"


def call_config(project: Path, *, retry: bool | None = None, trust: Path | None = None):
    env = {
        **os.environ,
        "PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.defpath}",
        "CLAUDE_PLUGIN_ROOT": str(PLUGIN),
        "FURATENA_VERIFY_TRUST_ROOT": "" if trust is None else str(trust),
    }
    if retry is None:
        return subprocess.run(
            [sys.executable, "-I", str(SCRIPT), "--root", str(project)],
            check=False,
            capture_output=True,
            text=True,
            env=env,
            timeout=45,
        )
    hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text())
    cmd = hooks["hooks"]["Stop"][0]["hooks"][0]["command"]
    return subprocess.run(
        cmd,
        shell=True,
        check=False,
        capture_output=True,
        text=True,
        env=env,
        cwd=project,
        timeout=45,
        input=json.dumps(
            {"hook_event_name": "Stop", "cwd": str(project), "stop_hook_active": retry}
        ),
    )


def test_manifests_resolve_the_same_skill_and_hook() -> None:
    codex = json.loads((PLUGIN / "plugin.json").read_text())
    claude = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())
    codex_market = json.loads((REPO / ".agents/plugins/marketplace.json").read_text())
    claude_market = json.loads((REPO / ".claude-plugin/marketplace.json").read_text())
    assert codex["name"] == claude["name"] == "furatena-verify"
    assert codex["version"] == claude["version"]
    assert REPO / codex_market["plugins"][0]["source"]["path"] == PLUGIN
    assert REPO / claude_market["plugins"][0]["source"] == PLUGIN
    assert (PLUGIN / codex["extensions"]["com.openai"]["hooks"]).is_file()
    assert (PLUGIN / "skills/verify-furatena/SKILL.md").is_file()


def test_no_config_never_runs_checks_or_inherits_other_repos(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (project / ".git").mkdir()
    (tmp_path / ".furatena-verify.json").write_text("invalid")
    result = call_config(project, retry=False, trust=tmp_path)
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
    assert call_config(project).returncode == 1


def test_stop_hook_requires_an_exact_locally_trusted_config_root(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (project / ".git").mkdir()
    (project / ".furatena-verify.json").write_text("invalid")
    for trust in (None, tmp_path, Path("project")):
        result = call_config(project, retry=False, trust=trust)
        assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
    local_trust = call_config(project, retry=False, trust=project)
    assert local_trust.returncode == 2
    assert "Invalid .furatena-verify.json" in local_trust.stderr


@pytest.mark.parametrize("app_root", ["../outside", "/tmp", "outside-link"])
def test_refuses_configured_path_escape(tmp_path: Path, app_root: str) -> None:
    (tmp_path / "outside-link").symlink_to(tmp_path.parent, target_is_directory=True)
    (tmp_path / ".furatena-verify.json").write_text(json.dumps({"app_root": app_root}))
    result = call_config(tmp_path)
    assert result.returncode == 1
    assert "configured project" in result.stderr


def test_real_checker_with_agent_contracts_and_bounded_retry(tmp_path: Path) -> None:
    fura = Path(sys.executable).with_name("fura")
    project = tmp_path / "project with spaces"
    project.mkdir()
    (project / ".git").write_text("gitdir: /unused\n")
    app = project / "docs-site"
    subprocess.run([str(fura), "init", str(app), "--name", "Verifier Docs"], check=True, timeout=30)
    config = project / ".furatena-verify.json"
    config.write_text(json.dumps({"app_root": app.name, "agent_contracts": True}))
    source = app / "content/docs/get-started.md"
    before = source.read_text()
    result = call_config(project)
    assert result.returncode == 0, result.stderr
    assert "content and agent contract checks passed" in result.stdout
    clean = call_config(app, retry=False, trust=project)
    assert (clean.returncode, clean.stdout, clean.stderr) == (0, "", "")
    assert source.read_text() == before
    source.write_text(before + "\n\n[Broken internal link](/docs/does-not-exist/)\n")

    first = call_config(app, retry=False, trust=project)
    assert first.returncode == 2
    assert "fura check failed" in first.stderr
    assert "does-not-exist" in first.stderr
    retry = call_config(app, retry=True, trust=project)
    assert retry.returncode == 0
    assert "still did not pass after one retry" in json.loads(retry.stdout)["systemMessage"]
    assert call_config(project).returncode == 1
