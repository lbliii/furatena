"""Release one stable Furatena publisher to the active Docs libraries."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
import tomllib
from pathlib import Path
from typing import Any
from urllib.error import HTTPError

from furatena.settings import GitHubActions, LibraryRollout, Settings
from scripts.reader_baselines import (
    LIBRARIES,
    VERSION,
    Pin,
    fetch,
    load,
    resolve_site,
    wheel_digest,
)
from scripts.rollout_candidate import SITE, migration_changes

FLAGS = "https://raw.githubusercontent.com/lbliii/lbliii/main/auto-upgrade/enabled.json"
SOURCE = "site/publisher.in"
LOCK = "site/publisher.txt"
# The default Pages artifact expires after one day. Scheduled audits of older
# deployments verify pins and CI without claiming a new browser result.
ARTIFACT_AUDIT_WINDOW = dt.timedelta(hours=20)


def summary(message: str, step_summary: Path | None) -> None:
    print(message, flush=True)
    if path := step_summary:
        with Path(path).open("a") as stream:
            print(message, file=stream)
            print(file=stream)


def fetch_optional(url: str) -> bytes | None:
    """Fetch a file that a migrated site may no longer have."""
    try:
        return fetch(url)
    except HTTPError as exc:
        if exc.code == 404:
            return None
        raise


def gh_environment(settings: Settings, *, write: bool = False) -> dict[str, str]:
    """Use the read-only workflow token for public data. Only mutations need the App."""
    env = dict(settings.process_env)
    env.pop("READER_WRITE_TOKEN", None)
    token = settings.rollout.write_token
    if write:
        if not token:
            raise ValueError("A scoped App token is required for publisher changes")
        env["GH_TOKEN"] = token
    return env


def api(settings: Settings, path: str, method: str = "GET", **data: Any) -> Any:
    command = ["gh", "api", path, "--method", method]
    if data:
        command += ["--input", "-"]
    result = subprocess.run(
        command,
        env=gh_environment(settings, write=method != "GET"),
        input=json.dumps(data) if data else None,
        stdout=subprocess.PIPE,
        text=True,
        check=True,
        timeout=90,
    )
    return json.loads(result.stdout)


def latest() -> str:
    version = json.loads(fetch("https://pypi.org/pypi/furatena/json"))["info"]["version"]
    if not re.fullmatch(VERSION, version):
        raise ValueError("Expected a stable PyPI release")
    return version


def require_latest(version: str) -> None:
    """Wait for older PyPI responses, never wait out a newer release."""
    for attempt in range(20):
        if attempt:
            time.sleep(15)
        current = latest()
        if current == version:
            return
        if tuple(map(int, current.split("."))) > tuple(map(int, version.split("."))):
            raise ValueError("Release superseded during rollout")
    raise ValueError(f"PyPI still reports {current}, expected {version}")


def target(dist: Path | None, github: GitHubActions) -> str:
    """Bind the automatic rollout to the exact wheel accepted by Trusted Publishing."""
    if dist is None:
        version = latest()
        wheel_digest(version)
        return version
    version = tomllib.loads(Path("pyproject.toml").read_text())["project"]["version"]
    if not re.fullmatch(VERSION, version) or github.ref != f"refs/tags/v{version}":
        raise ValueError("Only stable vX.Y.Z release tags may roll out")
    wheel = dist / f"furatena-{version}-py3-none-any.whl"
    require_latest(version)
    if hashlib.sha256(wheel.read_bytes()).hexdigest() != wheel_digest(version):
        raise ValueError(f"PyPI wheel differs from the tested distribution for {version}")
    return version


def guard(name: str, version: str, rollout: LibraryRollout) -> None:
    require_latest(version)
    flags = json.loads(fetch(FLAGS))
    for key in ("enabled", "live"):
        switch = rollout.upgrade_enabled if key == "enabled" else rollout.upgrade_live
        if not switch or flags.get(key) is not True:
            raise ValueError(f"Upgrade switch {key} is off")
        for repo in ("furatena", name):
            if flags.get("repos", {}).get(repo, {}).get(key, True) is not True:
                raise ValueError(f"{repo} has disabled {key}")


def resolve_publisher_lock(version: str, previous: str, *, search_path: str = os.defpath) -> str:
    """Resolve wheel dependencies with deployed versions as preferences.

    Only pass plain pins to uv. Never interpret library-provided options, URLs,
    requirements includes or build scripts on the credentialed runner.
    """
    header = []
    pins = []
    for line in previous.splitlines():
        if not pins and line.startswith("#"):
            header.append(line)
        elif re.fullmatch(
            r"[a-zA-Z0-9][a-zA-Z0-9._-]*==[a-zA-Z0-9][a-zA-Z0-9.!+_-]*"
            r"(?: ; [a-zA-Z0-9_ '<>=!().*-]+)?",
            line,
        ):
            pins.append(line)
        else:
            raise ValueError(f"Unexpected requirement in {LOCK}")
    with tempfile.TemporaryDirectory(prefix="publisher-lock-") as tmp:
        output = Path(tmp) / "publisher.txt"
        output.write_text("\n".join(pins) + "\n", encoding="utf-8")
        subprocess.run(
            [
                "uv",
                "pip",
                "compile",
                "--no-config",
                "--only-binary",
                ":all:",
                "--python-version",
                "3.14",
                "--universal",
                "--no-annotate",
                "--no-header",
                "--quiet",
                "--output-file",
                output.name,
                "-",
            ],
            cwd=tmp,
            env={"PATH": search_path, "HOME": tmp},
            input=f"furatena[woff2]=={version}\n",
            text=True,
            check=True,
            timeout=120,
        )
        resolved = output.read_text(encoding="utf-8").splitlines()
    if resolved.count(f"furatena=={version}") != 1:
        raise ValueError(f"Missing requested Furatena version in {LOCK}")
    return "\n".join([*header, *resolved, ""])


def bump(
    pin: Pin, source: bytes, lock: bytes, version: str, *, search_path: str = os.defpath
) -> dict[str, str]:
    if not re.fullmatch(VERSION, version) or tuple(map(int, version.split("."))) < tuple(
        map(int, pin.version.split("."))
    ):
        raise ValueError("Refusing a downgrade or non-stable release")
    if hashlib.sha256(lock).hexdigest() != pin.lock_sha256:
        raise ValueError("Publisher lock differs from the deployed revision")
    requirement = f"furatena[woff2]=={pin.version}"
    old = f"furatena=={pin.version}"
    if source.decode().strip() != requirement or lock.decode().splitlines().count(old) != 1:
        raise ValueError("Publisher inputs require review")
    if pin.version == version:
        return {}
    return {
        SOURCE: source.decode().replace(requirement, f"furatena[woff2]=={version}"),
        LOCK: resolve_publisher_lock(version, lock.decode(), search_path=search_path),
    }


def open_upgrade(settings: Settings, name: str, pin: Pin, version: str, mode: str) -> str | None:
    repo = f"repos/lbliii/{name}"
    base = api(settings, f"{repo}/commits/main")
    sha = base["sha"]
    raw = f"https://raw.githubusercontent.com/lbliii/{name}/{sha}"
    tree = api(settings, f"{repo}/git/trees/{sha}?recursive=1")
    packs = sorted(
        entry["path"][len(SITE) + 1 :]
        for entry in tree["tree"]
        if entry["type"] == "blob"
        and entry["path"].startswith(f"{SITE}/presentation/")
        and entry["path"].endswith("/presentation-pack.json")
    )
    changes: dict[str, str | None] = dict(
        bump(
            pin,
            fetch(f"{raw}/{SOURCE}"),
            fetch(f"{raw}/{LOCK}"),
            version,
            search_path=settings.process_env.get("PATH", os.defpath),
        )
    )
    # Same candidate the library-site checks build: pin bump plus the target
    # version's configuration migrations, run by this Furatena checkout.
    changes.update(
        migration_changes(
            {
                "docs.yaml": fetch_optional(f"{raw}/site/docs.yaml"),
                "mounts.yaml": fetch_optional(f"{raw}/site/mounts.yaml"),
                **{pack: fetch(f"{raw}/{SITE}/{pack}") for pack in packs},
            }
        )
    )
    step_summary = settings.github.step_summary
    if not changes:
        summary(f"**{name}** already uses Furatena {version} and needs no migration.", step_summary)
        return None
    if mode == "plan":
        summary(
            f"**{name}** would upgrade {pin.version} → {version} and change "
            + ", ".join(sorted(changes))
            + ".",
            step_summary,
        )
        return None
    guard(name, version, settings.rollout)
    branch = f"codex/furatena-{version}"
    title = f"Publish Docs with Furatena {version}"
    refs = api(settings, f"{repo}/git/matching-refs/heads/{branch}")
    existing = next((ref for ref in refs if ref["ref"] == f"refs/heads/{branch}"), None)
    # Construct a tree from the changed files only. Never run code from a library
    # or check it out on the credentialed runner.
    tree = api(
        settings,
        f"{repo}/git/trees",
        "POST",
        base_tree=base["commit"]["tree"]["sha"],
        tree=[
            {"path": path, "mode": "100644", "type": "blob", "content": content}
            if content is not None
            else {"path": path, "mode": "100644", "type": "blob", "sha": None}
            for path, content in sorted(changes.items())
        ],
    )["sha"]
    if existing:
        head = existing["object"]["sha"]
        commit = api(settings, f"{repo}/git/commits/{head}")
        if commit["tree"]["sha"] != tree or [p["sha"] for p in commit["parents"]] != [sha]:
            raise ValueError(f"{branch} changed or main advanced. Review the existing branch.")
    else:
        head = api(
            settings, f"{repo}/git/commits", "POST", message=title, tree=tree, parents=[sha]
        )["sha"]
        api(settings, f"{repo}/git/refs", "POST", ref=f"refs/heads/{branch}", sha=head)
    pulls = api(settings, f"{repo}/pulls?head=lbliii:{branch}&base=main&state=all")
    if pulls:
        pr = pulls[0]
        if (
            pr["state"] != "open"
            or pr["head"]["sha"] != head
            or pr["head"]["repo"]["full_name"] != f"lbliii/{name}"
        ):
            raise ValueError(f"Review the existing {branch} pull request")
    else:
        pr = api(
            settings,
            f"{repo}/pulls",
            "POST",
            title=title,
            head=branch,
            base="main",
            draft=mode == "draft",
            body=(
                f"Update the Docs publisher from {pin.version} to "
                f"[{version}](https://pypi.org/project/furatena/{version}/). "
                "Review any dependency changes in the resolved publisher lock. "
                "Furatena checks the deployed Pages build after merge."
            ),
        )
    summary(f"**{name}** [{title}]({pr['html_url']})", step_summary)
    if mode == "draft":
        return None
    return merge_when_green(settings, name, pr["number"], sha, head, version, set(changes))


def primary_workflow(name: str) -> str:
    return "Tests" if name in {"patitas", "rosettes", "zoomies"} else "CI"


def checks_ready(name: str, checks: list[dict[str, Any]]) -> bool:
    passed = set()
    for check in checks:
        result = check.get("conclusion") or check.get("state")
        if result in ("SKIPPED", "NEUTRAL"):
            continue
        if result in (
            "FAILURE",
            "ERROR",
            "TIMED_OUT",
            "CANCELLED",
            "ACTION_REQUIRED",
            "STARTUP_FAILURE",
            "STALE",
        ):
            raise ValueError(f"{name}: failed check {check.get('name') or check.get('context')}")
        if result != "SUCCESS":
            return False
        passed.add(check.get("workflowName"))
    required = {primary_workflow(name)}
    if name in {"kida", "milo-cli", "patitas", "rosettes"}:
        required.add("Deploy to GitHub Pages")
    return required <= passed


def merge_when_green(
    settings: Settings,
    name: str,
    number: int,
    base: str,
    head: str,
    version: str,
    expected_files: set[str],
) -> str:
    repo = f"lbliii/{name}"
    # Wait for check registration as well as completion, including optional jobs.
    stable = False
    for _ in range(80):
        time.sleep(25)
        pr = json.loads(
            subprocess.check_output(
                [
                    "gh",
                    "pr",
                    "view",
                    str(number),
                    "-R",
                    repo,
                    "--json",
                    "state,isDraft,baseRefName,baseRefOid,headRefOid,mergeStateStatus,reviewDecision,statusCheckRollup,files",
                ],
                env=gh_environment(settings),
                timeout=90,
            )
        )
        if (
            pr["state"] != "OPEN"
            or pr["isDraft"]
            or pr["baseRefName"] != "main"
            or pr["headRefOid"] != head
            or pr["baseRefOid"] != base
            or {file["path"] for file in pr["files"]} != expected_files
            or any(
                (file["additions"], file["deletions"]) != (1, 1)
                for file in pr["files"]
                if file["path"] in {SOURCE, LOCK}
            )
        ):
            raise ValueError(f"{name}: pull request changed during validation")
        ready = (
            checks_ready(name, pr["statusCheckRollup"])
            and pr["mergeStateStatus"] == "CLEAN"
            and pr["reviewDecision"] in ("", None, "APPROVED")
        )
        if ready and stable:
            guard(name, version, settings.rollout)
            result = api(
                settings,
                f"repos/{repo}/pulls/{number}/merge",
                "PUT",
                sha=head,
                merge_method="squash",
            )
            if not result["merged"]:
                raise ValueError(f"{name}: merge rejected")
            return result["sha"]
        stable = ready
    raise TimeoutError(f"{name}: checks or required reviews pending")


def deployed(settings: Settings, name: str, revision: str, wait: bool) -> dict[str, Any]:
    repo = f"repos/lbliii/{name}"
    for attempt in range(55 if wait else 1):
        if attempt:
            time.sleep(20)
        runs = api(settings, f"{repo}/actions/runs?head_sha={revision}&branch=main&per_page=100")[
            "workflow_runs"
        ]
        pushes = [
            r
            for r in runs
            if r["head_sha"] == revision
            and r["event"] in ("push", "workflow_dispatch")
            and r["head_branch"] == "main"
        ]
        if any(r["conclusion"] not in (None, "success", "skipped", "neutral") for r in pushes):
            raise ValueError(f"{name}: post-merge CI failed")
        pages = next(
            (
                r
                for r in pushes
                if r["path"] == ".github/workflows/pages.yml" and r["conclusion"] == "success"
            ),
            None,
        )
        ci = any(
            r["name"] == primary_workflow(name) and r["conclusion"] == "success" for r in pushes
        )
        if pages and ci and all(r["status"] == "completed" for r in pushes):
            return pages
    raise TimeoutError(f"{name}: missing main CI or Pages success for {revision}")


def evidence(
    settings: Settings,
    name: str,
    version: str,
    revision: str,
    out: Path,
    wait: bool,
    *,
    now: dt.datetime | None = None,
) -> None:
    run = deployed(settings, name, revision, wait)
    # The filtered successful-runs list can lag behind the exact main run.
    # Only retry older pins. A different revision of the same or newer version
    # cannot supply evidence for the requested deployment.
    seed = load()
    for attempt in range(10 if wait else 1):
        if attempt:
            time.sleep(15)
        current, previous = resolve_site(name, seed)
        if (current.revision, current.version) == (revision, version):
            break
        if tuple(map(int, current.version.split("."))) >= tuple(map(int, version.split("."))):
            raise ValueError(f"{name}: regression baseline does not match deployment")
    else:
        raise TimeoutError(f"{name}: still seeing {current.version} after {version} deployed")
    summary(
        f"**{name}** [{previous.version} → {current.version}]({run['html_url']})",
        settings.github.step_summary,
    )
    repo = f"repos/lbliii/{name}"
    out.mkdir(parents=True, exist_ok=True)
    report = {
        "library": name,
        **current._asdict(),
        "previous": previous._asdict(),
        "run": run["html_url"],
    }
    age = (now or dt.datetime.now(dt.UTC)) - dt.datetime.fromisoformat(run["updated_at"])
    if settings.github.scheduled and age > ARTIFACT_AUDIT_WINDOW:
        # The default Pages artifact expires after one day. Scheduled checks
        # audit older publisher pins without claiming a new browser result.
        report["baseline_only"] = True
    else:
        report["artifact"] = download(settings, repo, run["id"], out)
    (out / "deployment.json").write_text(json.dumps(report, indent=2) + "\n")


def download(settings: Settings, repo: str, run_id: int, out: Path) -> str:
    artifacts = api(settings, f"{repo}/actions/runs/{run_id}/artifacts")["artifacts"]
    matches = [a for a in artifacts if a["name"] == "github-pages" and not a["expired"]]
    if len(matches) != 1:
        raise ValueError(
            f"{repo}: expected one active Pages artifact. Rerun Pages before retrying."
        )
    artifact = matches[0]
    path = out / "pages.zip"
    with path.open("wb") as stream:
        subprocess.run(
            ["gh", "api", f"{repo}/actions/artifacts/{artifact['id']}/zip"],
            env=gh_environment(settings),
            stdout=stream,
            check=True,
            timeout=180,
        )
    with path.open("rb") as file:
        digest = "sha256:" + hashlib.file_digest(file, "sha256").hexdigest()
    if digest != artifact["digest"]:
        raise ValueError(f"{repo}: corrupt Pages artifact")
    return digest


def operation(event: str, dispatch: str, configured: str) -> str:
    if event == "schedule":
        return "verify"
    if event == "workflow_dispatch" and dispatch in ("plan", "verify"):
        return dispatch
    if event != "release" and not (event == "workflow_dispatch" and dispatch == "rollout"):
        raise ValueError("Unexpected rollout trigger")
    if configured not in ("merge", "draft", "plan"):
        raise ValueError("Unknown READER_ROLLOUT_MODE")
    return configured


def main(settings: Settings | None = None) -> None:
    settings = settings or Settings.load()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["prepare", "draft", "merge", "plan", "verify"])
    parser.add_argument("--library", choices=LIBRARIES)
    parser.add_argument("--version")
    parser.add_argument("--out", type=Path, default=Path("reader-proof"))
    args = parser.parse_args()
    if args.mode == "prepare":
        event = settings.github.event_name
        if event is None:
            raise ValueError("The rollout must run inside GitHub Actions")
        mode = operation(event, settings.rollout.operation, settings.rollout.mode)
        version = target(Path("dist") if event == "release" else None, settings.github)
        summary(f"Published Furatena **{version}**", settings.github.step_summary)
        if settings.github.output is None:
            raise ValueError("GITHUB_OUTPUT is required to publish the rollout plan")
        with settings.github.output.open("a") as stream:
            print(f"mode={mode}", file=stream)
            print(f"version={version}", file=stream)
            print("libraries=" + json.dumps(LIBRARIES), file=stream)
        return
    if not args.library or not re.fullmatch(VERSION, args.version or ""):
        parser.error("A library and stable version are required")
    name = args.library
    pin, _ = resolve_site(name, load())
    if args.mode == "verify" and pin.version != args.version:
        raise ValueError(f"{name} still serves {pin.version}, expected {args.version}")
    revision = pin.revision
    if args.mode != "verify":
        merged = open_upgrade(settings, name, pin, args.version, args.mode)
        if args.mode == "plan" or (args.mode == "draft" and pin.version != args.version):
            return
        if merged:
            revision = merged
    evidence(settings, name, args.version, revision, args.out, revision != pin.revision)


if __name__ == "__main__":
    main()
