"""Resolve an opaque access reference against one trusted reader edition."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from furatena.cli.commands._shared import CommandCategory, CommandModule
from furatena.cli.contracts import CommandResult


def _run(args: argparse.Namespace) -> CommandResult:
    from furatena.catalog.exceptions import CatalogConfigError
    from furatena.reader_audit import resolve_document_reference

    try:
        route = resolve_document_reference(args.snapshot_root, args.reference)
    except ValueError as exc:
        raise CatalogConfigError(str(exc)) from exc
    return CommandResult(
        command="reader-audit-ref",
        ok=True,
        summary=route,
        data={"url": route, "document_ref": args.reference},
    )


def configure(sub: Any) -> None:
    parser = sub.add_parser(
        "reader-audit-ref", help="Resolve a document reference against a trusted reader manifest"
    )
    parser.add_argument(
        "snapshot_root", type=Path, help="Protected edition containing reader-manifest.json"
    )
    parser.add_argument("reference", help="Opaque document reference from a reader audit event")
    parser.add_argument("--json", action="store_true", help="Print the structured result")
    parser.set_defaults(handler=_run)


COMMAND = CommandModule("reader-audit-ref", configure, CommandCategory.OPERATE)
