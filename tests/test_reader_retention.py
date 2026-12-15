"""Bounded audit storage, live operator review and failure semantics."""

from __future__ import annotations

import io
import json
import os
import sqlite3
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import pytest

from furatena.cli.main import main, run_command
from furatena.reader_audit import AuditUnavailable, JsonLinesAuditStream, record_decision
from furatena.reader_retention import RetentionError, SQLiteReaderAuditStore

_DAY = 86400


def _read(store, actor="agent"):
    return record_decision(
        store,
        actor=actor,
        action="reader.read",
        target="markdown",
        status=200,
        reason="allowed",
        method="GET",
        document_ref="1" * 32,
    )


def _raw_count(path):
    # A diagnostic only. Calling status or query would clean up expired rows itself.
    with closing(sqlite3.connect(path)) as connection:
        return connection.execute("SELECT count(*) FROM events").fetchone()[0]


def test_enforces_long_window_at_start_append_and_review(tmp_path):
    path = tmp_path / "private" / "audit.db"
    now = [1_800_000_000.0]

    def clock():
        return now[0]

    with SQLiteReaderAuditStore(path, retention_days=365, clock=clock) as initial:
        a = _read(initial)
        now[0] += 364 * _DAY
        b = _read(initial, "reader:alex")
        assert [e["event_id"] for e in initial.query()] == [b, a]
    now[0] += _DAY
    with SQLiteReaderAuditStore(path, clock=clock) as reopened:
        assert _raw_count(path) == 1
        assert reopened.retention_days == 365
        assert reopened.status()["newest_event_id"] == b
        assert reopened.query(event_id=a) == []
        now[0] += 364 * _DAY
        c = _read(reopened)
        assert _raw_count(path) == 1
        assert reopened.query()[0]["event_id"] == c
        now[0] += 365 * _DAY
        assert reopened.status()["count"] == 0
        assert reopened.query() == []
    assert path.stat().st_mode & 0o777 == 0o600
    assert path.parent.stat().st_mode & 0o777 == 0o700


def test_idle_cleanup_stops_and_uses_injected_clock(tmp_path):
    now = [1000.0]
    path = tmp_path / "private" / "reader.db"
    with SQLiteReaderAuditStore(path, clock=lambda: now[0]) as store:
        _read(store)
        store.start_maintenance(0.02)
        with pytest.raises(RetentionError):
            store.start_maintenance()
        now[0] += 91 * _DAY
        deadline = time.monotonic() + 4
        while _raw_count(path) and time.monotonic() < deadline:
            time.sleep(0.01)
        assert _raw_count(path) == 0
        assert store.maintenance_failures == 0
    with pytest.raises(AuditUnavailable):
        _read(store)
    store.close()


def test_bounded_concurrent_writers_and_lossless_mirror(tmp_path):
    path = tmp_path / "private" / "events.db"
    stream = io.StringIO()
    with SQLiteReaderAuditStore(path, mirror=JsonLinesAuditStream(stream), max_events=24) as store:
        with ThreadPoolExecutor(max_workers=4) as pool:
            ids = list(pool.map(lambda _: _read(store), range(48)))
        last = _read(store, "reader:alex")
        status = store.status()
        assert status["count"] == 24 and status["newest_event_id"] == last
        mirrored = [json.loads(line) for line in stream.getvalue().splitlines()]
        assert {e["event_id"] for e in mirrored} == {last, *ids}
        assert store.query(actor="reader:alex", outcome="allow") == [mirrored[-1]]
        assert not store.query(outcome="deny")
        assert not store.query(actor="x' OR '1'='1")
        retained = store.query(limit=24)
        assert len(retained) == 24
        target = tmp_path / "private" / "snapshot.jsonl"
        assert store.write_export(target) == 24
        assert target.stat().st_mode & 0o777 == 0o600
        assert [json.loads(line) for line in target.read_text().splitlines()] == retained[::-1]
        for existing in (target, path, path.with_name("events.db-journal")):
            with pytest.raises(RetentionError):
                store.write_export(existing)
        for limit in (0, -1, 1001):
            with pytest.raises(RetentionError):
                store.query(limit=limit)
    with SQLiteReaderAuditStore(path) as reopened:
        assert reopened.status() == status
        assert reopened.query(limit=24) == retained


