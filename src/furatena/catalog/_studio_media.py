"""Explicit public imports for the existing filesystem article image library."""

from __future__ import annotations

import base64
import hashlib
import io
import os
import tempfile
from typing import TYPE_CHECKING

from PIL import Image, ImageOps

from furatena.catalog.access import evaluate_author_access
from furatena.catalog.author_store import FilesystemAuthorMutationStore

if TYPE_CHECKING:
    from furatena.catalog.docs_app import DocsApp

_PREFIX = "/docs-theme/imported-images"


def can_import(app: DocsApp) -> bool:
    mount = app.catalog.default_mount
    return (
        app._is_author_mode()
        and not app.roots.managed
        and app.preview_environment is None
        and isinstance(app.author_store, FilesystemAuthorMutationStore)
        and mount.source.provider == "filesystem"
        and evaluate_author_access("publish", mount.access, app._browser_author_subject()).allowed
    )


def _png(encoded: str) -> bytes:
    if not encoded or len(encoded) > 4_000_000:
        raise ValueError("Choose a still PNG, JPEG or WebP under 3 MB.")
    try:
        raw = base64.b64decode(encoded, validate=True)
        with Image.open(io.BytesIO(raw), formats=("JPEG", "PNG", "WEBP")) as image:
            if max(image.size) > 4096 or getattr(image, "is_animated", False):
                raise ValueError("Choose a still image up to 4096 pixels per side.")
            # Decode the pixels and drop metadata, including GPS and pasted comments.
            clean = ImageOps.exif_transpose(image).convert("RGBA")
            clean.info.clear()
            buffer = io.BytesIO()
            clean.save(buffer, format="PNG")
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError("Choose a valid still PNG, JPEG or WebP image.") from exc
    data = buffer.getvalue()
    if len(data) > 8_000_000:
        raise ValueError("Resize this image to keep its PNG under 8 MB.")
    return data


def import_image(app: DocsApp, encoded: str) -> str:
    """Import sanitized pixels once. Never accept a target path or replace an asset."""
    data = _png(encoded)
    name = hashlib.sha256(data).hexdigest() + ".png"
    folder = app.config.root / "theme/assets/imported-images"
    if folder.resolve() != folder.absolute():
        raise OSError("Public images cannot be imported through a symbolic link.")
    with app._asset_lock:
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / name
        if target.is_symlink():
            raise OSError("The public image cannot be a symbolic link.")
        if target.exists():
            if (
                not target.is_file()
                or target.stat().st_size != len(data)
                or target.read_bytes() != data
            ):
                raise OSError(
                    "The destination already contains a different file. Check the library."
                )
        else:
            # Stage outside the public directory and link atomically, without overwrite.
            with tempfile.NamedTemporaryFile(dir=folder.parent) as temp:
                temp.write(data)
                temp.flush()
                os.link(temp.name, target)
        app.asset_release = app._build_asset_release()
    return f"{_PREFIX}/{name}"
