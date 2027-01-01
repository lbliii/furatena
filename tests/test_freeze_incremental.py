"""Observable incremental-freeze fingerprint behavior."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from furatena.catalog.content_profiles import ContentProfile, SectionRule
from furatena.catalog.freeze_incremental import (
    mount_content_fingerprint,
    read_mount_fingerprint,
    write_mount_fingerprint,
)


def _shard(*nodes: SimpleNamespace) -> SimpleNamespace:
    return SimpleNamespace(nodes=list(nodes))


def _node(slug: str, source_path: str, *, profile: str | None = None) -> SimpleNamespace:
    meta = {"profile": profile} if profile is not None else {}
    return SimpleNamespace(slug=slug, source_path=source_path, meta=meta)


def test_missing_source_files_change_the_mount_fingerprint(tmp_path: Path) -> None:
    present = tmp_path / "guide.md"
    present.write_text("# Guide\n", encoding="utf-8")
    shard = _shard(_node("guide", "guide.md"), _node("missing", "missing.md"))
    with_gap = mount_content_fingerprint(shard, tmp_path)
    present_only = mount_content_fingerprint(_shard(_node("guide", "guide.md")), tmp_path)
    assert with_gap != present_only

    (tmp_path / "missing.md").write_text("# Missing\n", encoding="utf-8")
    restored = mount_content_fingerprint(shard, tmp_path)
    assert restored != with_gap


def test_profile_fingerprints_ignore_mapping_key_order(tmp_path: Path) -> None:
    (tmp_path / "guide.md").write_text("# Guide\n", encoding="utf-8")
    shard = _shard(_node("guide", "guide.md", profile="custom"))
    first = {
        "custom": {
            "severity": "warning",
            "name": "custom",
            "sections": [{"role": "steps", "title": "Steps"}],
        }
    }
    second = {
        "custom": {
            "sections": [{"title": "Steps", "role": "steps"}],
            "name": "custom",
            "severity": "warning",
        }
    }
    assert mount_content_fingerprint(shard, tmp_path, profiles=first) == mount_content_fingerprint(
        shard, tmp_path, profiles=second
    )


def test_profile_object_and_canonical_mapping_agree(tmp_path: Path) -> None:
    (tmp_path / "guide.md").write_text("# Guide\n", encoding="utf-8")
    shard = _shard(_node("guide", "guide.md", profile="custom"))
    profile = ContentProfile("custom", (SectionRule("steps", "Steps"),))
    mapping = {
        "custom": {
            "name": "custom",
            "sections": [
                {
                    "role": "steps",
                    "title": "Steps",
                    "aliases": [],
                    "required": False,
                    "repeatable": False,
                }
            ],
            "severity": "warning",
        }
    }
    assert mount_content_fingerprint(
        shard, tmp_path, profiles={"custom": profile}
    ) == mount_content_fingerprint(shard, tmp_path, profiles=mapping)


def test_identical_bytes_under_moved_paths_change_the_fingerprint(tmp_path: Path) -> None:
    (tmp_path / "a.md").write_text("same\n", encoding="utf-8")
    (tmp_path / "b.md").write_text("same\n", encoding="utf-8")
    left = mount_content_fingerprint(_shard(_node("page", "a.md")), tmp_path)
    right = mount_content_fingerprint(_shard(_node("page", "b.md")), tmp_path)
    assert left != right


def test_fingerprint_reads_source_bytes_in_order(tmp_path: Path) -> None:
    (tmp_path / "guide.md").write_bytes(b"abc")
    shard = _shard(_node("guide", "guide.md"))
    first = mount_content_fingerprint(shard, tmp_path)
    (tmp_path / "guide.md").write_bytes(b"abd")
    assert mount_content_fingerprint(shard, tmp_path) != first


def test_corrupt_or_missing_fingerprints_are_stale(tmp_path: Path) -> None:
    mount_dir = tmp_path / "mount"
    mount_dir.mkdir()
    assert read_mount_fingerprint(mount_dir) is None
    fingerprint = mount_dir / "freeze.fingerprint"
    fingerprint.write_bytes(b"\xff\xfe not utf-8")
    assert read_mount_fingerprint(mount_dir) is None
    fingerprint.write_text("   \n", encoding="utf-8")
    assert read_mount_fingerprint(mount_dir) is None


def test_fingerprint_write_replaces_the_previous_file(tmp_path: Path) -> None:
    mount_dir = tmp_path / "mount"
    write_mount_fingerprint(mount_dir, "first-fingerprint")
    write_mount_fingerprint(mount_dir, "second-fingerprint")
    assert read_mount_fingerprint(mount_dir) == "second-fingerprint"
    leftovers = [path.name for path in mount_dir.iterdir() if path.name != "freeze.fingerprint"]
    assert leftovers == []


def test_freeze_hashes_each_dirty_mount_once(tmp_path: Path, monkeypatch) -> None:
    from furatena.catalog import freeze_incremental
    from furatena.catalog.freeze import FreezeCatalogOptions, freeze_catalog
    from furatena.cli.main import main

    site = tmp_path / "site"
    main(["init", str(site), "--name", "Fingerprint catalog"])
    calls = {"count": 0}
    original = freeze_incremental.mount_content_fingerprint

    def counted(shard, content_root, *, profiles=None):
        calls["count"] += 1
        return original(shard, content_root, profiles=profiles)

    monkeypatch.setattr(freeze_incremental, "mount_content_fingerprint", counted)
    frozen = tmp_path / "frozen"
    freeze_catalog(
        FreezeCatalogOptions(site / "docs.yaml", site, site, frozen, workers=1, autodoc=False)
    )
    assert calls["count"] == 1
    fingerprint_files = list(frozen.rglob("freeze.fingerprint"))
    assert fingerprint_files
    assert fingerprint_files[0].read_text(encoding="utf-8").strip()


def test_corrupt_fingerprint_marks_the_mount_dirty(tmp_path: Path) -> None:
    from furatena.catalog.config import load_docs_config
    from furatena.catalog.freeze import FreezeCatalogOptions, freeze_catalog
    from furatena.catalog.freeze_incremental import FreezeTrigger, mount_source_statuses
    from furatena.catalog.registry import CatalogRegistry
    from furatena.cli.main import main

    site = tmp_path / "site"
    main(["init", str(site), "--name", "Stale fingerprint"])
    frozen = tmp_path / "frozen"
    freeze_catalog(
        FreezeCatalogOptions(site / "docs.yaml", site, site, frozen, workers=1, autodoc=False)
    )
    fingerprint = next(frozen.rglob("freeze.fingerprint"))
    fingerprint.write_bytes(b"\xff\xfe")
    docs = load_docs_config(site / "docs.yaml")
    registry = CatalogRegistry(docs.mounts, repo_root=site, app_root=site, autodoc=False)
    status = mount_source_statuses(
        registry,
        frozen,
        renderer_fingerprint="renderer",
        trigger=FreezeTrigger(renderer_changed=False),
    )
    mount_status = next(iter(status.values()))
    assert mount_status["dirty"] is True
    assert "missing_source_fingerprint" in mount_status["drift_reasons"]
