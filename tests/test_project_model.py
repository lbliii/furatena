"""The project model generates the starter workflow, the quickstart and the runtime check."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from furatena.project.blocks import BLOCKS, expand_commands, render_block
from furatena.project.render import (
    quickstart,
    starter_quickstart,
    strip_command_blocks,
)
from furatena.project.spec import APP_LAYOUT, DEFAULT_SPEC, Step
from furatena.project.sync import documents, sync
from furatena.project.targets import GITHUB_PAGES

REPO = Path(__file__).resolve().parents[1]
STARTERS = ("minimal", "api-portal", "multi-mount", "governed-preview")

# Documents a newcomer reads. Commands here must come from a generated block.
GUARDED = (
    "README.md",
    "content/furatena/docs/get-started/quickstart.md",
    "content/furatena/docs/get-started/installation.md",
    "content/furatena/docs/get-started/standalone-site.md",
    "content/furatena/docs/get-started/one-edit.md",
    "content/furatena/docs/get-started/first-github-pages-deploy.md",
)
RETIRED_COMMAND = re.compile(
    r"(?:"
    r"\bpip install [\"]?furatena(?!\[)"
    r"|\buv venv\b"
    r"|\buv python install\b"
    r"|\bPYTHON_GIL\b"
    r"|\bfura (?:freeze|export)\b"
    r")"
)


def _init(root: Path, starter: str = "minimal") -> None:
    subprocess.run(
        [sys.executable, "-m", "furatena.cli.entry", "init", str(root), "--starter", starter],
        check=True,
        capture_output=True,
        env={**os.environ, "PYTHONPATH": str(REPO / "src")},
    )


def test_pages_workflow_builds_and_deploys_with_pages_permissions() -> None:
    workflow = yaml.safe_load(GITHUB_PAGES.workflow())
    jobs = workflow["jobs"]
    deploy = jobs["deploy"]

    assert deploy["needs"] == "build"
    assert deploy["permissions"] == {"pages": "write", "id-token": "write"}
    assert deploy["environment"]["name"] == "github-pages"
    assert deploy["steps"][-1]["uses"] == "actions/deploy-pages@v5"
    assert "github.event_name != 'pull_request'" in deploy["if"]
    assert "default_branch" in deploy["if"]
    build_uses = [step.get("uses", "") for step in jobs["build"]["steps"]]
    assert "actions/upload-pages-artifact@v5" in build_uses
    build_runs = "\n".join(step.get("run", "") for step in jobs["build"]["steps"])
    assert DEFAULT_SPEC.command(Step.BUILD) in build_runs
    assert "fura freeze" not in build_runs and "fura export" not in build_runs
    assert workflow["permissions"] == {"contents": "read"}


def test_agent_score_reads_the_public_deployment_without_publish_permissions() -> None:
    jobs = yaml.safe_load(GITHUB_PAGES.workflow())["jobs"]
    audit = jobs["agent-score"]
    assert audit["needs"] == "deploy"
    assert audit["permissions"] == {}
    assert "github.event.repository.private == false" in audit["if"]
    assert "vars.FURA_AGENT_SCORE != 'off'" in audit["if"]
    assert "steps.deployment.outputs.page_url" in jobs["deploy"]["outputs"]["page_url"]
    (step,) = audit["steps"]
    assert re.fullmatch(r"lbliii/furatena/\.github/actions/afdocs@[a-f0-9]{40}", step["uses"])
    assert "vars.FURA_BASE_URL || needs.deploy.outputs.page_url" in step["with"]["url"]


def test_pages_workflow_for_an_app_subdirectory_targets_that_app() -> None:
    workflow = yaml.safe_load(GITHUB_PAGES.workflow(layout=APP_LAYOUT))
    upload = next(
        s for s in workflow["jobs"]["build"]["steps"] if "upload-pages" in s.get("uses", "")
    )
    assert upload["with"]["path"] == "app/public"
    assert DEFAULT_SPEC.command(Step.BUILD, APP_LAYOUT) in GITHUB_PAGES.workflow(layout=APP_LAYOUT)


@pytest.mark.parametrize("starter", STARTERS)
def test_every_starter_ships_the_generated_pages_workflow(tmp_path: Path, starter: str) -> None:
    root = tmp_path / starter
    _init(root, starter)

    assert (root / ".github/workflows/docs.yml").read_text() == GITHUB_PAGES.workflow()
    assert (root / ".python-version").read_text().strip() == DEFAULT_SPEC.uv_python


def test_readme_and_starter_readme_share_one_quickstart(tmp_path: Path) -> None:
    root = tmp_path / "site"
    _init(root)
    readme = (REPO / "README.md").read_text()
    starter = (root / "README.md").read_text()

    shared = [DEFAULT_SPEC.command(Step.SERVE), DEFAULT_SPEC.command(Step.BUILD)]
    for command in shared:
        assert command in quickstart()
        assert command in starter_quickstart()
        assert command in readme
        assert command in starter
    assert DEFAULT_SPEC.install() in readme
    assert "<!-- fura:commands starter-quickstart -->" in starter


def test_guided_entry_points_match_the_homepage_and_feedback_form() -> None:
    command = render_block("preview-install").splitlines()[1]
    home = yaml.safe_load((REPO / "data/home.yaml").read_text())
    assert home["quick_start"]["commands"].splitlines()[0] == command
    assert "git+https://github.com/lbliii/furatena.git@main" in command
    for path in GUARDED:
        if path.endswith("first-github-pages-deploy.md"):
            continue
        lines = (REPO / path).read_text().splitlines()
        assert next(line for line in lines if line.startswith("uvx ")) == command
    form = yaml.safe_load((REPO / ".github/ISSUE_TEMPLATE/starter.yml").read_text())
    assert form["body"][-1]["attributes"]["options"][0]["required"] is True
    for doc in ("README.md", "src/furatena/project/templates/starter-readme.md"):
        text = (REPO / doc).read_text()
        assert "issues/new?template=starter.yml" in text
        assert "uv run --quiet python -m furatena.project.starter_info" in text


def test_guide_preview_uses_the_official_install_and_the_pages_check() -> None:
    preview = render_block("guide-preview")
    assert "git+https://github.com/lbliii/furatena.git@main" in preview
    assert "init guide-preview\ncd guide-preview" in preview
    check = DEFAULT_SPEC.run("evals --questions questions.json --public-dir public")
    assert preview.index(DEFAULT_SPEC.command(Step.BUILD)) < preview.index(check)
    assert check in GITHUB_PAGES.workflow()
    assert "--run-reviewed" not in preview


def test_command_blocks_in_the_repository_match_the_model() -> None:
    assert sync(REPO, check=True) == []


def _guarded_files(starter_root: Path) -> list[Path]:
    generated = [starter_root / "README.md", *sorted((starter_root / "content").rglob("*.md"))]
    templates = [p for p in documents(REPO / "src/furatena/project") if p.suffix in {".md", ".yml"}]
    return [REPO / name for name in GUARDED] + generated + templates


def test_guarded_documents_do_not_use_retired_install_or_build_commands(tmp_path: Path) -> None:
    root = tmp_path / "site"
    _init(root)
    offenders: list[str] = []
    for path in _guarded_files(root):
        text = strip_command_blocks(path.read_text(encoding="utf-8"))
        for number, line in enumerate(text.splitlines(), start=1):
            if RETIRED_COMMAND.search(line):
                offenders.append(f"{path.name}:{number}: {line.strip()}")
    assert not offenders, (
        "Write these commands as a <!-- fura:commands NAME --> block so they come from "
        "the project model:\n" + "\n".join(offenders)
    )


def test_every_command_block_names_a_known_block() -> None:
    for path in documents(REPO):
        text = path.read_text(encoding="utf-8")
        for name in re.findall(r"<!-- fura:commands ([a-z-]+)", text):
            assert name in BLOCKS, f"{path}: unknown block {name}"
        assert expand_commands(text) == text or path in sync(REPO, check=True)


def _fura(*args: str, gil: str | None = None) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PYTHONPATH": str(REPO / "src")}
    if gil is not None:
        env["PYTHON_GIL"] = gil
    return subprocess.run(
        [sys.executable, "-m", "furatena.cli.entry", *args],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def test_fura_refuses_to_start_with_the_gil_enabled() -> None:
    completed = _fura("--version", gil="1")

    assert completed.returncode != 0
    assert "free-threaded Python" in completed.stderr
    assert DEFAULT_SPEC.install() in completed.stderr


def test_fura_starts_on_free_threaded_python() -> None:
    completed = _fura("--version", gil="0")

    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.startswith("Furatena ")
