"""Local administration of the protected reader account directory."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from furatena.cli.commands._shared import (
    CommandCategory,
    CommandModule,
    _reader_audit_options,
    _reader_audit_sink,
)
from furatena.cli.contracts import CommandResult


def _run(args: argparse.Namespace) -> CommandResult | None:
    from furatena.catalog.exceptions import CatalogConfigError
    from furatena.reader_accounts import AccountError, update_account

    try:
        update_account(
            args.action,
            args.account_id,
            accounts_file=args.accounts_file,
            key_file=args.key_file,
            expires_at=args.expires_at,
            teams=tuple(args.team),
            clear_teams=args.clear_teams,
            audit_store=_reader_audit_sink(args, args.accounts_file, args.key_file),
        )
    except AccountError as exc:
        raise CatalogConfigError(str(exc)) from exc
    if args.audit_stdout:
        return None
    return CommandResult(
        command="reader-account", ok=True, summary="Updated the reader account directory."
    )


def configure(sub: Any) -> None:
    parser = sub.add_parser("reader-account", help="Manage individual reader credentials locally")
    parser.add_argument(
        "action", choices=["add", "rotate", "revoke", "set-teams"], help="Account operation"
    )
    parser.add_argument("account_id", help="Unique lowercase reader ID")
    parser.add_argument(
        "--accounts-file", type=Path, required=True, help="Private JSON account directory"
    )
    parser.add_argument("--key-file", type=Path, help="New owner-only key file for add or rotate")
    parser.add_argument("--expires-at", help="UTC expiration in YYYY-MM-DDTHH:MM:SSZ format")
    parser.add_argument(
        "--team", action="append", default=[], help="Reader team for add or set-teams (repeatable)"
    )
    parser.add_argument(
        "--clear-teams", action="store_true", help="Remove all memberships with set-teams"
    )
    _reader_audit_options(parser)
    parser.set_defaults(handler=_run)


COMMAND = CommandModule("reader-account", configure, CommandCategory.OPERATE)
