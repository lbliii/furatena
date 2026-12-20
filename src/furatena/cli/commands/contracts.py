"""Discover and verify documentation contracts."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from furatena.cli.commands._shared import CommandCategory, CommandModule
from furatena.cli.contracts import CommandResult, Diagnostic, ExitCode, command_name


def _run(args: argparse.Namespace) -> CommandResult:
    from furatena.catalog.docs_contracts import check_documentation_contracts

    name = command_name(args)
    try:
        report = check_documentation_contracts(
            args.paths,
            packages=tuple(args.probe),
            python=args.python or sys.executable,
            timeout=args.timeout,
            run=args.run,
            strict=args.strict,
        )
    except (OSError, ValueError) as error:
        return CommandResult(
            name,
            False,
            ExitCode.CONFIG_ERROR,
            str(error),
            diagnostics=(Diagnostic("error", str(error), rule_id="fura.contracts.input"),),
        )
    summary = report["summary"]
    title = (
        f"Markdown files {summary['files']}, Python fences {summary['python_fences']}, "
        f"executable examples {summary['examples']}. "
        f"{summary['passed']} checks passed, {summary['failed']} failed, "
        f"{summary['blocked']} blocked, {summary['pending']} pending."
    )
    diagnostics = []
    lines = [title]
    pending = []
    for item in report["contracts"]:
        status = item["status"]
        if status in {"failed", "blocked"} or (status == "pending" and args.strict):
            diagnostics.append(
                Diagnostic(
                    "error",
                    item["subject"] + " — " + item["reason"],
                    rule_id="fura.contracts." + item["kind"],
                    source_path=item["path"] or None,
                    line=item["line"] or None,
                )
            )
        if status != "passed":
            location = f"{item['path']}:{item['line']} " if item["path"] else ""
            target = pending if status == "pending" else lines
            target.append(f"{location}{status} {item['subject']} — {item['reason']}")
    lines.extend(pending[:5])
    if len(pending) > 5:
        lines.append("Use --json for all pending checks.")
    ok = report["ok"]
    return CommandResult(
        name,
        ok,
        ExitCode.SUCCESS if ok else ExitCode.VALIDATION_ERROR,
        title,
        tuple(diagnostics),
        data=report,
        terminal_lines=tuple(lines),
    )


def configure(sub: Any) -> None:
    parser = sub.add_parser(
        "contracts", help="Discover documentation contracts and verify reviewed examples"
    )
    parser.add_argument("paths", type=Path, nargs="+", help="Local Markdown files or directories")
    parser.add_argument(
        "--probe",
        action="append",
        default=[],
        metavar="PACKAGE",
        help="Import a trusted installed package and documented submodules (repeatable)",
    )
    parser.add_argument(
        "--run",
        action="store_true",
        help="Execute eligible Python examples in trusted files only. Not sandboxed.",
    )
    parser.add_argument("--python", default=None, help="Path to the Python executable under test")
    parser.add_argument(
        "--timeout", type=float, default=10.0, help="Seconds per example or import batch"
    )
    parser.add_argument(
        "--strict", action="store_true", help="Also fail on pending checks or no contracts"
    )
    parser.add_argument("--json", action="store_true", help="Emit the standard command result JSON")
    parser.set_defaults(handler=_run)


COMMAND = CommandModule("contracts", configure, CommandCategory.CHECK)
