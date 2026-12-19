#!/usr/bin/env python3
"""Record, locate, and retrieve the tested Python distributions by exact commit."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

WORKFLOW = "python-qualify.yml"
RECEIPT = "receipt.json"
MINIMUM_RETENTION = timedelta(minutes=30)


class QualificationError(ValueError):
    """No eligible release bytes are available."""


def _gh(*arguments: str) -> str:
    return subprocess.run(["gh", *arguments], check=True, capture_output=True, text=True).stdout


def _api(route: str, **query: str) -> dict[str, Any]:
    arguments = [part for key, value in query.items() for part in ("-f", f"{key}={value}")]
    return json.loads(_gh("api", "--method", "GET", route, *arguments))


def _positive_id(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def eligible_runs(
    runs: list[dict[str, Any]], *, repo: str, commit: str, workflow_id: int
) -> list[dict[str, Any]]:
    return sorted(
        (
            run
            for run in runs
            if run.get("head_sha") == commit
            and run.get("head_branch") == "main"
            and run.get("repository", {}).get("full_name") == repo
            and (run.get("head_repository") or {}).get("full_name") == repo
            and run.get("workflow_id") == workflow_id
            and run.get("event") in {"push", "workflow_dispatch"}
            and run.get("status") == "completed"
            and run.get("conclusion") == "success"
            and _positive_id(run.get("id"))
            and _positive_id(run.get("run_attempt"))
        ),
        key=lambda run: run["id"],
        reverse=True,
    )


def artifact_name(run_id: int, attempt: int) -> str:
    return f"qualified-python-dist-{run_id}-{attempt}"


def _retained(artifact: dict[str, Any], name: str, *, now: datetime) -> bool:
    expiry = artifact.get("expires_at")
    if (
        artifact.get("name") != name
        or artifact.get("expired") is not False
        or not isinstance(expiry, str)
    ):
        return False
    try:
        expires_at = datetime.fromisoformat(expiry)
    except ValueError:
        return False
    return expires_at.tzinfo is not None and expires_at >= now + MINIMUM_RETENTION


def locate(repo: str, commit: str) -> tuple[int, int]:
    if re.fullmatch(r"[0-9a-f]{40}", commit) is None:
        raise QualificationError("qualification requires a full lowercase source commit SHA")
    workflow = _api(f"repos/{repo}/actions/workflows/{WORKFLOW}")
    if workflow.get("path") != f".github/workflows/{WORKFLOW}" or not _positive_id(
        workflow.get("id")
    ):
        raise QualificationError("could not establish the repository's qualification workflow")
    workflow_id = workflow["id"]
    runs = _api(
        f"repos/{repo}/actions/workflows/{workflow_id}/runs",
        branch="main",
        head_sha=commit,
        status="success",
        per_page="100",
    )
    for run in eligible_runs(
        runs["workflow_runs"], repo=repo, commit=commit, workflow_id=workflow_id
    ):
        run_id, attempt = run["id"], run["run_attempt"]
        name = artifact_name(run_id, attempt)
        artifacts = _api(f"repos/{repo}/actions/runs/{run_id}/artifacts", name=name)
        now = datetime.now(UTC)
        matches = [
            artifact for artifact in artifacts["artifacts"] if _retained(artifact, name, now=now)
        ]
        if len(matches) == 1:
            return run_id, attempt
    raise QualificationError(
        f"{commit} has no successful exact-main {WORKFLOW} run with at least 30 minutes of artifact retention; "
        "qualify that commit on main before publishing"
    )


def _files(directory: Path, version: str) -> dict[str, str]:
    paths = sorted(directory.iterdir())
    wheel = re.compile(rf"furatena-{re.escape(version)}-[A-Za-z0-9_.-]+\.whl")
    if len(paths) != 2 or any(not path.is_file() or path.is_symlink() for path in paths):
        raise QualificationError("expected exactly one regular wheel and one regular sdist")
    names = [path.name for path in paths]
    if (
        not any(wheel.fullmatch(name) for name in names)
        or f"furatena-{version}.tar.gz" not in names
    ):
        raise QualificationError(f"distributions do not match Furatena {version}: {names}")
    digests = {}
    for path in paths:
        with path.open("rb") as stream:
            digests[path.name] = hashlib.file_digest(stream, "sha256").hexdigest()
    return digests


def receipt(
    bundle: Path, *, repo: str, commit: str, version: str, run_id: int, attempt: int
) -> dict[str, Any]:
    return {
        "repository": repo,
        "commit": commit,
        "version": version,
        "run_id": run_id,
        "attempt": attempt,
        "sha256": _files(bundle / "dist", version),
    }


def verify(
    bundle: Path, *, repo: str, commit: str, version: str, run_id: int, attempt: int
) -> None:
    if sorted(path.name for path in bundle.iterdir()) != ["dist", RECEIPT]:
        raise QualificationError("unexpected entries in the qualified bundle")
    if (bundle / RECEIPT).is_symlink() or (bundle / "dist").is_symlink():
        raise QualificationError("qualified bundle contains a symlink")
    actual = json.loads((bundle / RECEIPT).read_text(encoding="utf-8"))
    expected = receipt(
        bundle, repo=repo, commit=commit, version=version, run_id=run_id, attempt=attempt
    )
    if actual != expected:
        raise QualificationError("qualified distribution identity or file digest mismatch")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("record", "locate", "retrieve"):
        args = sub.add_parser(command)
        args.add_argument("--repo", required=True)
        args.add_argument("--commit", required=True)
        if command != "locate":
            args.add_argument("--version", required=True)
            args.add_argument("--bundle", type=Path, required=True)
        if command == "record":
            args.add_argument("--run-id", type=int, required=True)
            args.add_argument("--attempt", type=int, required=True)
    args = parser.parse_args()
    try:
        identity = {"repo": args.repo, "commit": args.commit}
        if args.command == "record":
            record = receipt(
                args.bundle,
                **identity,
                version=args.version,
                run_id=args.run_id,
                attempt=args.attempt,
            )
            (args.bundle / RECEIPT).write_text(
                json.dumps(record, indent=2) + "\n", encoding="utf-8"
            )
            return 0
        run_id, attempt = locate(**identity)
        if args.command == "retrieve":
            if args.bundle.exists():
                raise QualificationError("bundle output directory must not already exist")
            _gh(
                "run",
                "download",
                str(run_id),
                "--repo",
                args.repo,
                "--name",
                artifact_name(run_id, attempt),
                "--dir",
                str(args.bundle),
            )
            verify(args.bundle, **identity, version=args.version, run_id=run_id, attempt=attempt)
        print(
            f"Qualified distributions: https://github.com/{args.repo}/actions/runs/{run_id} (attempt {attempt})"
        )
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        print(f"Qualification failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
