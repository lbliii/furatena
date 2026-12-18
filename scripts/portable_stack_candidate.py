"""Run the pinned portable-stack export check against rollout candidates.

The cross-repository export check lives in the pinned Patitas checkout and builds
each peer's documentation site with the candidate Furatena. Before those builds,
this driver applies the candidate's configuration migrations to every peer site,
which is the same rollout candidate the library checks and the library rollout use.
The pinned script itself is not modified in Patitas; the driver inserts the
migration step into a temporary copy.
"""

from __future__ import annotations

import argparse
import runpy
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ANCHOR = "        check(workspace, folder)\n"

INJECT = """        sys.path.insert(0, "{scripts}")
        from rollout_candidate import migrate_site

        candidate_python = provider / ".venv/bin/python"
        peers = {{name: workspace / name for name in revisions()}}
        peers["patitas"] = ROOT
        for peer, repo in sorted(peers.items()):
            if peer in {{"furatena", "plume"}}:
                continue
            app = repo / "site"
            if not (app / "docs.yaml").is_file():
                continue
            migrate_site(candidate_python, app)
            subprocess.run(["git", "-C", repo, "add", "-A", "site"], check=True)
            if subprocess.check_output(["git", "-C", repo, "status", "--porcelain"]):
                subprocess.run(
                    [
                        "git", "-C", repo,
                        "-c", "user.name=furatena", "-c", "user.email=furatena@localhost",
                        "commit", "--quiet", "--no-gpg-sign", "-m", "Rollout candidate migration",
                    ],
                    check=True,
                )
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("script", type=Path, help="Pinned Patitas check_stack_exports.py")
    parser.add_argument("--furatena", type=Path, required=True)
    args = parser.parse_args()
    source = args.script.read_text(encoding="utf-8")
    if source.count(ANCHOR) != 1:
        raise SystemExit("pinned portable-stack check changed; update the candidate driver anchor")
    source = source.replace(ANCHOR, INJECT.format(scripts=HERE) + ANCHOR, 1)
    # Keep the copy beside the pinned script so its ROOT and pin paths resolve.
    patched = args.script.resolve().with_name(".check_stack_exports_candidate.py")
    patched.write_text(source, encoding="utf-8")
    try:
        _run(patched, args)
    finally:
        patched.unlink(missing_ok=True)


def _run(patched: Path, args: argparse.Namespace) -> None:
    sys.argv = [str(args.script), "--furatena", str(args.furatena.resolve())]
    sys.path.insert(0, str(args.script.resolve().parent))
    runpy.run_path(str(patched), run_name="__main__")


if __name__ == "__main__":
    main()
