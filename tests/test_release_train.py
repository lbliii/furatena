"""Tests for the single-path Furatena release train (scripts/release.py)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
import release

sys.path.remove(str(REPO / "scripts"))


def _init_fake_repo(tmp_path: Path, *, version: str = "0.7.0", with_fragment: bool = True) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "src" / "furatena").mkdir(parents=True)
    (repo / "app" / "reference-data").mkdir(parents=True)
    (repo / "changelog.d").mkdir()
    (repo / "docs").mkdir()
    (repo / release.SUPPORT_POLICY_PATH).write_text(
        json.dumps({"release_line": release.release_line(version)}), encoding="utf-8"
    )

    (repo / "pyproject.toml").write_text(
        f'[project]\nname = "furatena"\nversion = "{version}"\n',
        encoding="utf-8",
    )
    (repo / "src" / "furatena" / "__init__.py").write_text(
        '"""Derived version in tests."""\n',
        encoding="utf-8",
    )
    (repo / "app" / "reference-data" / "openapi.json").write_text(
        json.dumps({"openapi": "3.1.0", "info": {"title": "Furatena", "version": version}}) + "\n",
        encoding="utf-8",
    )
    (repo / "uv.lock").write_text(
        f'version = 1\n\n[[package]]\nname = "furatena"\nversion = "{version}"\n',
        encoding="utf-8",
    )
    (repo / "CHANGELOG.md").write_text(
        f"# Changelog\n\n<!-- towncrier release notes start -->\n\n## [{version}] — 2026-12-17\n\n- Initial release.\n",
        encoding="utf-8",
    )
    (repo / "changelog.d" / "README.md").write_text("Fragments go here.\n", encoding="utf-8")
    if with_fragment:
        (repo / "changelog.d" / "900.added.md").write_text(
            "Added automated release train.\n", encoding="utf-8"
        )

    def git(*args: str) -> None:
        subprocess.run(
            ["git", *args],
            cwd=repo,
            check=True,
            capture_output=True,
            text=True,
        )

    git("init", "-b", "main")
    git("config", "user.email", "test@example.com")
    git("config", "user.name", "Test")
    git("add", ".")
    git("commit", "-m", "Initial commit")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    git("tag", f"v{version}")
    return repo


def test_package_version_derives_from_pyproject() -> None:
    import furatena

    assert furatena.__version__ == release.read_pyproject_version(REPO)
    assert release.check_versions(root=REPO) == furatena.__version__


def test_check_versions_detects_mismatches_and_tag(tmp_path: Path) -> None:
    repo = _init_fake_repo(tmp_path, version="0.7.0")
    assert release.check_versions(root=repo) == "0.7.0"
    assert release.check_versions(root=repo, tag="v0.7.0") == "0.7.0"

    with pytest.raises(release.ReleaseError, match="does not match declared version"):
        release.check_versions(root=repo, tag="v0.8.0")

    (repo / "app" / "reference-data" / "openapi.json").write_text(
        json.dumps({"info": {"version": "0.6.9"}}), encoding="utf-8"
    )
    with pytest.raises(release.ReleaseError, match="version mismatch"):
        release.check_versions(root=repo)


def test_prepare_dry_run_shows_plan_without_writing(tmp_path: Path) -> None:
    repo = _init_fake_repo(tmp_path, version="0.7.0", with_fragment=True)
    before_pyproject = (repo / "pyproject.toml").read_text(encoding="utf-8")

    plan = release.prepare(version="0.8.0", dry_run=True, root=repo, skip_fetch=True)

    assert any("release/0.8.0" in step for step in plan)
    assert any("0.7.0 -> 0.8.0" in step for step in plan)
    assert any("900.added.md" in step for step in plan)
    assert (repo / "pyproject.toml").read_text(encoding="utf-8") == before_pyproject
    assert (repo / "changelog.d" / "900.added.md").exists()


def test_prepare_refuses_without_fragments(tmp_path: Path) -> None:
    repo = _init_fake_repo(tmp_path, version="0.7.0", with_fragment=False)
    with pytest.raises(release.ReleaseError, match="no pending changelog fragments"):
        release.prepare(version="0.8.0", dry_run=True, root=repo, skip_fetch=True)


def test_prepare_refuses_dirty_tree(tmp_path: Path) -> None:
    repo = _init_fake_repo(tmp_path, version="0.7.0", with_fragment=True)
    (repo / "README.md").write_text("dirty\n", encoding="utf-8")
    with pytest.raises(release.ReleaseError, match="working tree is not clean"):
        release.prepare(version="0.8.0", dry_run=True, root=repo, skip_fetch=True)


def test_prepare_refuses_non_increasing_version_or_existing_tag(tmp_path: Path) -> None:
    repo = _init_fake_repo(tmp_path, version="0.7.0", with_fragment=True)
    with pytest.raises(release.ReleaseError, match="greater than current version"):
        release.prepare(version="0.7.0", dry_run=True, root=repo, skip_fetch=True)
    with pytest.raises(release.ReleaseError, match="greater than current version"):
        release.prepare(version="0.6.11", dry_run=True, root=repo, skip_fetch=True)

    subprocess.run(["git", "tag", "v0.9.0"], cwd=repo, check=True)
    with pytest.raises(release.ReleaseError, match=r"greater than latest tag v0\.9\.0"):
        release.prepare(version="0.8.0", dry_run=True, root=repo, skip_fetch=True)


def test_bump_pyproject_updates_only_project_version(tmp_path: Path) -> None:
    repo = _init_fake_repo(tmp_path, version="0.7.0")
    release.bump_pyproject_version(repo, "0.8.0")
    assert release.read_pyproject_version(repo) == "0.8.0"


def test_publish_refuses_to_move_existing_tag_and_supports_dry_run(tmp_path: Path) -> None:
    repo = _init_fake_repo(tmp_path, version="0.7.0", with_fragment=False)
    with pytest.raises(release.ReleaseError, match=r"local tag v0\.7\.0 already exists"):
        release.publish(dry_run=True, root=repo, skip_fetch=True)

    subprocess.run(["git", "tag", "-d", "v0.7.0"], cwd=repo, check=True, capture_output=True)
    plan = release.publish(dry_run=True, root=repo, skip_fetch=True)
    assert any("Create annotated tag v0.7.0" in step for step in plan)
    assert any("verify-pypi" in step for step in plan)


def test_rehearsal_requires_disposable_detached_checkout(tmp_path: Path) -> None:
    repo = _init_fake_repo(tmp_path)
    with pytest.raises(release.ReleaseError, match="detach HEAD"):
        release.stage_rehearsal(root=repo)


def test_detached_rehearsal_uses_the_shared_next_version_stage(tmp_path: Path, monkeypatch) -> None:
    repo = _init_fake_repo(tmp_path)
    subprocess.run(["git", "switch", "--detach"], cwd=repo, check=True, capture_output=True)
    calls = []
    monkeypatch.setattr(release, "check_release_preflight", lambda **_: "0.7.0")
    monkeypatch.setattr(
        release, "stage_release_metadata", lambda root, version: calls.append((root, version))
    )

    assert release.stage_rehearsal(root=repo) == "0.8.0"
    assert calls == [(repo, "0.8.0")]


def test_rehearsal_workflow_cannot_publish() -> None:
    import yaml

    workflow = yaml.safe_load((REPO / ".github/workflows/release-rehearsal.yml").read_text())
    assert workflow["permissions"] == {"contents": "read"}
    job = workflow["jobs"]["rehearse"]
    assert job["strategy"]["matrix"]["surface"] == ["package", "image"]
    assert "permissions" not in job and "environment" not in job
    commands = "\n".join(step.get("run") or "" for step in job["steps"])
    assert "stage-rehearsal" in commands and "ci-migrated-readers" in commands
    assert "docker build" in commands
    assert all(
        cmd not in commands for cmd in ("docker push", "git push", "gh release", "release-publish")
    )


def test_publish_requires_qualified_artifacts_before_tagging(tmp_path: Path, monkeypatch) -> None:
    repo = _init_fake_repo(tmp_path, with_fragment=False)
    subprocess.run(["git", "tag", "-d", "v0.7.0"], cwd=repo, check=True, capture_output=True)
    real_run = subprocess.run

    def run(command, **kwargs):
        if command[:3] == ["gh", "release", "view"]:
            return subprocess.CompletedProcess(command, 1, "", "release not found")
        return real_run(command, **kwargs)

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(release, "check_bundled_pack_bounds", lambda *_: None)
    real_release_run = release._run

    def fail_qualification(command, **kwargs):
        if command[1:3] == ["scripts/qualified_python_dist.py", "locate"]:
            assert "--commit" in command
            raise release.ReleaseError("no exact-main qualification")
        return real_release_run(command, **kwargs)

    monkeypatch.setattr(release, "_run", fail_qualification)
    with pytest.raises(release.ReleaseError, match="no exact-main qualification"):
        release.publish(root=repo, skip_fetch=True)
    assert not real_run(["git", "tag"], cwd=repo, check=True, capture_output=True).stdout
