"""Fura CLI parser wiring and command dispatch."""

from __future__ import annotations

import argparse

from furatena.catalog.exceptions import CatalogError
from furatena.catalog.presentation_pack import PresentationPackError
from furatena.cli._help import GroupedHelpFormatter
from furatena.cli.commands import COMMANDS
from furatena.cli.commands._shared import _finish_result, _json_output
from furatena.cli.contracts import (
    CommandResult,
    command_result_from_catalog_error,
    command_result_from_presentation_error,
)

__all__ = ["main", "run_command"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fura",
        description="Fura — CLI for Furatena (hypermedia docs catalog)",
        formatter_class=GroupedHelpFormatter,
    )
    parser.add_argument(
        "--version", action="version", version=f"Furatena {__import__('furatena').__version__}"
    )
    parser.add_argument("--app-root", default=None, help="Furatena app root containing docs.yaml")
    parser.add_argument("--config", default=None, help="Path to docs.yaml")
    parser.add_argument("--autodoc-config", default=None, help="Path to autodoc.yaml")
    parser.set_defaults(cli_parser=parser)
    subparsers = parser.add_subparsers(
        dest="command", required=True, metavar="<command>", title="Commands"
    )
    for command in COMMANDS:
        command.configure(subparsers)
    return parser


def _invoke(argv: list[str] | None = None) -> tuple[argparse.Namespace, CommandResult | None]:
    args = build_parser().parse_args(argv)
    try:
        return args, args.handler(args)
    except CatalogError as exc:
        return args, command_result_from_catalog_error(str(args.command), exc)
    except (PresentationPackError, LookupError) as exc:
        return args, command_result_from_presentation_error(args, exc)


def run_command(argv: list[str]) -> CommandResult | None:
    """Run command logic in-process without terminal or JSON presentation."""
    return _invoke(argv)[1]


def main(argv: list[str] | None = None) -> None:
    args, result = _invoke(argv)
    if result is not None:
        _finish_result(
            result,
            json_output=_json_output(args),
            diagnostics_stderr=getattr(args, "audit_stdout", False),
        )


if __name__ == "__main__":
    main()
