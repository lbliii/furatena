---
title: Update an existing site
description: Opt into Furatena updates, review a release, rebuild a static site or roll back a managed deployment.
weight: 37
lang: en
type: doc
tags: [upgrades, updates, GitHub, deployment, rollback]
category: onboarding
---

An existing starter stays on its exact Furatena version until you opt in.
From the repository root containing `pyproject.toml` and either `docs.yaml`
or `app/docs.yaml`, run this once with uv. It works even if the site's
installed CLI predates the upgrade command.

```bash
uvx --isolated --refresh --python 3.14t --from furatena fura upgrade --enable
```

Commit the two files printed by the command and push them to the default
branch. This adds a policy and a GitHub workflow. It leaves your current
version, deployment workflow, theme, branding and content in place. You can
repeat the command safely. For a new project, use
`fura init manual --updates automatic`.

| Preference | Behavior |
| --- | --- |
| `--enable` | Automatic patches for packaged themes after a successful check and fresh export. Other updates require review. |
| `--enable review` | Open a pull request for every update and wait for a person to merge it. |
| `--disable` | Keep the existing version. Scheduled runs skip this site. |

Use the same `uvx` prefix for any of these commands until the project's
own `fura` supports upgrades. Commit policy changes, and close any open
update PRs you no longer want.

## GitHub sites

Allow GitHub Actions to create pull requests in repository settings. Run
**Actions → Furatena updates → Run workflow** for an immediate check, or
wait for the daily run. Open the pull request to download light and dark
screenshots of the public homepage. The candidate runs in a read-only job.
A separate job proposes only the dependency pin and lockfile.

By default you merge the PR yourself. For automatic patch merges, provide
a repository secret named `FURA_UPGRADE_TOKEN` with contents and pull request
write access scoped to this repository, and enable auto-merge and squash
merges. Keep your normal branch protections and required checks. If the
repository requires approval, the PR waits for it. The separate token lets
a merge trigger your existing deployment workflow. Without a publishing
workflow, deploy the new export as you do today.

Furatena selects the newest patch on your current release line first.
Feature and major releases always go to review. Custom layouts, theme code
and template overrides also go to review. Check your customized pages and
the release notes before merging. To undo a merged update, revert its PR
and redeploy the previous build.

## Local builds

```bash
fura upgrade
fura upgrade --apply
```

The first command reports the proposed version and any theme overrides.
The second resolves dependencies in a temporary copy, verifies the exact CLI
version, checks content and makes a fresh export. Use your normal
`FURA_BASE_URL` and `FURA_BASE_PATH` for a site mounted below a domain root.
A custom theme, a major change or a minor change before 1.0 requires
`fura upgrade --apply --to X.Y.Z` with a reviewed release number.

Only after validation succeeds does Furatena replace the dependency pin,
`uv.lock`, `frozen/` and `public/`. Keep custom files out of generated output.
Commit the dependency changes and publish `public/` or restart with
`uv run fura serve`. A content refresh alone does not upgrade Furatena.

## Managed deployments

Use `fura upgrade --enable --local` to save the policy without adding a
GitHub workflow. In a dedicated deployment checkout, schedule
`fura upgrade --scheduled --rollout /absolute/path/to/adapter`. Check the
JSON result for updates waiting for approval. To approve a specific update,
run `fura upgrade --apply --to X.Y.Z` with the same `--rollout` option.

The adapter is an executable supplied by the hosting operator. It runs
from the project root and receives one action at a time.

1. `deploy` rolls out the validated build and retains the previous release.
2. `health` waits for readiness and verifies the deployed version against
   `FURA_EXPECTED_VERSION`. Exit zero only when both match.
3. If either action fails, Furatena restores the previous files and calls
   `rollback`, then calls `health` with the previous version. A failed
   rollback requires operator intervention.

Each action has ten minutes and receives `FURA_PREVIOUS_VERSION` and
`FURA_TARGET_VERSION`. Keep credentials in the host's secret store.
Without an adapter, scheduled updates rebuild local files only.

This workflow supports one exact `furatena==X.Y.Z` dependency in the
project. Resolve ranges, custom package sources and Git pins with your
maintainer first. For a content-only repository backed by an immutable
container image, upgrade the approved runtime image separately and keep
the content volume attached.
