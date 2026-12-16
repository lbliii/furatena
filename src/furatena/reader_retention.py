"""Private, bounded SQLite retention for native reader audit events."""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sqlite3
import sys
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import closing, contextmanager, suppress
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from furatena.catalog.audit_store import normalize_audit_event
from furatena.reader_audit import ReaderAuditSink, check_audit_file

_APP_ID = 0x46555241
_DEFAULT_DAYS = 90
_DEFAULT_EVENTS = 100_000
_MAX_QUERY = 1000
_FIELDS = frozenset(
    {
        "schema_version",
        "event_type",
        "event_id",
        "timestamp",
        "correlation_id",
        "tenant",
        "site",
        "actor",
        "action",
        "target",
        "outcome",
        "status",
        "reason",
        "method",
        "document_ref",
        "session_effects",
        "account_id",
    }
)


class RetentionError(RuntimeError):
    """An operator-safe diagnostic for a failed store or maintenance operation."""


def _private_path(path: Path, *, create_parent: bool) -> Path:
    path = path.expanduser().absolute()
    if path.parent.is_symlink() or any(
        (parent / marker).exists()
        for parent in path.resolve().parents
        for marker in ("reader-manifest.json", "export.manifest.json", "freeze.manifest.json")
    ):
        raise RetentionError("Keep the audit database and exports outside all served directories.")
    if create_parent:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.parent.stat()
    if info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise RetentionError("Use an owner-only directory for audit databases and private exports.")
    check_audit_file(path)
    return path.resolve()


def _positive(value: int) -> int:
    if type(value) is not int or not 1 <= value <= 2_147_483_647:
        raise RetentionError("Choose a positive whole number for each audit retention limit.")
    return value


def _notice(message: str) -> None:
    # The primary commit has succeeded even if both output streams are closed.
    with suppress(Exception):
        print(message, file=sys.stderr, flush=True)


def _encode(event: Mapping[str, Any], now: float) -> tuple[dict[str, Any], str]:
    # Retain the native schema only. Never persist arbitrary extras from a sink caller.
    record = normalize_audit_event(event, clock=lambda: now)
    if (
        record.keys() - _FIELDS
        or record["event_type"] != "furatena.reader.audit"
        or record["site"] is not None
        or record["tenant"] is not None
        or record["correlation_id"] != record["event_id"]
        or not re.fullmatch("[a-f0-9]{32}", record["event_id"])
        or not re.fullmatch(
            r"(?:agent|anonymous|shared|operator|reader:[a-z0-9][a-z0-9._-]{0,63})", record["actor"]
        )
        or not re.fullmatch(
            r"reader\.(?:login|logout|read|request|account\.(?:add|rotate|revoke|set-teams|other))",
            record["action"],
        )
        or record["target"]
        not in {
            "html",
            "markdown",
            "text",
            "catalog",
            "search",
            "fulltext",
            "identity",
            "asset",
            "session",
            "other",
            "account",
        }
        or record["outcome"] not in {"allow", "deny", "error"}
        or type(record.get("status")) is not int
        or not re.fullmatch("[a-z_]{1,32}", record["reason"])
        or record.get("method", "OTHER") not in {"GET", "HEAD", "POST", "OTHER"}
        or (
            "account_id" in record
            and not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", record["account_id"])
        )
        or (
            "document_ref" in record
            and (
                record["status"] != 200 or not re.fullmatch("[a-f0-9]{32}", record["document_ref"])
            )
        )
    ):
        raise RetentionError(
            "Only normalized native reader events can enter the retained audit log."
        )
    for effect in record.get("session_effects", []):
        if (
            set(effect) != {"actor", "reason"}
            or not re.fullmatch(r"(?:shared|reader:[a-z0-9][a-z0-9._-]{0,63})", effect["actor"])
            or not re.fullmatch("[a-z_]{1,32}", effect["reason"])
        ):
            raise RetentionError("Only native reader session effects can enter the audit log.")
    payload = json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False)
    if len(payload) > 16384:
        raise RetentionError("This reader event exceeds the supported audit record size.")
    return record, payload


