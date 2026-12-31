# PyPI publishing

Furatena publishes the open-source `furatena` package to PyPI with **Trusted
Publishing** (OIDC). No long-lived PyPI API token is stored in the repository.
`python-qualify.yml` builds once on the merged `main` commit, tests those bytes,
and retains them without publication authority. After the GitHub Release is
published, `python-publish.yml` selects the exact commit's qualified bytes →
OIDC publish → Python 3.14t PyPI install verification → library rollout.

`pyproject.toml` `[project].version` is the single source of truth for the
version. `furatena.__version__` derives from it automatically, and
`scripts/release.py` updates `app/reference-data/openapi.json`, `uv.lock`,
and the `MAJOR.MINOR` release line in `docs/support-policy.json`. The release
gate checks their alignment before publishing.

## One-time setup (before first release)

1. **Make the GitHub repository public** (`lbliii/furatena`). Trusted Publishing
   and public install docs assume a public source repository.
2. Create a GitHub Environment named **`pypi`**
   (Settings → Environments → New environment) restricted to `v*.*.*` tags.
3. On [PyPI Trusted Publishers](https://pypi.org/manage/account/publishing/),
   register a pending publisher (or project publisher after the first upload)
   with these exact values:

   | Field | Value |
   | --- | --- |
   | PyPI project name | `furatena` |
   | Owner | `lbliii` |
   | Repository | `furatena` |
   | Workflow name | `python-publish.yml` |
   | Environment name | `pypi` |

## Release train (every release)

Start from clean, up-to-date `main` with at least one pending fragment in
`changelog.d/`:

1. Preview every step without modifying files:

   ```bash
   make release-dry-run VERSION=x.y.z
   ```

2. Cut the release pull request:

   ```bash
   make release VERSION=x.y.z
   ```

   This verifies clean `main`, checks that `x.y.z` is greater than the latest
   tag and that all version locations currently match, creates `release/x.y.z`,
   bumps `pyproject.toml`, assembles `changelog.d/` into `CHANGELOG.md` with
   Towncrier, regenerates `app/reference-data/openapi.json`, refreshes
   `uv.lock`, commits, pushes, and opens the release PR.

3. Review and merge the release PR to `main`.

4. Confirm **Qualify Python distributions** is green on the exact `main` commit
   you will tag. It builds and install-tests the wheel and sdist, runs
   `twine check`, and tests that wheel against deployed library sites in Chromium,
   WebKit, and Firefox. Both [scale checks](PERFORMANCE.md#large-site-release-checks)
   must pass on the same wheel. Qualification stores the tested files for 30 days
   with a checksum receipt tied to the commit, version and run attempt.
   Leave at least 30 minutes
   before the artifact expires when promoting it. If no eligible run
   started and the intended commit is still the head of `main`, dispatch
   **Qualify Python distributions** on `main`. A PR run cannot qualify a release.
   To confirm the bundle without downloading or publishing:

   ```bash
   python3 scripts/qualified_python_dist.py locate --repo lbliii/furatena --commit "$(git rev-parse HEAD)"
   ```

5. Pull clean `main`, verify its head is the qualified commit, and publish the tag
   and GitHub Release:

   ```bash
   git checkout main && git pull --ff-only
   make release-publish
   ```

   This creates an immutable annotated tag `vx.y.z` at the merged `main`
   commit (refusing to move an existing tag) and publishes the GitHub Release
   from the matching `CHANGELOG.md` section.

6. `.github/workflows/python-publish.yml` runs automatically:
   - **release-gate**: validates tag and source version alignment.
   - **release-qualified-dist**: retrieves the successful exact-main qualification
     attempt for the tagged commit and verifies the receipt against the retained
     files. Missing, expired, mismatched, or unqualified artifacts block upload.
   - **pypi-publish**: uploads those same distributions via Trusted Publishing.
     It never rebuilds the package.
   - **verify-pypi**: installs `furatena==x.y.z` directly from PyPI on Python
     3.14t (`PYTHON_GIL=0`) and checks the exact version and CLI help. It creates a
     site in a temporary directory, resolves the generated project independently,
     checks the source, builds under a project subpath and runs the starter
     question. A failure holds downstream rollout. The uploaded version remains
     available. Pause invitations and use the last verified install instructions
     until a corrected version passes.
   - **reader-rollout**: runs the [library rollout](RELEASING.md#library-release-automation)
     for stable releases. If that final job fails, retry the rollout without
     republishing the package.

## Install after publish

```bash
export PYTHON_GIL=0
uv tool install --python 3.14t furatena
fura --help
fura init ./my-docs --name "My Docs"
fura --app-root ./my-docs serve
```

Requires free-threaded CPython 3.14 (`3.14t`) with `PYTHON_GIL=0` for the
supported runtime line. The `pypi-publish` job itself does **not** set
`PYTHON_GIL=0` — the PyPI upload action runs a non-free-threaded interpreter.

## Non-goals

- This runbook does not replace GHCR private-image operations; those remain
  optional and are documented in [RELEASING.md](RELEASING.md).
- Railway template marketplace listing and kickbacks are separate operator
  work; the template should install Furatena from PyPI once this path is live.
