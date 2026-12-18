"""Pull-request CI event brakes skip expensive proof on draft revisions."""

from __future__ import annotations

from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]

PR_PROOF_EVENTS = {"opened", "reopened", "synchronize", "ready_for_review", "converted_to_draft"}


def test_pages_workflow_skips_expensive_lanes_on_draft_pull_requests() -> None:
    workflow = yaml.safe_load(
        (REPO / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
    )
    triggers = workflow.get("on") or workflow.get(True)

    assert set(triggers["pull_request"]["types"]) == PR_PROOF_EVENTS
    for lane in ("coverage", "browser", "release", "export", "agent"):
        assert workflow["jobs"][lane]["if"] == f"fromJSON(needs.fast.outputs.plan).{lane}"
    for lane in ("fast", "public-safety"):
        assert "if" not in workflow["jobs"][lane]
    assert workflow["jobs"]["contract"]["needs"] == "fast"
    assert workflow["jobs"]["public-safety"]["needs"] == "fast"
    assert "if" not in workflow["jobs"]["contract"]
    public_safety_runs = [
        step["run"]
        for step in workflow["jobs"]["public-safety"]["steps"]
        if isinstance(step.get("run"), str)
    ]
    assert any("make ci-public-safety" in run for run in public_safety_runs)


def test_private_candidate_workflow_has_no_pull_request_or_merge_group_trigger() -> None:
    workflow = yaml.safe_load((REPO / ".github/workflows/private-image.yml").read_text())
    triggers = workflow.get("on") or workflow[True]
    assert set(triggers) == {"push", "workflow_dispatch"}
    assert triggers["push"]["branches"] == ["main"]


def test_preview_reporting_skips_railway_on_drafts_and_removes_on_conversion() -> None:
    workflow = yaml.safe_load(
        (REPO / ".github" / "workflows" / "preview-report.yml").read_text(encoding="utf-8")
    )
    triggers = workflow.get("on") or workflow.get(True)

    assert "converted_to_draft" in triggers["pull_request_target"]["types"]
    report = workflow["jobs"]["report"]
    railway = workflow["jobs"]["railway"]

    assert "converted_to_draft" in report["if"]
    assert "github.event.pull_request.draft == false" in report["if"]
    assert "head.repo.full_name == github.repository" in report["if"]
    assert "user.type != 'Bot'" in report["if"]
    assert "converted_to_draft" in railway["if"]
    assert "github.event.pull_request.draft == false" in railway["if"]
    preview_state = report["env"]["PREVIEW_STATE"]
    assert "converted_to_draft" in preview_state
    assert "'removed'" in preview_state


def test_pull_request_workflows_cancel_superseded_runs_by_pr_number() -> None:
    pages = yaml.safe_load(
        (REPO / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
    )
    private_image = yaml.safe_load(
        (REPO / ".github" / "workflows" / "private-image.yml").read_text(encoding="utf-8")
    )
    concurrency = pages["concurrency"]
    assert "github.event.pull_request.number" in concurrency["group"]
    assert "pages-pr-" in concurrency["group"]
    assert concurrency["cancel-in-progress"] == "${{ github.event_name == 'pull_request' }}"
    # Consolidated proof and steward workflows were folded into pages.yml.
    for path in ("pdf-proof.yml", "pr-image-proof.yml", "steward-network.yml"):
        assert not (REPO / ".github/workflows" / path).exists()
    assert private_image["concurrency"]["cancel-in-progress"] is False

    lifecycle = private_image["concurrency"]
    assert "private-image-lifecycle" in lifecycle["group"]
    assert "github.sha" in lifecycle["group"]


def test_pages_workflow_classifies_pull_requests_from_exact_diffs() -> None:
    workflow = yaml.safe_load(
        (REPO / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
    )
    scope = next(step for step in workflow["jobs"]["fast"]["steps"] if step.get("id") == "scope")

    assert workflow["env"]["PYTHON_GIL"] == "0"
    assert scope["env"]["PYTHON_GIL"] == "1"
    assert scope["run"] == "python scripts/ci_event_plan.py"
    checkout = workflow["jobs"]["fast"]["steps"][0]
    assert checkout["with"]["fetch-depth"] == 0


def test_ci_event_brake_documentation_records_baseline_and_rollback() -> None:
    docs = (REPO / "docs" / "CI.md").read_text(encoding="utf-8")

    assert "## CI event brakes" in docs
    assert "966 workflow runs" in docs
    assert "2,471 unrounded hosted-runner minutes" in docs
    assert "**Rollback:**" in docs
    assert "Convert to draft" in docs
    assert "ready_for_review` uses the same diff" in docs


def test_every_workflow_declares_concurrency_and_pr_workflows_cancel_superseded_runs() -> None:
    workflows_dir = REPO / ".github" / "workflows"
    non_cancelling_release_workflows = {
        "python-publish.yml",
        "private-image.yml",
        "reader-rollout.yml",
    }
    for path in sorted(workflows_dir.glob("*.yml")):
        workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
        concurrency = workflow.get("concurrency")
        assert isinstance(concurrency, dict) and concurrency.get("group"), (
            f"{path.name} must define a concurrency group"
        )
        triggers = workflow.get("on") or workflow.get(True)
        trigger_names = set(triggers)
        cancel = concurrency.get("cancel-in-progress")
        if trigger_names & {"pull_request", "pull_request_target"}:
            assert cancel is True or cancel == "${{ github.event_name == 'pull_request' }}", (
                f"{path.name} runs on pull requests and must cancel superseded runs"
            )
            group = str(concurrency["group"])
            assert "pull_request.number" in group or "github.ref" in group, (
                f"{path.name} PR concurrency group must be keyed by PR number or ref"
            )
        if path.name in non_cancelling_release_workflows:
            assert cancel is False, f"{path.name} must not cancel in-progress release/publish runs"