class SQLiteReaderAuditStore:
    """Commit reader events to local disk before optionally mirroring them to a stream."""

    def __init__(
        self,
        path: str | Path,
        *,
        retention_days: int | None = None,
        max_events: int | None = None,
        mirror: ReaderAuditSink | None = None,
        clock: Callable[[], float] = time.time,
        create: bool = True,
    ) -> None:
        self._clock = clock
        self._mirror = mirror
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._worker: threading.Thread | None = None
        self.mirror_failures = 0
        self.maintenance_failures = 0
        if retention_days is not None:
            _positive(retention_days)
        if max_events is not None:
            _positive(max_events)
        try:
            self.path = _private_path(Path(path), create_parent=create)
            new = create and not self.path.exists()
            if new:
                os.close(os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
            info = self.path.stat()
            self._identity = (info.st_dev, info.st_ino)
            with self._transaction() as db:
                if new:
                    db.execute(f"PRAGMA application_id={_APP_ID}")
                    db.execute("PRAGMA user_version=1")
                    db.execute(
                        "CREATE TABLE policy (id INTEGER PRIMARY KEY CHECK(id=1),days INTEGER NOT NULL,cap INTEGER NOT NULL)"
                    )
                    db.execute(
                        "INSERT INTO policy VALUES (1,?,?)",
                        (retention_days or _DEFAULT_DAYS, max_events or _DEFAULT_EVENTS),
                    )
                    db.execute(
                        "CREATE TABLE events (seq INTEGER PRIMARY KEY AUTOINCREMENT,received REAL NOT NULL,event_id TEXT UNIQUE NOT NULL,stamp REAL NOT NULL,actor TEXT NOT NULL,outcome TEXT NOT NULL,payload TEXT NOT NULL)"
                    )
                    db.execute("CREATE INDEX expiry ON events(received)")
                if (
                    db.execute("PRAGMA application_id").fetchone()[0] != _APP_ID
                    or db.execute("PRAGMA user_version").fetchone()[0] != 1
                ):
                    raise RetentionError(
                        "Open a supported Furatena reader audit database for this operation."
                    )
                days, cap = db.execute("SELECT days,cap FROM policy WHERE id=1").fetchone()
                self.retention_days = _positive(days)
                self.max_events = _positive(cap)
                if retention_days not in (None, days) or max_events not in (None, cap):
                    raise RetentionError(
                        "The requested limits conflict with the persisted audit retention policy."
                    )
                if create:
                    self._expire(db, self._now())
        except OSError, ValueError, TypeError, sqlite3.Error:
            raise RetentionError(
                "Check ownership and permissions for the private reader audit database."
            ) from None

    def _now(self) -> float:
        now = float(self._clock())
        if not math.isfinite(now) or now < 0:
            raise RetentionError("A valid clock is required to enforce reader audit retention.")
        return now

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        # Each operation owns its connection. SQLite serializes the worker with CLI jobs.
        with self._lock:
            if self._stop.is_set():
                raise RetentionError("The reader audit database is closed for this worker.")
            try:
                info = self.path.lstat()
                if (
                    (info.st_dev, info.st_ino) != self._identity
                    or info.st_nlink != 1
                    or info.st_uid != os.geteuid()
                    or info.st_mode & 0o077
                    or self.path.parent.stat().st_mode & 0o077
                ):
                    raise RetentionError(
                        "Audit storage changed identity or lost its private permissions."
                    )
                with closing(
                    sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True, timeout=5)
                ) as db:
                    db.execute("PRAGMA trusted_schema=OFF")
                    db.execute("PRAGMA secure_delete=ON")
                    db.execute("PRAGMA synchronous=FULL")
                    db.execute("BEGIN IMMEDIATE")
                    with db:
                        yield db
            except OSError, sqlite3.Error:
                raise RetentionError(
                    "Could not complete the private reader audit database transaction."
                ) from None

    def _expire(self, db: sqlite3.Connection, now: float) -> int:
        return db.execute(
            "DELETE FROM events WHERE received<=?", (now - self.retention_days * 86400,)
        ).rowcount

    def append(self, event: Mapping[str, Any]) -> dict[str, Any]:
        """Persist exactly once per event ID, enforcing both limits in the same transaction."""
        with self._transaction() as db:
            now = self._now()
            try:
                record, payload = _encode(event, now)
            except ValueError, TypeError, KeyError, RecursionError:
                raise RetentionError(
                    "The audit sink accepts only normalized native reader decisions."
                ) from None
            self._expire(db, now)
            cursor = db.execute(
                "INSERT INTO events(received,event_id,stamp,actor,outcome,payload) VALUES (?,?,?,?,?,?)",
                (
                    now,
                    record["event_id"],
                    record["timestamp"],
                    record["actor"],
                    record["outcome"],
                    payload,
                ),
            )
            # Sequences are issued only on committed inserts. Expiry removes older rows.
            if cursor.lastrowid is not None and cursor.lastrowid > self.max_events:
                db.execute("DELETE FROM events WHERE seq<=?", (cursor.lastrowid - self.max_events,))
        if self._mirror is not None:
            try:
                self._mirror.append(record)
            except Exception:
                with self._lock:
                    self.mirror_failures += 1
                _notice("Reader audit mirror failed after the database commit.")
        return record

    def purge(self) -> int:
        """Remove events whose receipt time is outside the stored policy."""
        with self._transaction() as db:
            return self._expire(db, self._now())

    def status(self) -> dict[str, Any]:
        """Return a compact liveness and retention summary without event content."""
        with self._transaction() as db:
            self._expire(db, self._now())
            count = db.execute("SELECT count(*) FROM events").fetchone()[0]
            oldest = db.execute("SELECT stamp FROM events ORDER BY seq LIMIT 1").fetchone()
            newest = db.execute(
                "SELECT stamp,event_id FROM events ORDER BY seq DESC LIMIT 1"
            ).fetchone()
            return {
                "count": count,
                "retention_days": self.retention_days,
                "max_events": self.max_events,
                "oldest_timestamp": oldest[0] if oldest else None,
                "newest_timestamp": newest[0] if newest else None,
                "newest_event_id": newest[1] if newest else None,
            }

    def query(
        self,
        *,
        event_id: str | None = None,
        actor: str | None = None,
        outcome: str | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """Review a bounded set of recent records, newest first."""
        if _positive(limit) > _MAX_QUERY:
            raise RetentionError("Query at most 1000 audit records at a time.")
        filters = {"event_id": event_id, "actor": actor, "outcome": outcome}
        where = " AND ".join(name + "=?" for name, value in filters.items() if value is not None)
        sql = (
            "SELECT payload FROM events"
            + (" WHERE " + where if where else "")
            + " ORDER BY seq DESC LIMIT ?"
        )
        values = [v for v in filters.values() if v is not None]
        with self._transaction() as db:
            self._expire(db, self._now())
            return [json.loads(row[0]) for row in db.execute(sql, (*values, limit))]

    def write_export(self, path: Path) -> int:
        """Atomically publish a new owner-only JSONL export, oldest event first."""
        try:
            target = _private_path(Path(path), create_parent=False)
            if target.exists() or str(target).startswith(str(self.path) + "-"):
                raise RetentionError(
                    "Choose an unused export path separate from the reader audit database."
                )
            count = 0
            with NamedTemporaryFile(dir=target.parent) as tmp:
                with self._transaction() as db:
                    self._expire(db, self._now())
                    for (payload,) in db.execute("SELECT payload FROM events ORDER BY seq"):
                        tmp.write(payload.encode("utf-8") + b"\n")
                        count += 1
                tmp.flush()
                os.fsync(tmp.fileno())
                os.link(tmp.name, target)
            return count
        except OSError, ValueError:
            raise RetentionError(
                "Use a new owner-only output file in a private directory."
            ) from None

    def start_maintenance(self, interval_seconds: float = 3600) -> None:
        """Start one idle expiry loop in the serving worker, after any server fork."""
        if not math.isfinite(interval_seconds) or not 0 < interval_seconds <= 86400:
            raise RetentionError("Use a positive maintenance interval no longer than one day.")

        def run() -> None:
            while not self._stop.wait(interval_seconds):
                try:
                    self.purge()
                except Exception:
                    if not self._stop.is_set():
                        self.maintenance_failures += 1
                        _notice(
                            "Reader audit maintenance failed. Check private database availability."
                        )

        with self._lock:
            if self._stop.is_set() or self._worker is not None:
                raise RetentionError("Start audit maintenance once in an active serving worker.")
            self._worker = threading.Thread(target=run, name="reader-audit-expiry", daemon=True)
            self._worker.start()

    def close(self) -> None:
        """Stop idle retention and reject any subsequent writes."""
        with self._lock:
            self._stop.set()
            worker = self._worker
        if worker is not None:
            worker.join()

    def __enter__(self) -> SQLiteReaderAuditStore:
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()


def add_operator_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "operation", choices=["status", "query", "purge", "export"], help="Local audit operation"
    )
    parser.add_argument(
        "--audit-db", type=Path, required=True, help="Existing private SQLite reader audit database"
    )
    parser.add_argument("--event-id", help="Match one event ID for query")
    parser.add_argument("--actor", help="Match a trusted audit actor for query")
    parser.add_argument(
        "--outcome", choices=["allow", "deny", "error"], help="Match a decision outcome for query"
    )
    parser.add_argument("--limit", type=int, help="Maximum query rows (default 20, maximum 1000)")
    parser.add_argument("--output", type=Path, help="New JSON Lines file for export")
    parser.add_argument("--json", action="store_true", help="Print the structured operator result")


