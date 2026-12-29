"""Persistence boundary for author source mutations.

Store implementations own compare-and-swap semantics.  Callers must treat a
returned revision as an opaque precondition and supply it when replacing
source.  A durable backend must preserve both source and revision ordering
across process restarts; the in-memory backend intentionally preserves neither
and is suitable only for tests, previews, and embedding in a single process.
"""

from __future__ import annotations

import hashlib
import os
import secrets
import stat
from collections.abc import Iterator, Mapping
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path
from threading import RLock
from typing import Protocol


def source_revision(source: str) -> str:
    """Return the stable revision token used by author store backends."""
    return f"sha256:{hashlib.sha256(source.encode('utf-8')).hexdigest()}"


@dataclass(frozen=True, slots=True)
class AuthorSourceSnapshot:
    """One source value and the revision required to replace it."""

    path: Path
    source: str
    revision: str


class AuthorStoreError(Exception):
    """Base class for expected author store failures."""


class AuthorSourceNotFound(AuthorStoreError):
    """Raised when a source path does not exist in the store."""

    def __init__(self, path: Path) -> None:
        self.path = path
        super().__init__(f"author source not found: {path}")


class AuthorSourceConflict(AuthorStoreError):
    """Raised when create or compare-and-swap would overwrite newer source."""

    def __init__(
        self,
        path: Path,
        *,
        expected_revision: str | None,
        current_revision: str | None,
    ) -> None:
        self.path = path
        self.expected_revision = expected_revision
        self.current_revision = current_revision
        super().__init__(f"author source revision conflict: {path}")


class AuthorMutationStore(Protocol):
    """Source store contract for author reads and atomic mutations.

    ``replace`` is a compare-and-swap operation: implementations must compare
    and write within one synchronization boundary. Durable implementations are
    additionally responsible for preserving committed source across restarts
    and coordinating writers that do not share an in-process lock.
    """

    def exists(self, path: Path) -> bool:
        """Return whether ``path`` currently names a source record."""

    def read(self, path: Path) -> AuthorSourceSnapshot:
        """Read source or raise :class:`AuthorSourceNotFound`."""

    def create(self, path: Path, source: str) -> AuthorSourceSnapshot:
        """Create source or raise :class:`AuthorSourceConflict` if it exists."""

    def replace(
        self,
        path: Path,
        source: str,
        *,
        expected_revision: str | None,
    ) -> AuthorSourceSnapshot:
        """Atomically replace source when its current revision is expected."""


class InMemoryAuthorMutationStore:
    """Free-threading-safe, process-local author source store.

    Records disappear with this object and are not shared across processes.
    The lock is required on CPython free-threading builds; correctness never
    depends on the GIL serializing dictionary access.
    """

    def __init__(self, records: Mapping[Path, str] | None = None) -> None:
        self._sources = {_path_key(path): source for path, source in (records or {}).items()}
        self._lock = RLock()

    def exists(self, path: Path) -> bool:
        with self._lock:
            return _path_key(path) in self._sources

    def read(self, path: Path) -> AuthorSourceSnapshot:
        key = _path_key(path)
        with self._lock:
            try:
                source = self._sources[key]
            except KeyError as exc:
                raise AuthorSourceNotFound(key) from exc
            return _snapshot(key, source)

    def create(self, path: Path, source: str) -> AuthorSourceSnapshot:
        key = _path_key(path)
        with self._lock:
            if key in self._sources:
                current = self._sources[key]
                raise AuthorSourceConflict(
                    key,
                    expected_revision=None,
                    current_revision=source_revision(current),
                )
            self._sources[key] = source
            return _snapshot(key, source)

    def replace(
        self,
        path: Path,
        source: str,
        *,
        expected_revision: str | None,
    ) -> AuthorSourceSnapshot:
        key = _path_key(path)
        with self._lock:
            try:
                current = self._sources[key]
            except KeyError as exc:
                raise AuthorSourceNotFound(key) from exc
            current_revision = source_revision(current)
            if expected_revision != current_revision:
                raise AuthorSourceConflict(
                    key,
                    expected_revision=expected_revision,
                    current_revision=current_revision,
                )
            self._sources[key] = source
            return _snapshot(key, source)


