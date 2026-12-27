"""Offline regression checks for post-publication library upgrades."""

import datetime as dt
import hashlib
import io
import json
import tarfile
import zipfile
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def stamp(hours_ago: float) -> str:
    """A GitHub updated_at value, as the API returns it."""
    at = dt.datetime.now(dt.UTC) - dt.timedelta(hours=hours_ago)
    return at.strftime("%Y-%m-%dT%H:%M:%SZ")


LOCK = b"example==1.2.3\nfuratena==0.6.7\n"
SOURCE = b"furatena[woff2]==0.6.7\n"


@pytest.fixture
def rollout(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT))
    from scripts import reader_rollout

    return reader_rollout


@pytest.fixture
def settings(rollout):
    """A rollout that runs outside GitHub Actions, independent of the ambient environment."""
    from furatena.settings import Settings

    return Settings.from_env({})


@pytest.fixture
def pin(rollout):
    return rollout.Pin("a" * 40, "0.6.7", hashlib.sha256(LOCK).hexdigest(), "b" * 64)


@pytest.mark.parametrize(
    ("publisher", "sizes"),
    [
        ("0.8.4", [54, 43, 35, 35]),
        ("0.8.5", [46, 36, 32, 32]),
        ("0.8.6", [46, 36, 32, 32]),
        ("0.9.0", [34, 34, 29, 29]),
        ("0.8.10", [34, 34, 29, 29]),
        (None, [34, 34, 29, 29]),
    ],
)
def test_title_size_follows_publisher_pin_or_unreleased_candidate(rollout, publisher, sizes):
    from scripts.migrated_readers import title_size

    widths = (1440, 1024, 390, 320)
    assert [title_size(w, deployed_version=publisher) for w in widths] == sizes


def test_workflow_isolates_automation_and_browser(rollout):
    from scripts.reader_live import SCENES

    assert set(SCENES) == set(rollout.LIBRARIES) - {"zoomies"}
    data = yaml.safe_load((ROOT / ".github/workflows/reader-rollout.yml").read_text())
    assert set(data.get("on") or data[True]) == {"workflow_call", "schedule", "workflow_dispatch"}
    assert data["permissions"] == {"contents": "read"}
    jobs = data["jobs"]
    assert "refs/heads/main" in jobs["prepare"]["if"]
    for job, module in (("library", "reader_rollout"), ("starter", "starter_candidate")):
        steps = jobs[job]["steps"]
        install = next(
            i for i, s in enumerate(steps) if s.get("run") == "uv sync --locked --no-dev"
        )
        mint = next(i for i, s in enumerate(steps) if s.get("id") == "app")
        run = next(i for i, s in enumerate(steps) if f"-m scripts.{module}" in s.get("run", ""))
        assert install < mint < run
        assert steps[run]["run"].startswith(".venv/bin/python -m ")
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
    from furatena.settings import Settings

    monkeypatch.setenv("GH_TOKEN", "read-only")
    monkeypatch.setenv("READER_WRITE_TOKEN", "app")
    settings = Settings.load()
    calls = []

    def request(cmd, **kwargs):
        env = kwargs["env"]
        assert "READER_WRITE_TOKEN" not in env
        calls.append(env["GH_TOKEN"])
        return rollout.subprocess.CompletedProcess(cmd, 0, stdout="{}")

    monkeypatch.setattr(rollout.subprocess, "run", request)
    rollout.api(settings, "read")
    rollout.api(settings, "pr", "POST", title="Upgrade")
    rollout.api(settings, "merge", "PUT", sha="tested")
    assert calls == ["read-only", "app", "app"]
    monkeypatch.delenv("READER_WRITE_TOKEN")
    with pytest.raises(ValueError, match="scoped App token"):
        rollout.api(Settings.load(), "merge", "PUT", sha="tested")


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
    from furatena.settings import Settings

    monkeypatch.chdir(tmp_path)
    Path("pyproject.toml").write_text('[project]\nversion="0.6.8"')
    (tmp_path / "furatena-0.6.8-py3-none-any.whl").write_bytes(b"wheel")
    github = Settings.from_env({"GITHUB_REF": "refs/tags/v0.6.8"}).github
    monkeypatch.setattr(rollout, "latest", lambda: "0.6.8")
    monkeypatch.setattr(rollout, "wheel_digest", lambda _: "c" * 64)
    with pytest.raises(ValueError, match="wheel differs"):
        rollout.target(tmp_path, github)
    monkeypatch.setattr(rollout, "wheel_digest", lambda _: hashlib.sha256(b"wheel").hexdigest())
    assert rollout.target(tmp_path, github) == "0.6.8"
    other_tag = Settings.from_env({"GITHUB_REF": "refs/tags/v0.6.9"}).github
    with pytest.raises(ValueError, match="stable"):
        rollout.target(tmp_path, other_tag)


