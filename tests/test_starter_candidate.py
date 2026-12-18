from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def starter_candidate(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT))
    from scripts import starter_candidate

    return starter_candidate


def test_candidate_branch_matches_the_upgrade_branch_name(starter_candidate) -> None:
    assert starter_candidate.candidate_branch("main", "0.8.0") == "codex/furatena-0.8.0"
    assert (
        starter_candidate.candidate_branch("conformance-v2", "0.8.0")
        == "codex/furatena-0.8.0-conformance-v2"
    )


def test_target_version_follows_migrations_until_the_package_is_bumped(
    starter_candidate, tmp_path: Path
) -> None:
    newest = max(m.version for m in starter_candidate.MIGRATIONS)
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "0.0.1"\n')
    assert starter_candidate.target_version(tmp_path) == newest
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "99.0.0"\n')
    assert starter_candidate.target_version(tmp_path) == "99.0.0"


def test_image_checks_read_the_computed_candidate_refs() -> None:
    workflow = (ROOT / ".github/workflows/pages.yml").read_text()
    assert "codex/furatena-0." not in workflow
    assert "steps.starter-candidate.outputs.diagnostic" in workflow
    assert "steps.starter-candidate.outputs.second" in workflow
