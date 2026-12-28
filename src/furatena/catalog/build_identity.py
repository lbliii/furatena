"""Runtime identity for deployed Furatena builds."""

from __future__ import annotations

import json
import os
import re
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

from furatena.catalog.channel_manifest import catalog_fingerprint
from furatena.catalog.content_deployment import current_generation

_RAILWAY_BUILD = Path("/opt/furatena-railway-build")
_PACKAGES = ("bengal-chirp", "bengal-pounce")


def _railway_build() -> tuple[str, str] | None:
    """Read the immutable Git build receipt outside the mounted data volume."""
    try:
        commit, checksum = _RAILWAY_BUILD.read_text(encoding="ascii").splitlines()
    except OSError, ValueError:
        return None
    digest, _, name = checksum.partition("  ")
    if (
        name != "/app/app/frozen/catalog.json"
        or not re.fullmatch(r"[0-9a-f]{40}", commit)
        or not re.fullmatch(r"[0-9a-f]{64}", digest)
    ):
        return None
    return commit, digest


def _content_identity() -> dict[str, Any]:
    state_root = os.environ.get("FURA_CONTENT_STATE_ROOT", "/data/furatena").strip()
    root = Path(state_root).expanduser()
    running_generation = current_generation()
    if running_generation and re.fullmatch(r"[A-Za-z0-9._-]{1,128}", running_generation):
        receipt = root / "generations" / running_generation / "receipt.json"
    else:
        receipt = root / "active" / "receipt.json"
    try:
        payload = json.loads(receipt.read_text(encoding="utf-8"))
    except OSError, ValueError:
        managed = running_generation or os.environ.get("FURA_CONTENT_REPOSITORY", "").strip()
        return {
            "status": "unknown" if managed else "embedded",
            "generation": None,
            "resolved_ref": None,
        }
    if not isinstance(payload, dict):
        return {"status": "unknown", "generation": None, "resolved_ref": None}
    selected_generation = _selected_generation(root)
    return {
        "status": str(payload.get("status") or "unknown"),
        "generation": payload.get("generation"),
        "selected_generation": selected_generation,
        "activation_pending_restart": bool(
            running_generation and selected_generation != running_generation
        ),
        "resolved_ref": payload.get("resolved_ref"),
        "image_digest": payload.get("image_digest"),
        "build_commit": payload.get("build_commit"),
        "promoted_at": payload.get("promoted_at"),
    }


def _selected_generation(root: Path) -> str | None:
    try:
        target = (root / "active").resolve(strict=True)
    except OSError:
        return None
    generations = (root / "generations").resolve()
    return target.name if target.is_relative_to(generations) else None


def _package_version(distribution: str) -> str:
    try:
        return version(distribution)
    except PackageNotFoundError:
        return "unknown"


def deployed_build_identity(catalog: Any) -> dict[str, Any]:
    """Describe the code, server stack, and frozen graph serving this request."""
    git_sha = (
        os.environ.get("FURA_BUILD_GIT_SHA")
        or os.environ.get("RAILWAY_GIT_COMMIT_SHA")
        or "unknown"
    ).strip()
    receipt = _railway_build()
    content = _content_identity()
    if receipt and content["status"] == "embedded":
        content.update(resolved_ref=receipt[0], catalog_sha256=receipt[1])
    build: dict[str, Any] = {
        "content": content,
        "distribution": os.environ.get("FURA_DISTRIBUTION", "source").strip() or "source",
        "git_sha": git_sha or "unknown",
        "image": {
            "channel": os.environ.get("FURA_IMAGE_CHANNEL", "development").strip() or "development",
            "digest": os.environ.get("FURA_IMAGE_DIGEST", "unknown").strip() or "unknown",
            "version": os.environ.get("FURA_IMAGE_VERSION", "development").strip() or "development",
        },
        "packages": {distribution: _package_version(distribution) for distribution in _PACKAGES},
        "freeze_fingerprint": catalog_fingerprint(catalog),
    }
    if receipt:
        build["distribution"] = "source"
        deployed = os.environ.get("RAILWAY_GIT_COMMIT_SHA", "").strip()
        build["railway"] = {
            "build_commit": receipt[0],
            "deployment_commit": deployed if re.fullmatch(r"[0-9a-f]{40}", deployed) else None,
        }
    return build
