"""Shared parser-to-runner contract and CLI environment helpers."""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from furatena.catalog.exceptions import CatalogConfigError
from furatena.cli.contracts import (
    CommandResult,
    ExitCode,
    command_result_from_catalog_error,
)


class CommandCategory(StrEnum):
    """Display groups for top-level fura --help, in display order."""

    START = "Start"
    BUILD = "Build and publish"
    CHECK = "Check"
    AUTHOR = "Author"
    AGENTS = "Agents and integrations"
    OPERATE = "Operate"


@dataclass(frozen=True, slots=True)
class CommandModule:
    """One command owns parser registration, help category, and execution dispatch."""

    name: str
    configure: Callable[[Any], None]
    category: CommandCategory


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[4]


def _default_app_root() -> Path:
    cwd = Path.cwd()
    if (cwd / "docs.yaml").is_file():
        return cwd
    if (cwd / "app" / "docs.yaml").is_file():
        return cwd / "app"
    repo_app = _repo_root() / "app"
    if (repo_app / "docs.yaml").is_file():
        return repo_app
    return cwd


def _app_root(args: argparse.Namespace | None = None) -> Path:
    raw = getattr(args, "app_root", None) if args is not None else None
    raw = raw or os.environ.get("FURA_APP_ROOT")
    return Path(raw).expanduser().resolve() if raw else _default_app_root().resolve()


def _docs_yaml(args: argparse.Namespace | None = None) -> Path:
    raw = getattr(args, "config", None) if args is not None else None
    app_root = _app_root(args)
    path = Path(raw).expanduser().resolve() if raw else app_root / "docs.yaml"
    if raw and path.parent != app_root:
        raise CatalogConfigError(
            "--config must name docs.yaml directly beneath --app-root/FURA_APP_ROOT; "
            f"received app root {app_root} and config {path}.",
            path=path,
            operation="resolve application roots",
        )
    return path


def command_result_from_presentation_error(args: Any, exc: Exception) -> CommandResult:
    """Report a theme or presentation selection failure as a docs.yaml config error."""
    try:
        docs_yaml: Path | None = _docs_yaml(args)
    except CatalogConfigError:
        docs_yaml = None
    where = f"{docs_yaml}: " if docs_yaml is not None else ""
    error = CatalogConfigError(
        f"{where}invalid theme or presentation setting: {exc}",
        path=docs_yaml,
        operation="load docs.yaml",
    )
    return command_result_from_catalog_error(str(args.command), error)


def _repo_for_app(app_root: Path) -> Path:
    return app_root.parent if app_root.name == "app" else app_root


def _autodoc_config(args: argparse.Namespace | None, repo_root: Path) -> Path | None:
    raw = getattr(args, "autodoc_config", None) if args is not None else None
    path = Path(raw).expanduser().resolve() if raw else repo_root / "config" / "autodoc.yaml"
    return path if path.is_file() else None


def _ensure_pythonpath() -> None:
    repo = _repo_root()
    src = str(repo / "src")
    app = str(_default_app_root())
    existing = os.environ.get("PYTHONPATH", "")
    parts = [part for part in (src, app, existing) if part]
    os.environ["PYTHONPATH"] = os.pathsep.join(parts)


def _json_output(args: argparse.Namespace) -> bool:
    return bool(getattr(args, "json", False))


def _finish_result(
    result: CommandResult, *, json_output: bool, diagnostics_stderr: bool = False
) -> None:
    if json_output:
        result.write_json()
    else:
        for line in result.terminal_lines or (result.summary,):
            print(line, file=sys.stderr if diagnostics_stderr else None)
    if result.exit_code:
        raise SystemExit(int(result.exit_code))


def _coerce_exit_code(code: object) -> int:
    if code is None:
        return 0
    if isinstance(code, int):
        return code
    return int(ExitCode.INTERNAL_ERROR)


def _reader_audit_options(parser: argparse.ArgumentParser) -> None:
    audit = parser.add_mutually_exclusive_group()
    audit.add_argument(
        "--audit-file", type=Path, help="Append reader decisions to a private JSON Lines file"
    )
    audit.add_argument(
        "--audit-db", type=Path, help="Retain reader events in a private SQLite database"
    )
    parser.add_argument(
        "--audit-retention-days",
        type=int,
        help="Database retention window in days (new default 90)",
    )
    parser.add_argument(
        "--audit-max-events", type=int, help="Most recent events to retain (new default 100000)"
    )
    parser.add_argument(
        "--audit-stdout", action="store_true", help="Write reader audit JSON Lines to stdout"
    )


def _reader_audit_sink(args: argparse.Namespace, *private: Path | None) -> Any:
    from furatena.catalog.audit_store import JsonLinesAuditStore
    from furatena.reader_audit import JsonLinesAuditStream, check_audit_file
    from furatena.reader_retention import RetentionError, SQLiteReaderAuditStore

    if not args.audit_db and (
        args.audit_retention_days is not None or args.audit_max_events is not None
    ):
        raise CatalogConfigError("Set audit retention limits only with a private audit database.")
    if args.audit_stdout and args.audit_file:
        raise CatalogConfigError("Use the stdout mirror with a database or by itself.")
    stream = JsonLinesAuditStream(sys.stdout) if args.audit_stdout else None
    try:
        if args.audit_db is not None:
            check_audit_file(args.audit_db, *private)
            return SQLiteReaderAuditStore(
                args.audit_db,
                retention_days=args.audit_retention_days,
                max_events=args.audit_max_events,
                mirror=stream,
            )
        if args.audit_file is None:
            return stream
        check_audit_file(args.audit_file, *private)
        return JsonLinesAuditStore(args.audit_file)
    except RetentionError as exc:
        raise CatalogConfigError(str(exc)) from exc
    except OSError, ValueError:
        raise CatalogConfigError(
            "Use a separate private audit file outside snapshots and credentials."
        ) from None
