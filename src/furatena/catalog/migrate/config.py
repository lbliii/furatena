"""Versioned, idempotent configuration migrations shipped with breaking releases.

Each migration rewrites a site's configuration on disk once. The runtime never
reads the old format: migrations are a one-way rewrite tool, not a compat reader.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import yaml

_MOUNTS_LINE = re.compile(
    r"""^mounts:[ \t]*(?P<value>"[^"]*"|'[^']*'|[^#\s][^#]*?)?[ \t]*(?P<comment>#.*)?$"""
)


class ConfigMigrationError(ValueError):
    """A site cannot be migrated automatically and needs manual review."""


@dataclass
class MigrationResult:
    migration: str
    version: str
    status: str  # "applied", "planned", or "unchanged"
    changed: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {
            "migration": self.migration,
            "version": self.version,
            "status": self.status,
            "changed": list(self.changed),
            "removed": list(self.removed),
        }


def _inline_mounts(
    app_root: Path, docs_yaml: Path, *, write: bool
) -> tuple[str, list[str], list[str]]:
    legacy = app_root / "mounts.yaml"
    docs_text = docs_yaml.read_text(encoding="utf-8") if docs_yaml.is_file() else ""
    docs_raw = yaml.safe_load(docs_text) if docs_text.strip() else {}
    if docs_raw is None:
        docs_raw = {}
    if not isinstance(docs_raw, dict):
        raise ConfigMigrationError(f"{docs_yaml} is not a YAML mapping")
    docs_mounts = docs_raw.get("mounts")

    if not legacy.is_file():
        if isinstance(docs_mounts, str):
            raise ConfigMigrationError(
                f"{docs_yaml} points mounts at {docs_mounts!r}, but that file does not exist"
            )
        return "unchanged", [], []

    legacy_raw = yaml.safe_load(legacy.read_text(encoding="utf-8")) or {}
    if not isinstance(legacy_raw, dict) or set(legacy_raw) != {"mounts"}:
        raise ConfigMigrationError(f"{legacy} must contain only a top-level 'mounts:' list")
    entries = legacy_raw["mounts"]
    if not isinstance(entries, list) or not entries:
        raise ConfigMigrationError(f"{legacy} must contain a nonempty 'mounts:' list")

    if isinstance(docs_mounts, list):
        if docs_mounts != entries:
            raise ConfigMigrationError(
                f"{docs_yaml} already defines inline mounts that differ from {legacy}; review manually"
            )
        if write:
            legacy.unlink()
        return ("applied" if write else "planned"), [], [legacy.name]
    if docs_mounts is not None and not isinstance(docs_mounts, str):
        raise ConfigMigrationError(f"{docs_yaml} has an unsupported 'mounts:' value")
    if isinstance(docs_mounts, str) and Path(docs_mounts).name != "mounts.yaml":
        raise ConfigMigrationError(
            f"{docs_yaml} points mounts at {docs_mounts!r}; only mounts.yaml can be inlined automatically"
        )

    block = yaml.safe_dump({"mounts": entries}, sort_keys=False, default_flow_style=None)
    lines = docs_text.splitlines(keepends=True)
    replaced = False
    output: list[str] = []
    for line in lines:
        match = _MOUNTS_LINE.match(line.rstrip("\r\n"))
        if match and not replaced and isinstance(docs_mounts, str):
            newline = "\r\n" if line.endswith("\r\n") else "\n"
            comment = match.group("comment")
            pieces = block.splitlines()
            if comment:
                pieces[0] = f"{pieces[0]}  {comment}"
            output.append(newline.join(pieces) + newline)
            replaced = True
            continue
        output.append(line)
    if isinstance(docs_mounts, str) and not replaced:
        raise ConfigMigrationError(f"could not find the top-level 'mounts:' line in {docs_yaml}")
    if docs_mounts is None:
        if output and not output[-1].endswith("\n"):
            output[-1] += "\n"
        if output and output[-1].strip():
            output.append("\n")
        output.append(block)
    new_text = "".join(output)
    parsed = yaml.safe_load(new_text) or {}
    if parsed.get("mounts") != entries:
        raise ConfigMigrationError(f"rewriting {docs_yaml} did not produce the expected mounts")
    if write:
        docs_yaml.write_text(new_text, encoding="utf-8")
        legacy.unlink()
    return ("applied" if write else "planned"), [docs_yaml.name], [legacy.name]


@dataclass(frozen=True)
class ConfigMigration:
    id: str
    version: str
    summary: str
    apply: Callable[..., tuple[str, list[str], list[str]]]


MIGRATIONS: tuple[ConfigMigration, ...] = (
    ConfigMigration(
        id="inline-mounts",
        version="0.8.0",
        summary="Move mounts.yaml inline into docs.yaml and delete mounts.yaml",
        apply=_inline_mounts,
    ),
)


def _parts(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", version)[:3])


def migrate_config(
    app_root: Path,
    *,
    docs_yaml: Path | None = None,
    target_version: str | None = None,
    write: bool = True,
) -> list[MigrationResult]:
    """Apply every config migration up to ``target_version`` (default: all). Idempotent."""
    app_root = app_root.resolve()
    docs_yaml = (docs_yaml or app_root / "docs.yaml").resolve()
    results: list[MigrationResult] = []
    for migration in MIGRATIONS:
        if target_version is not None and _parts(migration.version) > _parts(target_version):
            continue
        status, changed, removed = migration.apply(app_root, docs_yaml, write=write)
        results.append(MigrationResult(migration.id, migration.version, status, changed, removed))
    return results
