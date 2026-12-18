"""Versioned configuration migrations: inline mounts.yaml into docs.yaml."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from furatena.catalog.migrate.config import ConfigMigrationError, migrate_config

DOCS = """site:
  name: Example
  tagline: Kept
mounts: mounts.yaml
compose:
  collection:
    data: data/collections.yaml
"""
MOUNTS = """mounts:
  - id: docs
    label: Documentation
    content_root: content
    default: true
    extensions: [".md"]
"""


def _site(tmp_path: Path, docs: str = DOCS, mounts: str | None = MOUNTS) -> Path:
    (tmp_path / "docs.yaml").write_text(docs, encoding="utf-8")
    if mounts is not None:
        (tmp_path / "mounts.yaml").write_text(mounts, encoding="utf-8")
    return tmp_path


def test_inline_mounts_rewrites_docs_and_removes_legacy_file(tmp_path: Path) -> None:
    root = _site(tmp_path)
    result = next(r for r in migrate_config(root) if r.migration == "inline-mounts")
    assert result.status == "applied"
    assert not (root / "mounts.yaml").exists()
    text = (root / "docs.yaml").read_text(encoding="utf-8")
    assert "mounts: mounts.yaml" not in text
    assert "tagline: Kept" in text
    assert "compose:" in text
    loaded = yaml.safe_load(text)
    assert loaded["mounts"] == yaml.safe_load(MOUNTS)["mounts"]


def test_inline_mounts_is_idempotent(tmp_path: Path) -> None:
    root = _site(tmp_path)
    migrate_config(root)
    before = (root / "docs.yaml").read_text(encoding="utf-8")
    result = next(r for r in migrate_config(root) if r.migration == "inline-mounts")
    assert result.status == "unchanged"
    assert (root / "docs.yaml").read_text(encoding="utf-8") == before


def test_dry_run_writes_nothing(tmp_path: Path) -> None:
    root = _site(tmp_path)
    result = next(r for r in migrate_config(root, write=False) if r.migration == "inline-mounts")
    assert result.status == "planned"
    assert (root / "mounts.yaml").is_file()
    assert (root / "docs.yaml").read_text(encoding="utf-8") == DOCS


def test_conflicting_inline_mounts_need_review(tmp_path: Path) -> None:
    docs = "mounts:\n  - id: other\n    content_root: content\n"
    root = _site(tmp_path, docs=docs)
    with pytest.raises(ConfigMigrationError, match="differ"):
        migrate_config(root)
    assert (root / "mounts.yaml").is_file()


def test_target_version_before_migration_skips_it(tmp_path: Path) -> None:
    root = _site(tmp_path)
    assert migrate_config(root, target_version="0.7.0") == []
    assert (root / "mounts.yaml").is_file()