def test_durable_commit_precedes_optional_output_and_rejects_untrusted_fields(tmp_path, capsys):
    path = tmp_path / "private" / "audit.db"

    class BrokenMirror:
        def append(self, event):
            assert _raw_count(path) == 1
            raise OSError("do-not-expose-provider-errors")

    with SQLiteReaderAuditStore(path, mirror=BrokenMirror()) as store:
        event_id = _read(store)
        assert store.mirror_failures == 1
        assert store.status()["newest_event_id"] == event_id
        out, err = capsys.readouterr()
        assert "mirror failed" in err and "do-not-expose" not in out + err
        original = store.query()[0]
        for changes in (
            {"raw_path": "/private.html"},
            {"query": "secret query"},
            {"actor": "bad\nactor"},
            {"reason": "?key=secret"},
            {"session_effects": [{"key_hash": "test"}]},
        ):
            with pytest.raises(RetentionError):
                store.append(original | changes)
        with pytest.raises(RetentionError):
            store.append(original)
        assert store.query() == [original]
        path.rename(path.with_suffix(".backup"))
        with pytest.raises(AuditUnavailable):
            _read(store)
        assert store.mirror_failures == 1
        assert not path.exists()


def test_privacy_guards_reject_unsafe_files_and_wrong_schema(tmp_path):
    private = tmp_path / "private"
    private.mkdir(mode=0o700)
    file = private / "original"
    file.write_text("unrelated")
    file.chmod(0o600)
    symlink = private / "link"
    symlink.symlink_to(file)
    other = private / "other"
    os.link(file, other)
    for path in (file, symlink, other):
        with pytest.raises(RetentionError):
            SQLiteReaderAuditStore(path)
    other.unlink()
    with pytest.raises(RetentionError):
        SQLiteReaderAuditStore(file)
    assert file.read_text() == "unrelated"
    public = tmp_path / "public"
    public.mkdir(mode=0o700)
    (public / "reader-manifest.json").write_text("{}")
    with pytest.raises(RetentionError):
        SQLiteReaderAuditStore(public / "nested" / "db")
    assert not (public / "nested").exists()
    private.chmod(0o755)
    with pytest.raises(RetentionError):
        SQLiteReaderAuditStore(private / "db")
    for option in ({"retention_days": 0}, {"max_events": -1}, {"max_events": True}):
        with pytest.raises(RetentionError):
            SQLiteReaderAuditStore(tmp_path / "invalid" / "db", **option)
    assert not (tmp_path / "invalid").exists()


def test_operator_cli_preserves_policy_and_does_not_create_missing_database(tmp_path, capsys):
    path = tmp_path / "private" / "audit.db"
    args = ["--audit-db", str(path), "--json"]
    for op in ("query", "purge", "status", "export"):
        extra = ["--output", str(tmp_path / "out.jsonl")] if op == "export" else []
        result = run_command(["reader-audit", op, *args, *extra])
        assert result and not result.ok and not path.parent.exists()
    main(
        [
            "reader-account",
            "add",
            "alice",
            "--accounts-file",
            str(tmp_path / "members.json"),
            "--key-file",
            str(tmp_path / "new.key"),
            "--audit-db",
            str(path),
            "--audit-retention-days",
            "210",
            "--audit-max-events",
            "321",
            "--audit-stdout",
        ]
    )
    original = json.loads(capsys.readouterr().out)
    result = run_command(["reader-audit", "status", *args])
    assert result and result.ok
    assert result.data["retention_days"] == 210 and result.data["max_events"] == 321
    assert "alice" not in json.dumps(result.data)
    assert result.data["newest_event_id"] == original["event_id"]
    main(["reader-audit", "query", *args, "--event-id", original["event_id"]])
    assert json.loads(capsys.readouterr().out)["data"]["events"] == [original]
    cmd = [sys.executable, "-S", "-m", "furatena.reader_retention"]
    src = Path(__file__).resolve().parents[1] / "src"
    proc = subprocess.run(
        [*cmd, "status", *args], cwd=src, text=True, capture_output=True, check=True
    )
    assert json.loads(proc.stdout)["data"] == result.data
    export = path.with_suffix(".jsonl")
    main(["reader-audit", "export", *args, "--output", str(export)])
    assert json.loads(export.read_text()) == original
    with pytest.raises(RetentionError):
        SQLiteReaderAuditStore(path, retention_days=90)
    with SQLiteReaderAuditStore(path) as reopened:
        assert reopened.status() == result.data
    result = run_command(["reader-audit", "purge", *args])
    assert result and result.data == {"removed": 0}
