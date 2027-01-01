"""Local CI commands remain in parity with documented lane names."""

import shlex
import subprocess
import tomllib
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
LANES = ("fast", "contract", "public-safety", "coverage", "export", "browser", "agent", "release")


def test_makefile_exposes_documented_ci_lanes() -> None:
    makefile = (REPO / "Makefile").read_text(encoding="utf-8")
    docs = (REPO / "docs" / "CI.md").read_text(encoding="utf-8")

    for lane in LANES:
        target = f"ci-{lane}"
        assert f"{target}:" in makefile
        assert f"make {target}" in docs


def test_ci_lanes_use_shared_project_commands() -> None:
    makefile = (REPO / "Makefile").read_text(encoding="utf-8")

    assert "FREE_THREADED = env PYTHON_GIL=0" in makefile
    assert "format-check:" in makefile
    assert "$(UV_RUN) ruff format --check ." in makefile
    assert "ci-fast: format-check" in makefile
    assert "preflight: format-check design-check preflight-static" in makefile
    assert "preflight-static: format-check design-lint import-contracts" in makefile
    assert "design-check: design-lint" in makefile
    assert "ci-fast: format-check design-lint" in makefile
    assert "scripts/check_studio_design.py --watch" in makefile
    assert (
        "FURA_REQUIRE_CHROMIUM=1 $(PYTEST) tests/test_author_sse_browser.py::test_studio_design_preflight"
        in makefile
    )
    assert "$(UV_RUN) ruff check src tests app" in makefile
    assert "$(UV_RUN) fura check" in makefile
    assert "$(COVERAGE) run --branch" in makefile
    assert 'FURA_TEST_FROZEN_DIR="$$(mktemp -d)/frozen"' in makefile
    assert "scripts/check_core_coverage.py" in makefile
    export = makefile.split("\nci-export:\n", 1)[1].split("\n\n", 1)[0]
    assert export.index("$(MAKE) pages-build") < export.index("$(MAKE) ci-layout")
    assert "$(UV_RUN) python scripts/ci_layout.py" in makefile
    assert "--junitxml=$(BROWSER_RESULTS)/smoke.xml" in makefile
    assert '-m "browser and browser_smoke" $(BROWSER_TESTS)' in makefile
    assert "--junitxml=$(BROWSER_RESULTS)/authoring.xml" in makefile
    assert '-m "browser and browser_authoring" $(BROWSER_TESTS)' in makefile
    assert "--junitxml=$(BROWSER_RESULTS)/responsive.xml" in makefile
    assert '-m "browser and browser_responsive" $(BROWSER_TESTS)' in makefile
    assert "--junitxml=$(BROWSER_RESULTS)/full.xml" in makefile
    assert '-m "browser and browser_full" $(BROWSER_TESTS)' in makefile
    assert "--junitxml=$(BROWSER_RESULTS)/htmx4-preview.xml" in makefile
    assert '-m "browser and browser_htmx4" $(BROWSER_TESTS)' in makefile
    assert "$(UV_RUN) fura check --agent-only --json" in makefile
    assert "fura docs-reference" in makefile
    assert "generated-cli-config.md --check" in makefile
    assert "$(UV_RUN) fura docs-quality" in makefile
    assert "tests/test_docs_quality.py" in makefile
    assert "tests/test_integrator_operations_reference.py" in makefile
    assert "tests/test_domain_errors.py" in makefile
    assert "$(UV_RUN) ty check" in makefile
    assert "tests/test_record_types.py" in makefile
    assert "tests/test_search_hot_paths.py" in makefile
    assert "tests/test_chirp_docs_incremental.py" in makefile
    assert "src/furatena/catalog/preview_contracts.py" in makefile
    assert "src/furatena/catalog/preview_security.py" in makefile
    assert "src/furatena/catalog/railway_preview.py" in makefile
    assert "src/furatena/catalog/railway_preview_controller.py" in makefile
    assert "src/furatena/catalog/preview_conformance.py" in makefile
    assert "src/furatena/catalog/federation_publish.py" in makefile
    assert "src/furatena/catalog/federation_s3.py" in makefile
    assert "src/furatena/cli/commands/publish_shard.py" in makefile
    assert "tests/test_preview_contracts.py" in makefile
    assert "tests/test_preview_schemas.py" in makefile
    assert "tests/test_preview_fixtures.py" in makefile
    assert "tests/test_preview_security.py" in makefile
    assert "tests/test_railway_preview.py" in makefile
    assert "tests/test_railway_preview_controller.py" in makefile
    assert "tests/test_preview_conformance.py" in makefile
    assert "tests/test_preview_reporting_workflow.py" in makefile
    assert "tests/test_federation_artifacts.py" in makefile
    assert "tests/test_federation_publish.py" in makefile
    assert "tests/test_federation_s3.py" in makefile
    assert "tests/test_cli_publish_shard.py" in makefile
    assert "uv build --clear --no-sources --no-create-gitignore" in makefile
    assert "scripts/check_distributions.py --dist-dir dist" in makefile
    assert "env -u FURA_BASE_URL -u FURA_BASE_PATH -u FURA_WORKERS $(PYTEST)" in makefile
    assert "FURA_BASE_URL=https://lbliii.github.io/furatena" in makefile
    assert "FURA_BASE_PATH=/furatena" in makefile
    assert "FURA_WORKERS=8" in makefile
    assert "python -m furatena.catalog.artifact_audit app/public" in makefile
    assert "python scripts/benchmark_catalog.py $(BENCHMARK_ARGS)" in makefile


