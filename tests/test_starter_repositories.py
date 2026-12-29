"""Maintained clone-to-export starter repository contracts."""

from __future__ import annotations

import json
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from furatena import __version__
from furatena.catalog.benchmarks import assert_free_threading
from furatena.cli.main import run_command


@pytest.mark.parametrize(
    ("starter", "expected_marker"),
    (
        ("minimal", "docs/get-started"),
        ("api-portal", "listWidgets"),
        ("multi-mount", "sdk:latest:docs/sdk-quickstart"),
        ("governed-preview", "docs/get-started"),
    ),
)
def test_starter_runs_from_init_through_static_export(
    tmp_path: Path,
    starter: str,
    expected_marker: str,
) -> None:
    assert_free_threading()
    app_root = tmp_path / starter

    initialized = run_command(
        ["init", str(app_root), "--name", f"{starter} docs", "--starter", starter, "--json"]
    )
    checked = run_command(
        [
            "--app-root",
            str(app_root),
            "check",
            "--content-only",
            "--warnings-as-errors",
            "--json",
        ]
    )
    run_command(["--app-root", str(app_root), "build", "--catalog-only", "--json"])
    run_command(["--app-root", str(app_root), "build", "--base-path", "", "--json"])

    assert initialized is not None and initialized.ok
    assert initialized.data["starter"] == starter
    assert checked is not None and checked.ok
    assert (app_root / "frozen/channels.json").is_file()
    assert (app_root / "public/channels.json").is_file()
    gate = run_command(
        [
            "evals",
            "--questions",
            str(app_root / "questions.json"),
            "--public-dir",
            str(app_root / "public"),
        ]
    )
    assert gate and gate.ok, gate
    assert gate.data["coverage"]["example"]["skipped"] == 1
    catalog = (app_root / "frozen/catalog.json").read_text(encoding="utf-8")
    assert expected_marker in catalog


@pytest.mark.parametrize("starter", ("minimal", "api-portal", "multi-mount", "governed-preview"))
def test_starter_dependencies_ci_and_audience_stay_release_aligned(
    tmp_path: Path,
    starter: str,
) -> None:
    app_root = tmp_path / starter
    result = run_command(["init", str(app_root), "--name", "Acme Platform", "--starter", starter])

    assert result is not None and result.ok
    with (app_root / "pyproject.toml").open("rb") as handle:
        project = tomllib.load(handle)["project"]
    assert project["requires-python"] == ">=3.14,<3.15"
    assert project["dependencies"] == [f"furatena=={__version__}"]
    workflow = (app_root / ".github/workflows/docs.yml").read_text(encoding="utf-8")
    assert "astral-sh/setup-uv@v8.2.0" in workflow
    assert "uv sync --python 3.14t" in workflow
    assert (
        workflow.index("uv run fura build")
        < workflow.index("uv run fura evals --questions questions.json --public-dir public")
        < workflow.index("actions/upload-pages-artifact")
    )
    assert "--run-reviewed" not in workflow
    assert "actions/deploy-pages@v5" in workflow
    assert "fura check --content-only --warnings-as-errors" in workflow
    readme = (app_root / "README.md").read_text(encoding="utf-8")
    assert f"`{starter}` starter" in readme
    assert "**Audience:**" in readme
    assert "uv run fura serve" in readme
    assert "uv run fura build" in readme


def test_starter_generation_is_safe_under_free_threading(tmp_path: Path) -> None:
    assert_free_threading()
    starters = ("minimal", "api-portal", "multi-mount", "governed-preview")

    def generate(index: int) -> tuple[str, int]:
        starter = starters[index % len(starters)]
        result = run_command(
            [
                "init",
                str(tmp_path / f"starter-{index}"),
                "--starter",
                starter,
                "--json",
            ]
        )
        assert result is not None and result.ok
        return starter, int(result.data["count"])

    with ThreadPoolExecutor(max_workers=12) as executor:
        results = list(executor.map(generate, range(36)))

    assert len(results) == 36
    assert {starter for starter, _ in results} == set(starters)
    assert all(count >= 14 for _, count in results)


