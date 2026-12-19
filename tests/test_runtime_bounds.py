from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from furatena.catalog.migrate.config import migrate_config
from furatena.catalog.runtime_bounds import (
    RuntimeBoundError,
    ceiling,
    manifest_runtime,
    widen,
    widen_manifest,
)

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
import release

sys.path.remove(str(REPO / "scripts"))

PACK = """{
  "schema_version": 1,
  "id": "gossip",
  "runtime": ">=0.5.1,<0.8.0"
}
"""


def test_ceiling_is_the_next_minor() -> None:
    assert ceiling("0.8.0") == "0.9.0"
    assert ceiling("0.8.3") == "0.9.0"
    assert ceiling("1.2.0") == "1.3.0"


TARGET_VERSION = "0.8.0"


def test_widen_keeps_lower_bound_and_moves_the_ceiling() -> None:
    target = TARGET_VERSION
    assert widen(">=0.5.1,<0.8.0", target) == f">=0.5.1,<{ceiling(target)}"
    assert widen("<=0.7.9", target) == f"<{ceiling(target)}"
    assert widen("==0.7.0", target) == f">=0.7.0,<{ceiling(target)}"
    assert widen("*", target) == "*"
    assert widen(">=0.5.1,<0.9.0", target) == ">=0.5.1,<0.9.0"
    with pytest.raises(RuntimeBoundError):
        widen(">=0.9.0,<1.0.0", target)


def test_widen_manifest_changes_only_the_runtime_field() -> None:
    updated = widen_manifest(PACK, TARGET_VERSION)
    assert updated == PACK.replace('<0.8.0"', '<0.9.0"')
    assert widen_manifest(updated, TARGET_VERSION) == updated


def test_bundled_packs_admit_the_declared_version() -> None:
    """Fails when a bundled pack would reject the version this checkout declares or ships next."""
    version = release.read_pyproject_version(REPO)
    release.check_bundled_pack_bounds(version, REPO)


def test_preflight_reports_all_rejecting_bundled_packs(tmp_path: Path) -> None:
    paths = [
        tmp_path / "src/furatena/themes/future/presentation-pack.json",
        tmp_path / "app/presentation/future/presentation-pack.json",
    ]
    for path in paths:
        path.parent.mkdir(parents=True)
        path.write_text(PACK, encoding="utf-8")

    with pytest.raises(release.ReleaseError) as error:
        release.check_bundled_pack_bounds("0.8.0", tmp_path)

    for path in paths:
        assert path.relative_to(tmp_path).as_posix() in str(error.value)

    release.widen_bundled_pack_bounds("0.8.0", tmp_path)
    release.check_bundled_pack_bounds("0.8.0", tmp_path)


def test_release_widens_every_bundled_pack(tmp_path: Path) -> None:
    for relative in (
        "src/furatena/themes/docs/presentation-pack.json",
        "src/furatena/themes/vanilla/presentation-pack.json",
        "app/presentation/showcase/presentation-pack.json",
    ):
        path = tmp_path / relative
        path.parent.mkdir(parents=True)
        path.write_text(PACK, encoding="utf-8")
    release.widen_bundled_pack_bounds("0.8.0", tmp_path)
    for manifest in release.bundled_pack_manifests(tmp_path):
        assert manifest_runtime(manifest) == ">=0.5.1,<0.9.0"


def _site_with_pack(tmp_path: Path) -> Path:
    site = tmp_path / "site"
    pack = site / "presentation" / "gossip"
    pack.mkdir(parents=True)
    (site / "docs.yaml").write_text("mounts: []\n", encoding="utf-8")
    (pack / "presentation-pack.json").write_text(PACK, encoding="utf-8")
    return site


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        ("0.8.0", ">=0.5.1,<0.9.0"),
        ("0.9.0", ">=0.5.1,<0.10.0"),
    ],
)
def test_migration_widens_library_pack_bounds_idempotently(
    tmp_path: Path, target: str, expected: str
) -> None:
    site = _site_with_pack(tmp_path)
    manifest = site / "presentation" / "gossip" / "presentation-pack.json"
    results = {r.migration: r for r in migrate_config(site, target_version=target)}
    assert results["widen-pack-runtime"].status == "applied"
    assert results["widen-pack-runtime"].changed == ["presentation/gossip/presentation-pack.json"]
    assert json.loads(manifest.read_text())["runtime"] == expected
    again = {r.migration: r for r in migrate_config(site, target_version=target)}
    assert again["widen-pack-runtime"].status == "unchanged"


def test_migration_dry_run_leaves_pack_untouched(tmp_path: Path) -> None:
    site = _site_with_pack(tmp_path)
    manifest = site / "presentation" / "gossip" / "presentation-pack.json"
    results = {r.migration: r for r in migrate_config(site, write=False)}
    assert results["widen-pack-runtime"].status == "planned"
    assert manifest.read_text() == PACK


def test_migration_before_its_version_is_skipped(tmp_path: Path) -> None:
    site = _site_with_pack(tmp_path)
    migrate_config(site, target_version="0.7.0")
    assert (site / "presentation" / "gossip" / "presentation-pack.json").read_text() == PACK
