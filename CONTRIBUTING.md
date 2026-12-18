# Contributing to Furatena

Furatena targets free-threaded CPython 3.14 and keeps behavior aligned across
browser, static, CLI, and agent surfaces. For an issue brief, paired test cases,
and a review handoff, see the [contributor factory guide](docs/contributor-factory.md).

## Set up

```bash
uv sync --group dev
PYTHON_GIL=0 uv run fura check
```

Use a focused branch and preserve unrelated working-tree changes. Do not stage
or rewrite files outside the intended change.

## Validate

For search, edition or agent changes, follow the [retrieval architecture](docs/RETRIEVAL_ARCHITECTURE.md)
from source to citation. [Replay public questions on live and frozen catalogs](docs/AGENT_WORKFLOWS.md#verify-a-retrieval-change)
to catch missing pages, misleading matches and changes in citation targets.

Run the smallest relevant tests while iterating, then the lanes affected by the
change:

```bash
make ci-fast
make ci-contract
make ci-coverage
make ci-agent
make ci-release
```

Browser, export, and PDF changes also require their corresponding `ci-browser`,
`ci-export`, or `ci-pdf-proof` lane. See [docs/CI.md](docs/CI.md).

## Describe the change

Add `changelog.d/ISSUE.TYPE.md` using one of `added`, `changed`, `deprecated`,
`removed`, `fixed`, or `security`. Write for users and operators, not the Git
history. Preview assembled notes with `make changelog-draft`.

Pull requests should state the outcome, validation evidence, compatibility or
security impact, and any follow-up that remains deliberately open.

## Releases

Releases follow the single automated release train in [docs/PYPI.md](docs/PYPI.md):
run `make release-dry-run VERSION=x.y.z` and `make release VERSION=x.y.z` to
open the release PR from `changelog.d/` fragments, merge it to `main`, then
run `make release-publish` from clean `main`. Never move a published tag or
replace an uploaded distribution; see [docs/RELEASING.md](docs/RELEASING.md) for
post-publish checks and incident recovery.