def test_governed_preview_starter_has_secure_reference_integration(tmp_path: Path) -> None:
    app_root = tmp_path / "governed"
    run_command(["init", str(app_root), "--starter", "governed-preview"])

    railway = tomllib.loads((app_root / "railway.toml").read_text(encoding="utf-8"))
    assert railway["build"]["builder"] == "dockerfile"
    assert railway["deploy"]["healthcheckPath"] == "/readyz"
    assert railway["deploy"]["startCommand"] == "sh /app/scripts/railway-start.sh"
    assert railway["environments"]["pr"]["deploy"] == {
        "startCommand": "/usr/bin/env FURA_PR_PREVIEW=1 sh /app/scripts/railway-start.sh",
        "numReplicas": 1,
        "overlapSeconds": 0,
        "drainingSeconds": 0,
    }
    dockerfile = (app_root / "Dockerfile").read_text(encoding="utf-8")
    assert "ARG FURA_PREVIEW_AUTH_TOKEN" not in dockerfile
    assert "FURA_BUILD_GIT_SHA=$RAILWAY_GIT_COMMIT_SHA" in dockerfile
    conformance = (app_root / "scripts/preview_report.py").read_text(encoding="utf-8")
    assert "preview_reporting import main" in conformance
    workflow = (app_root / ".github/workflows/preview-report.yml").read_text(encoding="utf-8")
    assert "pull_request_target" in workflow
    assert "pull-requests: write" in workflow
    assert "issues: write" not in workflow
    assert "head.repo.full_name == github.repository" in workflow
    assert "user.type != 'Bot'" in workflow
    assert "runs-on: ubuntu-latest" in workflow
    assert "uses: lbliii/furatena" not in workflow
    assert "FURA_PREVIEW_AUTH_TOKEN: ${{ secrets.FURA_PREVIEW_AUTH_TOKEN }}" in workflow
    preview_docs = (app_root / "PREVIEWS.md").read_text(encoding="utf-8")
    assert "Never" in preview_docs
    assert "one replica" in preview_docs
    assert ".env.preview" in (app_root / ".gitignore").read_text(encoding="utf-8")


def test_governed_preview_guide_does_not_advertise_unavailable_hosted_access() -> None:
    guide = (Path(__file__).resolve().parents[1] / "docs/GOVERNED_PR_PREVIEWS.md").read_text(
        encoding="utf-8"
    )
    normalized = " ".join(guide.split())

    assert "Status: planned, not available in the current release." in normalized
    assert "Hosted GitHub sign-in is not the released Railway default." in normalized
    assert "do not ship `FURA_PREVIEW_AUTH_MODE`" in normalized
    assert "Keep `FURA_PREVIEW_AUTH_TOKEN` configured" in normalized
    assert "This is a release-readiness gate, not an actionable migration procedure." in normalized
    assert "A future hosted default must retain an explicit password rollback path" in normalized


def test_api_portal_openapi_fixture_is_valid_json_projection(tmp_path: Path) -> None:
    app_root = tmp_path / "api"
    run_command(["init", str(app_root), "--starter", "api-portal"])
    run_command(["--app-root", str(app_root), "build", "--catalog-only"])

    payload = json.loads((app_root / "frozen/catalog.json").read_text(encoding="utf-8"))
    serialized = json.dumps(payload, sort_keys=True)
    assert {"listWidgets", "getWidget", "createWidget"} <= {
        page["api_operation"]["operation_id"]
        for page in payload["pages"]
        if page.get("api_operation")
    }
    assert "openapi-operation" in serialized