class FilesystemAuthorMutationStore:
    """Local POSIX store for cooperating writers sharing a filesystem.

    A fresh directory descriptor per mutation serializes the revision check and
    commit across threads and processes, independent of the GIL. Unlike a lock
    on the file itself it survives rename. Readers see only complete files.
    """

    def exists(self, path: Path) -> bool:
        return _path_key(path).is_file()

    def read(self, path: Path) -> AuthorSourceSnapshot:
        key = _path_key(path)
        return self._read_unlocked(key)

    def create(self, path: Path, source: str) -> AuthorSourceSnapshot:
        key = _path_key(path)
        key.parent.mkdir(parents=True, exist_ok=True)
        with _directory_lock(key.parent) as directory:
            if key.exists():
                current_revision = (
                    source_revision(key.read_text(encoding="utf-8")) if key.is_file() else None
                )
                raise AuthorSourceConflict(
                    key,
                    expected_revision=None,
                    current_revision=current_revision,
                )
            _commit_source(key, source, directory, create=True)
            return _snapshot(key, source)

    def replace(
        self,
        path: Path,
        source: str,
        *,
        expected_revision: str | None,
    ) -> AuthorSourceSnapshot:
        key = _path_key(path)
        if not key.parent.is_dir():
            raise AuthorSourceNotFound(key)
        with _directory_lock(key.parent) as directory:
            current = self._read_unlocked(key)
            if expected_revision != current.revision:
                raise AuthorSourceConflict(
                    key,
                    expected_revision=expected_revision,
                    current_revision=current.revision,
                )
            _commit_source(key, source, directory, create=False)
            return _snapshot(key, source)

    def organize(
        self,
        snapshots: list[AuthorSourceSnapshot],
        changes: dict[Path, str],
        *,
        destination: Path | None = None,
    ) -> None:
        """Check the whole ordering before writing. A move never overwrites a destination."""
        parents = {item.path.parent for item in snapshots}
        if destination is not None:
            destination.parent.mkdir(parents=True, exist_ok=True)
            parents.add(destination.parent)
        with ExitStack() as stack:
            locks = {p: stack.enter_context(_directory_lock(p)) for p in sorted(parents)}
            for item in snapshots:
                current = self._read_unlocked(item.path)
                if current.revision != item.revision:
                    raise AuthorSourceConflict(
                        item.path,
                        expected_revision=item.revision,
                        current_revision=current.revision,
                    )
            if destination is not None:
                (item,) = snapshots
                directory = locks[destination.parent]
                # A move must not relax permissions on a private source.
                with item.path.open("r+b") as existing:
                    permissions = stat.S_IMODE(os.fstat(existing.fileno()).st_mode) & 0o777
                _commit_source(
                    destination, changes[item.path], directory, create=True, mode=permissions
                )
                try:
                    item.path.unlink()
                except OSError:
                    destination.unlink()
                    raise
                os.fsync(locks[item.path.parent])
                return

            written = []
            try:
                for item in snapshots:
                    if item.path in changes:
                        _commit_source(
                            item.path, changes[item.path], locks[item.path.parent], create=False
                        )
                        written.append(item)
            except OSError:
                for item in reversed(written):
                    _commit_source(item.path, item.source, locks[item.path.parent], create=False)
                raise

    @staticmethod
    def _read_unlocked(path: Path) -> AuthorSourceSnapshot:
        if not path.is_file():
            raise AuthorSourceNotFound(path)
        return _snapshot(path, path.read_text(encoding="utf-8"))


@contextmanager
def _directory_lock(directory: Path) -> Iterator[int]:
    # The static CLI also imports this module on hosts without POSIX locks.
    if os.name == "nt":
        raise OSError("Use a POSIX host for this write or edit the Markdown file directly.")
    import fcntl

    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield fd
    finally:
        os.close(fd)


def _commit_source(
    path: Path, source: str, directory: int, *, create: bool, mode: int | None = None
) -> None:
    """Stage beside the target and sync the bytes before making them visible."""
    if not create:
        # Preserve the existing write permission check even in writable directories.
        with path.open("r+b") as current:
            mode = stat.S_IMODE(os.fstat(current.fileno()).st_mode) & 0o777
    stage = path.parent / f".fura-{secrets.token_hex(16)}.tmp"
    fd = os.open(stage, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666 if mode is None else 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(source)
            stream.flush()
            if mode is not None:
                os.fchmod(stream.fileno(), mode)
            os.fsync(stream.fileno())
        if create:
            # link never replaces a file created by an external editor.
            try:
                os.link(stage, path)
            except FileExistsError as exc:
                raise AuthorSourceConflict(
                    path, expected_revision=None, current_revision=None
                ) from exc
        else:
            os.replace(stage, path)
    finally:
        stage.unlink(missing_ok=True)
    os.fsync(directory)


DEFAULT_AUTHOR_MUTATION_STORE = FilesystemAuthorMutationStore()


def _path_key(path: Path) -> Path:
    return path.expanduser().resolve()


def _snapshot(path: Path, source: str) -> AuthorSourceSnapshot:
    return AuthorSourceSnapshot(path=path, source=source, revision=source_revision(source))
