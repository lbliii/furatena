"""Release support policy and public-surface contracts."""

from __future__ import annotations

import importlib
import json
import os
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
POLICY_PATH = ROOT / "docs" / "support-policy.json"


def _policy() -> dict[str, object]:
    return json.loads(POLICY_PATH.read_text(encoding="utf-8"))


def test_python_support_metadata_matches_free_threaded_release_runtime() -> None:
    policy = _policy()
    python_policy = policy["python"]
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]

    assert policy["release_line"] == project["version"].rsplit(".", 1)[0]
    assert project["requires-python"] == python_policy["requires_python"]
    assert sys.implementation.name == python_policy["implementation"].lower()
    assert f"{sys.version_info.major}.{sys.version_info.minor}" == python_policy["version"]
    assert os.environ.get("PYTHON_GIL") == "0"
    gil_probe = getattr(sys, "_is_gil_enabled", None)
    assert callable(gil_probe), "support policy requires a free-threaded CPython build"
    assert gil_probe() is python_policy["gil_enabled"]


def test_machine_readable_public_python_exports_match_modules() -> None:
    public_python = _policy()["public_python"]

    for module_name, expected_symbols in public_python.items():
        module = importlib.import_module(module_name)
        assert sorted(module.__all__) == sorted(expected_symbols)
        for symbol in expected_symbols:
            assert hasattr(module, symbol), f"{module_name}.{symbol} is not importable"


def test_policy_defines_every_required_contract_and_deprecation_window() -> None:
    policy = _policy()
    documents = policy["contract_documents"]
    assert set(documents) == {
        "cli",
        "config",
        "dcp",
        "mcp",
        "source_adapters",
        "themes",
    }
    for relative_path in documents.values():
        assert (ROOT / relative_path).is_file()

    deprecation = policy["deprecation"]
    assert deprecation["minimum_days"] >= 90
    assert deprecation["minimum_minor_releases"] >= 2


@pytest.fixture
def release_script(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return importlib.import_module("release")


@pytest.mark.parametrize(
    ("version", "expected"), [("0.7.1", "0.7"), ("0.8.0", "0.8"), ("1.0.0", "1.0")]
)
def test_release_synchronizes_support_line_without_changing_policy(
    tmp_path: Path, release_script, version: str, expected: str
) -> None:
    policy = {**_policy(), "release_line": "0.7"}
    path = tmp_path / release_script.SUPPORT_POLICY_PATH
    path.parent.mkdir()
    original_text = json.dumps(policy, ensure_ascii=False, indent=2) + "\n"
    path.write_text(original_text, encoding="utf-8")

    release_script.sync_support_policy(tmp_path, version)

    assert json.loads(path.read_text(encoding="utf-8")) == {**policy, "release_line": expected}
    assert path.read_text(encoding="utf-8") == original_text.replace(
        f'"release_line": "{policy["release_line"]}"', f'"release_line": "{expected}"'
    )


def test_release_gate_rejects_a_stale_support_line(tmp_path: Path, release_script) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "0.8.0"\n', encoding="utf-8")
    (tmp_path / "uv.lock").write_text(
        '[[package]]\nname = "furatena"\nversion = "0.8.0"\n', encoding="utf-8"
    )
    openapi = tmp_path / "app/reference-data/openapi.json"
    openapi.parent.mkdir(parents=True)
    openapi.write_text('{"info": {"version": "0.8.0"}}\n', encoding="utf-8")
    policy_path = tmp_path / release_script.SUPPORT_POLICY_PATH
    policy_path.parent.mkdir()
    policy_path.write_text('{"release_line": "0.7"}\n', encoding="utf-8")

    with pytest.raises(
        release_script.ReleaseError, match=r"docs/support-policy\.json.*expected '0\.8'"
    ):
        release_script.check_versions(root=tmp_path, tag="v0.8.0")

    release_script.sync_support_policy(tmp_path, "0.8.0")
    assert release_script.check_versions(root=tmp_path, tag="v0.8.0") == "0.8.0"
