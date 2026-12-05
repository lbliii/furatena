#!/usr/bin/env python3
"""Decide whether a trusted preview job should report and configure Railway.

Reads immutable Git objects for an eligible same-repo pull request. Never checks
out pull-request files, never changes the work tree, and never runs pull-request
code. Exact base and head revisions must already be full lowercase commit SHAs
before any fetch or diff.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from classify_ci_paths import classify_paths, parse_name_status

PREVIEW_LABEL = "preview"
CLEANUP_ACTIONS = frozenset({"closed", "converted_to_draft"})
DIFF_ACTIONS = frozenset({"opened", "reopened", "synchronize", "ready_for_review"})
_SHA = re.compile(r"[0-9a-f]{40}\Z")


@dataclass(frozen=True)
class PreviewScope:
    report: bool
    configure: bool
    reason: str


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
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
    env["GIT_OPTIONAL_LOCKS"] = "0"
    env["GIT_PAGER"] = ""
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GCM_INTERACTIVE"] = "never"
    return subprocess.run(
        [
            "git",
            "--no-pager",
            "--no-optional-locks",
            "-c",
            "core.hooksPath=/dev/null",
            "-C",
            str(repo),
            *args,
        ],
        check=False,
        capture_output=True,
        stdin=subprocess.DEVNULL,
        env=env,
    )


def _sha(value: object, field: str) -> str:
    if not isinstance(value, str) or _SHA.fullmatch(value) is None:
        raise ValueError(
            f"The preview event field {field!r} requires a full lowercase hexadecimal commit SHA."
        )
    return value


def _is_commit(repo: Path, sha: str) -> bool:
    result = _git(repo, "cat-file", "-t", sha)
    return result.returncode == 0 and result.stdout.strip() == b"commit"


def _ensure_commit(repo: Path, sha: str) -> bool:
    if _is_commit(repo, sha):
        return True
    _git(
        repo,
        "fetch",
        "--no-tags",
        "--no-write-fetch-head",
        "--no-recurse-submodules",
        "origin",
        sha,
    )
    return _is_commit(repo, sha)


def _changed_paths(repo: Path, base: str, head: str) -> list[str]:
    result = _git(
        repo,
        "diff",
        "--name-status",
        "-z",
        "--find-renames",
        "--find-copies-harder",
        "--no-ext-diff",
        "--no-textconv",
        base,
        head,
        "--",
    )
    if result.returncode != 0:
        raise subprocess.CalledProcessError(result.returncode, ["git", "diff"])
    return parse_name_status(result.stdout)


def _scope_for_changes(repo: Path, base: str, head: str, requested: bool) -> PreviewScope:
    try:
        if not (_ensure_commit(repo, base) and _ensure_commit(repo, head)):
            return PreviewScope(True, True, "exact commits unavailable")
        paths = _changed_paths(repo, base, head)
    except (OSError, subprocess.CalledProcessError, ValueError):
        return PreviewScope(True, True, "exact commits unavailable")
    # Rename and copy records carry both names; the shared classifier selects each one.
    impacted = classify_paths(paths)["preview"]
    if impacted or requested:
        reason = "changed paths" if impacted else "preview label"
        return PreviewScope(report=True, configure=True, reason=reason)
    return PreviewScope(report=False, configure=False, reason="no preview impact")


def _eligible(pull: dict, repository: str) -> bool:
    if not isinstance(repository, str):
        raise ValueError("The trusted repository name must be a string.")
    head = pull.get("head")
    if head is None:
        return False
    if not isinstance(head, dict):
        raise ValueError("The preview event field 'pull_request.head' must be an object.")
    repo_info = head.get("repo")
    if repo_info is None:
        return False
    if not isinstance(repo_info, dict):
        raise ValueError("The preview event field 'pull_request.head.repo' must be an object.")
    full_name = repo_info.get("full_name")
    if not isinstance(full_name, str):
        raise ValueError(
            "The preview event field 'pull_request.head.repo.full_name' must be a string."
        )
    if full_name != repository:
        return False
    user = pull.get("user")
    if not isinstance(user, dict):
        raise ValueError("The preview event field 'pull_request.user' must be an object.")
    user_type = user.get("type")
    if not isinstance(user_type, str):
        raise ValueError("The preview event field 'pull_request.user.type' must be a string.")
    if user_type == "Bot":
        return False
    draft = pull.get("draft")
    if type(draft) is not bool:
        raise ValueError("The pull-request payload must provide an explicit boolean draft status.")
    return not draft


def _has_preview_label(pull: dict) -> bool:
    labels = pull.get("labels", [])
    if labels is None:
        return False
    if not isinstance(labels, list):
        raise ValueError("The pull_request labels field must be a list.")
    for label in labels:
        if not isinstance(label, dict):
            raise ValueError("Each pull_request label must be an object.")
        name = label.get("name")
        if not isinstance(name, str):
            raise ValueError("Each pull_request label must have a string name.")
        if name == PREVIEW_LABEL:
            return True
    return False


def _commit_shas(pull: dict) -> tuple[str, str]:
    base = pull.get("base")
    head = pull.get("head")
    if not isinstance(base, dict) or not isinstance(head, dict):
        raise ValueError("The pull request must include base and head objects.")
    return (
        _sha(base.get("sha"), "pull_request.base.sha"),
        _sha(head.get("sha"), "pull_request.head.sha"),
    )


def _labeled_scope(payload: dict, pull: dict) -> PreviewScope:
    label = payload.get("label")
    if not isinstance(label, dict):
        raise ValueError("The labeled pull request event must include a label object.")
    name = label.get("name")
    if not isinstance(name, str):
        raise ValueError("The labeled pull request event must name the label with a string.")
    if name != PREVIEW_LABEL:
        return PreviewScope(report=False, configure=False, reason="unrelated label")
    _commit_shas(pull)
    return PreviewScope(report=True, configure=True, reason="preview label")


def _pull_request_scope(payload: dict, repository: str, repo: Path) -> PreviewScope:
    action = payload.get("action")
    if not isinstance(action, str) or not action:
        raise ValueError("The pull_request_target action must be a non-empty string.")
    if action in CLEANUP_ACTIONS:
        return PreviewScope(report=True, configure=False, reason="cleanup")
    if action not in DIFF_ACTIONS and action != "labeled":
        return PreviewScope(report=False, configure=False, reason="ineligible")
    pull = payload.get("pull_request")
    if not isinstance(pull, dict):
        raise ValueError("The pull_request_target payload must include a pull_request object.")
    if not _eligible(pull, repository):
        return PreviewScope(report=False, configure=False, reason="ineligible")
    if action == "labeled":
        return _labeled_scope(payload, pull)
    return _scope_for_changes(repo, *_commit_shas(pull), _has_preview_label(pull))


def _dispatch_scope(payload: dict) -> PreviewScope:
    if "inputs" not in payload or payload["inputs"] is None:
        return PreviewScope(report=True, configure=False, reason="workflow dispatch")
    inputs = payload["inputs"]
    if not isinstance(inputs, dict):
        raise ValueError("The workflow_dispatch inputs must be an object when supplied.")
    # The workflow event serializes boolean inputs as lowercase strings.
    flag = inputs.get("configure_railway", False)
    configure = flag is True or flag == "true"
    return PreviewScope(report=True, configure=configure, reason="workflow dispatch")


def build_preview_scope(
    event_name: str, payload: object, repository: str, repo: Path
) -> PreviewScope:
    if not isinstance(event_name, str) or not event_name:
        raise ValueError("The preview event name must be a non-empty string.")
    if not isinstance(payload, dict):
        raise ValueError("The preview event payload must be a JSON object before planning.")
    if event_name == "repository_dispatch":
        return PreviewScope(report=True, configure=False, reason="repository dispatch")
    if event_name == "workflow_dispatch":
        return _dispatch_scope(payload)
    if event_name == "pull_request_target":
        return _pull_request_scope(payload, repository, repo)
    return PreviewScope(report=False, configure=False, reason="ineligible")


def _write_output(path: Path, scope: PreviewScope) -> None:
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"report={str(scope.report).lower()}\n")
        handle.write(f"configure={str(scope.configure).lower()}\n")


def main() -> int:
    env = os.environ
    try:
        output = Path(env["GITHUB_OUTPUT"])
        payload = json.loads(Path(env["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
        scope = build_preview_scope(
            env["GITHUB_EVENT_NAME"], payload, env["GITHUB_REPOSITORY"], Path.cwd()
        )
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        subprocess.CalledProcessError,
    ) as error:
        print(
            f"Could not plan Furatena preview scope for {env.get('GITHUB_EVENT_NAME')!r}: {error}",
            file=sys.stderr,
        )
        return 1
    _write_output(output, scope)
    print(f"Preview decision: {scope.reason}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
