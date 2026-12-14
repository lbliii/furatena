"""GitHub preview reporting is writable, idempotent, and fork-safe."""

from __future__ import annotations

from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]


def test_preview_reporting_workflow_uses_trusted_default_branch_code() -> None:
    path = REPO / ".github" / "workflows" / "preview-report.yml"
    workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
    triggers = workflow.get("on") or workflow.get(True)

    assert set(triggers) == {
        "pull_request_target",
        "repository_dispatch",
        "workflow_dispatch",
    }
    assert "paths" not in triggers["pull_request_target"]
    assert {"closed", "converted_to_draft", "ready_for_review", "labeled"} <= set(
        triggers["pull_request_target"]["types"]
    )
    scope = workflow["jobs"]["scope"]
    assert scope["permissions"] == {"contents": "read"}
    assert "env" not in scope
    assert scope["steps"][0]["with"] == {
        "ref": "${{ github.event.repository.default_branch }}",
        "fetch-depth": 1,
    }
    assert [step.get("run") for step in scope["steps"] if "run" in step] == [
        "python3 scripts/ci_preview_scope.py"
    ]
    assert workflow["jobs"]["report"]["needs"] == "scope"
    assert "needs.scope.outputs.report == 'true'" in workflow["jobs"]["report"]["if"]
    assert set(workflow["jobs"]["railway"]["needs"]) == {"scope", "report", "fast-proof"}
    assert "needs.scope.outputs.configure == 'true'" in workflow["jobs"]["railway"]["if"]
    fast = workflow["jobs"]["fast-proof"]
    assert fast["needs"] == "scope" and fast["if"] == "needs.scope.outputs.configure == 'true'"
    assert fast["permissions"] == {"contents": "read", "actions": "read", "pull-requests": "read"}
    assert fast["steps"][0]["with"]["ref"] == "${{ github.event.repository.default_branch }}"
    assert fast["steps"][1]["run"] == "python3 scripts/ci_preview_fast.py"
    assert "RAILWAY" not in str(fast)
    assert workflow["permissions"] == {
        "contents": "read",
        "checks": "write",
        "pull-requests": "write",
    }
    report = workflow["jobs"]["report"]
    assert "head.repo.full_name == github.repository" in report["if"]
    assert "user.type != 'Bot'" in report["if"]
    assert "converted_to_draft" in report["if"]
    assert "github.event.pull_request.draft == false" in report["if"]
    checkout = report["steps"][0]
    assert checkout["with"]["ref"] == "${{ github.event.repository.default_branch }}"

    assert workflow["concurrency"]["cancel-in-progress"] is True
    group = workflow["concurrency"]["group"]
    assert "github.event.label.name != 'preview'" in group
    assert "format('preview-ignored-label-{0}', github.run_id)" in group
    assert "format('preview-report-{0}', github.event.pull_request.number" in group
    assert "github.event.label.name == 'preview'" in scope["if"]
    railway = workflow["jobs"]["railway"]
    assert "head.repo.full_name == github.repository" in railway["if"]
    assert "user.type != 'Bot'" in railway["if"]
    assert "converted_to_draft" in railway["if"]
    assert "github.event.pull_request.draft == false" in railway["if"]
    assert railway["env"]["RAILWAY_API_TOKEN"] == "${{ secrets.RAILWAY_API_TOKEN }}"
    assert "FURA_PREVIEW_AUTH_TOKEN" not in railway["env"]
    assert railway["timeout-minutes"] == 10
    assert railway["steps"][0]["with"]["ref"] == ("${{ github.event.repository.default_branch }}")
    commands = [step.get("run", "") for step in railway["steps"]]
    assert "npm install --global @railway/cli@5.30.4" in commands
    assert any("scripts/railway_preview_controller.py" in command for command in commands)
    assert any("--timeout-seconds 480" in command for command in commands)


def test_reporter_upserts_one_check_and_marker_comment() -> None:
    script = (REPO / "src/furatena/catalog/preview_reporting.py").read_text(encoding="utf-8")

    assert 'CHECK_NAME = "Furatena preview conformance"' in script
    assert 'COMMENT_MARKER = "<!-- furatena-preview -->"' in script
    assert "api.patch(f\"/check-runs/{existing['id']}\"" in script
    assert "api.patch(f\"/issues/comments/{existing_comment['id']}\"" in script
    assert "FURA_PREVIEW_AUTH_TOKEN" in script
    assert (
        "token" not in script.partition("def _check_payload")[2].partition("def _check_summary")[0]
    )


def test_cleanup_verifies_removal_separately_from_provisioning() -> None:
    jobs = yaml.safe_load((REPO / ".github/workflows/preview-report.yml").read_text())["jobs"]
    report = jobs["report"]
    assert "RAILWAY_API_TOKEN" not in report["env"]
    assert "FURA_PREVIEW_AUTH_TOKEN" not in report["env"]
    steps = report["steps"]
    verify = next(step for step in steps if "--verify-removal" in step.get("run", ""))
    assert verify["if"] == "env.PREVIEW_STATE == 'removed'"
    assert verify["env"] == {"RAILWAY_API_TOKEN": "${{ secrets.RAILWAY_API_TOKEN }}"}
    assert jobs["railway"]["env"]["RAILWAY_PROJECT_ID"] in verify["run"]
    assert jobs["railway"]["env"]["RAILWAY_SERVICE_ID"] in verify["run"]
    publish = next(step for step in steps if "scripts/preview_report.py" in step.get("run", ""))
    assert publish["if"] == "env.PREVIEW_STATE != 'removed'"
    assert "RAILWAY_API_TOKEN" not in publish["env"]
    configure = jobs["railway"]["steps"][-1]["run"]
    assert "github.event.pull_request.user.id == github.event.repository.owner.id" in configure
    assert "github.event_name == 'workflow_dispatch'" in configure
    assert "--require-environment" in configure
