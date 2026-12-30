"""Check the shared Pages action without fetching Plume or publishing a site."""

import os
import runpy
import subprocess
import sys
import tomllib
from pathlib import Path
from urllib.request import urlopen

import pytest
import yaml

ACTION = Path(__file__).resolve().parents[1] / ".github/actions/docs-theme-stress"


def test_library_stress_uses_only_staged_files_and_propagates_failures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pages = tmp_path / "guide with spaces"
    (pages / "docs").mkdir(parents=True)
    (pages / "index.html").write_text("Landing")
    (pages / "docs/index.html").write_text("Reader")
    output = tmp_path / "stress"
    monkeypatch.setattr(sys, "argv", ["run.py", "milo-cli", str(pages), str(output)])
    monkeypatch.setenv("PYTHON_GIL", "0")

    def plume(command: list, *, env: dict, check: bool) -> None:
        assert check and "PYTHON_GIL" not in env
        assert command[command.index("plume") :][:3] == ["plume", "theme", "stress"]
        assert command[command.index("--output") + 1] == output
        url = command[command.index("--url") + 1]
        config = command[command.index("--config") + 1]
        data = tomllib.loads(config.read_text())
        assert data["project"]["name"] == "milo-cli"
        settings = data["tool"]["plume"]
        assert set(settings["stress"]) == {"font", "accent", "spacing", "corners"}
        matrix = settings["theme"]
        assert matrix["widths"] == [390, 1280]
        assert matrix["schemes"] == ["light", "dark"]
        assert set(matrix["pages"]) == {"home", "reader"}
        for page, expected in (("home", b"Landing"), ("reader", b"Reader")):
            spec = matrix["pages"][page]
            assert spec["scope"] == ".fura-root"
            assert spec["path"].startswith("/milo-cli/")
            with urlopen(url + spec["path"], timeout=3) as response:
                assert response.read() == expected
        raise subprocess.CalledProcessError(1, command)

    monkeypatch.setattr(subprocess, "run", plume)
    with pytest.raises(subprocess.CalledProcessError):
        runpy.run_path(str(ACTION / "run.py"), run_name="__main__")
    assert os.environ["PYTHON_GIL"] == "0"


@pytest.mark.parametrize("name", ["../other", "milo-cli"])
def test_stress_rejects_bad_prefix_or_missing_reader(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    (tmp_path / "index.html").touch()
    if name != "milo-cli":
        (tmp_path / "docs").mkdir()
        (tmp_path / "docs/index.html").touch()
    monkeypatch.setattr(sys, "argv", ["run.py", name, str(tmp_path), "reports"])
    with pytest.raises(SystemExit, match="2"):
        runpy.run_path(str(ACTION / "run.py"), run_name="__main__")


def test_stress_reports_survive_a_failed_check() -> None:
    run, upload = yaml.safe_load((ACTION / "action.yml").read_text())["runs"]["steps"]
    assert "continue-on-error" not in run and "run.py" in run["run"]
    assert "always()" in upload["if"]
    assert upload["with"]["if-no-files-found"] == "error"
    assert upload["with"]["path"].endswith("/docs-theme-stress/")


def test_library_studio_separates_owned_and_generated_styles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pages = tmp_path / "pages"
    (pages / "docs").mkdir(parents=True)
    (pages / "index.html").write_text("Landing")
    (pages / "docs/index.html").write_text("Reader")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PLUME", "local-plume")
    monkeypatch.setattr(sys, "argv", ["run.py", "example", str(pages), "--studio", "--no-open"])
    calls = []

    def plume(command: list, *, env: dict, check: bool) -> None:
        assert check and "PYTHON_GIL" not in env
        assert command[:3] == ["local-plume", "theme", "studio"]
        assert "--no-open" in command and "--output" not in command
        assert [command[i + 1] for i, arg in enumerate(command) if arg == "--reference-css"] == [
            str(pages / "docs-theme"),
            str(pages / "docs-assets"),
        ]
        config = command[command.index("--config") + 1]
        calls.append(tomllib.loads(config.read_text())["tool"]["plume"].get("design"))

    monkeypatch.setattr(subprocess, "run", plume)
    runpy.run_path(str(ACTION / "run.py"), run_name="__main__")
    (tmp_path / "site/presentation").mkdir(parents=True)
    runpy.run_path(str(ACTION / "run.py"), run_name="__main__")
    assert calls == [None, {"include": ["site/presentation"]}]


def test_studio_stages_a_fresh_export_before_serving(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PLUME", "local-plume")
    monkeypatch.setattr(sys, "argv", ["run.py", "example", "--studio", "--release-feed"])
    steps = []

    def run(command: list, *, env: dict, check: bool) -> None:
        assert check
        if "fura" in command:
            assert "--release-feed" in command
            assert command[command.index("--base-path") + 1] == "/example"
            steps.append("export")
        elif "site/verify_pages.py" in command:
            pages = Path(env["FURA_OUTPUT_ROOT"]) / "pages"
            (pages / "docs").mkdir(parents=True)
            (pages / "index.html").write_text("Landing")
            (pages / "docs/index.html").write_text("Reader")
            steps.append("stage")
        else:
            assert command[:3] == ["local-plume", "theme", "studio"]
            steps.append("serve")

    monkeypatch.setattr(subprocess, "run", run)
    runpy.run_path(str(ACTION / "run.py"), run_name="__main__")
    assert steps == ["export", "stage", "serve"]


def test_docs_runner_and_style_audit_match_the_visual_review_release() -> None:
    root = ACTION.parents[2]
    review = yaml.safe_load((root / ".github/workflows/theme-review.yml").read_text())
    version = review["jobs"]["screens"]["with"]["plume-version"]
    tools = runpy.run_path(str(ACTION / "run.py"))["TOOLS"]
    assert f"plume-pages[visual]=={version}" in tools
    assert f"plume-pages=={version}" in (root / "Makefile").read_text()
