"""Offline regression checks for post-publication library upgrades."""

import hashlib
import io
import json
import tarfile
import zipfile
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
LOCK = b"example==1.2.3\nfuratena==0.6.7\n"
SOURCE = b"furatena[woff2]==0.6.7\n"


@pytest.fixture
def rollout(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT))
    from scripts import reader_rollout

    return reader_rollout


@pytest.fixture
def pin(rollout):
    return rollout.Pin("a" * 40, "0.6.7", hashlib.sha256(LOCK).hexdigest(), "b" * 64)


def test_workflow_isolates_automation_and_browser(rollout):
    from scripts.reader_live import SCENES

    assert set(SCENES) == set(rollout.LIBRARIES) - {"zoomies"}
    data = yaml.safe_load((ROOT / ".github/workflows/reader-rollout.yml").read_text())
    assert set(data.get("on") or data[True]) == {"workflow_call", "schedule", "workflow_dispatch"}
    assert data["permissions"] == {"contents": "read"}
    jobs = data["jobs"]
    assert "refs/heads/main" in jobs["prepare"]["if"]
    library = jobs["library"]
    assert library["strategy"]["fail-fast"] is False
    assert "needs.prepare.outputs.libraries" in library["strategy"]["matrix"]["library"]
    app = next(step for step in library["steps"] if step.get("id") == "app")
    assert app["with"]["repositories"] == "${{ matrix.library }}"
    assert {k: v for k, v in app["with"].items() if k.startswith("permission-")} == {
        "permission-contents": "write",
        "permission-pull-requests": "write",
    }
    assert (
        app["if"]
        == "needs.prepare.outputs.mode == 'merge' || needs.prepare.outputs.mode == 'draft'"
    )
    assert set(library["permissions"].values()) == {"read"}
    credentials = next(
        step["env"] for step in library["steps"] if "GH_TOKEN" in step.get("env", {})
    )
    assert credentials["GH_TOKEN"] == "${{ github.token }}"
    assert credentials["READER_WRITE_TOKEN"] == "${{ steps.app.outputs.token }}"
    assert "persist-credentials: false" in yaml.safe_dump(library)
    browser = yaml.safe_dump(jobs["verify"])
    assert "secrets." not in browser and "GH_TOKEN" not in browser
    assert "playwright install --with-deps chromium webkit" in browser
    assert "scripts.reader_live" in browser
    assert "scripts.reader_live" not in yaml.safe_dump(library)


def test_github_credentials_are_separated(rollout, monkeypatch):
    monkeypatch.setenv("GH_TOKEN", "read-only")
    monkeypatch.setenv("READER_WRITE_TOKEN", "app")
    calls = []

    def request(cmd, **kwargs):
        env = kwargs["env"]
        assert "READER_WRITE_TOKEN" not in env
        calls.append(env["GH_TOKEN"])
        return rollout.subprocess.CompletedProcess(cmd, 0, stdout="{}")

    monkeypatch.setattr(rollout.subprocess, "run", request)
    rollout.api("read")
    rollout.api("pr", "POST", title="Upgrade")
    rollout.api("merge", "PUT", sha="tested")
    assert calls == ["read-only", "app", "app"]
    monkeypatch.delenv("READER_WRITE_TOKEN")
    with pytest.raises(ValueError, match="scoped App token"):
        rollout.api("merge", "PUT", sha="tested")


def test_no_writes_for_schedule_or_unsolicited_triggers(rollout):
    assert rollout.operation("schedule", "", "merge") == "verify"
    assert rollout.operation("workflow_dispatch", "plan", "merge") == "plan"
    assert rollout.operation("workflow_dispatch", "verify", "merge") == "verify"
    assert rollout.operation("release", "", "draft") == "draft"
    with pytest.raises(ValueError):
        rollout.operation("pull_request", "rollout", "merge")
    with pytest.raises(ValueError):
        rollout.operation("release", "", "enabled")


