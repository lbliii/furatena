"""Trusted preview scope uses exact local commits and never checks out a pull request."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "ci_preview_scope.py"
REPOSITORY = "acme/furatena"
MISSING = "a" * 40
OTHER = "b" * 40


def git_env() -> dict[str, str]:
    env = os.environ.copy()
    for key in (
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_NAMESPACE",
        "GIT_EXTERNAL_DIFF",
    ):
        env.pop(key, None)
    return env


def git(repo: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", "-C", str(repo), *args], text=True, env=git_env()
    ).strip()


def init_repo(path: Path) -> Path:
    path.mkdir()
    git(path, "init", "-q")
    git(path, "config", "user.name", "Fixture")
    git(path, "config", "user.email", "fixture@example.invalid")
    return path


def save(repo: Path) -> str:
    subprocess.check_call(["git", "-C", str(repo), "add", "-A", "--"], env=git_env())
    subprocess.check_call(["git", "-C", str(repo), "commit", "-qm", "fixture"], env=git_env())
    return git(repo, "rev-parse", "HEAD")


def write(repo: Path, name: str, content: str) -> None:
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)


def snapshot(repo: Path) -> tuple[str, str, str, bytes, bytes]:
    head = git(repo, "rev-parse", "--verify", "HEAD")
    tree = git(repo, "rev-parse", "--verify", "HEAD^{tree}")
    index_tree = git(repo, "write-tree")
    status = subprocess.check_output(
        ["git", "-C", str(repo), "status", "--porcelain=v1", "-z"], env=git_env()
    )
    objects = subprocess.check_output(
        ["git", "-C", str(repo), "rev-list", "--objects", "--all"], env=git_env()
    )
    return head, tree, index_tree, status, objects


def pull(
    action: str,
    base: str,
    head: str,
    *,
    full_name: str = REPOSITORY,
    user_type: str = "User",
    draft: object = False,
    labels: object | None = None,
    label: object | None = None,
    include_shas: bool = True,
) -> dict:
    head_info: dict = {"ref": "topic", "repo": {"full_name": full_name}}
    base_info: dict = {"ref": "main", "repo": {"full_name": REPOSITORY}}
    if include_shas:
        head_info["sha"] = head
        base_info["sha"] = base
    body: dict = {
        "action": action,
        "pull_request": {
            "draft": draft,
            "user": {"login": "octocat", "type": user_type},
            "head": head_info,
            "base": base_info,
            "labels": [] if labels is None else labels,
        },
    }
    if label is not None:
        body["label"] = label
    return body


def run(
    repo: Path,
    event: str,
    payload: object,
    *,
    repository: str = REPOSITORY,
    expect_error: bool = False,
) -> tuple[bool, bool] | None:
    event_file = repo.parent / "event.json"
    event_file.write_text(json.dumps(payload))
    output = repo.parent / "github-output"
    output.write_text("existing=true\n")
    before = snapshot(repo) if (repo / ".git").exists() else None
    result = subprocess.run(
        [sys.executable, str(SCRIPT)],
        cwd=repo,
        env={
            **os.environ,
            "GITHUB_EVENT_NAME": event,
            "GITHUB_EVENT_PATH": str(event_file),
            "GITHUB_OUTPUT": str(output),
            "GITHUB_REPOSITORY": repository,
        },
        capture_output=True,
        text=True,
    )
    lines = output.read_text().splitlines()
    assert lines[0] == "existing=true"
    if before is not None:
        assert snapshot(repo) == before
        assert not (repo / ".git" / "FETCH_HEAD").exists()
    if expect_error:
        assert result.returncode and result.stderr and len(lines) == 1
        return None
    assert result.returncode == 0, result.stderr
    assert len(lines) == 3
    report = lines[1].removeprefix("report=")
    configure = lines[2].removeprefix("configure=")
    assert report in {"true", "false"} and configure in {"true", "false"}
    return report == "true", configure == "true"


def name_status(raw: bytes) -> list[tuple[bytes, list[str]]]:
    parts = raw.split(b"\0")
    if parts and parts[-1] == b"":
        parts.pop()
    records: list[tuple[bytes, list[str]]] = []
    index = 0
    while index < len(parts):
        status = parts[index]
        count = 2 if status[:1] in {b"R", b"C"} else 1
        names = [os.fsdecode(part) for part in parts[index + 1 : index + 1 + count]]
        records.append((status, names))
        index += 1 + count
    return records


def test_rename_selects_both_paths_without_checkout(tmp_path: Path) -> None:
    repo = init_repo(tmp_path / "repo")
    write(repo, "content/guide.md", "same\n")
    base = save(repo)
    (repo / "docs").mkdir()
    git(repo, "mv", "--", "content/guide.md", "docs/guide.md")
    head = save(repo)
    raw = subprocess.check_output(
        [
            "git",
            "-C",
            str(repo),
            "diff",
            "--name-status",
            "-z",
            "--find-renames",
            "--find-copies-harder",
            base,
            head,
            "--",
        ],
        env=git_env(),
    )
    renamed = [names for status, names in name_status(raw) if status.startswith(b"R")]
    assert renamed == [["content/guide.md", "docs/guide.md"]]
    assert run(repo, "pull_request_target", pull("opened", base, head)) == (True, True)
    assert git(repo, "rev-parse", "HEAD") == head


def test_unusual_filenames_remain_opaque_data(tmp_path: Path) -> None:
    repo = init_repo(tmp_path / "repo")
    write(repo, "docs/note.md", "before\n")
    base = save(repo)
    unusual = "content/headings [topic]\tand\nnotes.md"
    write(repo, unusual, "opaque\n")
    write(repo, "--no-ext-diff", "flag-like\n")
    head = save(repo)
    assert run(repo, "pull_request_target", pull("reopened", base, head)) == (True, True)
    assert git(repo, "rev-parse", "HEAD") == head


def test_configured_external_diff_does_not_run(tmp_path: Path) -> None:
    repo = init_repo(tmp_path / "repo")
    git(repo, "config", "diff.fixture.command", "/usr/bin/false")
    git(repo, "config", "diff.fixture.textconv", "/usr/bin/false")
    write(repo, ".gitattributes", "*.md diff=fixture\n")
    write(repo, "docs/note.md", "before\n")
    base = save(repo)
    write(repo, "docs/note.md", "after\n")
    head = save(repo)
    assert run(repo, "pull_request_target", pull("synchronize", base, head)) == (False, False)


def test_docs_only_change_has_no_preview_impact(tmp_path: Path) -> None:
    repo = init_repo(tmp_path / "repo")
    write(repo, "docs/note.md", "before\n")
    base = save(repo)
    write(repo, "docs/note.md", "after\n")
    head = save(repo)
    assert run(repo, "pull_request_target", pull("synchronize", base, head)) == (False, False)


def test_exact_payload_commits_win_over_the_checked_out_tree(tmp_path: Path) -> None:
    repo = init_repo(tmp_path / "repo")
    write(repo, "docs/note.md", "before\n")
    base = save(repo)
    write(repo, "content/guide.md", "guide\n")
    preview_head = save(repo)
    (repo / "content/guide.md").unlink()
    write(repo, "docs/note.md", "checked out\n")
    checked_out = save(repo)
    assert git(repo, "rev-parse", "HEAD") == checked_out
    assert run(repo, "pull_request_target", pull("synchronize", base, preview_head)) == (
        True,
        True,
    )
    assert git(repo, "rev-parse", "HEAD") == checked_out
    assert run(repo, "pull_request_target", pull("opened", base, checked_out)) == (False, False)


@pytest.mark.parametrize("action", ["opened", "reopened", "synchronize", "ready_for_review"])
def test_preview_label_falls_back_when_paths_do_not_impact(tmp_path: Path, action: str) -> None:
    repo = init_repo(tmp_path / "repo")
    write(repo, "docs/note.md", "before\n")
    base = save(repo)
    write(repo, "docs/note.md", "after\n")
    head = save(repo)
    labels = [{"name": "docs"}, {"name": "preview", "color": "0e8a16"}]
    assert run(
        repo,
        "pull_request_target",
        pull(action, base, head, labels=labels),
    ) == (True, True)
    assert run(
        repo,
        "pull_request_target",
        pull(action, base, head, labels=[{"name": "Preview"}]),
    ) == (False, False)


@pytest.mark.parametrize("action", ["closed", "converted_to_draft"])
def test_cleanup_reports_without_a_diff(tmp_path: Path, action: str) -> None:
    repo = init_repo(tmp_path / "repo")
    write(repo, "content/guide.md", "guide\n")
    save(repo)
    write(repo, "content/guide.md", "changed\n")
    head = save(repo)
    assert run(repo, "pull_request_target", {"action": action}) == (True, False)
    assert run(
        repo,
        "pull_request_target",
        pull(
            action,
            "not-a-sha",
            "also-bad",
            full_name="fork/copy",
            user_type="Bot",
            draft=True,
        ),
    ) == (True, False)
    assert git(repo, "rev-parse", "HEAD") == head


def test_cleanup_does_not_need_a_git_checkout(tmp_path: Path) -> None:
    work = tmp_path / "not-a-repo"
    work.mkdir()
    event_file = tmp_path / "event.json"
    event_file.write_text(json.dumps({"action": "closed"}))
    output = tmp_path / "github-output"
    output.write_text("existing=true\n")
    result = subprocess.run(
        [sys.executable, str(SCRIPT)],
        cwd=work,
        env={
            **os.environ,
            "GITHUB_EVENT_NAME": "pull_request_target",
            "GITHUB_EVENT_PATH": str(event_file),
            "GITHUB_OUTPUT": str(output),
            "GITHUB_REPOSITORY": REPOSITORY,
        },
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert output.read_text().splitlines() == [
        "existing=true",
        "report=true",
        "configure=false",
    ]
    assert list(work.iterdir()) == []


@pytest.mark.parametrize(
    ("full_name", "user_type", "draft"),
    [
        ("fork/copy", "User", False),
        (REPOSITORY, "Bot", False),
        (REPOSITORY, "User", True),
    ],
)
def test_forks_bots_and_drafts_never_configure(
    tmp_path: Path, full_name: str, user_type: str, draft: bool
) -> None:
    repo = init_repo(tmp_path / "repo")
    write(repo, "docs/note.md", "before\n")
    base = save(repo)
    write(repo, "content/guide.md", "guide\n")
    head = save(repo)
    labels = [{"name": "preview"}]
    payload = pull(
        "opened",
        base,
        head,
        full_name=full_name,
        user_type=user_type,
        draft=draft,
        labels=labels,
    )
    assert run(repo, "pull_request_target", payload) == (False, False)
    payload["pull_request"]["head"]["sha"] = "refs/heads/topic"
    payload["pull_request"]["base"].pop("sha")
    assert run(repo, "pull_request_target", payload) == (False, False)


def test_labeled_event_reacts_only_to_the_preview_label(tmp_path: Path) -> None:
    repo = init_repo(tmp_path / "repo")
    write(repo, "docs/note.md", "before\n")
    base = save(repo)
    write(repo, "content/guide.md", "guide\n")
    head = save(repo)
    unrelated = pull(
        "labeled",
        base,
        head,
        labels=[{"name": "preview"}],
        label={"name": "bug"},
    )
    assert run(repo, "pull_request_target", unrelated) == (False, False)
    wrong_case = pull("labeled", MISSING, OTHER, label={"name": "Preview"})
    assert run(repo, "pull_request_target", wrong_case) == (False, False)
    requested = pull(
        "labeled",
        MISSING,
        OTHER,
        label={"name": "preview"},
    )
    assert run(repo, "pull_request_target", requested) == (True, True)
    del requested["pull_request"]["head"]["sha"]
    assert run(repo, "pull_request_target", requested, expect_error=True) is None
    fork = pull(
        "labeled",
        base,
        head,
        full_name="fork/copy",
        label={"name": "preview"},
    )
    assert run(repo, "pull_request_target", fork) == (False, False)


@pytest.mark.parametrize(
    ("flag", "configure"),
    [
        (True, True),
        (False, False),
        ("false", False),
        ("true", True),
        ("False", False),
        (0, False),
        (1, False),
        (None, False),
    ],
)
def test_workflow_dispatch_configure_requires_an_explicit_boolean(
    tmp_path: Path, flag: object, configure: bool
) -> None:
    work = tmp_path / "dispatch"
    work.mkdir()
    decision = run(
        work,
        "workflow_dispatch",
        {"inputs": {"pr_number": "9", "configure_railway": flag}},
    )
    assert decision == (True, configure)


def test_repository_dispatch_reports_without_configuring(tmp_path: Path) -> None:
    work = tmp_path / "dispatch"
    work.mkdir()
    decision = run(
        work,
        "repository_dispatch",
        {
            "action": "furatena-preview",
            "client_payload": {"configure_railway": True, "configure": "true"},
        },
    )
    assert decision == (True, False)
    assert run(work, "workflow_dispatch", {}) == (True, False)
    assert run(work, "pull_request", {"action": "opened"}) == (False, False)


def test_missing_commits_take_a_broader_preview_without_checkout(tmp_path: Path) -> None:
    repo = init_repo(tmp_path / "repo")
    write(repo, "docs/note.md", "stable\n")
    head = save(repo)
    assert run(repo, "pull_request_target", pull("opened", MISSING, OTHER)) == (True, True)
    assert git(repo, "rev-parse", "HEAD") == head
    assert not (repo / ".git" / "FETCH_HEAD").exists()
    assert not (repo / ".git" / "refs" / "preview").exists()


@pytest.mark.parametrize(
    "payload",
    [
        [],
        {"action": None},
        {"action": "opened"},
        {"action": "opened", "pull_request": []},
        {
            "action": "opened",
            "pull_request": {
                "draft": "false",
                "user": {"type": "User"},
                "head": {"sha": "c" * 40, "repo": {"full_name": REPOSITORY}},
                "base": {"sha": "d" * 40},
                "labels": [],
            },
        },
        {
            "action": "synchronize",
            "pull_request": {
                "draft": False,
                "user": {"type": "User"},
                "head": {"sha": "C" * 40, "repo": {"full_name": REPOSITORY}},
                "base": {"sha": "d" * 40},
                "labels": [{"name": "preview"}],
            },
        },
        {
            "action": "opened",
            "pull_request": {
                "draft": False,
                "user": {"type": "User"},
                "head": {"sha": "abc", "repo": {"full_name": REPOSITORY}},
                "base": {"sha": "d" * 40},
                "labels": [],
            },
        },
        {
            "action": "labeled",
            "label": "preview",
            "pull_request": {
                "draft": False,
                "user": {"type": "User"},
                "head": {"sha": "c" * 40, "repo": {"full_name": REPOSITORY}},
                "base": {"sha": "d" * 40},
            },
        },
        {
            "action": "opened",
            "pull_request": {
                "draft": False,
                "user": {"type": "User"},
                "head": {"sha": "c" * 40, "repo": {"full_name": REPOSITORY}},
                "base": {"sha": "d" * 40},
                "labels": "preview",
            },
        },
    ],
)
def test_malformed_security_fields_fail_before_output(tmp_path: Path, payload: object) -> None:
    repo = init_repo(tmp_path / "repo")
    write(repo, "content/guide.md", "guide\n")
    save(repo)
    assert run(repo, "pull_request_target", payload, expect_error=True) is None


def test_malformed_dispatch_inputs_fail_before_output(tmp_path: Path) -> None:
    work = tmp_path / "dispatch"
    work.mkdir()
    event_file = tmp_path / "event.json"
    event_file.write_text("{")
    output = tmp_path / "github-output"
    output.write_text("existing=true\n")
    broken = subprocess.run(
        [sys.executable, str(SCRIPT)],
        cwd=work,
        env={
            **os.environ,
            "GITHUB_EVENT_NAME": "workflow_dispatch",
            "GITHUB_EVENT_PATH": str(event_file),
            "GITHUB_OUTPUT": str(output),
            "GITHUB_REPOSITORY": REPOSITORY,
        },
        capture_output=True,
        text=True,
    )
    assert broken.returncode and broken.stderr
    assert output.read_text() == "existing=true\n"
    assert run(work, "workflow_dispatch", {"inputs": []}, expect_error=True) is None
