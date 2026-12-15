"""Digest-only account directories and local provisioning for protected reader editions."""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from furatena.catalog.reader_teams import reader_teams
from furatena.reader_audit import AuditUnavailable, ReaderAuditSink, record_decision, validate_sink


class AccountError(ValueError):
    """Invalid reader configuration. Messages never include credentials or input data."""


class _AccountIOError(AccountError):
    """A local account file operation failed."""


@dataclass(frozen=True, slots=True)
class ReaderAccount:
    """A reader credential, with an optional absolute UTC expiration."""

    id: str
    key_hash: str
    enabled: bool = True
    expires_at: str | None = None
    teams: tuple[str, ...] = ()

    def active(self, now: float) -> bool:
        return self.enabled and (
            self.expires_at is None or now < datetime.fromisoformat(self.expires_at).timestamp()
        )


def _unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise AccountError("Each account directory field must occur exactly once.")
    return fields


def _digest_valid(digest: str) -> bool:
    return bool(
        isinstance(digest, str)
        and re.fullmatch(r"[a-f0-9]{64}", digest)
        and digest != hashlib.sha256(b"").hexdigest()
    )


def _parse(raw: str, agent_hash: str | None = None) -> dict[str, ReaderAccount]:
    try:
        data = json.loads(raw, object_pairs_hook=_unique_fields)
        if (
            not isinstance(data, dict)
            or set(data) != {"schema_version", "accounts"}
            or type(data["schema_version"]) is not int
            or data["schema_version"] != 1
            or not isinstance(data["accounts"], list)
        ):
            raise ValueError
        result = {}
        hashes = {agent_hash}
        for fields in data["accounts"]:
            account = ReaderAccount(**fields)
            account = replace(account, teams=reader_teams(account.teams))
            if (
                not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", account.id)
                or type(account.enabled) is not bool
                or not _digest_valid(account.key_hash)
            ):
                raise ValueError
            if "expires_at" in fields:
                expiry = fields["expires_at"]
                if not re.fullmatch(
                    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", expiry
                ):
                    raise ValueError
                datetime.fromisoformat(expiry)
            if account.id in result or account.key_hash in hashes:
                raise AccountError("Use unique reader IDs and distinct reader and agent digests.")
            result[account.id] = account
            hashes.add(account.key_hash)
        return result
    except AccountError:
        raise
    except ValueError, TypeError, KeyError, RecursionError:
        raise AccountError("Supply a valid version 1 JSON reader account directory.") from None


def _read(path: Path, agent_hash: str | None = None) -> dict[str, ReaderAccount]:
    try:
        if path.is_symlink() or not path.is_file():
            raise OSError
        return _parse(path.read_text(encoding="utf-8"), agent_hash)
    except OSError, UnicodeError:
        raise AccountError(
            "Use a readable regular file for the reader account directory."
        ) from None


class AccountDirectory:
    """Resolve a single credential source, reloading file-backed policies on each request."""

    def __init__(
        self,
        *,
        reader_hash: str | None,
        agent_hash: str,
        accounts_json: str | None,
        accounts_file: str | Path | None,
    ) -> None:
        if sum(v is not None for v in (reader_hash, accounts_json, accounts_file)) != 1:
            raise AccountError("Choose exactly one reader digest, account file or JSON directory.")
        if not _digest_valid(agent_hash):
            raise AccountError("Set a valid SHA-256 digest for the agent key.")
        self.agent_hash = agent_hash
        self.file = Path(accounts_file) if accounts_file is not None else None
        if reader_hash is not None:
            if not _digest_valid(reader_hash) or reader_hash == agent_hash:
                raise AccountError("Set distinct SHA-256 digests for the reader and agent keys.")
            # The legacy shared key has no individual identity.
            self._accounts = {"": ReaderAccount("", reader_hash)}
        elif self.file is not None:
            self._accounts = _read(self.file, agent_hash)
        else:
            self._accounts = _parse(accounts_json or "", agent_hash)

    def active(self) -> dict[str, ReaderAccount]:
        accounts = _read(self.file, self.agent_hash) if self.file is not None else self._accounts
        now = time.time()
        return {name: account for name, account in accounts.items() if account.active(now)}


def _encode(accounts: dict[str, ReaderAccount]) -> str:
    rows = []
    for account in accounts.values():
        row: dict[str, Any] = {
            "id": account.id,
            "key_hash": account.key_hash,
            "enabled": account.enabled,
        }
        if account.expires_at is not None:
            row["expires_at"] = account.expires_at
        if account.teams:
            row["teams"] = list(account.teams)
        rows.append(row)
    return json.dumps({"schema_version": 1, "accounts": rows}, indent=2) + "\n"