def test_dead_spikes_are_removed_and_public_returns_are_linted() -> None:
    config = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))

    assert "ANN201" in config["tool"]["ruff"]["lint"]["select"]
    assert config["dependency-groups"]["dev"].count("ruff==0.15.20") == 1
    assert config["project"]["optional-dependencies"]["dev"].count("ruff==0.15.20") == 1
    for relative_path in (
        "app/spike_threading.py",
        "app/export_catalog.py",
        "app/freeze_catalog.py",
        "src/furatena/catalog/directives/templates.py",
    ):
        assert not (REPO / relative_path).exists()


def test_github_actions_uses_named_make_lanes_and_scoped_caches() -> None:
    workflow_path = REPO / ".github" / "workflows" / "pages.yml"
    workflow = yaml.safe_load(workflow_path.read_text(encoding="utf-8"))
    jobs = workflow["jobs"]
    triggers = workflow.get("on") or workflow.get(True)

    assert workflow["env"]["PYTHON_GIL"] == "0"
    assert triggers["pull_request"]["types"] == [
        "opened",
        "synchronize",
        "reopened",
        "ready_for_review",
        "converted_to_draft",
    ]
    assert set(jobs) == {*LANES, "pdf", "image", "ci-gate", "deploy", "hosted-pdf-proof"}
    for lane in LANES:
        job = jobs[lane]
        commands = [step.get("run") for step in job["steps"] if "run" in step]
        if lane == "browser":
            assert {
                "make ci-browser-smoke",
                "make ci-browser-chrome",
                "make ci-browser-htmx4-preview",
                "make ci-browser-full",
            } <= set(commands)
        else:
            assert f"make ci-{lane}" in commands
        setup = next(
            step for step in job["steps"] if step.get("uses") == "./.github/actions/setup-python-uv"
        )
        assert setup["with"]["cache-suffix"] == "${{ github.job }}"
        assert any(step.get("uses") == "actions/checkout@v7.0.0" for step in job["steps"])

    for lane in ("coverage", "export", "browser", "agent", "release"):
        assert jobs[lane]["needs"] == "fast"
        assert jobs[lane]["if"] == f"fromJSON(needs.fast.outputs.plan).{lane}"
    for lane in ("fast", "contract", "public-safety"):
        assert "if" not in jobs[lane]
    assert jobs["contract"]["needs"] == jobs["public-safety"]["needs"] == "fast"
    fast_runs = [step.get("run") for step in jobs["fast"]["steps"] if "run" in step]
    assert "uv run python scripts/check_dependency_imports.py" in fast_runs
    assert "uv run python scripts/check_internal_imports.py" in fast_runs
    assert jobs["fast"]["outputs"] == {"plan": "${{ steps.scope.outputs.plan }}"}
    scope = next(step for step in jobs["fast"]["steps"] if step.get("id") == "scope")
    assert scope["run"] == "python scripts/ci_event_plan.py"
    assert (
        jobs["browser"]["timeout-minutes"]
        == "${{ github.event_name == 'pull_request' && 10 || 20 }}"
    )
    assert set(jobs["ci-gate"]["needs"]) == {*LANES, "pdf", "image"}
    assert set(jobs["deploy"]["needs"]) == {"ci-gate", "export"}
    export_lane = next(
        step for step in jobs["export"]["steps"] if step.get("name") == "Export lane"
    )
    assert "env" not in export_lane
    export_steps = jobs["export"]["steps"]
    assert any(
        step.get("run") == "uv run playwright install --with-deps chromium"
        for step in export_steps[: export_steps.index(export_lane)]
    )

    export_uses = {step.get("uses") for step in jobs["export"]["steps"]}
    release_uses = {step.get("uses") for step in jobs["release"]["steps"]}
    browser_uses = {step.get("uses") for step in jobs["browser"]["steps"]}
    assert "actions/upload-pages-artifact@v3" in export_uses
    assert "actions/upload-artifact@v4" in release_uses
    assert "actions/upload-artifact@v4" in browser_uses

    browser_steps = {step.get("name"): step for step in jobs["browser"]["steps"]}
    assert browser_steps["Browser smoke lane"]["if"] == "github.event_name == 'pull_request'"
    assert browser_steps["Browser full lane"]["if"] == "github.event_name != 'pull_request'"
    diagnostics = browser_steps["Upload browser diagnostics"]
    assert diagnostics["if"] == "always()"
    assert diagnostics["with"]["path"].splitlines() == [
        "browser-results/*.xml",
        "browser-results/reader/**/*.png",
    ]
    assert diagnostics["with"]["retention-days"] == 14
    assert all("--reruns" not in str(step.get("run") or "") for step in jobs["browser"]["steps"])


