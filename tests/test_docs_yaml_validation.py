"""What an operator sees when docs.yaml is malformed, mistyped, or has unknown keys."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from furatena.catalog.config import load_docs_config
from furatena.catalog.docs_yaml import TOP_LEVEL_KEYS
from furatena.catalog.exceptions import CatalogConfigError

REPO = Path(__file__).resolve().parents[1]

GOOD = """
site:
  name: Example
mounts:
  - id: docs
    label: Documentation
    content_root: content
    default: true
"""


def _site(tmp_path: Path, docs_yaml: str) -> Path:
    root = tmp_path / "site"
    (root / "content" / "docs").mkdir(parents=True)
    (root / "content" / "docs" / "_index.md").write_text("# Docs\n", encoding="utf-8")
    (root / "docs.yaml").write_text(docs_yaml, encoding="utf-8")
    return root


def _fura(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("FURA_", "CHIRP_"))}
    env["PYTHONPATH"] = str(REPO / "src")
    return subprocess.run(
        [sys.executable, "-m", "furatena.cli.entry", "--app-root", str(root), *args],
        capture_output=True,
        text=True,
        env=env,
        cwd=root,
        timeout=120,
    )


def test_good_docs_yaml_still_loads(tmp_path: Path) -> None:
    root = _site(tmp_path, GOOD)
    assert load_docs_config(root / "docs.yaml").site.name == "Example"


def test_malformed_yaml_reports_file_line_and_problem(tmp_path: Path) -> None:
    root = _site(tmp_path, "site:\n  name: [unclosed\n")
    result = _fura(root, "check")
    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert "Traceback" not in output
    assert f"{root / 'docs.yaml'}:" in output
    assert "invalid YAML" in output
    assert "expected valid YAML" in output


def test_wrong_typed_value_reports_key_line_expected_and_found(tmp_path: Path) -> None:
    root = _site(tmp_path, "site:\n  name: Example\nbrand: [1, 2]\n")
    result = _fura(root, "check")
    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert "Traceback" not in output
    assert f"{root / 'docs.yaml'}:3: brand:" in output
    assert (
        "found a list" in output and "expected true, false, or a YAML file inside brand/" in output
    )


@pytest.mark.parametrize("command", ["check", "build"])
@pytest.mark.parametrize(
    ("docs_yaml", "needle"),
    [
        ("- a\n- b\n", "must be a mapping of settings"),
        ("views: [a]\n", "views: wrong type (expected a mapping; found a list)"),
        ("overrides: [a]\n", "overrides: wrong type"),
        ("compose: [a]\n", "compose: wrong type"),
        ("extras: [a]\n", "extras: wrong type"),
        ("standards: [a]\n", "standards:"),
        ("settings_review: maybe\n", "settings_review:"),
        (
            "i18n:\n  languages: 3\n",
            "i18n.languages: wrong type (expected a list; found the number 3)",
        ),
        ("theme:\n  tokens: [x]\n", "theme.tokens: wrong type (expected text; found a list)"),
        ("presentation:\n  skin: [x]\n", "presentation.skin: wrong type"),
        ("views:\n  doc: [a]\n", "views.doc: wrong type"),
        ("shell: [a]\n", "shell: wrong type"),
        (
            "site:\n  home:\n    hero: 3\n",
            "site.home.hero: wrong type (expected a mapping; found the number 3)",
        ),
        ("theme:\n  use: nope\n", "unknown theme pack 'nope'"),
        ("presentation:\n  layout: nope\n", "unknown presentation layout 'nope'"),
    ],
)
def test_bad_docs_yaml_never_prints_a_traceback(
    tmp_path: Path, command: str, docs_yaml: str, needle: str
) -> None:
    root = _site(tmp_path, docs_yaml)
    result = _fura(root, command)
    output = result.stdout + result.stderr
    assert result.returncode != 0, output
    assert "Traceback" not in output, output
    assert str(root / "docs.yaml") in output
    assert needle in output, output


def test_unknown_top_level_key_is_an_error_with_suggestion(tmp_path: Path) -> None:
    root = _site(tmp_path, GOOD + "brandd: true\n")
    result = _fura(root, "check")
    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert "Traceback" not in output
    assert "brandd: unknown top-level key 'brandd'; did you mean 'brand'?" in output


def test_unknown_top_level_key_without_close_match_has_no_suggestion(tmp_path: Path) -> None:
    root = _site(tmp_path, GOOD + "zzzzqqq: true\n")
    with pytest.raises(CatalogConfigError) as info:
        load_docs_config(root / "docs.yaml")
    message = str(info.value)
    assert "unknown top-level key 'zzzzqqq'" in message
    assert "did you mean" not in message
    assert "expected one of" in message


def test_json_output_reports_config_error_without_traceback(tmp_path: Path) -> None:
    root = _site(tmp_path, GOOD + "brandd: true\n")
    result = _fura(root, "check", "--json")
    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert "Traceback" not in output
    assert "fura.config" in output
    assert "did you mean 'brand'?" in output


def test_repo_docs_yaml_files_use_only_known_top_level_keys() -> None:
    import yaml

    paths = [
        p
        for p in REPO.rglob("docs.yaml")
        if ".venv" not in p.parts and ".docs-cache" not in p.parts
    ]
    assert paths
    for path in paths:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        unknown = sorted(str(k) for k in raw if str(k) not in TOP_LEVEL_KEYS)
        assert not unknown, f"{path}: {unknown}"
