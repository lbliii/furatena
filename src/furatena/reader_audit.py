"""Opt-in, structured reader decisions. Never pass request data to a sink."""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Mapping
from pathlib import Path
from threading import Lock
from typing import Any, Protocol, TextIO

from furatena.catalog.audit_store import JsonLinesAuditStore, normalize_audit_event
from furatena.catalog.reader_teams import matches_reader_audience, reader_teams


class ReaderAuditSink(Protocol):
    """Append-only subset of the existing catalog AuditStore contract."""

    def append(self, event: Mapping[str, Any]) -> dict[str, Any]: ...


class AuditUnavailable(RuntimeError):
    """A configured sink could not accept an access decision."""


class JsonLinesAuditStream:
    """Serialize one flushed JSON object per decision to an operator-owned stream."""

    def __init__(self, stream: TextIO) -> None:
        self._stream = stream
        self._lock = Lock()

    def append(self, event: Mapping[str, Any]) -> dict[str, Any]:
        record = normalize_audit_event(event)
        line = json.dumps(record, separators=(",", ":"), sort_keys=True) + "\n"
        with self._lock:
            if self._stream.write(line) != len(line):
                raise OSError("The audit stream did not accept the complete record.")
            self._stream.flush()
        return record


def check_audit_file(path: Path, *private: str | Path | None) -> None:
    """Keep audit records outside snapshots, credentials and other private inputs."""
    try:
        destination = path.expanduser().resolve()
        if (
            path.expanduser().is_symlink()
            or any(destination.is_relative_to(Path(p).resolve()) for p in private if p is not None)
            or (
                destination.exists()
                and (
                    not destination.is_file()
                    or destination.stat().st_nlink != 1
                    or destination.stat().st_mode & 0o077
                )
            )
        ):
            raise ValueError("Choose a separate private audit file outside the served snapshot.")
    except OSError:
        raise ValueError("Choose a writable private audit file outside the snapshot.") from None


def validate_sink(sink: ReaderAuditSink | None, *private: str | Path | None) -> None:
    if isinstance(sink, JsonLinesAuditStore):
        check_audit_file(sink.path, *private)
    elif sink is not None and not callable(getattr(sink, "append", None)):
        raise ValueError("Configure an audit sink with an append method.")


def document_reference(route: str, teams: tuple[str, ...]) -> str:
    """Opaque route identifier scoped to the exact edition, stable across restarts."""
    identity = json.dumps(["furatena.reader.document.v1", teams, route], separators=(",", ":"))
    return uuid.uuid5(uuid.NAMESPACE_URL, identity).hex


def resolve_document_reference(snapshot_root: str | Path, reference: str) -> str:
    """Resolve a reference against an operator-provided trusted manifest locally."""
    try:
        root = Path(snapshot_root)
        marker = root / "reader-manifest.json"
        if (
            not re.fullmatch("[a-f0-9]{32}", reference)
            or root.is_symlink()
            or marker.is_symlink()
            or not marker.is_file()
        ):
            raise ValueError
        data = json.loads(marker.read_bytes())
        teams = reader_teams(data.get("teams", []))
        if not matches_reader_audience(data, teams):
            raise ValueError
        matches = [
            page["url"]
            for page in data["pages"]
            if document_reference(page["url"], teams) == reference
        ]
        if len(matches) == 1 and matches[0].startswith("/") and matches[0].isprintable():
            return matches[0]
    except OSError, TypeError, ValueError, KeyError, AttributeError, RecursionError:
        pass
    raise ValueError("No matching reader document in the supplied trusted manifest.")


def reader_actor(account_id: str) -> str:
    return f"reader:{account_id}" if account_id else "shared"


def resource_type(path: str) -> str:
    known = {
        "/catalog.json": "catalog",
        "/search.json": "search",
        "/fulltext.json": "fulltext",
        "/me.json": "identity",
        "/session": "session",
        "/logout": "session",
    }
    if path in known:
        return known[path]
    if path.endswith(("/", ".html")):
        return "html"
    if path.endswith(".md"):
        return "markdown"
    if path.endswith(".txt"):
        return "text"
    if path.endswith((".css", ".js")):
        return "asset"
    return "other"


def record_decision(
    sink: ReaderAuditSink,
    *,
    actor: str,
    action: str,
    target: str,
    status: int,
    reason: str,
    method: str | None = None,
    document_ref: str | None = None,
    session_effects: list[dict[str, str]] | None = None,
    account_id: str | None = None,
) -> str:
    """Emit only trusted identity, bounded protocol fields and approved references."""
    fields: dict[str, Any] = {
        "event_type": "furatena.reader.audit",
        "actor": actor,
        "action": action,
        "target": target,
        "outcome": "error" if status >= 500 else "deny" if status >= 400 else "allow",
        "status": status,
        "reason": reason,
    }
    if method is not None:
        fields["method"] = method if method in {"GET", "HEAD", "POST"} else "OTHER"
    if status == 200 and document_ref is not None:
        fields["document_ref"] = document_ref
    if session_effects:
        fields["session_effects"] = session_effects
    if account_id is not None:
        fields["account_id"] = account_id
    event = normalize_audit_event(fields)
    event_id = event["event_id"]
    try:
        sink.append(event)
    except Exception:
        # Sink errors can include private paths or provider credentials.
        raise AuditUnavailable(
            "The configured reader audit sink could not record this decision."
        ) from None
    return event_id
