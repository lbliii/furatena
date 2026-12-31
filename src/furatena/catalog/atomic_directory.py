"""Last-known-good directory transactions for freeze and static deployment output."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path


def _clone_path(source: Path, destination: Path) -> None:
    """Ask Darwin to clone a file or directory in one filesystem operation."""
    import ctypes

    clone = ctypes.CDLL(None, use_errno=True).clonefile
    clone.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
    clone.restype = ctypes.c_int
    if clone(os.fsencode(source), os.fsencode(destination), 0) != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), destination)


def _clone_directory(source: Path, destination: Path) -> None:
    _clone_path(source, destination)


def copy_asset(source: Path, target: Path) -> None:
    """Use copy-on-write for new local assets without ever sharing writable inodes."""
    if sys.platform == "darwin" and not source.is_symlink() and not target.exists():
        try:
            _clone_path(source, target)
            return
        except ImportError, AttributeError, OSError:
            pass
    shutil.copy2(source, target)


class AtomicDirectoryTransaction:
    """Build in a sibling tree and atomically promote only completed output."""

    def __init__(self, target: Path, *, operation: str) -> None:
        self.target = target.expanduser().resolve()
        self.operation = operation
        token = uuid.uuid4().hex
        self.staging = self.target.parent / f".{self.target.name}.{operation}.pending.{token}"
        self.backup = self.target.parent / f".{self.target.name}.{operation}.backup.{token}"
        self._committed = False

    def prepare(self, *, seed_existing: bool = True, verified_seed: Path | None = None) -> Path:
        self.reconcile(self.target, operation=self.operation)
        self.target.parent.mkdir(parents=True, exist_ok=True)
        if seed_existing and verified_seed is not None:
            os.replace(verified_seed, self.staging)
        elif seed_existing and self.target.is_dir():
            self._seed()
        else:
            self.staging.mkdir(parents=True)
        return self.staging

    def _seed(self) -> None:
        # Darwin's system copy can clone a complete tree on APFS. The staged
        # files have independent inodes even if the exporter writes in place.
        # Never hard-link writable output to the last successful publication.
        # A seeded link could redirect a later in-place write outside staging.
        pending = [self.target]
        while pending:
            with os.scandir(pending.pop()) as entries:
                for entry in entries:
                    if entry.is_dir(follow_symlinks=False):
                        pending.append(Path(entry.path))
                    elif not entry.is_file(follow_symlinks=False):
                        self.staging.mkdir()
                        return
        if sys.platform == "darwin":
            # cp -c still visits every entry in user space. A directory
            # clone avoids that work and keeps every write off the live tree.
            try:
                _clone_directory(self.target, self.staging)
                return
            except ImportError, AttributeError, OSError:
                if self.staging.exists():
                    shutil.rmtree(self.staging)
            try:
                subprocess.run(
                    ["/bin/cp", "-cRp", str(self.target), str(self.staging)],
                    check=True,
                    stderr=subprocess.PIPE,
                )
                return
            except OSError, subprocess.CalledProcessError:
                if self.staging.exists():
                    shutil.rmtree(self.staging)
        shutil.copytree(self.target, self.staging, copy_function=shutil.copy2)

    def commit(self, *, recycle: Path | None = None) -> None:
        if not self.staging.is_dir():
            raise RuntimeError(f"{self.operation} staging directory is missing: {self.staging}")
        if self.target.exists():
            os.replace(self.target, self.backup)
        try:
            os.replace(self.staging, self.target)
        except BaseException:
            if self.backup.exists() and not self.target.exists():
                os.replace(self.backup, self.target)
            raise
        self._committed = True
        if recycle is not None and self.backup.is_dir():
            try:
                os.replace(self.backup, recycle)
                return
            except OSError:
                # The published tree is already committed. Losing a cache
                # generation must not report this as a failed deployment.
                shutil.rmtree(self.backup, ignore_errors=True)
        else:
            shutil.rmtree(self.backup, ignore_errors=True)

    def cleanup(self) -> None:
        shutil.rmtree(self.staging, ignore_errors=True)
        if self._committed:
            shutil.rmtree(self.backup, ignore_errors=True)

    @classmethod
    def reconcile(cls, target: Path, *, operation: str) -> bool:
        """Restore an orphaned backup after a worker died during promotion."""
        target = target.expanduser().resolve()
        parent = target.parent
        if not parent.is_dir():
            return False
        backups = sorted(
            parent.glob(f".{target.name}.{operation}.backup.*"),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )
        restored = False
        if not target.exists() and backups:
            os.replace(backups.pop(0), target)
            restored = True
        for path in backups:
            shutil.rmtree(path, ignore_errors=True)
        for path in parent.glob(f".{target.name}.{operation}.pending.*"):
            shutil.rmtree(path, ignore_errors=True)
        return restored
