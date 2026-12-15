"""Bounded API examples, isolated per session in one process.

Each store belongs to one configured tenant/site/mount/edition. The caller
authorizes the origin and operation. No data survives a restart or crosses
workers. Expired sessions are reclaimed on the next operation.
"""

from __future__ import annotations

import json
import re
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from threading import Lock

_MAX_COLLECTIONS = 32
_MAX_ROWS = 256
_MAX_BYTES = 256 * 1024
_NAME = re.compile(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,127}")


class SandboxError(Exception):
    """A fixed, reader-safe message and HTTP status."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


@dataclass(slots=True)
class _Session:
    origin: str
    expires: float
    snapshot: bytes


def _snapshot(data: dict[str, list[dict[str, object]]]) -> bytes:
    """Bound the serialized state and reject values JSON would silently coerce."""
    if sum(map(len, data.values())) > _MAX_ROWS:
        raise SandboxError(429, "Sandbox record limit reached. Delete a record or reset.")
    encoder = json.JSONEncoder(ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    encoded = bytearray()
    try:
        for chunk in encoder.iterencode(data):
            encoded.extend(chunk.encode())
            if len(encoded) > _MAX_BYTES:
                raise SandboxError(413, "Sandbox data exceeds the size limit.")
        # JSON encoding normally coerces non-string keys and tuples.
        if json.loads(encoded) != data:
            raise ValueError
    except TypeError, ValueError, RecursionError:
        raise SandboxError(400, "Use JSON objects with string keys and finite values.") from None
    return bytes(encoded)


def _seed_snapshot(seed: dict[str, list[dict[str, object]]]) -> bytes:
    if not isinstance(seed, dict) or not 1 <= len(seed) <= _MAX_COLLECTIONS:
        raise ValueError("Configure between 1 and 32 sandbox collections.")
    for name, rows in seed.items():
        if not isinstance(name, str) or not _NAME.fullmatch(name) or not isinstance(rows, list):
            raise ValueError("Use named sandbox collections containing lists of JSON objects.")
        if len(rows) > _MAX_ROWS:
            raise ValueError("Reduce the number of records in the sandbox seed.")
        ids: set[str] = set()
        for row in rows:
            key = row.get("id") if isinstance(row, dict) else None
            if not isinstance(key, str) or not _NAME.fullmatch(key) or key in ids:
                raise ValueError("Give each sandbox record a unique URL-safe string id.")
            ids.add(key)
    try:
        return _snapshot(seed)
    except SandboxError as exc:
        raise ValueError(str(exc)) from None


class SandboxStore:
    """Single-process sessions with a fixed lifetime from creation or reset."""

    def __init__(
        self,
        *,
        seed: dict[str, list[dict[str, object]]],
        ttl_seconds: int = 900,
        max_sessions: int = 100,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if type(ttl_seconds) is not int or ttl_seconds < 1:
            raise ValueError("Use a positive integer sandbox lifetime in seconds.")
        if type(max_sessions) is not int or max_sessions < 1:
            raise ValueError("Use a positive integer sandbox session limit per process.")
        if not callable(clock):
            raise ValueError("Provide a monotonic clock for the sandbox session store.")
        self._seed = _seed_snapshot(seed)
        self._ttl = ttl_seconds
        self._limit = max_sessions
        self._clock = clock
        self._lock = Lock()
        self._sessions: dict[str, _Session] = {}

    def _prune(self) -> float:
        now = self._clock()
        for token in [key for key, entry in self._sessions.items() if entry.expires <= now]:
            del self._sessions[token]
        return now

    def _require(self, origin: str, session: str) -> _Session:
        entry = self._sessions.get(session) if isinstance(session, str) else None
        if entry is None or entry.origin != origin:
            raise SandboxError(410, "Sandbox session unavailable. Start a new session.")
        return entry

    def _issue(self, origin: str, now: float) -> str:
        token = secrets.token_urlsafe(32)
        while token in self._sessions:
            token = secrets.token_urlsafe(32)
        self._sessions[token] = _Session(origin, now + self._ttl, self._seed)
        return token

    def create(self, origin: str) -> str:
        if not isinstance(origin, str) or not origin.strip() or len(origin) > 2048:
            raise SandboxError(400, "Provide a valid sandbox origin.")
        with self._lock:
            now = self._prune()
            if len(self._sessions) >= self._limit:
                raise SandboxError(429, "Sandbox session limit reached. Try again later.")
            return self._issue(origin, now)

    def reset(self, origin: str, session: str) -> str:
        with self._lock:
            now = self._prune()
            self._require(origin, session)
            replacement = self._issue(origin, now)
            del self._sessions[session]
            return replacement

    def close(self, origin: str, session: str) -> None:
        with self._lock:
            self._prune()
            self._require(origin, session)
            del self._sessions[session]

    def execute(
        self,
        *,
        origin: str,
        session: str,
        collection: str,
        method: str,
        item_id: str | None,
        body: dict[str, object] | None,
    ) -> tuple[int, object]:
        with self._lock:
            self._prune()
            entry = self._require(origin, session)
            # Decode a private working copy. Commit only after all checks pass.
            data = json.loads(entry.snapshot)
            rows = data.get(collection)
            if rows is None:
                raise SandboxError(404, "Sandbox collection not found.")
            allowed = ("GET", "POST") if item_id is None else ("GET", "PUT", "PATCH", "DELETE")
            if method not in allowed:
                raise SandboxError(405, "Unsupported sandbox operation.")
            if method in ("GET", "DELETE") and body is not None:
                raise SandboxError(400, "Omit the request body for this operation.")
            index = None
            if item_id is not None:
                index = next((i for i, row in enumerate(rows) if row["id"] == item_id), None)
                if index is None:
                    raise SandboxError(404, "Sandbox record not found.")
            if method == "GET":
                return 200, rows if index is None else rows[index]
            if method == "DELETE":
                rows.pop(index)
                entry.snapshot = _snapshot(data)
                return 204, None
            if not isinstance(body, dict):
                raise SandboxError(400, "Provide a JSON object for this operation.")
            if index is None:
                key = secrets.token_hex(12)
                while any(row["id"] == key for row in rows):
                    key = secrets.token_hex(12)
                record = {**body, "id": key}
                rows.append(record)
            else:
                if body.get("id", item_id) != item_id:
                    raise SandboxError(400, "The sandbox record id cannot change.")
                previous = rows[index] if method == "PATCH" else {}
                record = {**previous, **body, "id": item_id}
                rows[index] = record
            entry.snapshot = _snapshot(data)
            return (201 if index is None else 200), record
