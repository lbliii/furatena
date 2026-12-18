"""Publish the content starter's rollout candidate branches for the image checks.

The image checks clone the starter over HTTPS from GitHub, so they cannot see a
candidate built only on the runner. This command builds the same rollout
candidate the library rollout commits, the starter ref plus the target version's
configuration migrations, and pushes it to a stable rollout-named branch in the
starter repository. It never opens or merges a pull request.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from furatena.catalog.migrate.config import MIGRATIONS
from scripts.rollout_candidate import migrate_site

STARTER = "https://github.com/lbliii/furatena-content-starter.git"
APP = "app"


def target_version() -> str:
    """The version whose migrations the candidate carries."""
    return max((m.version for m in MIGRATIONS), key=lambda v: tuple(map(int, v.split("."))))


def candidate_branch(source_ref: str, version: str, default_ref: str = "main") -> str:
    """Rollout branch name, the same codex/furatena-<version> the upgrade PR uses."""
    base = f"codex/furatena-{version}"
    return base if source_ref == default_ref else f"{base}-{source_ref}"


def git(*args: str, cwd: Path) -> str:
    return subprocess.check_output(["git", *args], cwd=cwd, text=True).strip()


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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-ref", action="append", default=None)
    parser.add_argument("--push", action="store_true", help="Push the candidate branches")
    parser.add_argument("--repository", default=STARTER)
    args = parser.parse_args()
    refs = args.source_ref or ["main", "conformance-v2"]
    version = target_version()
    with tempfile.TemporaryDirectory(prefix="starter-candidate-") as tmp:
        repo = Path(tmp) / "starter"
        subprocess.run(["git", "clone", "--quiet", args.repository, str(repo)], check=True)
        for ref in refs:
            branch = candidate_branch(ref, version)
            changed = build(repo, ref, branch)
            print(f"{ref} -> {branch} ({'migrated' if changed else 'already migrated'})")
            if args.push:
                git("push", "--force-with-lease", "origin", f"{branch}:{branch}", cwd=repo)


if __name__ == "__main__":
    main()