def test_bump_is_surgical_idempotent_and_forward_only(rollout, pin, monkeypatch):
    monkeypatch.setattr(
        rollout,
        "resolve_publisher_lock",
        lambda version, lock, *, search_path: lock.replace("0.6.7", version),
    )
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


def test_upgrade_resolves_incompatible_pins_without_runner_credentials(rollout, monkeypatch):
    lock = b"# generated\nfuratena==0.8.3\npatitas==0.7.0\n"
    pin = rollout.Pin("a" * 40, "0.8.3", hashlib.sha256(lock).hexdigest(), "b" * 64)
    monkeypatch.setenv("READER_WRITE_TOKEN", "private")
    monkeypatch.setenv("GH_TOKEN", "private")

    def compile_lock(args, *, cwd, env, input, **kwargs):
        assert input == "furatena[woff2]==0.8.4\n"
        assert env == {"PATH": "/tools/bin", "HOME": str(cwd)}
        assert "--no-config" in args and args[args.index("--only-binary") + 1] == ":all:"
        path = Path(cwd) / args[args.index("--output-file") + 1]
        assert path.read_text() == "furatena==0.8.3\npatitas==0.7.0\n"
        path.write_text("furatena==0.8.4\npatitas==0.7.1\n")

    monkeypatch.setattr(rollout.subprocess, "run", compile_lock)
    result = rollout.bump(pin, b"furatena[woff2]==0.8.3\n", lock, "0.8.4", search_path="/tools/bin")
    assert result[rollout.LOCK] == "# generated\nfuratena==0.8.4\npatitas==0.7.1\n"


@pytest.mark.parametrize(
    "item", ["-r other.txt", "--index-url https://example.org", "pkg @ file:/tmp/pkg"]
)
def test_publisher_rejects_untrusted_instructions(rollout, item):
    with pytest.raises(ValueError, match="Unexpected requirement"):
        rollout.resolve_publisher_lock("0.8.4", f"furatena==0.8.3\n{item}\n")


def test_global_and_repository_switches_apply_before_merge(rollout, monkeypatch):
    from furatena.settings import Settings

    switches = Settings.from_env(
        {"AUTO_UPGRADE_ENABLED": "true", "AUTO_UPGRADE_LIVE": "true"}
    ).rollout
    flags = {"enabled": True, "live": True, "repos": {"kida": {"live": False}}}
    monkeypatch.setattr(rollout, "fetch", lambda _: json.dumps(flags).encode())
    monkeypatch.setattr(rollout, "latest", lambda: "0.6.8")
    rollout.guard("chirp", "0.6.8", switches)
    with pytest.raises(ValueError, match="disabled"):
        rollout.guard("kida", "0.6.8", switches)
    with pytest.raises(ValueError, match="superseded"):
        rollout.guard("chirp", "0.6.7", switches)
    flags["enabled"] = False
    with pytest.raises(ValueError, match="switch"):
        rollout.guard("chirp", "0.6.8", switches)