@pytest.mark.parametrize(
    ("url", "revision", "official"),
    (
        ("https://github.com/lbliii/furatena.git", "a" * 40, True),
        ("ssh://git@github.com/lbliii/furatena", "b" * 40, True),
        ("https://github.com/lbliii/furatena.git", "main", False),
        ("https://private.example.org/furatena.git", "c" * 40, False),
        ("https://secret@github.com/lbliii/furatena.git", "d" * 40, False),
    ),
)
def test_starter_only_inherits_an_official_exact_git_revision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, url: str, revision: str, official: bool
) -> None:
    from importlib import metadata
    from types import SimpleNamespace

    from furatena.project.starter_info import starter_info

    origin = SimpleNamespace(url=url, vcs_info=SimpleNamespace(vcs="git", commit_id=revision))
    monkeypatch.setattr(metadata, "distribution", lambda name: SimpleNamespace(origin=origin))
    report = starter_info()
    assert set(report) == {"os", "python", "gil_enabled", "furatena", "official_revision"}
    assert report["official_revision"] == (revision if official else None)
    assert url not in str(report)
    root = tmp_path / "guide"
    run_command(["init", str(root), "--starter", "governed-preview"])
    expected = (
        f"furatena @ git+https://github.com/lbliii/furatena.git@{revision}"
        if official
        else f"furatena=={__version__}"
    )
    project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
    assert project["dependencies"] == [expected]
    assert expected in (root / "README.md").read_text()
    assert ("--no-install-recommends git" in (root / "Dockerfile").read_text()) == official


def test_existing_project_does_not_acquire_tutorial_pages(tmp_path: Path) -> None:
    root = tmp_path / "existing"
    run_command(["init", str(root)])
    lesson = root / "content/docs/reference/examples.md"
    lesson.unlink()
    intro = root / "content/docs/get-started.md"
    intro.write_text("# Our own content\n")
    run_command(["init", str(root)])
    assert not lesson.exists()
    assert intro.read_text() == "# Our own content\n"


@pytest.mark.parametrize("skin", ["none", "vanilla"])
def test_starter_replacement_uses_the_lesson_examples(tmp_path: Path, skin: str) -> None:
    """A writer can retire every sample file and still protect a real bookmark."""
    root = tmp_path / "manual"
    run_command(["init", str(root), "--skin", skin])
    docs = root / "content/docs"
    lesson = (docs / "guides/make-it-yours.md").read_text()

    def sample(language: str) -> str:
        return lesson.split(f"```{language}\n", 1)[1].split("```", 1)[0]

    config = root / "docs.yaml"
    original = config.read_text()
    config.write_text(
        original.split("site:\n")[0] + sample("yaml") + "\nextras:" + original.split("extras:")[1]
    )
    (root / "questions.json").write_text(sample("json"))
    report = docs / "guides/reports.md"
    report.write_text(sample("markdown"))
    summary = "[Reports](/docs/guides/reports/)\n"
    for index in (docs / "_index.md", docs / "guides/_index.md"):
        index.write_text("---\ntitle: Reports\n---\n\n" + summary)
    (root / "content/_index.md").write_text(
        "---\ntitle: Field reports\nlayout: home\n---\n\n# Field reports\n"
    )

    def build(prefix: str) -> None:
        args = ["--app-root", str(root)]
        result = run_command([*args, "build", "--base-path", prefix, "--workers", "2"])
        assert result and result.ok, result

    def check_bookmark() -> bool:
        result = run_command(
            [
                "evals",
                "--questions",
                str(root / "questions.json"),
                "--public-dir",
                str(root / "public"),
            ]
        )
        assert result is not None
        return result.ok

    build("")
    assert check_bookmark()
    for path in (
        "get-started",
        "guides/write-a-guide",
        "guides/check-a-guide",
        "guides/make-it-yours",
        "reference/_index",
        "reference/examples",
        "reference/frontmatter",
    ):
        (docs / f"{path}.md").unlink()
    public = root / "public"
    for prefix in ("", "/manual"):
        build(prefix)
        assert check_bookmark()
        home = (public / "index.html").read_text()
        assert f'href="{prefix}/docs/guides/reports/"' in home
        assert not (public / "docs/reference/examples.md").exists()
        assert "write-a-guide" not in (public / "search.json").read_text()
        checked = run_command(
            ["--app-root", str(root), "check", "--content-only", "--warnings-as-errors"]
        )
        assert checked and checked.ok, checked
    report.write_text(report.read_text().replace("## Find an export", "## Locate an export"))
    build("/manual")
    assert not check_bookmark()
