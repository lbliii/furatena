"""Operator-only CLI for retained reader decisions."""

from __future__ import annotations

import argparse
import json
from typing import Any

from furatena.cli.commands._shared import CommandCategory, CommandModule
from furatena.cli.contracts import CommandResult


def _run(args: argparse.Namespace) -> CommandResult:
    from furatena.catalog.exceptions import CatalogConfigError
    from furatena.reader_retention import RetentionError, operator_result

    try:
        data = operator_result(args)
    except RetentionError as exc:
        raise CatalogConfigError(str(exc)) from exc
    return CommandResult(
        command="reader-audit",
        ok=True,
        summary="Completed the requested local reader audit operation.",
        data=data,
        terminal_lines=(json.dumps(data, sort_keys=True),),
    )


def configure(sub: Any) -> None:
    from furatena.reader_retention import add_operator_arguments

    parser = sub.add_parser(
        "reader-audit", help="Review or expire private reader audit records locally"
    )
    add_operator_arguments(parser)
    parser.set_defaults(handler=_run)


COMMAND = CommandModule("reader-audit", configure, CommandCategory.OPERATE)