def test_draft_repeat_and_changed_branch(rollout, monkeypatch, pin, settings):
    writes = []
    branch = "refs/heads/codex/furatena-0.6.8"
    current = {"tree": {"sha": "safe"}, "parents": [{"sha": "base"}]}
    pr = {
        "head": {"sha": "head", "repo": {"full_name": "lbliii/kida"}},
        "state": "open",
        "html_url": "https://github.com/lbliii/kida/pull/1",
    }
    refs = []

    def api(settings, path, method="GET", **data):
        if method == "GET" and "/git/trees/" in path:
            return {"tree": []}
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
    monkeypatch.setattr(
        rollout,
        "resolve_publisher_lock",
        lambda version, lock, *, search_path: lock.replace("0.6.7", version),
    )
    monkeypatch.setattr(rollout, "fetch", lambda url: SOURCE if url.endswith(".in") else LOCK)
    # This library is already migrated: inline mounts and no mounts.yaml.
    monkeypatch.setattr(
        rollout,
        "fetch_optional",
        lambda url: (
            b"mounts:\n  - id: docs\n    content_root: content\n"
            if url.endswith("docs.yaml")
            else None
        ),
    )
    monkeypatch.setattr(rollout, "guard", lambda *_: None)
    rollout.open_upgrade(settings, "kida", pin, "0.6.8", "plan")
    assert not writes
    for _ in range(2):
        rollout.open_upgrade(settings, "kida", pin, "0.6.8", "draft")
    assert writes.count("repos/lbliii/kida/pulls") == 1
    current["tree"]["sha"] = "different"
    with pytest.raises(ValueError, match="changed"):
        rollout.open_upgrade(settings, "kida", pin, "0.6.8", "draft")