def update_account(
    action: str,
    account_id: str,
    *,
    accounts_file: Path,
    key_file: Path | None = None,
    expires_at: str | None = None,
    teams: tuple[str, ...] = (),
    clear_teams: bool = False,
    audit_store: ReaderAuditSink | None = None,
) -> None:
    """Provision an account and optionally record the operator's decision before writing."""
    try:
        validate_sink(audit_store, accounts_file, key_file)
    except ValueError as exc:
        raise AccountError(str(exc)) from exc
    action_name = action if action in {"add", "rotate", "revoke", "set-teams"} else "other"

    def record(status: int, reason: str) -> None:
        if audit_store is None:
            return
        record_decision(
            audit_store,
            actor="operator",
            action=f"reader.account.{action_name}",
            target="account",
            status=status,
            reason=reason,
            account_id=account_id if status == 200 else None,
        )

    try:
        try:
            _update_account(
                action,
                account_id,
                accounts_file=accounts_file,
                key_file=key_file,
                expires_at=expires_at,
                teams=teams,
                clear_teams=clear_teams,
                authorize=lambda: record(200, "authorized"),
            )
        except AccountError as exc:
            if isinstance(exc, _AccountIOError):
                record(503, "write_error")
            else:
                record(400, "invalid_operation")
            raise
    except AuditUnavailable as exc:
        raise AccountError(
            "The account operation could not be recorded by the audit sink."
        ) from exc


def _update_account(
    action: str,
    account_id: str,
    *,
    accounts_file: Path,
    key_file: Path | None = None,
    expires_at: str | None = None,
    teams: tuple[str, ...] = (),
    clear_teams: bool = False,
    authorize: Callable[[], None],
) -> None:
    """Atomically provision or update a local reader account. Never return its key."""
    import fcntl

    issuing = action in {"add", "rotate"}
    if (not issuing and action not in {"revoke", "set-teams"}) or issuing != (key_file is not None):
        raise AccountError("Only add and rotate require a new private key file.")
    if not issuing and expires_at is not None:
        raise AccountError("Set expiry only when adding or rotating a reader key.")
    try:
        teams = reader_teams(teams)
    except ValueError as exc:
        raise AccountError(str(exc)) from exc
    if action == "set-teams":
        if bool(teams) == clear_teams:
            raise AccountError("Specify one or more teams or explicitly clear all memberships.")
    elif clear_teams or (teams and action != "add"):
        raise AccountError("Change reader teams only when adding or updating memberships.")
    try:
        if key_file is not None and key_file.resolve() == accounts_file.resolve():
            raise AccountError("Use different paths for the directory and the key.")
        # Lock the directory so replacing the data file cannot split concurrent writers.
        fd = os.open(accounts_file.parent, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            accounts = (
                _read(accounts_file) if accounts_file.exists() or accounts_file.is_symlink() else {}
            )
            existing = accounts.get(account_id)
            if action == "add" and existing is not None:
                raise AccountError("Choose a new reader ID or rotate the existing account.")
            if action != "add" and (existing is None or not existing.enabled):
                raise AccountError("Select an existing enabled reader account for this operation.")
            if action == "set-teams":
                accounts[account_id] = replace(accounts[account_id], teams=teams)
            elif key_file is None:
                accounts[account_id] = replace(accounts[account_id], enabled=False)
            else:
                key = secrets.token_urlsafe(32)
                digest = hashlib.sha256(key.encode("ascii")).hexdigest()
                if any(a.key_hash == digest for a in accounts.values()):
                    raise AccountError(
                        "Unable to generate a distinct key. Try the operation again."
                    )
                if existing is not None and expires_at is None:
                    expires_at = existing.expires_at
                accounts[account_id] = ReaderAccount(
                    account_id,
                    digest,
                    expires_at=expires_at,
                    teams=existing.teams if existing is not None else teams,
                )
            encoded = _encode(accounts)
            validated = _parse(encoded)
            if key_file is not None and not validated[account_id].active(time.time()):
                raise AccountError("Choose a future UTC expiration for the new reader key.")
            if key_file is not None and (key_file.exists() or key_file.is_symlink()):
                raise AccountError("Choose an unused private file for the new key.")
            # No credentials or policy changes are published before the audit write.
            authorize()
            with NamedTemporaryFile(dir=accounts_file.parent, delete_on_close=False) as tmp:
                tmp.write(encoded.encode("utf-8"))
                tmp.close()
                if key_file is not None:
                    key_fd = os.open(key_file, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                    with os.fdopen(key_fd, "w", encoding="ascii") as output:
                        output.write(key)
                os.replace(tmp.name, accounts_file)
        finally:
            os.close(fd)
    except OSError:
        raise _AccountIOError(
            "Check the account directory and use an unused private key path."
        ) from None
