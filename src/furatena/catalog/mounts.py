"""Inline mount configuration for docs.yaml."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from furatena.catalog.access import AccessPolicy
from furatena.catalog.exceptions import CatalogConfigError
from furatena.catalog.sources.types import GitEditionPolicy, MountSourceConfig

__all__ = ["MOUNTS_YAML_REMOVED_ERROR", "MountConfig", "load_mounts", "parse_mounts"]

MOUNTS_YAML_REMOVED_ERROR = (
    "Separate mounts.yaml files and 'mounts: <path>' strings are no longer supported. "
    "Define mounts inline in docs.yaml under a 'mounts:' list, or omit 'mounts:' to use "
    "the default content/ directory.\n\n"
    "Example in docs.yaml:\n"
    "mounts:\n"
    "  - id: docs\n"
    "    label: Documentation\n"
    "    content_root: content\n"
    "    default: true"
)


@dataclass(frozen=True, slots=True)
class MountConfig:
    """One documentation mount in a federated portal."""

    id: str
    label: str
    content_root: Path
    url_prefix: str = ""
    default: bool = False
    source: MountSourceConfig = field(default_factory=MountSourceConfig)
    access: AccessPolicy = field(default_factory=AccessPolicy)
    editions: GitEditionPolicy | None = None


def _normalize_prefix(prefix: str) -> str:
    cleaned = prefix.strip()
    if not cleaned or cleaned == "/":
        return ""
    cleaned = "/" + cleaned.strip("/")
    return f"{cleaned}/"


def _default_mount(base_dir: Path) -> tuple[MountConfig, ...]:
    source = MountSourceConfig.from_mount_dict(
        {
            "extensions": [".md", ".mdx", ".html"],
            "format_map": {
                ".md": "patitas-markdown",
                ".mdx": "mdx",
                ".html": "html",
            },
        }
    )
    return (
        MountConfig(
            id="docs",
            label="Documentation",
            content_root=(base_dir / "content").resolve(),
            default=True,
            source=source,
        ),
    )


def parse_mounts(
    raw_mounts: object,
    *,
    base_dir: Path,
    config_path: Path | None = None,
) -> tuple[MountConfig, ...]:
    """Parse inline mounts: from docs.yaml or return the default content/ mount."""
    legacy_file = base_dir / "mounts.yaml"
    if legacy_file.is_file():
        raise CatalogConfigError(
            MOUNTS_YAML_REMOVED_ERROR,
            path=legacy_file,
            operation="load mounts",
        )
    if raw_mounts is None:
        return _default_mount(base_dir)
    if isinstance(raw_mounts, str) or not isinstance(raw_mounts, list):
        raise CatalogConfigError(
            MOUNTS_YAML_REMOVED_ERROR,
            path=config_path or base_dir / "docs.yaml",
            operation="load mounts",
        )
    mounts: list[MountConfig] = []
    for item in raw_mounts:
        if not isinstance(item, dict):
            continue
        mount_id = str(item.get("id") or "").strip()
        if not mount_id:
            continue
        source_config = MountSourceConfig.from_mount_dict(item)
        edition_policy = GitEditionPolicy.from_mount_dict(
            item,
            mount_id=mount_id,
            git_backed=source_config.git is not None,
        )
        content_raw = str(item.get("content_root") or "").strip()
        if content_raw:
            content_root = Path(content_raw)
        elif source_config.git is not None:
            content_root = base_dir / ".docs-cache" / "sources" / mount_id / "repo"
            if source_config.git.path:
                content_root = content_root / source_config.git.path
        else:
            content_root = Path("content")
        if not content_root.is_absolute():
            content_root = base_dir / content_root
        content_root = content_root.resolve()
        mounts.append(
            MountConfig(
                id=mount_id,
                label=str(item.get("label") or mount_id),
                content_root=content_root,
                url_prefix=_normalize_prefix(str(item.get("url_prefix") or "")),
                default=bool(item.get("default")),
                source=source_config,
                access=AccessPolicy.from_mount_dict(item),
                editions=edition_policy,
            )
        )
    if not mounts:
        raise CatalogConfigError(
            MOUNTS_YAML_REMOVED_ERROR,
            path=config_path or base_dir / "docs.yaml",
            operation="load mounts",
        )
    return tuple(mounts)


def load_mounts(config_path: Path, *, repo_root: Path | None = None) -> tuple[MountConfig, ...]:
    """Load inline mount definitions from docs.yaml."""
    del repo_root
    if config_path.name == "mounts.yaml":
        raise CatalogConfigError(
            MOUNTS_YAML_REMOVED_ERROR,
            path=config_path,
            operation="load mounts",
        )
    if not config_path.is_file():
        return _default_mount(config_path.parent)
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        return _default_mount(config_path.parent)
    return parse_mounts(raw.get("mounts"), base_dir=config_path.parent, config_path=config_path)