def test_merge_requires_actual_checks_and_the_unchanged_head(rollout, monkeypatch, settings):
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

    def merge(settings, path, method, **kwargs):
        requests.append((path, method, kwargs))
        return {"merged": True, "sha": "landed"}

    monkeypatch.setattr(rollout, "api", merge)

    def run():
        return rollout.merge_when_green(
            settings, "kida", 1, "base", "tested", "0.6.8", {rollout.SOURCE, rollout.LOCK}
        )

    assert run() == "landed"
    assert requests == [
        ("kida", "0.6.8", settings.rollout),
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


def test_deployment_cannot_use_another_revision_or_a_failed_run(rollout, monkeypatch, settings):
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
    monkeypatch.setattr(rollout, "api", lambda *_: {"workflow_runs": runs})
    with pytest.raises(TimeoutError):
        rollout.deployed(settings, "chirp", "new", False)
    run["head_sha"] = "new"
    with pytest.raises(TimeoutError):
        rollout.deployed(settings, "chirp", "new", False)
    runs.append(dict(run, path="ci.yml", name="CI"))
    assert rollout.deployed(settings, "chirp", "new", False) == run
    runs.append(dict(run, path="other.yml", conclusion="failure"))
    with pytest.raises(ValueError, match="CI failed"):
        rollout.deployed(settings, "chirp", "new", False)


@pytest.mark.parametrize("slug", ["docs", "docs/get-started", "docs/get-started/installation"])
def test_artifact_matches_actual_site_and_rejects_stale_html(rollout, monkeypatch, tmp_path, slug):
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
        "docs/get-started/installation/index.html": b"/docs-assets/theme.abcd.css installation",
        "catalog.json": json.dumps({"pages": [{"slug": slug, "backlinks": ["/"]}]}).encode(),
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
    expected, route = reader_live.expected_files("zoomies", archive)
    assert route == slug + "/"
    assert expected[route] == hashlib.sha256(files[route + "index.html"]).hexdigest()
    assert set(expected) == {
        route,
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


def test_superseded_deployments_cannot_supply_evidence(
    rollout, pin, monkeypatch, tmp_path, settings
):
    monkeypatch.setattr(
        rollout, "deployed", lambda *_: {"html_url": "https://github.com/", "updated_at": stamp(1)}
    )
    monkeypatch.setattr(rollout, "resolve_site", lambda *_: (pin, pin))
    with pytest.raises(ValueError, match="baseline"):
        rollout.evidence(settings, "kida", pin.version, "b" * 40, tmp_path, True)
    assert not (tmp_path / "deployment.json").exists()


def test_invalid_artifact_digest_blocks_browser_input(rollout, monkeypatch, tmp_path, settings):
    artifact = {"name": "github-pages", "expired": False, "id": 42, "digest": "sha256:" + "0" * 64}
    monkeypatch.setattr(rollout, "api", lambda *_: {"artifacts": [artifact]})
    monkeypatch.setattr(
        rollout.subprocess, "run", lambda *args, **kwargs: kwargs["stdout"].write(b"damaged")
    )
    with pytest.raises(ValueError, match="corrupt"):
        rollout.download(settings, "repos/lbliii/kida", 1, tmp_path)
    artifact["expired"] = True
    with pytest.raises(ValueError, match="active Pages"):
        rollout.download(settings, "repos/lbliii/kida", 1, tmp_path)


def test_browser_collects_all_failures_without_silently_skipping_sites(
    rollout, monkeypatch, tmp_path, settings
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
        reader_live.check_all(tmp_path, "verify", "0.6.7", settings.github)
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


def test_fresh_deployment_waits_for_successful_pages_index(
    rollout, pin, monkeypatch, tmp_path, settings
):
    target = pin._replace(version="0.6.10", revision="c" * 40)
    observations = iter([(pin, pin), (target, pin)])
    sleeps = []
    monkeypatch.setattr(
        rollout, "deployed", lambda *_: {"html_url": "run", "id": 7, "updated_at": stamp(1)}
    )
    monkeypatch.setattr(rollout, "resolve_site", lambda *_: next(observations))
    monkeypatch.setattr(rollout, "download", lambda *_: "verified")
    monkeypatch.setattr(rollout.time, "sleep", sleeps.append)
    rollout.evidence(settings, "zoomies", target.version, target.revision, tmp_path, True)
    assert sleeps == [15]
    assert json.loads((tmp_path / "deployment.json").read_text())["revision"] == target.revision


@pytest.mark.parametrize("event", [None, "release", "workflow_dispatch", "schedule"])
@pytest.mark.parametrize(("hours_ago", "fresh"), [(1, True), (30, False)])
def test_only_scheduled_audits_of_old_deployments_skip_the_browser_artifact(
    rollout, pin, monkeypatch, tmp_path, event, hours_ago, fresh
):
    from furatena.settings import Settings

    settings = Settings.from_env({} if event is None else {"GITHUB_EVENT_NAME": event})
    target = pin._replace(version="0.6.10", revision="c" * 40)
    run = {"html_url": "run", "id": 7, "updated_at": stamp(hours_ago)}
    monkeypatch.setattr(rollout, "deployed", lambda *_: run)
    monkeypatch.setattr(rollout, "resolve_site", lambda *_: (target, pin))
    monkeypatch.setattr(rollout, "download", lambda *_: "verified")
    # The ambient environment must not decide the outcome.
    monkeypatch.setenv("GITHUB_EVENT_NAME", "schedule" if event != "schedule" else "push")
    rollout.evidence(settings, "zoomies", target.version, target.revision, tmp_path, False)
    report = json.loads((tmp_path / "deployment.json").read_text())
    audits_old_deployment = event == "schedule" and not fresh
    assert report.get("baseline_only", False) is audits_old_deployment
    assert ("artifact" in report) is not audits_old_deployment


@pytest.mark.parametrize("event", ["release", "schedule"])
def test_browser_check_honors_baseline_only_evidence_only_on_schedule(
    rollout, monkeypatch, tmp_path, event
):
    from furatena.settings import Settings
    from scripts import reader_live

    seen = []
    monkeypatch.setattr(reader_live, "verify", lambda name, out: seen.append(name))
    for name in rollout.LIBRARIES:
        site = tmp_path / ("pages-input-" + name)
        site.mkdir()
        (site / "deployment.json").write_text(
            json.dumps({"library": name, "version": "0.6.7", "run": "run", "baseline_only": True})
        )
    monkeypatch.setenv("GITHUB_EVENT_NAME", "push")
    reader_live.check_all(
        tmp_path, "verify", "0.6.7", Settings.from_env({"GITHUB_EVENT_NAME": event}).github
    )
    assert seen == ([] if event == "schedule" else list(rollout.LIBRARIES))