def test_pdf_and_image_run_as_read_only_jobs_in_pages_after_fast() -> None:
    workflows = REPO / ".github" / "workflows"
    jobs = yaml.safe_load((workflows / "pages.yml").read_text())["jobs"]
    for lane in ("pdf", "image"):
        job = jobs[lane]
        assert job["needs"] == "fast"
        assert f"fromJSON(needs.fast.outputs.plan).{lane}" in job["if"]
        if lane == "image":
            assert "github.event.pull_request.head.repo.full_name == github.repository" in job["if"]
            assert "github.event.pull_request.draft == false" in job["if"]
        assert job["permissions"] == {"contents": "read"}
        assert "secrets" not in job


def test_image_proof_job_runs_stock_python_without_the_free_threaded_gil_flag() -> None:
    workflow = yaml.safe_load((REPO / ".github/workflows/pages.yml").read_text())
    assert workflow["env"]["PYTHON_GIL"] == "0"
    assert workflow["jobs"]["image"]["env"]["PYTHON_GIL"] == "1"


def test_runtime_image_keeps_the_inputs_that_path_routing_promises() -> None:
    ignored = set((REPO / ".dockerignore").read_text().splitlines())
    assert {"docs", "tests", "benchmarks", "scripts/check_distributions.py"} <= ignored
    assert (
        not {
            "README.md",
            "app",
            "content",
            "src",
            "data",
            "pyproject.toml",
            "uv.lock",
            "scripts/railway-start.sh",
            "scripts/verify-live-artifacts.py",
        }
        & ignored
    )
    proof = yaml.safe_load((REPO / ".github/workflows/pages.yml").read_text())
    check = next(
        step
        for step in proof["jobs"]["image"]["steps"]
        if step.get("name") == "Check the runtime image boundaries used by path routing"
    )
    for artifact in (
        "docs/CI.md",
        "scripts/check_distributions.py",
        "tests",
        "benchmarks",
        "app/docs.yaml",
        "content/furatena",
        "scripts/railway-start.sh",
        "scripts/verify-live-artifacts.py",
    ):
        assert f'"{artifact}"' in check["run"]
    assert 'docker run --rm "$SUBJECT"' in check["run"]


def test_public_safety_lane_runs_the_required_suites_and_cli_canaries() -> None:
    recipe = subprocess.run(
        ["make", "--no-print-directory", "-ns", "ci-public-safety", "PYTEST=pytest"],
        cwd=REPO,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    commands = [shlex.split(line) for line in recipe.replace("\\\n", " ").splitlines()]
    suites, cli = commands
    assert suites[0] == "pytest"
    assert set(suites[1:]) == {
        "tests/test_public_safety_proof_map.py",
        "tests/test_visibility_audit.py",
        "tests/test_public_projection.py",
        "tests/test_access_isolation.py",
        "tests/test_chirp_docs_rbac.py",
        "tests/test_retrieval_conformance.py",
        "tests/test_preview_security.py",
    }
    assert cli[0] == "pytest"
    prefix = "tests/test_fura_cli_standalone.py::"
    assert set(cli[1:]) == {
        prefix + "test_export_excludes_unlinked_draft_pages",
        prefix + "test_export_json_reports_public_visibility_leak",
        prefix + "test_freeze_excludes_draft_pages_from_frozen_ir_and_preview",
        prefix + "test_author_mode_indexes_drafts_with_public_output_filtering",
    }


def test_stack_gate_uses_furatena_candidate_with_pinned_patitas() -> None:
    import re

    file = REPO / ".github/workflows/portable-stack.yml"
    workflow = yaml.safe_load(file.read_text())
    triggers = workflow.get("on") or workflow[True]
    assert set(triggers) == {"pull_request", "merge_group", "push", "workflow_dispatch"}
    assert workflow["permissions"] == {"contents": "read"}
    stack = workflow["jobs"]["stack"]
    assert "if" not in stack and "continue-on-error" not in stack
    candidate, runner, setup, check = stack["steps"]
    assert candidate["with"] == {"path": "furatena", "persist-credentials": False}
    assert runner["with"]["repository"] == "lbliii/patitas"
    assert re.fullmatch("[0-9a-f]{40}", runner["with"]["ref"])
    assert runner["with"]["persist-credentials"] is False
    assert setup["with"]["enable-cache"] is False
    assert check["working-directory"] == runner["with"]["path"] == "patitas"
    command = shlex.split(check["run"])
    assert command[-3:] == ["scripts/check_stack_exports.py", "--furatena", "../furatena"]
    assert "secrets" not in file.read_text() and "upload-artifact" not in file.read_text()
