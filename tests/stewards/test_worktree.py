"""Check task isolation against a local Git origin, without network access."""

import os
import subprocess
from pathlib import Path

import pytest

HELPER = Path(__file__).resolve().parents[2] / ".stewards/start-worktree.sh"


def test_start_worktree_uses_fresh_main_and_preserves_caller(tmp_path: Path) -> None:
    origin = tmp_path / "upstream"
    primary = tmp_path / "primary"
    home = tmp_path / "codex home"
    env = {**os.environ, "CODEX_HOME": str(home), "GIT_CONFIG_GLOBAL": os.devnull}

    def git(path: Path, *args: str) -> str:
        return subprocess.check_output(["git", "-C", path, *args], env=env, text=True).strip()

    def start(topic: str) -> Path:
        result = subprocess.check_output(["sh", HELPER, topic], cwd=primary, env=env, text=True)
        return Path(result.strip())

    git(tmp_path, "init", "-b", "main", str(origin))
    git(origin, "config", "user.name", "Fixture")
    git(origin, "config", "user.email", "fixture@example.invalid")
    git(origin, "commit", "--allow-empty", "-m", "base")
    git(tmp_path, "clone", str(origin), str(primary))
    old = git(primary, "rev-parse", "HEAD")
    (primary / "notes").write_text("unfinished")
    git(origin, "commit", "--allow-empty", "-m", "latest")
    latest = git(origin, "rev-parse", "HEAD")
    task = start("first-task")
    assert task == home / "worktrees/first-task/furatena"
    assert git(task, "rev-parse", "HEAD") == latest != old
    assert git(task, "branch", "--show-current") == "codex/first-task"
    assert not git(task, "status", "--porcelain")
    assert git(primary, "branch", "--show-current") == "main"
    assert git(primary, "rev-parse", "HEAD") == old
    assert (primary / "notes").read_text() == "unfinished"

    git(primary, "switch", "-c", "in-progress")
    for topic in ("first-task", "../outside", "two/parts"):
        with pytest.raises(subprocess.CalledProcessError):
            start(topic)
    second = start("second-task")
    assert git(second, "rev-parse", "HEAD") == latest
    assert git(primary, "branch", "--show-current") == "in-progress"
    git(primary, "remote", "set-url", "origin", str(tmp_path / "missing"))
    with pytest.raises(subprocess.CalledProcessError):
        start("offline")
    assert not (home / "worktrees/offline").exists()
    assert not git(primary, "branch", "--list", "codex/offline")