def test_tested_wheel_must_be_the_published_wheel(rollout, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("pyproject.toml").write_text('[project]\nversion="0.6.8"')
    (tmp_path / "furatena-0.6.8-py3-none-any.whl").write_bytes(b"wheel")
    monkeypatch.setenv("GITHUB_REF", "refs/tags/v0.6.8")
    monkeypatch.setattr(rollout, "latest", lambda: "0.6.8")
    monkeypatch.setattr(rollout, "wheel_digest", lambda _: "c" * 64)
    with pytest.raises(ValueError, match="wheel differs"):
        rollout.target(tmp_path)
    monkeypatch.setattr(rollout, "wheel_digest", lambda _: hashlib.sha256(b"wheel").hexdigest())
    assert rollout.target(tmp_path) == "0.6.8"
    monkeypatch.setenv("GITHUB_REF", "refs/tags/v0.6.9")
    with pytest.raises(ValueError, match="stable"):
        rollout.target(tmp_path)


def test_bump_is_surgical_idempotent_and_forward_only(rollout, pin):
    assert rollout.bump(pin, SOURCE, LOCK, "0.6.7") == {}
    changed = rollout.bump(pin, SOURCE, LOCK, "0.6.10")
    assert changed == {
        "site/publisher.in": "furatena[woff2]==0.6.10\n",
        "site/publisher.txt": "example==1.2.3\nfuratena==0.6.10\n",
    }
    for version in ["0.6.6", "0.6.8a1", "0.6.8\nother"]:
        with pytest.raises(ValueError):
            rollout.bump(pin, SOURCE, LOCK, version)
    with pytest.raises(ValueError, match="deployed"):
        rollout.bump(pin, SOURCE, LOCK + b"other==1.0.0\n", "0.6.8")
    with pytest.raises(ValueError, match="inputs"):
        rollout.bump(pin, SOURCE + b"other==1.0.0\n", LOCK, "0.6.8")


def test_global_and_repository_switches_apply_before_merge(rollout, monkeypatch):
    for key in ("ENABLED", "LIVE"):
        monkeypatch.setenv("AUTO_UPGRADE_" + key, "true")
    flags = {"enabled": True, "live": True, "repos": {"kida": {"live": False}}}
    monkeypatch.setattr(rollout, "fetch", lambda _: json.dumps(flags).encode())
    monkeypatch.setattr(rollout, "latest", lambda: "0.6.8")
    rollout.guard("chirp", "0.6.8")
    with pytest.raises(ValueError, match="disabled"):
        rollout.guard("kida", "0.6.8")
    with pytest.raises(ValueError, match="superseded"):
        rollout.guard("chirp", "0.6.7")
    flags["enabled"] = False
    with pytest.raises(ValueError, match="switch"):
        rollout.guard("chirp", "0.6.8")


def test_draft_repeat_and_changed_branch(rollout, monkeypatch, pin):
    writes = []
    branch = "refs/heads/codex/furatena-0.6.8"
    current = {"tree": {"sha": "safe"}, "parents": [{"sha": "base"}]}
    pr = {
        "head": {"sha": "head", "repo": {"full_name": "lbliii/kida"}},
        "state": "open",
        "html_url": "https://github.com/lbliii/kida/pull/1",
    }
    refs = []

    def api(path, method="GET", **data):
        if method == "POST":
            writes.append(path)
            if path.endswith("/trees"):
                assert {f["path"] for f in data["tree"]} == {rollout.SOURCE, rollout.LOCK}
                return {"sha": "safe"}
            if path.endswith("/commits"):
                assert data["parents"] == ["base"]
                return {"sha": "head"}
            if path.endswith("/refs"):
                assert data["ref"] == branch
                refs.append({"ref": branch, "object": {"sha": "head"}})
                return {}
            assert path.endswith("/pulls") and data["draft"]
            return pr
        if path.endswith("/commits/main"):
            return {"sha": "base", "commit": {"tree": {"sha": "original"}}}
        if "/matching-refs/" in path:
            return refs
        if path.endswith("/git/commits/head"):
            return current
        assert "/pulls?" in path
        return [pr] if "repos/lbliii/kida/pulls" in writes else []

    monkeypatch.setattr(rollout, "api", api)
    monkeypatch.setattr(rollout, "fetch", lambda url: SOURCE if url.endswith(".in") else LOCK)
    monkeypatch.setattr(rollout, "guard", lambda *_: None)
    rollout.open_upgrade("kida", pin, "0.6.8", "plan")
    assert not writes
    for _ in range(2):
        rollout.open_upgrade("kida", pin, "0.6.8", "draft")
    assert writes.count("repos/lbliii/kida/pulls") == 1
    current["tree"]["sha"] = "different"
    with pytest.raises(ValueError, match="changed"):
        rollout.open_upgrade("kida", pin, "0.6.8", "draft")


def test_merge_requires_actual_checks_and_the_unchanged_head(rollout, monkeypatch):
    checks = [{"workflowName": "CI", "conclusion": "SUCCESS"}]
    assert not rollout.checks_ready("kida", checks)
    assert not rollout.checks_ready("kida", [])
    checks.append({"workflowName": "Deploy to GitHub Pages", "conclusion": "SUCCESS"})
    assert rollout.checks_ready("kida", checks)
    with pytest.raises(ValueError, match="failed check"):
        rollout.checks_ready("kida", [*checks, {"state": "FAILURE"}])
    pr = {
        "state": "OPEN",
        "baseRefOid": "base",
        "baseRefName": "main",
        "headRefOid": "tested",
        "isDraft": False,
        "reviewDecision": "",
        "statusCheckRollup": checks,
        "files": [
            {"path": path, "additions": 1, "deletions": 1}
            for path in (rollout.SOURCE, rollout.LOCK)
        ],
        "mergeStateStatus": "CLEAN",
    }
    monkeypatch.setattr(rollout.time, "sleep", lambda _: None)
    monkeypatch.setattr(rollout.subprocess, "check_output", lambda *args, **kwargs: json.dumps(pr))
    requests = []
    monkeypatch.setattr(rollout, "guard", lambda *args: requests.append(args))

    def merge(path, method, **kwargs):
        requests.append((path, method, kwargs))
        return {"merged": True, "sha": "landed"}

    monkeypatch.setattr(rollout, "api", merge)

    def run():
        return rollout.merge_when_green("kida", 1, "base", "tested", "0.6.8")

    assert run() == "landed"
    assert requests == [
        ("kida", "0.6.8"),
        ("repos/lbliii/kida/pulls/1/merge", "PUT", {"sha": "tested", "merge_method": "squash"}),
    ]
    requests.clear()
    pr["files"][0]["additions"] = 2
    with pytest.raises(ValueError, match="changed"):
        run()
    pr["files"][0]["additions"] = 1
    pr["files"][0]["path"] = "site/other.txt"
    with pytest.raises(ValueError, match="changed"):
        run()
    pr["files"][0]["path"] = rollout.SOURCE
    pr["reviewDecision"] = "CHANGES_REQUESTED"
    with pytest.raises(TimeoutError):
        run()
    pr["headRefOid"] = "changed"
    with pytest.raises(ValueError, match="changed"):
        run()
    assert not requests


def test_deployment_cannot_use_another_revision_or_a_failed_run(rollout, monkeypatch):
    run = {
        "name": "Deploy to GitHub Pages",
        "head_sha": "old",
        "head_branch": "main",
        "event": "push",
        "path": ".github/workflows/pages.yml",
        "conclusion": "success",
        "status": "completed",
    }
    runs = [run]
    monkeypatch.setattr(rollout, "api", lambda _: {"workflow_runs": runs})
    with pytest.raises(TimeoutError):
        rollout.deployed("chirp", "new", False)
    run["head_sha"] = "new"
    with pytest.raises(TimeoutError):
        rollout.deployed("chirp", "new", False)
    runs.append(dict(run, path="ci.yml", name="CI"))
    assert rollout.deployed("chirp", "new", False) == run
    runs.append(dict(run, path="other.yml", conclusion="failure"))
    with pytest.raises(ValueError, match="CI failed"):
        rollout.deployed("chirp", "new", False)


def test_artifact_matches_actual_site_and_rejects_stale_html(rollout, monkeypatch, tmp_path):
    from scripts import reader_live

    files = {
        "docs-assets/manifest.json": b'{"theme_css":"theme.abcd.css"}',
        "docs-assets/theme.abcd.css": b"css",
        "index.html": b"home",
        "404.html": b"recovery",
        "docs-theme/generated/theme-preset.css": b"shared",
        "docs-theme/local/styles.css": b"skin",
        "docs-theme/local/js/fura-static-search.js": b"recovery script",
        "docs/index.html": b"/docs-assets/theme.abcd.css",
        "docs/get-started/index.html": b"/docs-assets/theme.abcd.css",
    }
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w") as tar:
        for path, body in files.items():
            entry = tarfile.TarInfo("./" + path)
            entry.size = len(body)
            tar.addfile(entry, io.BytesIO(body))
    archive = tmp_path / "pages.zip"
    with zipfile.ZipFile(archive, "w") as zipped:
        zipped.writestr("artifact.tar", stream.getvalue())
    expected = reader_live.expected_files("zoomies", archive)
    assert set(expected) == {
        "",
        "docs/",
        "docs/get-started/",
        "docs-assets/theme.abcd.css",
        "404.html",
        "docs-theme/generated/theme-preset.css",
        "docs-theme/local/styles.css",
        "docs-theme/local/js/fura-static-search.js",
    }
    monkeypatch.setattr(
        reader_live,
        "fetch",
        lambda route: files[route if route in files else route + "index.html"],
    )
    reader_live.wait_for_pages("", expected)
    files["404.html"] = b"old"
    monkeypatch.setattr(reader_live.time, "sleep", lambda _: None)
    with pytest.raises(ValueError, match="differs"):
        reader_live.wait_for_pages("", expected)
    with pytest.raises(KeyError, match="api"):
        reader_live.expected_files("kida", archive)


def test_superseded_deployments_cannot_supply_evidence(rollout, pin, monkeypatch, tmp_path):
    monkeypatch.setattr(rollout, "deployed", lambda *_: {"html_url": "https://github.com/"})
    monkeypatch.setattr(rollout, "resolve_site", lambda *_: (pin, pin))
    with pytest.raises(ValueError, match="baseline"):
        rollout.evidence("kida", pin.version, "b" * 40, tmp_path, True)
    assert not (tmp_path / "deployment.json").exists()


def test_invalid_artifact_digest_blocks_browser_input(rollout, monkeypatch, tmp_path):
    artifact = {"name": "github-pages", "expired": False, "id": 42, "digest": "sha256:" + "0" * 64}
    monkeypatch.setattr(rollout, "api", lambda *_: {"artifacts": [artifact]})
    monkeypatch.setattr(
        rollout.subprocess, "run", lambda *args, **kwargs: kwargs["stdout"].write(b"damaged")
    )
    with pytest.raises(ValueError, match="corrupt"):
        rollout.download("repos/lbliii/kida", 1, tmp_path)
    artifact["expired"] = True
    with pytest.raises(ValueError, match="active Pages"):
        rollout.download("repos/lbliii/kida", 1, tmp_path)


def test_browser_collects_all_failures_without_silently_skipping_sites(
    rollout, monkeypatch, tmp_path
):
    from scripts import reader_live

    seen = []

    def verify(name, out):
        seen.append(name)
        if name == "chirp":
            raise ValueError("bad page")

    monkeypatch.setattr(reader_live, "verify", verify)
    for name in rollout.LIBRARIES[:-1]:
        site = tmp_path / ("pages-input-" + name)
        site.mkdir()
        (site / "deployment.json").write_text(
            json.dumps({"library": name, "version": "0.6.7", "run": "run"})
        )
    with pytest.raises(ExceptionGroup) as caught:
        reader_live.check_all(tmp_path, "verify", "0.6.7")
    assert tuple(seen) == rollout.LIBRARIES[:-1]
    assert len(caught.value.exceptions) == 2


def test_pypi_lag_retries_only_older_versions(rollout, monkeypatch):
    sleeps = []
    monkeypatch.setattr(rollout.time, "sleep", sleeps.append)
    versions = iter(["0.6.9", "0.6.10", "0.6.11"])
    monkeypatch.setattr(rollout, "latest", lambda: next(versions))
    rollout.require_latest("0.6.10")
    with pytest.raises(ValueError, match="superseded"):
        rollout.require_latest("0.6.10")
    assert sleeps == [15]


def test_fresh_deployment_waits_for_successful_pages_index(rollout, pin, monkeypatch, tmp_path):
    target = pin._replace(version="0.6.10", revision="c" * 40)
    observations = iter([(pin, pin), (target, pin)])
    sleeps = []
    monkeypatch.setattr(rollout, "deployed", lambda *_: {"html_url": "run", "id": 7})
    monkeypatch.setattr(rollout, "resolve_site", lambda *_: next(observations))
    monkeypatch.setattr(rollout, "download", lambda *_: "verified")
    monkeypatch.setattr(rollout.time, "sleep", sleeps.append)
    rollout.evidence("zoomies", target.version, target.revision, tmp_path, True)
    assert sleeps == [15]
    assert json.loads((tmp_path / "deployment.json").read_text())["revision"] == target.revision
