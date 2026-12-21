"""Patitas AST JSON persistence for incremental invalidation."""

from __future__ import annotations

import gzip
import zlib
from contextvars import ContextVar
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from threading import Lock
from typing import BinaryIO

from patitas.nodes import Document
from patitas.serialization import from_json, to_json

# Maximum decoded bytes per compressed sidecar. Larger documents use plain
# JSON so the writer cannot create a shard that the reader refuses to load.
_MAX_AST_BYTES = 32 * 1024 * 1024
_COMPRESS_AT = 8192


def sidecar_path(slug_path: str, raw: str) -> str:
    if len(raw) >= _COMPRESS_AT and len(raw.encode("utf-8")) < _MAX_AST_BYTES:
        return f"{slug_path}.json.gz"
    return f"{slug_path}.json"


def _encode(raw: str, *, compressed: bool) -> bytes:
    payload = (raw.rstrip() + "\n").encode("utf-8")
    if compressed:
        return gzip.compress(payload, compresslevel=3, mtime=0)
    return payload


def write_sidecar(path: Path, raw: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_encode(raw, compressed=path.suffix == ".gz"))


class FreezeSidecars:
    """Single-use handoff from a full build's parse workers to its exporter.

    Carry final bytes, never a second copy of every tree as uncompressed JSON.
    Only the exporter can choose a filename or decide which pages are public.
    """

    def __init__(self, budget: int = 32 * 1024 * 1024) -> None:
        self._remaining = budget
        self._lock = Lock()
        self._ready: dict[int, tuple[Document, str, bytes]] = {}

    def prepare(self, document: Document) -> None:
        with self._lock:
            if self._remaining <= 0:
                return
        raw = document_to_json(document)
        suffix = sidecar_path("", raw)
        data = _encode(raw, compressed=suffix == ".json.gz")
        with self._lock:
            # Include an allowance for each dictionary entry. Once full,
            # leave subsequent pages on the ordinary per-worker path.
            self._remaining -= len(data) + 256
            if self._remaining >= 0:
                self._ready[id(document)] = (document, suffix, data)

    def take(self, document: object) -> tuple[str, bytes] | None:
        with self._lock:
            item = self._ready.pop(id(document), None)
        if item is None:
            return None
        return item[1], item[2]


freeze_sidecars: ContextVar[FreezeSidecars | None] = ContextVar("freeze_sidecars", default=None)


def _inflate(stream: BinaryIO) -> str:
    with gzip.GzipFile(fileobj=stream, mode="rb") as reader:
        data = reader.read(_MAX_AST_BYTES + 1)
    if len(data) > _MAX_AST_BYTES:
        msg = "decoded AST exceeds the sidecar size limit"
        raise ValueError(msg)
    return data.decode("utf-8")


@dataclass(frozen=True, slots=True)
class PackedSidecar:
    """Validated bytes belonging to a single immutable catalog generation."""

    data: bytes

    def text(self) -> str:
        return _inflate(BytesIO(self.data))


def read_sidecar(
    root: Path, relative: str, *, keep_compressed: bool = False
) -> str | PackedSidecar | None:
    """Validate local sidecars before publication, even when retaining gzip bytes."""
    from furatena.catalog.exceptions import CatalogLoadError

    path = root / relative
    try:
        if Path(relative).is_absolute() or not path.resolve().is_relative_to(root.resolve()):
            msg = "sidecar path escapes the AST directory"
            raise ValueError(msg)
        if not path.is_file():
            return None
        if path.suffix != ".gz":
            return path.read_text(encoding="utf-8")
        with path.open("rb") as stream:
            if keep_compressed:
                # Bound the input too. Oversized gzip headers or padding
                # must not become permanent residents of the catalog.
                size = stream.seek(0, 2)
                stream.seek(0)
                packed = stream.read(min(size, _MAX_AST_BYTES) + 1)
                if len(packed) <= _MAX_AST_BYTES:
                    sidecar = PackedSidecar(packed)
                    text = sidecar.text()
                    return sidecar if len(packed) < len(text) else text
                stream.seek(0)
            return _inflate(stream)
    except (OSError, EOFError, ValueError, zlib.error) as exc:
        raise CatalogLoadError(
            f"Invalid frozen AST sidecar {relative}. Check the path and JSON encoding. Details: {exc}.",
            path=path,
            operation="load_frozen",
        ) from exc


def document_to_json(document: Document) -> str:
    """Serialize a Patitas document AST to JSON."""
    return to_json(document)


def document_from_json(raw: str) -> Document:
    """Restore a Patitas document AST from JSON."""
    from furatena.catalog.directives.registry import create_directive_registry

    return from_json(raw, directive_registry=create_directive_registry())


def ast_roundtrip_error(raw: str) -> str | None:
    """Return an error message when frozen AST JSON cannot round-trip on Patitas."""
    try:
        document = document_from_json(raw)
        roundtrip = to_json(document)
        # A canonical sidecar has already passed the exact same decoder.
        # Writers append one newline on disk. Recheck any other change,
        # including normalization of documents from older Patitas releases.
        if roundtrip != raw.removesuffix("\n"):
            document_from_json(roundtrip)
    except (KeyError, TypeError, ValueError) as exc:
        return str(exc)
    return None
