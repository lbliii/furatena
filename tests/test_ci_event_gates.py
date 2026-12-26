"""Exercise the Pages event planner and stable result through the workflow commands."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "scripts"
ALWAYS = {"fast", "contract", "public-safety"}
PRIMARY = ALWAYS | {"coverage", "export", "browser", "agent", "release", "pdf", "image"}
MAIN = "refs/heads/main"


def git(repo: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


def commit(repo: Path, name: str, content: str) -> str:
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    git(repo, "add", "--", name)
    git(repo, "commit", "-qm", "fixture")
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def history(tmp_path: Path) -> tuple[Path, str, str]:
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "Fixture")
    git(repo, "config", "user.email", "fixture@example.invalid")
    base = commit(repo, "docs/CI.md", "original\n")
    head = commit(repo, "docs/CI.md", "new\n")
    return repo, base, head


def run_plan(
    repo: Path,
    event: str,
    payload: dict,
    sha: str,
    ref: str = MAIN,
    *,
    expect_error: bool = False,
    receipt: dict | None = None,
) -> set[str]:
    event_file = repo.parent / "event.json"
    event_file.write_text(json.dumps(payload))
    output = repo.parent / "github-output"
    output.write_text("existing=true\n")
    result = subprocess.run(
        [sys.executable, str(SCRIPTS / "ci_event_plan.py")],
        cwd=repo,
        env={
            **os.environ,
            "GITHUB_EVENT_NAME": event,
            "GITHUB_EVENT_PATH": str(event_file),
            "GITHUB_OUTPUT": str(output),
            "GITHUB_SHA": sha,
            "GITHUB_REF": ref,
        },
        capture_output=True,
        text=True,
    )
    lines = output.read_text().splitlines()
    assert lines[0] == "existing=true"
    if expect_error:
        assert result.returncode and result.stderr and len(lines) == 1 and not result.stdout
        return set()
    assert result.returncode == 0, result.stderr
    assert len(lines) == 2 and lines[1].startswith("plan=")
    plan = json.loads(lines[1].removeprefix("plan="))
    assert set(plan) == PRIMARY and all(type(value) is bool for value in plan.values())
    selected = {lane for lane, required in plan.items() if required}
    if receipt is not None:
        (line,) = result.stdout.splitlines()
        prefix = "Furatena CI plan "
        assert line.startswith(prefix)
        assert json.loads(line[len(prefix) :]) == receipt | {"selected_lanes": sorted(selected)}
    elif event not in {"pull_request", "push"}:
        assert result.stdout == ""
    return selected


def test_pull_request_uses_exact_payload_diff_and_applies_draft_brakes(history) -> None:
    repo, base, doc = history
    head = commit(repo, "some-new-part/file.py", "uncertain impact\n")
    local = {"full_name": "example/furatena"}
    payload = {
        "pull_request": {
            "base": {"sha": base, "repo": local},
            "head": {"sha": head, "repo": local},
            "draft": False,
        }
    }
    # PR GITHUB_SHA identifies the synthetic merge commit, not pull_request.head.sha.
    assert run_plan(repo, "pull_request", payload, doc, "refs/pull/1/merge") == PRIMARY
    payload["pull_request"]["head"]["repo"] = {"full_name": "contributor/fork"}
    assert run_plan(repo, "pull_request", payload, doc, "refs/pull/1/merge") == PRIMARY - {"image"}
    payload["pull_request"]["head"]["repo"] = None
    assert run_plan(repo, "pull_request", payload, doc, "refs/pull/1/merge") == PRIMARY - {"image"}
    payload["pull_request"]["head"]["repo"] = local
    payload["pull_request"]["draft"] = True
    assert run_plan(repo, "pull_request", payload, doc, "refs/pull/1/merge") == ALWAYS
    payload["pull_request"]["draft"] = False
    payload["pull_request"]["head"]["sha"] = doc
    assert run_plan(repo, "pull_request", payload, head, "refs/pull/1/merge") == ALWAYS


@pytest.mark.parametrize(
    ("action", "draft", "known_action"),
    [
        ("ready_for_review", False, "ready_for_review"),
        ("synchronize", False, "synchronize"),
        ("converted_to_draft", True, "converted_to_draft"),
        ("unexpected action\nsecond line", False, None),
    ],
)
def test_pr_log_receipt_captures_only_validated_planning_inputs(
    history, action, draft, known_action
):
    repo, base, merge = history
    head = commit(repo, "Makefile", "policy change")
    local = {"full_name": "example/furatena"}
    payload = {
        "action": action,
        "pull_request": {
            "draft": draft,
            "title": "private fixture title",
            "body": "unlogged body",
            "base": {"sha": base, "repo": local},
            "head": {"sha": head, "repo": local},
        },
    }
    expected = {
        "event": "pull_request",
        "action": known_action,
        "draft": draft,
        "base_sha": base,
        "head_sha": head,
        "github_merge_sha": merge,
    }
    assert run_plan(
        repo, "pull_request", payload, merge, "refs/pull/1/merge", receipt=expected
    ) == (ALWAYS if draft else PRIMARY)


def test_receipt_omits_unusable_merge_sha_and_normalizes_missing_action(history):
    repo, base, head = history
    pr = {"draft": True, "base": {"sha": base}, "head": {"sha": head}}
    expected = {
        "event": "pull_request",
        "action": None,
        "draft": True,
        "base_sha": base,
        "head_sha": head,
    }
    assert (
        run_plan(repo, "pull_request", {"pull_request": pr}, "unusable sha", receipt=expected)
        == ALWAYS
    )


def test_main_push_receipt_identifies_the_measured_range(history):
    repo, base, head = history
    expected = {"event": "push", "before_sha": base, "after_sha": head}
    assert (
        run_plan(
            repo,
            "push",
            {"before": base, "after": head, "pusher": {"name": "unlogged"}},
            head,
            receipt=expected,
        )
        == ALWAYS
    )


def test_merge_group_keeps_changes_restored_within_the_candidate(history) -> None:
    repo, _, base = history
    commit(repo, "app/theme/layouts/docs_app.html", "render\n")
    git(repo, "rm", "-q", "app/theme/layouts/docs_app.html")
    git(repo, "commit", "-qm", "restore candidate tree")
    head = git(repo, "rev-parse", "HEAD")
    assert git(repo, "diff", "--name-only", base, head) == ""
    payload = {"merge_group": {"base_sha": base, "head_sha": head, "base_ref": MAIN}}
    assert run_plan(
        repo, "merge_group", payload, head, "refs/heads/gh-readonly-queue/main/test"
    ) == PRIMARY - {"coverage", "release"}


def test_merge_commit_uses_both_contributors_and_uncertain_history_forces_full(history) -> None:
    repo, _, base = history
    git(repo, "switch", "-qc", "contributor")
    topic = commit(repo, "app/theme/layouts/docs_app.html", "render")
    git(repo, "switch", "-qc", "candidate", base)
    commit(repo, "docs/CI.md", "candidate docs")
    git(repo, "merge", "--no-ff", "-qm", "test merge", "contributor")
    head = git(repo, "rev-parse", "HEAD")
    group = {"merge_group": {"base_sha": base, "head_sha": head}}
    assert run_plan(repo, "merge_group", group, head) == PRIMARY - {"coverage", "release"}
    group["merge_group"]["base_sha"] = topic
    assert run_plan(repo, "merge_group", group, head) == PRIMARY
    unrelated = git(repo, "commit-tree", "HEAD^{tree}", "-m", "independent root")
    group["merge_group"]["base_sha"] = unrelated
    run_plan(repo, "merge_group", group, head, expect_error=True)


def test_main_uses_the_full_push_range_and_new_branch_backstop(history) -> None:
    repo, base, doc = history
    assert run_plan(repo, "push", {"before": base, "after": doc}, doc) == ALWAYS
    head = commit(repo, "new-product/runtime.py", "unknown\n")
    assert run_plan(repo, "push", {"before": base, "after": head}, head) == PRIMARY - {"image"}
    assert run_plan(repo, "push", {"before": "0" * 40, "after": head}, head) == PRIMARY - {"image"}


@pytest.mark.parametrize("event", ["schedule", "workflow_dispatch"])
def test_nightly_and_manual_force_all_primary_lanes(history, event: str) -> None:
    repo, _, head = history
    assert run_plan(repo, event, {}, head) == PRIMARY


def test_missing_or_wrong_candidate_never_publishes_a_plan(history) -> None:
    repo, base, head = history
    cases = [
        ("push", {"before": base, "after": base}, head, MAIN),
        ("push", {"before": base, "after": head}, head, "refs/heads/other"),
        ("push", {"before": "f" * 40, "after": head}, head, MAIN),
        ("merge_group", {"merge_group": {"base_sha": base, "head_sha": head}}, base, MAIN),
        (
            "pull_request",
            {"pull_request": {"base": {"sha": base}, "head": {"sha": "-bad"}, "draft": True}},
            head,
            MAIN,
        ),
        (
            "pull_request",
            {"pull_request": {"base": {"sha": base}, "head": {"sha": head}, "draft": "false"}},
            head,
            MAIN,
        ),
        ("workflow_dispatch", {}, base, MAIN),
        ("schedule", [], head, MAIN),
        ("release", {}, head, MAIN),
    ]
    for event, payload, sha, ref in cases:
        run_plan(repo, event, payload, sha, ref, expect_error=True)


@pytest.mark.parametrize("heavy", ["browser", "pdf", "image"])
def test_stable_gate_requires_every_selected_result_and_only_planned_skips(heavy: str) -> None:
    plan = {lane: lane in ALWAYS or lane == heavy for lane in PRIMARY}
    needs = {
        lane: {"result": "success" if selected else "skipped", "outputs": {}}
        for lane, selected in plan.items()
    }
    needs["fast"]["outputs"]["plan"] = json.dumps(plan)

    def gate(results: dict) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(SCRIPTS / "ci_event_gate.py")],
            env={**os.environ, "GITHUB_EVENT_NAME": "push", "CI_JOB_RESULTS": json.dumps(results)},
            capture_output=True,
            text=True,
        )

    assert gate(needs).returncode == 0
    for lane, result in (
        (heavy, "skipped"),
        (heavy, "failure"),
        ("contract", "failure"),
        ("coverage", "cancelled"),
        ("export", "success"),
        ("fast", "skipped"),
    ):
        damaged = needs | {lane: needs[lane] | {"result": result}}
        checked = gate(damaged)
        assert checked.returncode and lane in checked.stderr
    missing = needs.copy()
    del missing["agent"]
    assert gate(missing).returncode
    for damaged_plan in (None, {}, plan | {"contract": False}, plan | {"release": "false"}):
        needs["fast"]["outputs"]["plan"] = json.dumps(damaged_plan)
        assert gate(needs).returncode


@pytest.mark.parametrize("draft", [True, False])
def test_gate_rechecks_live_pr_before_accepting_the_plan(history, draft: bool) -> None:
    repo, base, head = history
    pr = {
        "number": 42,
        "state": "open",
        "draft": draft,
        "base": {"ref": "main", "sha": base},
        "head": {"sha": head},
    }
    event = {"number": 42, "pull_request": pr}
    # A draft and a ready docs-only change can legitimately select the same lanes.
    selected = run_plan(repo, "pull_request", event, base, "refs/pull/42/merge")
    assert selected == ALWAYS
    needs: dict[str, dict[str, object]] = {
        lane: {"result": "success" if lane in selected else "skipped"} for lane in PRIMARY
    }
    needs["fast"]["outputs"] = {"plan": json.dumps({lane: lane in selected for lane in PRIMARY})}

    def gate() -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(SCRIPTS / "ci_event_gate.py")],
            env={
                **os.environ,
                "GITHUB_EVENT_NAME": "pull_request",
                "GITHUB_EVENT_PATH": str(repo.parent / "event.json"),
                "RUNNER_TEMP": str(repo.parent),
                "CI_JOB_RESULTS": json.dumps(needs),
            },
            capture_output=True,
            text=True,
        )

    live = repo.parent / "current-pr.json"
    assert gate().returncode != 0
    live.write_text(json.dumps(pr))
    result = gate()
    assert result.returncode == 0, result.stderr
    assert "matches the current PR" in result.stdout
    for change in (
        {"draft": not draft},
        {"draft": int(draft)},
        {"base": {"ref": "release", "sha": base}},
        {"base": {"ref": "main", "sha": head}},
        {"head": {"sha": base}},
        {"state": "closed"},
        {"number": 43},
        {"head": None},
    ):
        live.write_text(json.dumps(pr | change))
        result = gate()
        assert result.returncode != 0 and "Furatena CI gate failed" in result.stderr, change
    live.write_text("incomplete response")
    assert gate().returncode != 0


def test_stable_workflow_keeps_publication_on_trusted_main_events() -> None:
    workflow = yaml.safe_load((REPO / ".github/workflows/pages.yml").read_text())
    events = workflow.get("on") or workflow[True]
    assert events["merge_group"] == {"types": ["checks_requested"], "branches": ["main"]}
    assert events["schedule"] and "workflow_dispatch" in events
    assert workflow["permissions"] == {"contents": "read"}
    jobs = workflow["jobs"]
    gate = jobs["ci-gate"]
    assert gate["name"] == "Furatena CI" and gate["if"] == "always()"
    assert set(gate["needs"]) == PRIMARY
    assert gate["permissions"] == {"contents": "read", "pull-requests": "read"}
    snapshot, checkout, check = gate["steps"]
    assert snapshot["if"] == "github.event_name == 'pull_request'"
    assert snapshot["env"] == {
        "GH_TOKEN": "${{ github.token }}",
        "PR_NUMBER": "${{ github.event.number }}",
    }
    assert 'gh api "repos/$GITHUB_REPOSITORY/pulls/$PR_NUMBER"' in snapshot["run"]
    assert '"$RUNNER_TEMP/current-pr.json"' in snapshot["run"]
    assert checkout["uses"].startswith("actions/checkout@")
    assert checkout["with"]["persist-credentials"] is False
    assert check["env"] == {"PYTHON_GIL": "1", "CI_JOB_RESULTS": "${{ toJSON(needs) }}"}
    assert check["run"] == "python scripts/ci_event_gate.py"
    publish = "github.ref == 'refs/heads/main' && (github.event_name == 'push' || github.event_name == 'workflow_dispatch')"
    upload = next(
        step
        for step in jobs["export"]["steps"]
        if step.get("uses") == "actions/upload-pages-artifact@v3"
    )
    assert upload["if"] == publish
    assert upload["with"]["path"] == "${{ runner.temp }}/pages-redirects"
    assert any(
        "scripts/pages_canonical.py app/public" in step.get("run", "")
        for step in jobs["export"]["steps"]
    )
    deploy = jobs["deploy"]
    assert set(deploy["needs"]) == {"ci-gate", "export"}
    assert (
        deploy["if"]
        == "always() && !cancelled() && needs.ci-gate.result == 'success' && needs.export.result == 'success' && "
        + publish
    )
    assert deploy["permissions"] == {"pages": "write", "id-token": "write"}
    assert "permissions" not in jobs["export"]
    hosted = jobs["hosted-pdf-proof"]
    assert hosted["needs"] == ["deploy"]
    assert any(
        "https://furatena.dev/proof/pdf-stress/" in step.get("run", "") for step in hosted["steps"]
    )
    # Explicit status handling keeps skipped optional ancestors from suppressing the probe.
    assert hosted["if"] == "always() && !cancelled() && needs.deploy.result == 'success'"
    assert "permissions" not in hosted and workflow["permissions"] == {"contents": "read"}
