"""Contract tests for the open-source PyPI Trusted Publishing workflow."""

from __future__ import annotations

from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
WORKFLOW = REPO / ".github" / "workflows" / "python-publish.yml"


def test_python_publish_workflow_matches_trusted_publishing_pattern() -> None:
    source = WORKFLOW.read_text(encoding="utf-8")
    workflow = yaml.safe_load(source)
    triggers = workflow.get("on") or workflow.get(True)
    jobs = workflow["jobs"]

    assert triggers == {"release": {"types": ["published"]}}
    assert workflow["permissions"] == {"contents": "read"}
    assert workflow["concurrency"]["cancel-in-progress"] is False
    assert set(jobs) == {
        "release-gate",
        "release-qualified-dist",
        "pypi-publish",
        "verify-pypi",
        "reader-rollout",
    }
    rollout = jobs["reader-rollout"]
    assert rollout["needs"] == ["verify-pypi", "release-qualified-dist"]
    assert rollout["permissions"] == dict.fromkeys(
        ("contents", "actions", "checks", "statuses", "pull-requests"), "read"
    )
    called = yaml.safe_load((WORKFLOW.parent / "reader-rollout.yml").read_text())
    assert rollout["permissions"] == called["jobs"]["library"]["permissions"]
    trigger = called.get("on") or called[True]
    assert trigger["workflow_call"]["inputs"]["release-dist-artifact"]["required"] is True
    download = next(
        step
        for step in called["jobs"]["prepare"]["steps"]
        if step.get("uses") == "actions/download-artifact@v4"
    )
    assert download["if"] == "github.event_name == 'release'"
    assert download["with"]["name"] == "${{ inputs.release-dist-artifact }}"
    handoff = "${{ needs.release-qualified-dist.outputs.artifact }}"
    assert rollout["with"]["release-dist-artifact"] == handoff
    assert jobs["pypi-publish"]["steps"][0]["with"]["name"] == handoff
    assert rollout["uses"] == "./.github/workflows/reader-rollout.yml"
    assert "!github.event.release.prerelease" in rollout["if"]

    assert jobs["release-qualified-dist"]["needs"] == ["release-gate"]
    assert jobs["pypi-publish"]["needs"] == ["release-qualified-dist"]
    assert jobs["verify-pypi"]["needs"] == ["pypi-publish"]
    assert jobs["pypi-publish"]["permissions"] == {"id-token": "write"}
    assert jobs["pypi-publish"]["environment"] == {
        "name": "pypi",
        "url": "https://pypi.org/p/furatena",
    }

    # Gate/build/verify need free-threaded Python; publish must not inherit PYTHON_GIL=0
    # (pypa/gh-action-pypi-publish runs a non-free-threaded interpreter).
    assert "env" not in workflow or "PYTHON_GIL" not in workflow.get("env", {})
    assert jobs["release-gate"]["env"]["PYTHON_GIL"] == "0"
    assert jobs["release-qualified-dist"]["permissions"] == {"contents": "read", "actions": "read"}
    assert jobs["verify-pypi"]["env"]["PYTHON_GIL"] == "0"
    assert "PYTHON_GIL" not in jobs["pypi-publish"].get("env", {})

    assert "PYPI_TOKEN" not in source
    assert "pypa/gh-action-pypi-publish@release/v1" in source
    assert "make ci-release" not in source
    assert "uv build" not in source
    retrieve = jobs["release-qualified-dist"]["steps"][1]["run"]
    assert "qualified_python_dist.py retrieve" in retrieve
    assert '"$(git rev-parse HEAD)"' in retrieve
    assert "path: qualified-python-dist/dist/" in source
    assert "furatena.__version__" in source
    assert 'tag="${GITHUB_REF_NAME#v}"' in source
    assert "scripts/release.py check" in source
    assert "--python 3.14t" in source
    assert "fura --version" in source


def test_pypi_verifies_the_generated_project_before_rollout() -> None:
    job = yaml.safe_load(WORKFLOW.read_text())["jobs"]["verify-pypi"]
    script = next(step["run"] for step in job["steps"] if "run" in step)
    commands = [
        'grep -Fxq "Furatena ${version}"',
        'if [[ "$verified" != true ]]',
        'cd "$(mktemp -d)"',
        '--from "furatena==${version}" fura init my-docs',
        "cd my-docs",
        "uv sync --no-cache --python 3.14t",
        'test "$(uv run fura --version)" = "Furatena ${version}"',
        "uv run fura check --content-only --warnings-as-errors",
        'FURA_BASE_URL="https://example.org/manual" uv run fura build',
        "uv run fura evals --questions questions.json --public-dir public",
    ]
    positions = [script.index(command) for command in commands]
    assert positions == sorted(positions)
    assert "--run-reviewed" not in script


def test_pypi_runbook_documents_trusted_publisher_registration() -> None:
    docs = (REPO / "docs" / "PYPI.md").read_text(encoding="utf-8")
    decision = (REPO / "docs" / "OSS_DISTRIBUTION_DECISION.md").read_text(encoding="utf-8")

    assert "Trusted Publishing" in docs
    assert "python-publish.yml" in docs
    assert "Environment name" in docs
    assert "`pypi`" in docs
    assert "lbliii" in docs
    assert "furatena" in docs
    assert "make release VERSION=" in docs
    assert "make release-publish" in docs
    assert "make gh-release" not in docs
    assert "make changelog" not in docs
    assert "MIT" in decision
    assert "Railway" in decision
    assert "kickbacks" in decision.lower() or "marketplace" in decision.lower()


def test_python_qualification_builds_and_checks_once_without_publication_authority() -> None:
    source = (WORKFLOW.parent / "python-qualify.yml").read_text(encoding="utf-8")
    workflow = yaml.safe_load(source)
    triggers = workflow.get("on") or workflow.get(True)
    assert set(triggers) == {"push", "workflow_dispatch"}
    assert triggers["push"]["branches"] == ["main"]
    assert {"Makefile", "pyproject.toml"} <= set(triggers["push"]["paths"])
    assert workflow["permissions"] == {"contents": "read"}
    job = workflow["jobs"]["qualify"]
    assert job["if"] == "github.ref == 'refs/heads/main'"
    assert "permissions" not in job
    assert job["env"]["PYTHON_GIL"] == "0"
    assert source.count("make ci-release") == 1
    assert "uvx twine check dist/*" in source
    assert "FURA_READER_BROWSERS: chromium,webkit,firefox" in source
    assert source.index("make ci-release") < source.index("make ci-migrated-readers")
    assert source.index("make ci-migrated-readers") < source.index(
        "qualified_python_dist.py record"
    )
    assert "id-token" not in source
    assert "pypi-publish" not in source
