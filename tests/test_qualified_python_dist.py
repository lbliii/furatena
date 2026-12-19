"""Qualification identity and exact bytes for PyPI promotion."""

import importlib.util
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "qualified_python_dist.py"
SPEC = importlib.util.spec_from_file_location("qualified_python_dist", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
qualification = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(qualification)
REPO = "lbliii/furatena"
COMMIT = "a" * 40
VERSION = "0.8.0"
RUN_ID = 101
ATTEMPT = 2


def _run(**overrides):
    return {
        "head_sha": COMMIT,
        "head_branch": "main",
        "repository": {"full_name": REPO},
        "head_repository": {"full_name": REPO},
        "workflow_id": 99,
        "event": "push",
        "status": "completed",
        "conclusion": "success",
        "id": RUN_ID,
        "run_attempt": ATTEMPT,
        **overrides,
    }


@pytest.mark.parametrize(
    "override",
    [
        {"head_sha": "b" * 40},
        {"head_branch": "other"},
        {"event": "pull_request"},
        {"repository": {"full_name": "other/furatena"}},
        {"head_repository": {"full_name": "other/furatena"}},
        {"workflow_id": 100},
        {"conclusion": "failure"},
        {"status": "in_progress"},
        {"run_attempt": None},
        {"id": "123"},
    ],
)
def test_rejects_ineligible_actions_runs(override):
    runs = [_run(**override), _run(id=100, event="workflow_dispatch")]
    eligible = qualification.eligible_runs(runs, repo=REPO, commit=COMMIT, workflow_id=99)
    assert [run["id"] for run in eligible] == [100]


@pytest.mark.parametrize(
    ("expired", "minutes", "eligible"),
    [(True, 100, False), (False, 15, False), (False, None, False), (False, 60, True)],
)
def test_locate_selects_exact_successful_attempt_with_retained_artifact(
    monkeypatch, expired, minutes, eligible
):
    def api(route, **query):
        if route.endswith("/workflows/python-qualify.yml"):
            return {"id": 99, "path": ".github/workflows/python-qualify.yml"}
        if route.endswith("/workflows/99/runs"):
            assert query["head_sha"] == COMMIT
            return {"workflow_runs": [_run()]}
        assert route.endswith(f"/runs/{RUN_ID}/artifacts")
        assert query["name"] == f"qualified-python-dist-{RUN_ID}-{ATTEMPT}"
        return {
            "artifacts": [
                {"name": f"qualified-python-dist-{RUN_ID}-1", "expired": False},
                {
                    "name": query["name"],
                    "expired": expired,
                    "expires_at": (datetime.now(UTC) + timedelta(minutes=minutes)).isoformat()
                    if minutes is not None
                    else None,
                },
            ]
        }

    monkeypatch.setattr(qualification, "_api", api)
    if not eligible:
        with pytest.raises(qualification.QualificationError, match="no successful exact-main"):
            qualification.locate(REPO, COMMIT)
    else:
        assert qualification.locate(REPO, COMMIT) == (RUN_ID, ATTEMPT)


@pytest.mark.parametrize("changed", ["wheel", "extra", "identity", None])
def test_receipt_verifies_exact_qualified_bytes_and_source(tmp_path, changed):
    dist = tmp_path / "dist"
    dist.mkdir()
    wheel = dist / f"furatena-{VERSION}-py3-none-any.whl"
    wheel.write_bytes(b"tested wheel")
    (dist / f"furatena-{VERSION}.tar.gz").write_bytes(b"tested sdist")
    identity = dict(repo=REPO, commit=COMMIT, version=VERSION, run_id=RUN_ID, attempt=ATTEMPT)
    receipt = qualification.receipt(tmp_path, **identity)
    (tmp_path / "receipt.json").write_text(json.dumps(receipt))

    if changed == "wheel":
        wheel.write_bytes(b"changed wheel")
    elif changed == "extra":
        (dist / "extra.whl").write_bytes(b"not qualified")
    elif changed == "identity":
        identity["attempt"] = 1

    if changed:
        with pytest.raises(qualification.QualificationError):
            qualification.verify(tmp_path, **identity)
    else:
        qualification.verify(tmp_path, **identity)


def test_retrieve_cli_downloads_the_explicit_verified_attempt(tmp_path, monkeypatch, capsys):
    bundle = tmp_path / "bundle"
    monkeypatch.setattr(qualification, "locate", lambda **_identity: (RUN_ID, ATTEMPT))
    monkeypatch.setattr(
        "sys.argv",
        [
            "qualified_python_dist.py",
            "retrieve",
            "--repo",
            REPO,
            "--commit",
            COMMIT,
            "--version",
            VERSION,
            "--bundle",
            str(bundle),
        ],
    )

    def download(*args):
        assert args == (
            "run",
            "download",
            str(RUN_ID),
            "--repo",
            REPO,
            "--name",
            f"qualified-python-dist-{RUN_ID}-{ATTEMPT}",
            "--dir",
            str(bundle),
        )
        dist = bundle / "dist"
        dist.mkdir(parents=True)
        (dist / f"furatena-{VERSION}-py3-none-any.whl").write_bytes(b"same wheel")
        (dist / f"furatena-{VERSION}.tar.gz").write_bytes(b"same sdist")
        receipt = qualification.receipt(
            bundle, repo=REPO, commit=COMMIT, version=VERSION, run_id=RUN_ID, attempt=ATTEMPT
        )
        (bundle / "receipt.json").write_text(json.dumps(receipt))

    monkeypatch.setattr(qualification, "_gh", download)
    assert qualification.main() == 0
    assert f"actions/runs/{RUN_ID} (attempt {ATTEMPT})" in capsys.readouterr().out
    assert qualification.main() == 1
    assert "must not already exist" in capsys.readouterr().err
