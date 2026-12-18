"""Publish the content starter's rollout candidate branches for the image checks.

The image checks clone the starter over HTTPS from GitHub, so they cannot see a
candidate built only on the runner. A candidate is the starter ref plus the
target version's configuration migrations, produced by the same migration code
the library rollout commits. It is pushed to a stable rollout-named branch in
the starter repository, the same `codex/furatena-<version>` name the library
upgrade branches use. This never opens or merges a pull request, and never
rewrites a candidate branch that already exists with different content.
"""

from __future__ import annotations

import argparse
import base64
import os
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from furatena.catalog.migrate.config import MIGRATIONS
from scripts.rollout_candidate import migrate_site

ROOT = Path(__file__).resolve().parents[1]

STARTER = "https://github.com/lbliii/furatena-content-starter.git"
APP = "app"
# The starter refs the image checks read: main for diagnostics, and both
# generations for the managed-content lifecycle, which needs two distinct refs.
SOURCE_REFS = ("main", "conformance-v2")


def _parts(version: str) -> tuple[int, ...]:
    return tuple(map(int, version.split(".")))


def target_version(root: Path = ROOT) -> str:
    """The version whose upgrade branch the candidates accompany.

    Before the release commit bumps the package version, that is the version of
    the newest configuration migration when it is newer than the package. Once
    the package is bumped, it is the package version, which is the version the
    rollout upgrades the libraries to.
    """
    package = tomllib.loads((root / "pyproject.toml").read_text())["project"]["version"]
    newest = max((m.version for m in MIGRATIONS), key=_parts, default=package)
    return newest if _parts(newest) > _parts(package) else package


def candidate_branch(source_ref: str, version: str, default_ref: str = "main") -> str:
    """Rollout branch name, the same codex/furatena-<version> the upgrade PR uses."""
    base = f"codex/furatena-{version}"
    return base if source_ref == default_ref else f"{base}-{source_ref}"


def git(*args: str, cwd: Path, env: dict[str, str] | None = None) -> str:
    return subprocess.check_output(["git", *args], cwd=cwd, env=env, text=True).strip()


def build(repo: Path, source_ref: str, branch: str) -> bool:
    git("fetch", "--quiet", "origin", source_ref, cwd=repo)
    git("checkout", "--quiet", "-B", branch, "FETCH_HEAD", cwd=repo)
    migrate_site(sys.executable, repo / APP)
    if not git("status", "--porcelain", cwd=repo):
        return False
    git("add", "-A", cwd=repo)
    git(
        "commit",
        "--quiet",
        "-m",
        "Rollout candidate: apply Furatena configuration migrations",
        cwd=repo,
    )
    return True


def push(repo: Path, branch: str) -> str:
    """Create the remote candidate branch, or keep it when it already matches."""
    local = git("rev-parse", f"{branch}^{{tree}}", cwd=repo)
    remote = git("ls-remote", "origin", f"refs/heads/{branch}", cwd=repo)
    if remote:
        git("fetch", "--quiet", "origin", branch, cwd=repo)
        if git("rev-parse", "FETCH_HEAD^{tree}", cwd=repo) == local:
            return "unchanged"
        raise SystemExit(f"{branch} already exists with different content. Review it.")
    env = dict(os.environ)
    token = env.get("READER_WRITE_TOKEN")
    if token:
        # Pass the scoped token through the environment, never on the command line.
        env.update(
            GIT_CONFIG_COUNT="1",
            GIT_CONFIG_KEY_0="http.https://github.com/.extraheader",
            GIT_CONFIG_VALUE_0="AUTHORIZATION: basic "
            + base64.b64encode(f"x-access-token:{token}".encode()).decode(),
        )
    git("push", "origin", f"{branch}:refs/heads/{branch}", cwd=repo, env=env)
    return "pushed"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-ref", action="append", default=None)
    parser.add_argument("--version", default=None)
    parser.add_argument("--push", action="store_true", help="Push the candidate branches")
    parser.add_argument(
        "--print-refs",
        action="store_true",
        help="Print the candidate refs for the image checks as GitHub outputs",
    )
    parser.add_argument("--repository", default=STARTER)
    args = parser.parse_args()
    version = args.version or target_version()
    refs = args.source_ref or list(SOURCE_REFS)
    if args.print_refs:
        main_branch = candidate_branch("main", version)
        print(f"diagnostic={main_branch}")
        print(f"first={main_branch}")
        print(f"second={candidate_branch('conformance-v2', version)}")
        return
    with tempfile.TemporaryDirectory(prefix="starter-candidate-") as tmp:
        repo = Path(tmp) / "starter"
        subprocess.run(["git", "clone", "--quiet", args.repository, str(repo)], check=True)
        git("config", "user.name", "furatena-rollout", cwd=repo)
        git("config", "user.email", "furatena-rollout@users.noreply.github.com", cwd=repo)
        for ref in refs:
            branch = candidate_branch(ref, version)
            changed = build(repo, ref, branch)
            state = push(repo, branch) if args.push else "not pushed"
            print(f"{ref} -> {branch} ({'migrated' if changed else 'already migrated'}, {state})")


if __name__ == "__main__":
    main()
