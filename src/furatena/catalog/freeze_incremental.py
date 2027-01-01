"""Incremental freeze helpers — skip unchanged mount shards."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import tempfile
from dataclasses import asdict, dataclass, is_dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from furatena.catalog.registry import CatalogRegistry

from furatena.catalog.deployment_manifest import (
    DeploymentManifest,
    collect_deployment_artifacts,
    write_deployment_manifest,
)


@dataclass(frozen=True, slots=True)
class FreezeTrigger:
    """Reasons a freeze may rebuild mounts even when source bytes match."""

    renderer_changed: bool
    full_rebuild: bool = False
    autodoc_changed: bool = False


class _Digest(Protocol):
    def update(self, data: bytes, /) -> None: ...


_FINGERPRINT_READ_SIZE = 1024 * 1024
_MISSING_FILE = b"\x00"
_PRESENT_FILE = b"\x01"


def _frame(digest: _Digest, payload: bytes) -> None:
    digest.update(len(payload).to_bytes(8, "big"))
    digest.update(payload)


def _canonical_profile_bytes(profile: object) -> bytes:
    payload: object
    if is_dataclass(profile) and not isinstance(profile, type):
        payload = asdict(profile)
    else:
        payload = profile
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode()


def _hash_source_file(digest: _Digest, path: Path) -> None:
    if not path.is_file():
        digest.update(_MISSING_FILE)
        return
    try:
        handle = path.open("rb")
    except OSError:
        digest.update(_MISSING_FILE)
        return
    digest.update(_PRESENT_FILE)
    read = 0
    with handle:
        while chunk := handle.read(_FINGERPRINT_READ_SIZE):
            digest.update(chunk)
            read += len(chunk)
    digest.update(read.to_bytes(8, "big"))


def mount_content_fingerprint(
    shard, content_root: Path, *, profiles: dict[str, Any] | None = None
) -> str:
    """Hash indexed source files for a mount shard."""
    digest = hashlib.sha256()
    profile_frames: dict[str, bytes] = {}
    for node in sorted(shard.nodes, key=lambda item: item.slug):
        rel = (node.source_path or "").strip()
        if not rel:
            continue
        # Moves between sections can preserve both the filename and bytes.
        _frame(digest, rel.encode())
        _hash_source_file(digest, content_root / rel)
        # A team can change searchable aliases without touching page bytes.
        name = getattr(node, "meta", {}).get("profile")
        if profiles is not None and isinstance(name, str):
            framed = profile_frames.get(name)
            if framed is None:
                framed = _canonical_profile_bytes(profiles.get(name))
                profile_frames[name] = framed
            _frame(digest, framed)
    return digest.hexdigest()[:16]


def read_mount_fingerprint(mount_dir: Path) -> str | None:
    path = mount_dir / "freeze.fingerprint"
    if not path.is_file():
        return None
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return None
    return text.strip() or None


def write_mount_fingerprint(mount_dir: Path, fingerprint: str) -> None:
    mount_dir.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".freeze.fingerprint.", dir=mount_dir)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(fingerprint + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp_name, mount_dir / "freeze.fingerprint")
    except Exception:
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise


def mount_source_statuses(
    registry: CatalogRegistry,
    out_dir: Path,
    *,
    renderer_fingerprint: str,
    trigger: FreezeTrigger,
) -> dict[str, dict[str, Any]]:
    """Return per-mount source sync state for the next freeze."""
    statuses: dict[str, dict[str, Any]] = {}
    health_by_mount = {
        item["id"]: item
        for item in getattr(registry, "source_health", lambda: {"mounts": []})().get("mounts", [])
        if isinstance(item, dict) and item.get("id")
    }
    for mount in registry.mounts:
        mount_dir = out_dir / "mounts" / mount.id
        shard = registry._shards.get(mount.id)
        health = health_by_mount.get(mount.id, {})
        current = (
            mount_content_fingerprint(shard, mount.content_root, profiles=registry.profiles)
            if shard is not None
            else None
        )
        previous = read_mount_fingerprint(mount_dir)
        drift_reasons: list[str] = []
        if trigger.full_rebuild:
            drift_reasons.append("full_rebuild")
        if trigger.renderer_changed:
            drift_reasons.append("renderer")
        if trigger.autodoc_changed and mount.default:
            drift_reasons.append("autodoc")
        if shard is None:
            drift_reasons.append("source_unavailable")
        elif previous is None:
            drift_reasons.append("missing_source_fingerprint")
        elif previous != current:
            drift_reasons.append("content")

        git = mount.source.git
        statuses[mount.id] = {
            "mount": mount.id,
            "provider": _mount_provider(shard),
            "source_repo": git.repo if git is not None else None,
            "source_ref": (git.resolved_ref or git.ref) if git is not None else None,
            "source_url": git.source_url if git is not None else None,
            "status": "failed" if shard is None else "pending" if drift_reasons else "skipped",
            "dirty": bool(drift_reasons) and shard is not None,
            "drift_reasons": drift_reasons,
            "content_fingerprint": current,
            "previous_content_fingerprint": previous,
            "renderer_fingerprint": renderer_fingerprint,
            "renderer_changed": trigger.renderer_changed,
            "page_count": len(shard.nodes) if shard is not None else 0,
            "source_root": mount.content_root.as_posix(),
            "url_prefix": mount.url_prefix,
            "health_status": health.get("status"),
            "source_error": (health.get("source") or {}).get("error") if health else None,
            "index_error": (health.get("index") or {}).get("error") if health else None,
        }
    return statuses


def _mount_provider(shard) -> str:
    for node in getattr(shard, "nodes", ()):
        provider = (getattr(node, "meta", {}) or {}).get("source_provider")
        if provider not in (None, ""):
            return str(provider)
    return "filesystem"


def set_mount_freeze_status(
    status: dict[str, Any],
    freeze_status: str,
    *,
    error: str | None = None,
) -> None:
    """Record the outcome for one mount without dropping pre-freeze drift context."""
    status["status"] = freeze_status
    if freeze_status in {"frozen", "skipped"}:
        status["dirty"] = False
    if error:
        status["error"] = error


def dirty_mount_ids(
    registry: CatalogRegistry,
    out_dir: Path,
    *,
    renderer_changed: bool,
) -> list[str]:
    """Return mount ids that need re-freezing."""
    if renderer_changed:
        return [mount.id for mount in registry.mounts]

    dirty: list[str] = []
    for mount in registry.mounts:
        mount_dir = out_dir / "mounts" / mount.id
        shard = registry._shards.get(mount.id)
        if shard is None:
            continue
        fingerprint = mount_content_fingerprint(
            shard, mount.content_root, profiles=registry.profiles
        )
        if read_mount_fingerprint(mount_dir) != fingerprint:
            dirty.append(mount.id)
    return dirty


def write_freeze_manifest(
    out_dir: Path,
    *,
    dirty_mounts: list[str],
    total_pages: int,
    mount_statuses: dict[str, dict[str, Any]] | None = None,
    renderer_fingerprint: str | None = None,
    renderer_changed: bool = False,
    edition_statuses: list[dict[str, Any]] | None = None,
    presentation: dict[str, Any] | None = None,
) -> None:
    mounts = [
        mount_dir.name for mount_dir in sorted((out_dir / "mounts").glob("*")) if mount_dir.is_dir()
    ]
    public_statuses = (
        [_public_status(status) for _mount_id, status in sorted(mount_statuses.items())]
        if mount_statuses is not None
        else []
    )
    renderer = (
        {"fingerprint": renderer_fingerprint, "changed": renderer_changed}
        if renderer_fingerprint is not None
        else {}
    )
    artifact_paths = [
        path.relative_to(out_dir)
        for path in out_dir.rglob("*")
        if path.is_file() and path.name != "freeze.manifest.json"
    ]
    extensions: dict[str, Any] = {
        "dirty_mounts": dirty_mounts,
        "mounts": mounts,
    }
    if renderer_fingerprint is not None:
        extensions["renderer"] = renderer
    if mount_statuses is not None:
        extensions["mount_status"] = public_statuses
    if edition_statuses is not None:
        extensions["edition_shards"] = edition_statuses
    if presentation is not None:
        extensions["presentation"] = presentation
    write_deployment_manifest(
        out_dir / "freeze.manifest.json",
        DeploymentManifest(
            target="freeze",
            mode="freeze",
            page_count=total_pages,
            artifacts=collect_deployment_artifacts(out_dir, artifact_paths),
            fingerprints={"renderer": renderer_fingerprint or ""},
            sync={
                "dirty_mounts": dirty_mounts,
                "mounts": mounts,
                "mount_status": public_statuses,
                "renderer_changed": renderer_changed,
                **({"edition_shards": edition_statuses} if edition_statuses is not None else {}),
                **({"presentation": presentation} if presentation is not None else {}),
            },
            extensions=extensions,
        ),
    )


def _public_status(status: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in status.items() if key not in {"dirty", "source_root"}}
