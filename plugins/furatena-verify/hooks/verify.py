"""Run the installed Furatena checker from a trusted, opted-in docs project."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

CONFIG = ".furatena-verify.json"
TRUST_ROOT_ENV = "FURATENA_VERIFY_TRUST_ROOT"
CONFIG_LIMIT = 16_384
DIAGNOSTIC_LIMIT = 3_000
CHECK_TIMEOUT = 40


class CheckError(Exception):
    pass


def find_config(cwd: Path) -> Path | None:
    # Stop at the nearest repo, including a .git file for linked worktrees.
    root = next((p for p in (cwd, *cwd.parents) if (p / ".git").exists()), cwd)
    for parent in (cwd, *cwd.parents):
        candidate = parent / CONFIG
        if candidate.exists() or candidate.is_symlink():
            return candidate
        if parent == root:
            break
    return None


def read_config(path: Path) -> tuple[Path, bool]:
    if path.is_symlink() or not path.is_file():
        raise CheckError(f"{CONFIG} must be a regular file, not a symlink.")
    with path.open("rb") as handle:
        raw = handle.read(CONFIG_LIMIT + 1)
    if len(raw) > CONFIG_LIMIT:
        raise CheckError(f"{CONFIG} exceeds {CONFIG_LIMIT} bytes.")
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise CheckError(f"Invalid {CONFIG}: {exc}") from exc
    if (
        not isinstance(data, dict)
        or "app_root" not in data
        or data.keys() - {"app_root", "agent_contracts"}
        or not isinstance(data.get("agent_contracts", False), bool)
    ):
        raise CheckError(
            f"{CONFIG} requires app_root and accepts optional boolean agent_contracts."
        )
    value = data["app_root"]
    if not isinstance(value, str) or not value or "\x00" in value:
        raise CheckError("app_root must be a nonempty project-relative directory.")
    relative = Path(value)
    if relative.is_absolute() or ".." in relative.parts:
        raise CheckError("app_root must stay within the configured project.")
    app = (path.parent / relative).resolve()
    if not app.is_relative_to(path.parent):
        raise CheckError("app_root resolves outside the configured project.")
    docs = app / "docs.yaml"
    if not docs.is_file() or docs.is_symlink():
        raise CheckError("app_root must contain a regular docs.yaml.")
    return app, data.get("agent_contracts", False)


def verify(config: Path) -> str:
    app, agent = read_config(config)
    search = os.pathsep.join(p for p in os.get_exec_path() if Path(p).is_absolute())
    fura = shutil.which("fura", path=search)
    if fura is None:
        raise CheckError("fura was not found on PATH. Install Furatena in the client environment.")
    args = [fura, "--app-root", str(app), "check", "--content-only", "--warnings-as-errors"]
    if agent:
        args.append("--agent")
    with tempfile.TemporaryFile() as output:
        try:
            result = subprocess.run(
                args,
                cwd=config.parent,
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
                timeout=CHECK_TIMEOUT,
                check=False,
                env={
                    key: value
                    for key, value in os.environ.items()
                    if key != "PYTHONPATH" and key != "PYTHONHOME"
                },
            )
        except subprocess.TimeoutExpired as exc:
            raise CheckError(f"fura check timed out after {CHECK_TIMEOUT}s.") from exc
        if result.returncode:
            output.seek(max(0, output.tell() - DIAGNOSTIC_LIMIT))
            diagnostic = output.read(DIAGNOSTIC_LIMIT).decode(errors="replace").strip()
            raise CheckError(f"fura check failed (exit {result.returncode}).\n{diagnostic}")
    return (
        "Furatena content and agent contract checks passed."
        if agent
        else "Furatena content checks passed."
    )


def hook() -> int:
    try:
        payload = json.load(sys.stdin)
        if (
            not isinstance(payload, dict)
            or payload.get("hook_event_name") != "Stop"
            or not isinstance(payload.get("cwd"), str)
            or not isinstance(payload.get("stop_hook_active"), bool)
        ):
            return 0
        cwd = Path(payload["cwd"])
        if not cwd.is_absolute() or not cwd.is_dir():
            return 0
        cwd = cwd.resolve()
    except ValueError, OSError, RuntimeError:
        return 0
    # A tracked project file is not consent to run a hook on a new checkout.
    try:
        trusted = Path(os.environ.get(TRUST_ROOT_ENV, ""))
        if not trusted.is_absolute() or not trusted.is_dir():
            return 0
        config = find_config(cwd)
        if config is not None and config.parent == trusted.resolve():
            verify(config)
    except (CheckError, OSError, ValueError, RuntimeError) as exc:
        note = str(exc)[:DIAGNOSTIC_LIMIT]
        if payload["stop_hook_active"]:
            print(
                json.dumps(
                    {"systemMessage": f"Furatena still did not pass after one retry. {note}"}
                )
            )
            return 0
        print(
            f"Furatena verification did not pass. Fix or report this check.\n{note}",
            file=sys.stderr,
        )
        return 2
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hook", action="store_true", help="Read a Stop event from stdin.")
    parser.add_argument(
        "--root", type=Path, default=Path.cwd(), help="Start directory for a manual check."
    )
    args = parser.parse_args()
    if args.hook:
        return hook()
    try:
        if not args.root.is_dir():
            raise CheckError("--root must name an existing directory.")
        config = find_config(args.root.resolve())
        if config is None:
            raise CheckError(f"No {CONFIG} found. Opt in a docs project first.")
        print(verify(config))
    except (CheckError, OSError, ValueError, RuntimeError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
