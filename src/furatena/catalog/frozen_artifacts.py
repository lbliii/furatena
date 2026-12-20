"""Read frozen bulk sidecars with stable HTTP validators."""

from __future__ import annotations

import hashlib
import os
import stat
import threading
from collections import OrderedDict
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import format_datetime
from pathlib import Path

from chirp.http.response import Response

_PUBLIC_REVALIDATE = "public, max-age=0, must-revalidate"


type _Signature = tuple[int, int, int, int, int]


def _signature(info: os.stat_result) -> _Signature:
    # A freshly published tree can preserve both file sizes and timestamps.
    return info.st_dev, info.st_ino, info.st_ctime_ns, info.st_mtime_ns, info.st_size


@dataclass(frozen=True, slots=True)
class _FrozenArtifact:
    signature: _Signature
    body: bytes
    etag: str
    last_modified: str


class FrozenArtifactStore:
    """Serve identity-scoped freeze files without rebuilding their payloads."""

    __slots__ = ("_budget", "_cache", "_lock", "_retained", "root")

    def __init__(self, root: Path | None, *, max_cache_bytes: int = 64 * 1024 * 1024) -> None:
        self.root = root
        self._budget = max(0, max_cache_bytes)
        self._retained = 0
        self._cache: OrderedDict[str, _FrozenArtifact] = OrderedDict()
        self._lock = threading.Lock()

    def response(self, relative_path: str, *, content_type: str) -> Response | None:
        """Return frozen bytes and validators, or ``None`` when unavailable."""
        artifact = self._read(relative_path)
        if artifact is None:
            return None
        return Response(
            artifact.body,
            content_type=content_type,
            headers=(
                ("ETag", artifact.etag),
                ("Last-Modified", artifact.last_modified),
                ("Cache-Control", _PUBLIC_REVALIDATE),
            ),
        )

    def _read(self, relative_path: str) -> _FrozenArtifact | None:
        if self.root is None:
            return None
        relative = Path(relative_path)
        if relative.is_absolute() or ".." in relative.parts:
            return None
        key = relative.as_posix()
        try:
            root = self.root.resolve(strict=True)
            path = (root / relative).resolve(strict=True)
            if not path.is_relative_to(root):
                return None
            info = path.stat()
            if not stat.S_ISREG(info.st_mode):
                return None
            with self._lock:
                cached = self._cache.get(key)
                if cached is not None and cached.signature == _signature(info):
                    self._cache.move_to_end(key)
                    return cached

            # Never hold the shared lock during bulk I/O. Read the identity
            # from the open file so a swap cannot label old bytes as new.
            with path.open("rb") as stream:
                info = os.fstat(stream.fileno())
                body = stream.read()
        except OSError:
            return None

        digest = hashlib.sha256(body).hexdigest()
        artifact = _FrozenArtifact(
            signature=_signature(info),
            body=body,
            etag=f'"{digest}"',
            last_modified=format_datetime(
                datetime.fromtimestamp(info.st_mtime, tz=UTC).replace(microsecond=0),
                usegmt=True,
            ),
        )
        with self._lock:
            previous = self._cache.pop(key, None)
            if previous is not None:
                self._retained -= len(previous.body)
            if 0 < len(body) <= self._budget:
                while self._retained + len(body) > self._budget:
                    _, evicted = self._cache.popitem(last=False)
                    self._retained -= len(evicted.body)
                self._cache[key] = artifact
                self._retained += len(body)
        return artifact
