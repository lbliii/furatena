"""Older library snapshots are skipped only when their pack bounds exclude the runtime."""

from __future__ import annotations

import io
import json
import sys
import tarfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from scripts import reader_baselines as rb

sys.path.remove(str(REPO))


def _archive(manifests: dict[str, object]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as tar:
        for name, payload in manifests.items():
            data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("version", "expression", "excluded"),
    [
        ("0.7.0", ">=0.5.1,<0.7.0", True),
        ("0.6.11", ">=0.5.1,<0.7.0", False),
        ("0.7.0", ">=0.5.1,<0.8.0", False),
        ("0.8.0", ">=0.5.1,<0.8.0", True),
        ("0.5.0", ">=0.5.1", True),
        ("0.7.0", "<=0.7.0", False),
        ("0.7.1", "<=0.7.0", True),
        ("0.7.0", "==0.7.0", False),
        ("0.7.0", "==0.6.0", True),
        ("0.7.0", ">0.7.0", True),
        ("0.7.0", "*", False),
        # Malformed or unknown bounds are never treated as proof of exclusion.
        ("0.7.0", "~=0.6", False),
        ("0.7.0", "<0.8.0, >=0.5", False),
        ("0.7.0", "", False),
        ("0.7.0", ">=0.5.1,<0.7.0 ", False),
        ("next", ">=0.5.1,<0.7.0", False),
    ],
)
def test_runtime_excludes_only_when_a_valid_bound_rejects_the_version(
    version: str, expression: str, excluded: bool
) -> None:
    assert rb.runtime_excludes(version, expression) is excluded


def test_site_pack_bounds_reads_only_site_local_manifests() -> None:
    archive = _archive(
        {
            "site/presentation/gossip/presentation-pack.json": {
                "id": "gossip",
                "runtime": ">=0.5.1,<0.7.0",
            },
            "site/presentation/broken/presentation-pack.json": b"{not json",
            "site/presentation/noruntime/presentation-pack.json": {"id": "noruntime"},
            "src/pkg/presentation/other/presentation-pack.json": {"id": "other", "runtime": "<0.1"},
            "site/publisher.txt": b"furatena==0.6.9\n",
        }
    )
    assert rb.site_pack_bounds(archive) == [
        rb.PackBound("site/presentation/gossip/presentation-pack.json", "gossip", ">=0.5.1,<0.7.0")
    ]
    assert rb.site_pack_bounds(_archive({"site/publisher.txt": b"furatena==0.6.9\n"})) == []


def test_previous_snapshot_is_skipped_when_its_pack_excludes_the_runtime() -> None:
    bounds = rb.site_pack_bounds(
        _archive(
            {
                "site/presentation/stride/presentation-pack.json": {
                    "id": "stride",
                    "runtime": ">=0.5.1,<0.7.0",
                }
            }
        )
    )
    reason = rb.previous_snapshot_skip("previous", "pounce", bounds, "0.7.0")
    assert reason is not None
    assert reason.startswith("skipped previous pounce: ")
    assert "'stride'" in reason and ">=0.5.1,<0.7.0" in reason and "0.7.0" in reason


def test_previous_snapshot_runs_when_its_packs_support_the_runtime_or_are_absent() -> None:
    widened = [
        rb.PackBound("site/presentation/stride/presentation-pack.json", "stride", ">=0.5.1,<0.8.0")
    ]
    assert rb.previous_snapshot_skip("previous", "pounce", widened, "0.7.0") is None
    assert rb.previous_snapshot_skip("previous", "zoomies", [], "0.7.0") is None
    unknown = [rb.PackBound("site/presentation/x/presentation-pack.json", "x", "~=0.6")]
    assert rb.previous_snapshot_skip("previous", "x", unknown, "0.7.0") is None


@pytest.mark.parametrize("runtime", [">=0.5.1,<0.7.0", ">=0.5.1,<0.8.0", "*"])
def test_current_snapshot_is_never_skipped(runtime: str) -> None:
    bounds = [rb.PackBound("site/presentation/gossip/presentation-pack.json", "gossip", runtime)]
    assert rb.previous_snapshot_skip("current", "chirp", bounds, "0.7.0") is None


def test_skip_is_recorded_in_log_summary_and_reports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    message = "skipped previous pounce: presentation pack 'stride' requires Furatena >=0.5.1,<0.7.0"
    rb.record_skip(message, tmp_path / "reports" / "pounce")

    assert "::notice title=Older library snapshot skipped::" + message in capsys.readouterr().out
    assert (tmp_path / "reports" / "pounce" / "skipped.txt").read_text() == message + "\n"
    assert message in summary.read_text()


def test_reader_fixture_skips_unsupported_previous_snapshots_before_installing() -> None:
    source = (REPO / "scripts" / "migrated_readers.py").read_text(encoding="utf-8")
    fixture = source.split("def library(", 1)[1].split("\n\ndef ", 1)[0]
    skip_at = fixture.index("previous_snapshot_skip(")
    assert "SNAPSHOT, name, site_pack_bounds(archive), __version__" in fixture
    assert skip_at < fixture.index("installed(lock, SITES.get(name))")
    assert "record_skip(reason, report)" in fixture
    assert "pytest.skip(reason)" in fixture
