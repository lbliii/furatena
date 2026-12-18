"""Local TLS or trusted reverse-proxy host for a single protected reader export."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Any

from furatena.cli.commands._shared import (
    CommandCategory,
    CommandModule,
    _reader_audit_options,
    _reader_audit_sink,
)


def _run_reader(args: argparse.Namespace) -> None:
    import ssl
    from wsgiref.simple_server import WSGIRequestHandler, make_server

    from furatena.catalog.exceptions import CatalogConfigError
    from furatena.reader import ReaderError, create_app

    class Handler(WSGIRequestHandler):
        def get_environ(self):
            env = super().get_environ()
            if not args.trust_proxy:
                env["HTTPS"] = "on"
            return env

        def log_request(self, code="-", size="-"):
            # A private path or search query must not enter an access log.
            pass

    if (args.trust_proxy and args.keyfile) or (args.certfile and not args.keyfile):
        raise CatalogConfigError(
            "Supply both TLS files for direct HTTPS or use only --trust-proxy."
        )
    try:
        port = int(args.port if args.port is not None else os.getenv("PORT", "8000"))
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError as exc:
        raise CatalogConfigError("Choose an available reader port between 1 and 65535.") from exc
    try:
        team_snapshots = {}
        for spec in args.team_snapshot:
            names, sep, path = spec.partition("=")
            key = tuple(names.split(","))
            if not sep or not path or key in team_snapshots:
                raise ReaderError("Supply each team snapshot once using team,team=PATH syntax.")
            team_snapshots[key] = Path(path)
        audit_store = _reader_audit_sink(
            args,
            args.snapshot_root,
            args.accounts_file,
            args.certfile,
            args.keyfile,
            *team_snapshots.values(),
        )
        app = create_app(
            args.snapshot_root,
            origin=os.getenv("GUIDE_ORIGIN", ""),
            reader_hash=os.getenv("READER_HASH"),
            accounts_json=os.getenv("READER_ACCOUNTS_JSON"),
            accounts_file=args.accounts_file,
            team_snapshots=team_snapshots,
            agent_hash=os.getenv("AGENT_HASH", ""),
            trust_proxy=args.trust_proxy,
            session_seconds=args.session_seconds,
            audit_store=audit_store,
        )
    except ReaderError as exc:
        raise CatalogConfigError(str(exc)) from exc
    try:
        with make_server(args.host, port, app, handler_class=Handler) as server:
            if not args.trust_proxy:
                context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                context.load_cert_chain(args.certfile, args.keyfile)
                server.socket = context.wrap_socket(server.socket, server_side=True)
            if args.audit_db is not None:
                audit_store.start_maintenance()
            try:
                server.serve_forever()
            finally:
                if args.audit_db is not None:
                    audit_store.close()
    except OSError as exc:
        raise CatalogConfigError("Check the reader bind address, port and TLS files.") from exc


def configure(sub: Any) -> None:
    reader = sub.add_parser(
        "reader", help="Serve a protected export with browser and agent authentication"
    )
    reader.add_argument(
        "snapshot_root", type=Path, help="Directory containing reader-manifest.json"
    )
    reader.add_argument(
        "--accounts-file",
        type=Path,
        help="Reload a private reader account directory at each request",
    )
    reader.add_argument(
        "--team-snapshot",
        action="append",
        default=[],
        metavar="TEAMS=PATH",
        help="Exact comma-separated team set and protected root (repeatable)",
    )
    reader.add_argument("--host", default="127.0.0.1", help="Bind address for the local reader")
    reader.add_argument("--port", type=int, help="Listen port (default PORT or 8000)")
    reader.add_argument(
        "--session-seconds",
        type=int,
        default=28800,
        help="Fixed browser session lifetime in seconds",
    )
    mode = reader.add_mutually_exclusive_group(required=True)
    mode.add_argument("--certfile", type=Path, help="TLS certificate chain for direct HTTPS")
    mode.add_argument(
        "--trust-proxy",
        action="store_true",
        help="Require a trusted TLS terminator that overwrites X-Forwarded-Proto",
    )
    reader.add_argument("--keyfile", type=Path, help="Private TLS key for direct HTTPS")
    _reader_audit_options(reader)
    reader.set_defaults(handler=_run_reader)


COMMAND = CommandModule("reader", configure, CommandCategory.OPERATE)
