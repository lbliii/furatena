#!/usr/bin/env python3
"""Single-path release train for Furatena: fragments -> release PR -> tag -> PyPI."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEMVER_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
TAG_RE = re.compile(r"^v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
FRAGMENT_TYPES = frozenset({"added", "changed", "deprecated", "removed", "fixed", "security"})
FRAGMENT_IGNORE = frozenset({"README.md", "TEMPLATE.md", ".gitkeep"})
SUPPORT_POLICY_PATH = Path("docs/support-policy.json")
RELEASE_REPOSITORY = "lbliii/furatena"


class ReleaseError(RuntimeError):
    """Raised when a release preflight check or step fails."""


@dataclass(frozen=True, slots=True)
class VersionLocations:
    pyproject: str
    package: str
    openapi: str
    uv_lock: str

    def mismatched(self) -> dict[str, str]:
        values = {
            "pyproject.toml": self.pyproject,
            "furatena.__version__": self.package,
            "app/reference-data/openapi.json": self.openapi,
            "uv.lock": self.uv_lock,
        }
        if len(set(values.values())) <= 1:
            return {}
        return values


def parse_semver(value: str) -> tuple[int, int, int]:
    match = SEMVER_RE.fullmatch(value.strip())
    if match is None:
        raise ReleaseError(
            f"version must be strict MAJOR.MINOR.PATCH (for example 0.8.0), got {value!r}"
        )
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def parse_tag(tag: str) -> str:
    match = TAG_RE.fullmatch(tag.strip())
    if match is None:
        raise ReleaseError(f"release tag must be exact vMAJOR.MINOR.PATCH, got {tag!r}")
    return tag.strip()[1:]


def read_pyproject_version(root: Path = ROOT) -> str:
    with (root / "pyproject.toml").open("rb") as handle:
        return str(tomllib.load(handle)["project"]["version"])


def read_openapi_version(root: Path = ROOT) -> str:
    data = json.loads((root / "app" / "reference-data" / "openapi.json").read_text("utf-8"))
    info = data.get("info")
    if not isinstance(info, dict) or not isinstance(info.get("version"), str):
        raise ReleaseError("app/reference-data/openapi.json is missing info.version")
    return info["version"]


def read_uv_lock_version(root: Path = ROOT) -> str:
    with (root / "uv.lock").open("rb") as handle:
        data = tomllib.load(handle)
    for package in data.get("package", ()):
        if isinstance(package, dict) and package.get("name") == "furatena":
            return str(package["version"])
    raise ReleaseError("uv.lock has no package entry for furatena")


def read_package_version(root: Path = ROOT) -> str:
    # furatena.__version__ is resolved from pyproject.toml when the package is
    # imported. Read it in a fresh interpreter so a release process that imported
    # furatena before bumping the version does not compare against the stale value.
    if root.resolve() == ROOT.resolve():
        env = dict(os.environ)
        env["PYTHONPATH"] = str(root / "src")
        result = subprocess.run(
            [sys.executable, "-c", "import furatena; print(furatena.__version__)"],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise ReleaseError(f"could not read furatena.__version__: {result.stderr.strip()}")
        return result.stdout.strip()
    init_path = root / "src" / "furatena" / "__init__.py"
    if init_path.is_file():
        text = init_path.read_text("utf-8")
        literal = re.search(r'^__version__\s*=\s*["\']([^"\']+)["\']', text, re.MULTILINE)
        if literal is not None:
            return literal.group(1)
    return read_pyproject_version(root)


def read_version_locations(root: Path = ROOT) -> VersionLocations:
    return VersionLocations(
        pyproject=read_pyproject_version(root),
        package=read_package_version(root),
        openapi=read_openapi_version(root),
        uv_lock=read_uv_lock_version(root),
    )


def release_line(version: str) -> str:
    major, minor, _ = parse_semver(version)
    return f"{major}.{minor}"


def read_support_policy(root: Path) -> dict[str, object]:
    try:
        policy = json.loads((root / SUPPORT_POLICY_PATH).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ReleaseError(f"could not read {SUPPORT_POLICY_PATH}: {exc}") from exc
    if not isinstance(policy, dict) or not isinstance(policy.get("release_line"), str):
        raise ReleaseError(f"{SUPPORT_POLICY_PATH} must contain a string release_line")
    return policy


def sync_support_policy(root: Path, version: str) -> None:
    policy = read_support_policy(root)
    expected = release_line(version)
    if policy["release_line"] != expected:
        policy["release_line"] = expected
        updated = json.dumps(policy, ensure_ascii=False, indent=2) + "\n"
        (root / SUPPORT_POLICY_PATH).write_text(updated, encoding="utf-8")


def check_versions(*, root: Path = ROOT, tag: str | None = None) -> str:
    locations = read_version_locations(root)
    mismatched = locations.mismatched()
    if mismatched:
        details = ", ".join(f"{name}={val!r}" for name, val in mismatched.items())
        raise ReleaseError(f"version mismatch across declared locations: {details}")
    version = locations.pyproject
    expected_line = release_line(version)
    actual_line = read_support_policy(root)["release_line"]
    if actual_line != expected_line:
        raise ReleaseError(
            f"{SUPPORT_POLICY_PATH} release_line is {actual_line!r}; "
            f"expected {expected_line!r} for Furatena {version}"
        )
    if tag is not None:
        tag_version = parse_tag(tag)
        if tag_version != version:
            raise ReleaseError(f"release tag {tag!r} does not match declared version {version!r}")
    return version


def pending_fragments(root: Path = ROOT) -> list[Path]:
    directory = root / "changelog.d"
    if not directory.is_dir():
        return []
    found: list[Path] = []
    for entry in sorted(directory.iterdir()):
        if not entry.is_file() or entry.name in FRAGMENT_IGNORE or entry.name.startswith("."):
            continue
        parts = entry.name.split(".")
        if len(parts) >= 3 and parts[-1] == "md" and parts[-2] in FRAGMENT_TYPES:
            found.append(entry)
    return found


def bundled_pack_manifests(root: Path = ROOT) -> list[Path]:
    """Every presentation pack shipped with Furatena: packaged themes and app packs."""
    manifests: list[Path] = []
    for base in (root / "src" / "furatena" / "themes", root / "app" / "presentation"):
        if base.is_dir():
            manifests.extend(sorted(base.rglob("presentation-pack.json")))
    return manifests


def widen_bundled_pack_bounds(version: str, root: Path = ROOT) -> list[Path]:
    """Rewrite bundled pack runtime bounds so every one admits the release version."""
    sys.path.insert(0, str(root / "src"))
    try:
        from furatena.catalog.runtime_bounds import widen_manifest
    finally:
        sys.path.remove(str(root / "src"))
    changed: list[Path] = []
    for manifest in bundled_pack_manifests(root):
        try:
            text = manifest.read_text(encoding="utf-8")
            updated = widen_manifest(text, version)
        except (OSError, ValueError) as exc:
            raise ReleaseError(f"{manifest.relative_to(root)}: {exc}") from exc
        if updated != text:
            manifest.write_text(updated, encoding="utf-8")
            changed.append(manifest)
    check_bundled_pack_bounds(version, root)
    return changed


def check_bundled_pack_bounds(version: str, root: Path = ROOT) -> None:
    from furatena.catalog.runtime_bounds import admits, manifest_runtime

    rejecting: list[str] = []
    manifests = bundled_pack_manifests(root)
    if not manifests:
        raise ReleaseError("no bundled presentation pack manifests found")
    for manifest in manifests:
        relative = manifest.relative_to(root).as_posix()
        try:
            runtime = manifest_runtime(manifest)
            if any(clause != clause.strip() for clause in runtime.split(",")) or not admits(
                version, runtime
            ):
                rejecting.append(f"{relative} ({runtime})")
        except (OSError, ValueError) as exc:
            rejecting.append(f"{relative} ({exc})")
    if rejecting:
        raise ReleaseError(
            f"bundled presentation packs reject Furatena {version}: " + "; ".join(rejecting)
        )


def stage_release_metadata(root: Path, version: str) -> None:
    """Apply the same candidate metadata for release PRs and disposable rehearsals."""
    bump_pyproject_version(root, version)
    sync_support_policy(root, version)
    widen_bundled_pack_bounds(version, root)
    if pending_fragments(root):
        _run(
            ["uv", "run", "towncrier", "build", "--yes", "--version", version],
            cwd=root,
            capture=False,
        )
        extract_changelog_section(root, version)
    _run(
        ["uv", "run", "python", "scripts/generate_furatena_openapi.py", "--write"],
        cwd=root,
        capture=False,
    )
    _run(["uv", "lock"], cwd=root, capture=False)
    check_release_preflight(root=root)


def check_release_preflight(*, root: Path = ROOT, tag: str | None = None) -> str:
    version = check_versions(root=root, tag=tag)
    check_bundled_pack_bounds(version, root)
    return version


def stage_rehearsal(*, root: Path = ROOT, version: str | None = None) -> str:
    """Stage a newer version in a clean detached checkout; never push, tag or publish."""
    if _git_output(["status", "--porcelain"], cwd=root):
        raise ReleaseError("release rehearsal requires a clean disposable checkout")
    if _git_output(["rev-parse", "--abbrev-ref", "HEAD"], cwd=root) != "HEAD":
        raise ReleaseError("detach HEAD in a disposable checkout before staging a rehearsal")
    current = check_release_preflight(root=root)
    major, minor, _ = parse_semver(current)
    target = version if version is not None else f"{major}.{minor + 1}.0"
    if parse_semver(target) <= parse_semver(current):
        raise ReleaseError(f"rehearsal version {target} must be newer than {current}")
    stage_release_metadata(root, target)
    return target


def bump_pyproject_version(root: Path, new_version: str) -> None:
    path = root / "pyproject.toml"
    text = path.read_text("utf-8")
    updated, count = re.subn(
        r'(?m)^(version\s*=\s*")[^"]+(")',
        rf"\g<1>{new_version}\g<2>",
        text,
        count=1,
    )
    if count != 1:
        raise ReleaseError(f"could not update [project].version in {path}")
    path.write_text(updated, encoding="utf-8")


def extract_changelog_section(root: Path, version: str) -> str:
    changelog = (root / "CHANGELOG.md").read_text("utf-8")
    heading_prefix = f"## [{version}]"
    lines = changelog.splitlines()
    collecting = False
    collected: list[str] = []
    for line in lines:
        if line.startswith(heading_prefix):
            collecting = True
            continue
        if collecting and line.startswith("## ["):
            break
        if collecting:
            collected.append(line)
    notes = "\n".join(collected).strip()
    if not collecting or not notes:
        raise ReleaseError(f"CHANGELOG.md has no populated {heading_prefix} section")
    return notes + "\n"


def latest_semver_tag(tags: list[str]) -> str | None:
    parsed: list[tuple[tuple[int, int, int], str]] = []
    for tag in tags:
        match = TAG_RE.fullmatch(tag.strip())
        if match is not None:
            ver = tag.strip()[1:]
            parsed.append((parse_semver(ver), tag.strip()))
    if not parsed:
        return None
    parsed.sort(key=lambda item: item[0])
    return parsed[-1][1]


def _run(
    cmd: list[str],
    *,
    cwd: Path,
    capture: bool = True,
    input_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        cmd,
        cwd=cwd,
        input=input_text,
        capture_output=capture,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        raise ReleaseError(f"command failed ({result.returncode}): {' '.join(cmd)}\n{detail}")
    return result


def _git_output(cmd: list[str], *, cwd: Path) -> str:
    return _run(["git", *cmd], cwd=cwd).stdout.strip()


def _ensure_clean_current_main(*, root: Path, skip_fetch: bool = False) -> str:
    status = _git_output(["status", "--porcelain"], cwd=root)
    if status:
        raise ReleaseError("working tree is not clean; commit or stash changes first")
    if not skip_fetch:
        _run(["git", "fetch", "origin", "main", "--tags"], cwd=root)
    head = _git_output(["rev-parse", "HEAD"], cwd=root)
    origin_main = _git_output(["rev-parse", "origin/main"], cwd=root)
    if head != origin_main:
        raise ReleaseError(
            f"HEAD ({head[:12]}) must match origin/main ({origin_main[:12]}) before releasing"
        )
    return head


def _list_git_tags(root: Path) -> list[str]:
    out = _git_output(["tag", "--list", "v*"], cwd=root)
    return [line for line in out.splitlines() if line.strip()]


def _remote_tag_exists(root: Path, tag: str) -> bool:
    out = _git_output(["ls-remote", "--tags", "origin", f"refs/tags/{tag}"], cwd=root)
    return bool(out.strip())


def prepare(
    *,
    version: str,
    dry_run: bool = False,
    open_pr: bool = True,
    root: Path = ROOT,
    skip_fetch: bool = False,
) -> list[str]:
    target_tuple = parse_semver(version)
    current_version = check_versions(root=root)
    current_tuple = parse_semver(current_version)
    if target_tuple <= current_tuple:
        raise ReleaseError(
            f"target version {version} must be greater than current version {current_version}"
        )

    _ensure_clean_current_main(root=root, skip_fetch=skip_fetch)

    tags = _list_git_tags(root)
    latest = latest_semver_tag(tags)
    if latest is not None and target_tuple <= parse_semver(latest[1:]):
        raise ReleaseError(f"target version {version} must be greater than latest tag {latest}")
    tag = f"v{version}"
    if tag in tags or (not skip_fetch and _remote_tag_exists(root, tag)):
        raise ReleaseError(f"tag {tag} already exists; never reuse or move a release tag")

    fragments = pending_fragments(root)
    if not fragments:
        raise ReleaseError(
            "no pending changelog fragments found in changelog.d/; add at least one fragment first"
        )

    branch = f"release/{version}"
    plan = [
        f"Create branch {branch} from origin/main",
        f"Update pyproject.toml [project].version: {current_version} -> {version}",
        f"Align {SUPPORT_POLICY_PATH} release_line: "
        f"{release_line(current_version)} -> {release_line(version)}",
        "Widen bundled presentation pack runtime bounds to include the new version",
        f"Assemble {len(fragments)} changelog fragment(s) into CHANGELOG.md with Towncrier: "
        + ", ".join(p.name for p in fragments),
        "Regenerate app/reference-data/openapi.json (uv run python scripts/generate_furatena_openapi.py --write)",
        "Refresh uv.lock (uv lock)",
        f"Verify all version locations match {version} and CHANGELOG.md has ## [{version}]",
        f"Commit release changes and push {branch} to origin",
    ]
    if open_pr:
        plan.append(f"Open release pull request for {branch} -> main via gh pr create")

    if dry_run:
        print(f"Dry run for Furatena {version} (no files modified):")
        for idx, step in enumerate(plan, start=1):
            print(f"  {idx}. {step}")
        return plan

    _run(["git", "checkout", "-b", branch], cwd=root)
    stage_release_metadata(root, version)
    notes = extract_changelog_section(root, version)

    _run(
        [
            "git",
            "add",
            "pyproject.toml",
            "CHANGELOG.md",
            "changelog.d",
            "app/reference-data/openapi.json",
            "uv.lock",
            SUPPORT_POLICY_PATH.as_posix(),
            *(manifest.relative_to(root).as_posix() for manifest in bundled_pack_manifests(root)),
        ],
        cwd=root,
    )
    _run(["git", "commit", "-m", f"Release {version}"], cwd=root)
    _run(["git", "push", "-u", "origin", branch], cwd=root, capture=False)

    if open_pr:
        pr_body = (
            f"Automated release preparation for Furatena **{version}**.\n\n"
            f"## Release notes\n\n{notes}\n"
            f"## Next step after merge\n\n"
            f"Wait for a successful exact-main Python qualification run, then run "
            f"make release-publish from clean main to tag v{version} and trigger "
            f"python-publish.yml (PyPI Trusted Publishing + 3.14t install verification).\n"
        )
        pr_res = _run(
            [
                "gh",
                "pr",
                "create",
                "--base",
                "main",
                "--head",
                branch,
                "--title",
                f"Release {version}",
                "--body",
                pr_body,
            ],
            cwd=root,
        )
        print(pr_res.stdout.strip())
    return plan


def publish(
    *,
    dry_run: bool = False,
    root: Path = ROOT,
    skip_fetch: bool = False,
) -> list[str]:
    version = check_versions(root=root)
    tag = f"v{version}"
    head = _ensure_clean_current_main(root=root, skip_fetch=skip_fetch)
    notes = extract_changelog_section(root, version)

    local_tags = _list_git_tags(root)
    if tag in local_tags:
        raise ReleaseError(f"local tag {tag} already exists; refusing to move an existing tag")
    if not skip_fetch and _remote_tag_exists(root, tag):
        raise ReleaseError(f"remote tag {tag} already exists; refusing to move an existing tag")

    if not dry_run:
        existing = subprocess.run(
            ["gh", "release", "view", tag],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
        if existing.returncode == 0:
            raise ReleaseError(f"GitHub release {tag} already exists")

    plan = [
        f"Require retained qualified distributions from exact main {head[:12]}",
        f"Create annotated tag {tag} at merged main commit {head[:12]}",
        f"Push tag {tag} to origin",
        f"Create GitHub release {tag} (title: furatena {version}) from CHANGELOG.md",
        "Trigger python-publish.yml -> release-gate -> release-qualified-dist -> pypi-publish -> verify-pypi (3.14t) -> reader-rollout",
    ]
    if dry_run:
        print(f"Dry run for publishing Furatena {version} ({tag}):")
        for idx, step in enumerate(plan, start=1):
            print(f"  {idx}. {step}")
        return plan

    check_bundled_pack_bounds(version, root)
    _run(
        [
            sys.executable,
            "scripts/qualified_python_dist.py",
            "locate",
            "--repo",
            RELEASE_REPOSITORY,
            "--commit",
            head,
        ],
        cwd=root,
        capture=False,
    )
    _run(["git", "tag", "-a", tag, "-m", f"Furatena {version}", head], cwd=root)
    _run(["git", "push", "origin", tag], cwd=root, capture=False)
    _run(
        [
            "gh",
            "release",
            "create",
            tag,
            "--verify-tag",
            "--target",
            "main",
            "--title",
            f"furatena {version}",
            "-F",
            "-",
        ],
        cwd=root,
        input_text=notes,
        capture=False,
    )
    print(f"Created GitHub release {tag}; python-publish.yml will publish and verify on PyPI.")
    return plan


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    check_cmd = subparsers.add_parser("check", help="Verify all declared version locations match")
    check_cmd.add_argument("--tag", default=None, help="Optional vX.Y.Z tag to verify against")

    prep_cmd = subparsers.add_parser(
        "prepare",
        help="Bump version, assemble changelog, refresh OpenAPI/lockfile, and open release PR",
    )
    prep_cmd.add_argument("--version", required=True, help="Target MAJOR.MINOR.PATCH version")
    prep_cmd.add_argument("--dry-run", action="store_true", help="Show steps without writing")
    prep_cmd.add_argument("--no-pr", action="store_true", help="Push branch without opening a PR")

    stage_cmd = subparsers.add_parser(
        "stage-rehearsal", help="Stage a next-version candidate in a disposable detached checkout"
    )
    stage_cmd.add_argument("--version", default=None, help="Defaults to the next minor version")

    pub_cmd = subparsers.add_parser(
        "publish",
        help="Tag merged main commit and create GitHub Release to trigger PyPI Trusted Publishing",
    )
    pub_cmd.add_argument("--dry-run", action="store_true", help="Show steps without tagging")

    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            version = check_release_preflight(tag=args.tag)
            print(
                f"version {version} matches pyproject.toml, furatena.__version__, "
                f"openapi.json, uv.lock, and {SUPPORT_POLICY_PATH} release_line; bundled packs admit it"
            )
        elif args.command == "prepare":
            prepare(version=args.version, dry_run=args.dry_run, open_pr=not args.no_pr)
        elif args.command == "stage-rehearsal":
            print(f"Staged a local rehearsal of Furatena {stage_rehearsal(version=args.version)}")
        elif args.command == "publish":
            publish(dry_run=args.dry_run)
    except ReleaseError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