def operator_result(args: argparse.Namespace) -> dict[str, Any]:
    """Open existing storage only and never replace its policy with operator defaults."""
    if (args.operation == "export") != (args.output is not None):
        raise RetentionError("Specify a new output path only for an audit export.")
    if args.operation != "query" and any(
        v is not None for v in (args.event_id, args.actor, args.outcome, args.limit)
    ):
        raise RetentionError("Use audit record filters only with the query operation.")
    with SQLiteReaderAuditStore(args.audit_db, create=False) as store:
        if args.operation == "query":
            return {
                "events": store.query(
                    event_id=args.event_id,
                    actor=args.actor,
                    outcome=args.outcome,
                    limit=20 if args.limit is None else args.limit,
                )
            }
        if args.operation == "export":
            return {"exported": store.write_export(args.output)}
        if args.operation == "purge":
            return {"removed": store.purge()}
        return store.status()


def main() -> None:
    """Standard-library operator CLI for installations that only ship the WSGI reader."""
    parser = argparse.ArgumentParser(description=__doc__)
    add_operator_arguments(parser)
    args = parser.parse_args()
    try:
        data = operator_result(args)
    except RetentionError as exc:
        parser.exit(1, str(exc) + "\n")
    print(json.dumps({"ok": True, "data": data} if args.json else data, sort_keys=True))


if __name__ == "__main__":
    main()
