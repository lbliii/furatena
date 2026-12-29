"""Regression coverage for the release archive inventory."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest


def test_wheel_requires_runtime_json_but_not_generated_caches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from scripts.check_distributions import _assert_archive_complete, _runtime_paths

    source = tmp_path / "src"
    corpus = source / "furatena/catalog/eval_datasets/v1/corpus"
    corpus.mkdir(parents=True)
    resource = corpus / "examples.json"
    resource.write_text("{}", encoding="utf-8")
    wheel = tmp_path / "furatena-0.1-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.write(resource, resource.relative_to(source))

    expected = _runtime_paths(tmp_path)
    _assert_archive_complete(wheel, expected)
    for cache in (".docs-cache", ".docs-cache-test", "__pycache__"):
        shards = corpus / cache / "link-reconciliation/v1/shards"
        shards.mkdir(parents=True)
        (shards / "generated.json").write_text("{}", encoding="utf-8")

    assert _runtime_paths(tmp_path) == expected
    (corpus / "required.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError, match=r"corpus/required\.json"):
        _assert_archive_complete(wheel, _runtime_paths(tmp_path))


def test_wheel_rejects_stale_theme_assets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from scripts.check_distributions import _assert_archive_complete

    wheel = tmp_path / "furatena-0.1-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("furatena/__init__.py", "")
        archive.writestr("furatena/themes/removed/skin.css", "body {}")
    with pytest.raises(RuntimeError, match="stale runtime files"):
        _assert_archive_complete(wheel, {"furatena/__init__.py"})


def test_release_proof_stops_before_running_cli_on_draft_leak(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from scripts.check_distributions import _PRIVATE_MARKER, _check_starter_release

    target = tmp_path / "public/search/results.json"
    target.parent.mkdir(parents=True)
    target.write_text(_PRIVATE_MARKER)
    with pytest.raises(RuntimeError, match=r"public/search/results\.json"):
        _check_starter_release("must-not-run", tmp_path, {})
