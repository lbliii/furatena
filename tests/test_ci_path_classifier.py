"""Production diffs and the checked ownership manifest select conservative CI proof."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "classify_ci_paths.py"
SPEC = spec_from_file_location("classify_ci_paths", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
MODULE = module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
MANDATORY = {"fast", "contract", "public-safety"}
ALL_LANES = MANDATORY | {
    "coverage",
    "export",
    "browser",
    "agent",
    "release",
    "pdf",
    "image",
    "preview",
}


RENDER_LANES = MANDATORY | {"browser", "export", "release", "pdf", "image", "preview"}


def selected(paths: list[str]) -> set[str]:
    return {lane for lane, required in MODULE.classify_paths(paths).items() if required}


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("docs/CI.md", MANDATORY),
        ("changelog.d/587.changed.md", MANDATORY),
        (".github/AGENTS.md", MANDATORY),
        (
            "src/furatena/catalog/record_types.py",
            MANDATORY | {"export", "agent", "release", "image"},
        ),
        ("src/furatena/catalog/render.py", RENDER_LANES),
        (
            "src/furatena/catalog/static_provenance.py",
            MANDATORY | {"export", "release", "pdf", "image", "preview"},
        ),
        ("src/furatena/catalog/develop_exports.py", RENDER_LANES),
        ("src/furatena/catalog/glossary_data.py", RENDER_LANES),
        ("src/furatena/catalog/homepage.py", RENDER_LANES),
        (
            "src/furatena/catalog/conditional_response.py",
            MANDATORY | {"browser", "preview", "image", "release"},
        ),
        ("src/furatena/catalog/chunks.py", MANDATORY | {"agent", "image", "release"}),
        ("src/furatena/themes/docs/views/doc.html", RENDER_LANES),
        ("src/furatena/catalog/browser_assets/js/docs-enhance.js", RENDER_LANES),
        ("src/furatena/catalog/browser_assets/css/reader-tools.css", RENDER_LANES),
        ("src/furatena/catalog/_wide_probe.js", RENDER_LANES),
        ("src/furatena/catalog/graph.py", ALL_LANES),
        ("scripts/reader_journey.py", RENDER_LANES),
        ("scripts/theme_preview.py", RENDER_LANES),
        ("studio.sh", RENDER_LANES),
        (".github/ISSUE_TEMPLATE/starter.yml", MANDATORY),
        ("scripts/check_chrome_slots.py", MANDATORY | {"browser"}),
        ("tests/test_chrome_stability.py", MANDATORY | {"browser"}),
        ("scripts/check_starter_journey.py", MANDATORY | {"release", "browser"}),
        ("scripts/check_distributions.py", MANDATORY | {"release"}),
        ("scripts/verify-unprivileged-image.sh", MANDATORY | {"image"}),
        ("scripts/check_htmx4_candidate.sh", MANDATORY | {"release", "browser"}),
        ("tests/test_mcp_catalog_search_app_browser.py", MANDATORY | {"browser"}),
        ("tests/reader_visuals.py", MANDATORY | {"browser"}),
        ("tests/test_fura_cli_standalone.py", MANDATORY | {"agent"}),
        (".agents/plugins/marketplace.json", MANDATORY | {"agent"}),
        (".claude-plugin/marketplace.json", MANDATORY | {"agent"}),
        ("plugins/furatena-verify/hooks/verify.py", MANDATORY | {"agent"}),
        ("tests/test_agent_verify_plugin.py", MANDATORY | {"agent"}),
        ("src/furatena/catalog/agent_lint.py", MANDATORY | {"release", "image", "agent"}),
        ("src/furatena/catalog/query.py", MANDATORY | {"export", "agent", "release", "image"}),
        (".github/workflows/preview-report.yml", ALL_LANES),
        (".dockerignore", ALL_LANES),
        ("app/theme/layouts/docs_app.html", ALL_LANES - {"coverage", "release"}),
        ("content/furatena/docs/about/roadmap.md", ALL_LANES - {"coverage", "release"}),
        ("src/furatena/catalog/access.py", ALL_LANES),
        ("src/furatena/catalog/team_store.py", ALL_LANES),
        (".github/workflows/any-new-job.yml", ALL_LANES),
        (".github/discovery/audit.py", ALL_LANES),
        ("uv.lock", ALL_LANES),
        ("tests/support.py", ALL_LANES),
        ("tests/fixtures/agent-contracts/v1/public.json", ALL_LANES),
        ("pyproject.toml", ALL_LANES),
        ("new-product/entry.py", ALL_LANES),
        ("src/furatena/new-subsystem/core.py", ALL_LANES),
        ("src/furatena/catalog/new_subsystem.py", ALL_LANES),
    ],
)
def test_path_ownership(path: str, expected: set[str]) -> None:
    assert selected([path]) == expected


def test_core_coverage_sources_and_recipe_select_coverage() -> None:
    baseline = json.loads((REPO / "config/core-coverage.json").read_text())
    proof = subprocess.check_output(
        ["make", "-ns", "ci-coverage", "PYTEST=pytest"], cwd=REPO, text=True
    )
    tests = {word for word in proof.split() if word.startswith("tests/") and word.endswith(".py")}
    assert tests and baseline["modules"]
    for path in [*baseline["modules"], *tests]:
        assert "coverage" in selected([path]), path


def test_pdf_owners_cover_the_pipeline_inputs() -> None:
    for path in (
        "app/docs.yaml",
        "content/furatena/proof/pdf-stress.md",
        "src/furatena/catalog/render.py",
        "src/furatena/themes/docs/views/doc.html",
        "scripts/pdf_proof.py",
        "scripts/print_matrix.py",
        "config/pdf-proof-baseline.json",
        "tests/test_pdf_proof.py",
        "config/autodoc.yaml",
    ):
        assert {"browser", "pdf"} <= selected([path])


def test_empty_diff_and_explicit_full_proof() -> None:
    assert selected([]) == set()
    assert all(MODULE.classify_paths([], force_all=True).values())
    assert selected(["docs/CI.md", "unknown/part"]) == ALL_LANES


@pytest.mark.parametrize("status", [b"A", b"M", b"D", b"T"])
def test_one_path_statuses_preserve_the_complete_name(status: bytes) -> None:
    filename = "docs/tab\tand\nnewline.md"
    assert list(MODULE.parse_name_status(status + b"\0" + os.fsencode(filename) + b"\0")) == [
        filename
    ]


@pytest.mark.parametrize("status", [b"C100", b"R087"])
def test_two_path_statuses_union_both_ownerships(status: bytes) -> None:
    old = "src/furatena/catalog/render.py"
    new = "docs/retired.md"
    for before, after in ((old, new), (new, old)):
        record = b"\0".join([status, os.fsencode(before), os.fsencode(after), b""])
        assert selected(list(MODULE.parse_name_status(record))) == RENDER_LANES


@pytest.mark.parametrize(
    "record",
    [
        b"M\0",
        b"M\0name",
        b"X\0name\0",
        b"R100\0old\0",
        b"C101\0old\0new\0",
        b"R75\0old\0new\0",
        b"D\0\0",
        b"A\0/absolute\0",
        b"T\0../up\0",
        b"M\0a//b\0",
        b"M\0name\0orphan\0",
    ],
)
def test_malformed_status_fails_before_any_output(tmp_path: Path, record: bytes) -> None:
    output = tmp_path / "github-output"
    output.write_text("previous=true\n")
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--github-output", str(output)],
        input=record,
        capture_output=True,
    )
    assert result.returncode != 0
    assert result.stderr and not result.stdout
    assert output.read_text() == "previous=true\n"


def test_real_git_diff_classifies_all_six_change_types(tmp_path: Path) -> None:
    def git(*args: str) -> bytes:
        return subprocess.check_output(["git", "-C", str(tmp_path), *args])

    git("init", "--quiet")
    for name in ("move", "source", "delete", "type", "modify"):
        (tmp_path / name).write_text((name + "\n") * 30)
    git("add", ".")
    git(
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=fixture@example.invalid",
        "commit",
        "-qm",
        "before",
    )
    renamed = "odd \tλ\n filename "
    (tmp_path / "move").rename(tmp_path / renamed)
    (tmp_path / "copy").write_bytes((tmp_path / "source").read_bytes())
    (tmp_path / "delete").unlink()
    (tmp_path / "type").unlink()
    (tmp_path / "type").symlink_to("source")
    (tmp_path / "add").write_text("new file\n")
    (tmp_path / "modify").write_text("changed\n")
    git("add", ".")
    raw = git(
        "diff",
        "--cached",
        "--name-status",
        "-z",
        "--find-renames",
        "--find-copies-harder",
        "HEAD",
        "--",
    )
    assert {b"A", b"C100", b"D", b"M", b"R100", b"T"}.issubset(raw.split(b"\0"))
    assert sorted(MODULE.parse_name_status(raw)) == sorted(
        ["add", "source", "copy", "delete", "modify", "move", renamed, "type"]
    )
    result = subprocess.check_output([sys.executable, str(SCRIPT)], input=raw).decode().splitlines()
    assert set(result) == {f"{lane}-required=true" for lane in ALL_LANES}


def test_tracked_paths_and_patterns_have_reviewable_owners() -> None:
    manifest = MODULE.load_manifest()
    raw = subprocess.check_output(["git", "-C", str(REPO), "ls-files", "-z"])
    tracked = [os.fsdecode(path) for path in raw.split(b"\0") if path]
    unowned = [path for path in tracked if not MODULE.covered_by_manifest(path, manifest)]
    assert not unowned, f"Add explicit CI impact ownership for {unowned}"
    assert not MODULE.covered_by_manifest("new-product/entry.py", manifest)
    patterns = manifest["full"] + [
        pattern for rule in manifest["rules"] for pattern in rule["paths"]
    ]
    stale = [p for p in patterns if not any(MODULE.matches(path, p) for path in tracked)]
    assert not stale, f"Update stale CI impact patterns {stale}"


def test_manifest_lane_owners_still_exist() -> None:
    manifest = MODULE.load_manifest()
    assert set(manifest["lanes"]) == ALL_LANES
    makefile = (REPO / "Makefile").read_text()
    for owner in manifest["lanes"].values():
        if owner.startswith("make "):
            assert owner.removeprefix("make ") + ":" in makefile
        else:
            workflow, job = owner.split("#")
            assert job in yaml.safe_load((REPO / workflow).read_text())["jobs"]


@pytest.mark.parametrize(
    "overrides",
    [
        {"version": True},
        {"lanes": {"coverage": "make ci-coverage"}},
        {"old_rules": []},
        {"rules": []},
        {"full": []},
        {"full": ["../outside"]},
        {"rules": [{"paths": ["docs/*.md"], "lanes": ["publishing"]}]},
        {"rules": [{"paths": ["docs/*.md"], "lanes": []}]},
        {"rules": [{"paths": ["docs/*.md", "docs/*.md"], "lanes": ["fast"]}]},
        {"rules": [{"paths": ["**"], "lanes": ["fast"]}]},
    ],
)
def test_invalid_manifest_fails_closed(tmp_path: Path, overrides: dict) -> None:
    path = tmp_path / "impact.json"
    path.write_text(json.dumps(MODULE.load_manifest() | overrides))
    with pytest.raises(ValueError):
        MODULE.load_manifest(path)


def test_manifest_rejects_empty_owners_and_duplicate_keys(tmp_path: Path) -> None:
    path = tmp_path / "impact.json"
    manifest = MODULE.load_manifest()
    manifest["lanes"]["coverage"] = " "
    path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError):
        MODULE.load_manifest(path)
    original = (REPO / "config" / "ci-impact.json").read_text()
    path.write_text(original.replace('"version": 1', '"version": 1, "version": 1'))
    with pytest.raises(ValueError):
        MODULE.load_manifest(path)


def test_forced_run_validates_its_manifest_before_appending_github_output(tmp_path: Path) -> None:
    script = tmp_path / "scripts" / SCRIPT.name
    script.parent.mkdir()
    script.write_bytes(SCRIPT.read_bytes())
    config = tmp_path / "config" / "ci-impact.json"
    config.parent.mkdir()
    config.write_text("{")
    output = tmp_path / "github-output"
    output.write_text("preserved=true\n")
    result = subprocess.run(
        [sys.executable, str(script), "--force-all", "--github-output", str(output)],
        input=b"",
        capture_output=True,
    )
    assert result.returncode and result.stderr
    assert output.read_text() == "preserved=true\n"
