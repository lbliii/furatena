# CI Lanes

Furatena exposes each validation surface as a reproducible Make target. Run
`make install` once, then use the same commands locally that GitHub Actions
uses. Runtime estimates are for a warm local dependency cache and are intended
for scheduling, not as enforced performance thresholds.

| Lane | Local command | Scope | Extra dependency | Expected runtime |
| --- | --- | --- | --- | --- |
| Fast | `make ci-fast` | Ruff 0.15.20 formatting and lint (including public return annotations), zero-diagnostic typed boundaries, owned ty diagnostic ratchets, steward-map integrity, Plume template parity and failure checks, chrome slot markers, and core catalog/config/theme unit tests | First run of `make plume-check` fetches pinned Plume and Kida via uv | ~30 seconds |
| Contract | `make ci-contract` | Structured `fura check`, authorization, content, response-shape, template reachability, card and callout search, CSP, and boost contracts | None beyond `make install` | ~60 seconds |
| Public safety | `make ci-public-safety` | Visibility canaries, public-projection privacy, access isolation, RBAC, retrieval private/archived parity, preview HTML exclusion, export/freeze public-filter proofs, and the proof-map ratchet | None beyond `make install` | ≤2 runner-minutes (target) |
| Coverage | `make ci-coverage` | Branch coverage and per-module ratchets for graph, access, export, and loader foundations | None beyond `make install` | ~60 seconds |
| Export | `make ci-export` | Static-export and DCP worker tests, a Pages build, rendered layout checks and an artifact URL crawl | `uv run playwright install chromium` | ~5 minutes |
| Browser | `make ci-browser` | Complete real-browser search, navigation, authoring, and responsive regression tier | `uv run playwright install chromium` | ~90 seconds |
| Agent | `make ci-agent` | MCP/resource lint, adapter parity, agent safety, and deterministic eval tests | None beyond `make install` | ~30 seconds |
| Release | `make ci-release` | Clean wheel/sdist build, archive audit, and isolated install smoke | None beyond `make install` | ~3 minutes |

The [large-site release checks](PERFORMANCE.md#large-site-release-checks)
run with `make ci-scale SCALE_SITE=datadog` and `make ci-scale SCALE_SITE=kubernetes`
during Python qualification. Each job downloads the same staged distribution
by artifact ID and retains its benchmark report for 30 days, including on
performance failures. Neither job has publishing permissions.

Short aliases are available for `make fast`, `make contract`, `make coverage`, `make browser`,
`make browser-smoke`, `make browser-authoring`, `make browser-responsive`, `make agent`, and `make ci-release`. The existing `make build` command remains a
direct product build. Use `make ci-export` for the complete export CI lane.

The Furatena Pages build in `make ci-export` sets `FURA_PLAYGROUND_URL` only
for the export and checks that the search operation points to the read-only
Railway gateway. The build makes no playground requests. Other sites keep
local request previews until their operators configure a gateway.

For retrieval changes, `ci-fast` includes the dataset, scoring and conformance
tests. `ci-public-safety` repeats the cross-surface conformance checks.
`ci-agent` checks agent contracts and exercises the CLI evaluation paths.
[Replaying the public questions against a fresh freeze](AGENT_WORKFLOWS.md#verify-a-retrieval-change)
is a separate developer check.

The lanes are intentionally independent so CI jobs can run in parallel and
retain a clear failure owner. `make test` remains the full pytest suite and is
the final local fallback when a change crosses multiple surfaces.

## Local design checks

Use `make design-watch` while editing Studio. It rechecks saved files until you press
Ctrl+C. Run `make design-lint` for the same check once. Both commands render the Plume
toolbar fragment with Kida for new and existing pages. They flag manual Save actions,
inconsistent labels, hardcoded control dimensions and gaps, and missing CSS tokens.
After changing the Plume header, run `sh app/site_templates/render.sh` to update both
runtime templates. The watcher reports stale copies and never writes them.

Before committing, run `make preflight`. It includes `make design-check`, which runs
the lint and a single Chromium test against a temporary local Studio site. Install
Chromium once with `uv run playwright install chromium`. A missing browser fails the check.
The test measures toolbar labels, overflow and target sizes at 320, 390 and 1280 pixels.
It reloads private edits and opens Review without applying changes to either source file.
See [Studio interaction targets](DESIGN.md#studio-interaction-targets) for the review criteria.

Preflight also checks Ruff format, lint, the ty ratchet and import boundaries. Dependency
automation uses `make preflight-static` to run these checks and the design lint on its
browser-free runner. The fast GitHub job runs the design lint. The browser smoke lane
exercises the same Studio test on pull requests that affect the interface. Independent
review still covers the rest of the interaction and visual hierarchy.

The contract lane also runs `fura docs-reference --check`. Parser, default,
configuration, or environment drift fails until the generated CLI/configuration
reference is refreshed and reviewed with the implementation change.

### Audit styles

Run `make style-check` for the same Plume audit that runs on every pull request,
including drafts. It installs a pinned CLI in an isolated uv environment. It checks
the sources in `[tool.plume.design]` for literal styles, broken token references,
conflicting declarations and missing interaction states. Inspect the reported rule
and its cascade before removing an earlier declaration. A clean scan still needs
a rendered comparison because the two reader layouts load different stylesheets.

The shared reader scale lives in `src/furatena/catalog/browser_assets/css/reader-scale.css`.
Both layouts ship it in their existing stylesheet. Prefer an existing semantic role
for theme changes. Keep site artwork in the site tokens and standalone settings
defaults in the settings stylesheet.

### Preview theme changes

After setting up the development environment, run `./studio.sh` from the
repository root. It uses uv to prepare the same Plume release as visual review
and install Chromium, or uses your `PLUME` executable if set. Click an element,
open **Trace styles** and select a token. Use **Compare live** to see
the homepage and a dark reader while editing. Undo or reset to discard a trial.
Only **Review** followed by **Apply to source** writes local CSS. Stop with Ctrl-C.

Use the Plume CLI from a separate environment with its `visual` extra and Chromium.
Set `PLUME` to that executable. From the repository root run
`uv venv --python 3.14 .venv-visual`, then
`uv pip install --python .venv-visual/bin/python 'plume-pages[visual]==0.5.1' 'playwright==1.66.0'`,
`.venv-visual/bin/playwright install chromium` and
`export PLUME="$PWD/.venv-visual/bin/plume"`.

```sh
PYTHON_GIL=0 .venv/bin/python scripts/theme_preview.py preview
PYTHON_GIL=0 .venv/bin/python scripts/theme_preview.py preview --set='--ink=light-dark(#21335e,#d7e3ff)'
PYTHON_GIL=0 .venv/bin/python scripts/theme_preview.py record
PYTHON_GIL=0 .venv/bin/python scripts/theme_preview.py check
PYTHON_GIL=0 .venv/bin/python scripts/theme_preview.py stress
```

The stress check uses `[tool.plume.stress]` to exercise compact and roomy themes.
Adjust the shared reader spacing steps and the 8px and 1rem radius stops to test the layout. The reader and site keep independent font stacks.
Review `.plume-theme/stress/index.html` or the PR's `theme-stress` artifact.
The check covers overflow, clipping, contrast on solid backgrounds, heading emphasis
and keyboard focus. Check artwork and reading order by eye. Use `"$PLUME" css --sprawl`
to review repeated and rarely used tokens before consolidating them.

Use the same isolated Plume installation to trace CSS changes from the repository root.

```sh
"$PLUME" css --impact=--ink
"$PLUME" css --json > /tmp/furatena-css.json
```

The CSS graph and theme preview share the source list in `[tool.plume.design]`.
The selection covers both packaged reader themes, catalog assets and public site styles. Several themes own an ink definition. Pick the intended file and scope before editing.
The preview report shows potential consumers alongside the rendered differences.
Use `--at FILE:LINE:COLUMN` with `--set=--ink=VALUE` and a new
`--output .plume-theme/trial` directory to test a source edit without overwriting the originals.


Each run builds a fresh public export in a temporary directory and serves it on loopback.
Set `FURA_THEME_EXPORT` to reuse a known public build while trying several palettes.
Unset it before checking new source edits. The homepage and reader use the shared
`.fura-root` scope, with the docs navigation loaded before capture. The preview table
in `pyproject.toml` applies only to experiments. Inspect `.plume-theme/preview/index.html`.

Record once from reviewed sources. The check uses the saved reference in
`.plume-theme/baseline/` and writes a comparison to `.plume-theme/check/index.html`.
Use `--baseline DIR` for a persistent reference on a matching browser and system.
Review differences before explicitly running `record --replace`. Keep the wider
`make verify-visual` matrix for navigation, interactions and release verification.

### Visual review in CI

Every non-draft pull request compares the proposed merge with its base in the
same Chromium installation. The check uses a temporary reference. No local
screenshots are committed or used by CI.

If pixels change, open **Visual approval** in the GitHub Actions run summary.
Download the linked archive, extract it and open `index.html`. Check each
marked screen in **Compare** and **Difference**. Reports expire after 14 days.

- For an unintended difference, push a fix.
- For an intentional difference, a maintainer with write access can copy the
  approval comment from the summary to the PR and choose **Re-run failed jobs**.
  The summary includes a terminal command for both actions.
- A new capture or commit requires a fresh decision. Broken captures and
  horizontal overflow require fixes. Merging makes the reviewed styles the
  starting point for the next PR.

## Ty diagnostic ratchets

`make ty-audit` runs ty 0.0.57 across `src/` and emits a structured report
without failing on the existing broad backlog. The categorized baseline lives in
`config/ty-diagnostics.json`; every diagnostic-bearing module records its rule
counts, owning area, root cause, actionable/upstream disposition, and likely
false-positive status. This keeps the full audit visible without turning an
unrelated edit into a repository-wide type-check wall.

`make ty-ratchet` is the blocking incremental gate used by `make ci-fast`.
Owned budgeted modules may reduce diagnostics but cannot increase their total,
increase an existing rule, or introduce a new rule. Zero-diagnostic modules may
not acquire any finding. The first wave owns configuration/public-schema
parsing budgets for `config.py` and adds the following
zero-diagnostic author/public-contract boundaries to the direct ty invocation:

- `catalog/api_governance.py`
- `catalog/author_store.py`
- `catalog/authoring.py`
- `catalog/lifecycle.py`
- `catalog/models.py`
- `cli/authoring.py`
- `cli/contracts.py`

When a wave fixes findings, lower the affected module and rule budgets in the
same change. Never raise a budget merely to make CI pass. A ty upgrade requires
a fresh categorized broad audit and an intentional baseline review because
diagnostic semantics can change between versions.

## Formatter contract

Contributors must use Ruff 0.15.20, pinned exactly in both development dependency
sets. Run `make format` to apply the formatter to the repository's Python files
and `make format-check` for a read-only local check. The Fast CI lane owns this
scope: `make ci-fast` depends on `format-check`, so formatting drift fails before
lint, typing, or unit tests run. Formatter upgrades must remain isolated from
semantic changes and regenerate line-number-derived references before review.

## Public documentation audits

The [agent score workflows](AGENT_SCORE.md) measure live sites and a local static build. The
daily stack check uses a fixed sample per library, stores each report separately
and enforces both overall and individual check baselines. It runs independently
of the publication jobs.

## Keeping old GitHub Pages links working

The public documentation lives at [furatena.dev](https://furatena.dev/).
Run `make ci-export` to exercise the full static reader at the project prefix.
The discovery audit checks that export before packaging starts.

After validation, `scripts/pages_canonical.py` builds a separate directory
for GitHub Pages. Only the old addresses in `config/pages-redirects.txt`
receive HTML redirects. This list includes the search, portal and developer
views omitted from the old sitemaps. Keep these addresses when reorganizing
the manual and maintain the corresponding paths on the live site.

Each page names a fixed destination on furatena.dev. A zero-second refresh
works without JavaScript. A browser with scripting also carries over the
query and fragment. Unknown paths get a local 404 with a search link.
GitHub Pages serves a static HTML response, so clients that expect an HTTP
Location header need to use the live site directly.

The workflow retains the verification file, downloadable Markdown, public
data and existing sitemap files for clients that use those URLs. It does
not advertise a sitemap from the redirect site. The hosted PDF check
runs against the public reader at furatena.dev.

## Cross-repository export

The separate Portable Markdown workflow checks the Furatena candidate on pull
requests, merge groups, pushes to main and manual runs. It uses the Patitas
revision in `.github/workflows/portable-stack.yml` and the eight consumer
revisions in that checkout’s `scripts/export_repositories.json`. Review those
pins when the corpus changes. The candidate replaces the Furatena pin.

To reproduce the check, use sibling checkouts and switch the Patitas checkout
to the reviewed revision. From Patitas run

```sh
uv run --python 3.14t --group dev python scripts/check_stack_exports.py --furatena ../furatena
```

The script clones the committed Furatena HEAD. It requires network access for
the public checkouts, locked publisher dependencies and the Python inventory.
It checks tracked guides, strict site conversion, fresh build fingerprints,
repeated static manifests and offline bundles. Each Chirp source tree has its
own build. The job has read-only repository permissions and publishes no
artifacts. The existing Pages and release jobs retain their own gates.

## Branch gates and artifacts

Pull requests always run fast, contract, and public-safety checks. Drafts
skip coverage, export, browser, agent, release, private-image, PDF, and
Railway controller work. Converting a PR to draft cancels superseded PR
work through its PR-number concurrency group. The separate preview reporter
verifies provider removal when the repository's Actions policy permits it to start.

The fast job validates the candidate and emits the primary lane plan. All
other primary proof starts after fast succeeds. The planner reads a Git
name-status diff for the event's exact commits. A copy or rename contributes both paths, and a deletion
contributes the removed path. NUL-delimited filenames preserve spaces,
Unicode and newlines. Missing commits, invalid records and invalid manifest
data fail the fast job before it publishes any routing decisions.

[The CI impact manifest](../config/ci-impact.json) names the proof owner for
each lane. Its `full` list selects all lanes for changes to workflows, lockfiles,
package policy, and public access policy. The remaining rules add their lanes
for every matching path. An unrecognized path selects all eleven lanes. Patterns
are repository-relative and case-sensitive. A single `*` stays within one path
segment and a trailing `/**` owns a directory tree. The fast lane checks that
each tracked path has an explicit owner, each pattern still matches tracked
files, and each named proof still exists. Add ownership when introducing a
new product path.

Coverage follows the ratcheted modules in `config/core-coverage.json`, the
matched coverage suites in the Makefile, and their supporting inputs. Browser
smoke follows the real rendering, navigation and browser-test owners. Changes
to mounted reader content select static export, browser, agent and PDF proof.
Repository operator guides and test harnesses are excluded from the runtime
Docker context. A packaging verifier exercises the wheel and source distribution.
Changes to the read-only image smoke script exercise the container. Unknown
paths still receive broad proof.

The validation workflow calls the PDF and image workflows with read-only
permissions. A same-repository, ready PR or a merge-group candidate runs the
selected read-only image proof. The existing same-repository image restriction applies.
Nightly and manual validation run the complete read-only backstop. A push to
main leaves registry publication, attestation, scan and digest boot in the
protected image workflow. Hosted PDF tests the primary reader on furatena.dev after Pages deployment.

The preview reporter evaluates impact in a separate read-only job using the
trusted default-branch classifier. A shallow checkout fetches only the pinned
commits it needs for a comparison. Label requests and cleanup skip that diff.
An eligible same-repository, non-bot, ready PR requests a
preview when its changes affect preview behavior or it carries the `preview`
label. Adding that label requests a preview without changing code. Draft
conversion and closure can report removal without reading a diff or configuring
Railway. Explicit dispatch retains its own configuration control. If a valid
eligible comparison is unavailable, the decision requests broader preview
coverage. Before starting Railway, a read-only job verifies the current
eligible PR, exact head commit, latest matching Pages workflow attempt and a
successful fast job. It waits up to five minutes for queued fast proof.
Reapply the preview label after fast succeeds if that wait expires. Removal
and reporting do not reserve a controller or wait on that proof.
Missing environments fail the preview check for this repository's owner and
manual configuration requests. For other authors, a missing environment
remains neutral because Railway requires workspace eligibility. Deployment,
conformance, and production-isolation failures still fail the check.
On cleanup, the reporter checks the live PR head and waits for Railway to
confirm absence before reporting removal. A stale event cannot replace the
current report. See [Railway previews](RAILWAY_PR_PREVIEWS.md).
The repository's policy governing trusted events still applies.

The fast job's classification step logs one `Furatena CI plan` JSON record for
each PR or main push. For a PR it captures the event action, draft flag,
base SHA, head SHA, GitHub's synthetic merge SHA and the selected lanes.
An unrecognized action is recorded as `null`. For a main push the record
identifies the before/after commits. Use the record on the candidate run
when checking whether a lifecycle transition received the expected proof.

The stable **Furatena CI** job checks ten results against the fast job's plan,
including the reusable read-only PDF and image proofs. Each selected job must succeed, and each unselected job must
report a skip. Missing results or plans, failures, cancellations, and unexpected
skips fail the gate.

For a PR, the gate reads its current state from GitHub before checkout.
The PR must still be open with the same number, draft status, target branch,
base commit and head commit as the event that selected the jobs. This also
applies when both states select the same jobs. The read token stays in the
lookup step. Other events skip the lookup.

If the PR changed during validation, use the run for the new event. After a
retarget to `main`, reopen the PR if GitHub did not start a new run. Rerunning
the old event repeats its original plan. If the lookup itself failed and the
PR is unchanged, retry the failed job.

| Event | Candidate and validation | Pages publication |
| --- | --- | --- |
| Draft PR | Exact base and head; fast, contract, and public-safety | None |
| Ready PR | `ready_for_review` uses the same diff as `synchronize`; run affected primary lanes with browser smoke when selected | None |
| Merge group | Union of first-parent changes from the group's base through its exact candidate, including paths restored later in the group; run affected lanes and the full browser tier when selected | None |
| Push to main | Compare push `before` and `after`; an initial push with no previous commit selects broad validation; the separate exact-digest workflow owns the main image | Deploy only when the plan selects export and every planned job succeeds |
| Nightly at 04:37 UTC | Full primary suite, including full browser, export, and agent checks | None |
| Manual dispatch | Full primary suite on the selected ref | Dispatching on main redeploys after the gate passes |

The protected image, preview, and Python package publication workflows retain
their own provenance checks and permissions. The PDF workflow also accepts a
manual request for its standalone proof.
A Pages deployment requires the redirect artifact from the export job and a successful
stable gate. The read-only hosted PDF probe runs after a successful deployment,
including when an optional validation lane was skipped. To request the
full suite manually, select **Run workflow** in Validate and deploy Furatena.
Select main only when you intend to redeploy Pages.

Path classification runs on the runner's stock Python with the GIL enabled.
Development tools and catalog tests use free-threaded CPython 3.14t.
Each job scopes the uv cache with its GitHub job name, so a cache or install
failure identifies one owning lane. The export job alone uploads the Pages
artifact, while the release job uploads a commit-named wheel/sdist artifact;
the browser job retains JUnit XML and changed reader screenshots for 14 days, and the remaining jobs keep their
diagnostics in their named job logs. Browser tests have zero automatic retries:
a flaky failure remains visible and blocks the owning PR or main run.

The release lane clears stale distributions and ignores local uv source
overrides before building. It audits both archives against every runtime Python
module, schema, fixture, template, vendor script, and theme asset in `src/`,
then installs the wheel and sdist into separate temporary environments. Each
installed copy is exercised from outside the checkout with Python isolated mode,
no `PYTHONPATH`, and the GIL disabled; imports, entry points, package data, and
the declared package version must all match without a repository path on
`sys.path`. Finally, each installed artifact must scaffold a new app, pass a
strict content check, render a live request, freeze, and export the complete
static, asset, and agent-output surface.

Every Make lane runs Python with `PYTHON_GIL=0`, matching the workflow's
free-threaded CPython 3.14t runtime. The export lane clears deployment
URL/base-path variables for unit tests, then applies production defaults inside
the Pages build. Its final crawler parses rendered HTML, JSON sidecars, sitemap
XML, and navigable text links; it fails on repeated or escaped base paths,
incorrect canonical origins, and missing targets while naming the source
artifact and public referrer. Export also derives unique canaries for every
draft, private, protected, and archived source, then scans all generated files
(including extracted PDF text and inventory payloads) for policy leaks.

The separate `private-image.yml` workflow publishes the optional runtime image
when one of its protected image inputs changes. A qualifying merge to `main` builds one
candidate, adds an SBOM and provenance,
scans the published digest, and pulls and boots that exact subject in a clean
job. Both pull-request image checks and registry-digest smoke resolve the same
versioned content-starter rollout refs for managed-content diagnostics, refresh,
and rollback. Prepare those migrated refs through the library rollout before
running image verification; the smoke job does not write to the starter.
After every exact-digest check passes, the smoke job stores a strict
promotion receipt for that workflow run and attempt. Protected manual promotion
rechecks the successful current run metadata and rejects missing, stale, or
mismatched evidence before selecting an existing digest without rebuilding it.
Protected manual operations promote, deprecate, or revoke existing digests
without rebuilding them. Rollback and replacement inputs resolve through their
exact stable release records and must remain non-revoked, registry-available,
and attested. Deprecation also proves that the named stable version owns its
digest; emergency revocation retains that durable association even when the
affected subject is unavailable. The open-source package publishes to PyPI via
Trusted Publishing ([PYPI.md](PYPI.md)); the isolated wheel and sdist lane
remains the packaging-integrity check used by both CI and the release gate.
See [RELEASING.md](RELEASING.md) for registry setup, verification, promotion,
rollback, revocation, and compromise procedures for any remaining image path.

The external production evidence workflow runs every six hours, keeps receipts
for 30 days, and cancels a superseded probe. Five-minute availability sampling
belongs in a dedicated uptime service; GitHub Actions retains the slower,
auditable artifact-integrity receipt and operational-issue routing.

## Public-safety proof map

Visibility and public-projection ownership across live, frozen, static, search,
PDF, inventory, DCP, agent, MCP, CLI, preview, and develop surfaces is recorded
in [PUBLIC_SAFETY_PROOF_MAP.md](PUBLIC_SAFETY_PROOF_MAP.md) (#583). Run
`make ci-public-safety` for the focused allowed/forbidden audience lane; keep
`make ci-export` as the Pages canary + URL artifact Protect.

The catalog maintainer owns the audience guarantees. The CI maintainer owns the
Make target and its workflow wiring. Every PR runs the lane, including
documentation-only changes. When a change adds a delivery surface, add its
allowed and forbidden audience cases to the proof map and lane. A change can
record no audience impact when it preserves both the visible data and who
can see it.

The fast lane checks the public-safety Make recipe for its seven full suites
and four explicit CLI test IDs. A missing test ID fails collection. If membership drifts, compare `make -n ci-public-safety` with the
proof map and restore the missing check, or update the map and membership test
alongside its replacement. For a visibility failure, run the failing case
for both the authorized reader and the excluded audience before rerunning
the lane.

On December 5, 2026, the hosted public-safety job occupied a runner for
[67 seconds](https://github.com/lbliii/furatena/actions/runs/47574262451/job/145844414441),
[89 seconds](https://github.com/lbliii/furatena/actions/runs/47574263150/job/145844526526),
and [71 seconds](https://github.com/lbliii/furatena/actions/runs/47574288223/job/145844479349)
on three draft PRs. A [main run](https://github.com/lbliii/furatena/actions/runs/47576658523/job/145852009519)
took 66 seconds. Measure the job from `started_at` to `completed_at` in
the Actions jobs API, including setup and cleanup. The public-safety epic
targets two runner-minutes. Investigate repeat overruns in the owning job.

## CI event brakes

Wave 1 of the CI cost saga (#577) adds deterministic brakes so agent-heavy pull
requests stop paying for obsolete or premature proof.

| Event | Cheap lanes (`fast`, `contract`, `public-safety`) | Expensive lanes | Preview / image / PDF |
| --- | --- | --- | --- |
| Draft open, sync, or push | Run | Skipped | Skipped |
| Convert to draft | Run if triggered | Skipped | Image/PDF work is cancelled. The trusted preview reporter verifies removal when its repository policy permits the trigger. |
| Ready for review | Run | Same base-to-head diff as sync | The stable gate includes selected PDF and read-only image proof. The trusted preview reporter uses its own checkout and impact decision. |
| Superseded push on same PR | New run; prior run canceled | Canceled with workflow | Canceled with workflow |
| Push to `main` | Run | Selected by push impact | Protected image and Pages publication keep their individual prerequisites. |

**Pre-change baseline (2026-08-01 through 2026-08-04):** 966 workflow runs,
3,491 job records, and 2,471 unrounded hosted-runner minutes in roughly 29
hours during agent-heavy development. General validation was 54.3% of cost; PR
preview reporting and Railway control 21.8%; private-image proof 15.6%; PDF
proof 6.9%.

**Replaying the hosted controls.** On a draft PR that changes an image or
rendering input, verify that fast, contract and public-safety run. Mark the
same head ready and check the selected proof. Push a new commit while a run
is active, then convert the PR to draft during its replacement run. Check the
old run IDs for cancellation and the new draft run for resolved required
checks. GitHub records skipped jobs even when no runner starts.

For each workflow run, the Actions jobs API provides the timestamps for
individual job executions. Sum the intervals for jobs assigned a runner,
including cancelled work. This counts parallel jobs separately and excludes
queue time. For example, replace `RUN_ID` with the numeric run ID:

```sh
gh api --paginate 'repos/lbliii/furatena/actions/runs/RUN_ID/jobs?per_page=100' \
  --jq '[.jobs[] | select((.runner_name // "") != "" and .conclusion != "skipped" and .completed_at != null) | ((.completed_at | fromdateiso8601) - (.started_at | fromdateiso8601))] | add // 0'
```

The command prints runner-seconds per page. Sum the pages and divide by 60
to get unrounded runner-minutes. Compare the same workflows, event types and
change paths when measuring savings.

**Hosted measurements, December 5, 2026.** PR #635 exercised the same head
(`8f2ffaaa`) as a draft and as a ready PR. Both required branch checks
(fast and contract) finished successfully, and public-safety ran on both.

| Event | Pages workflow | Image | PDF | Total runner-seconds |
| --- | ---: | ---: | ---: | ---: |
| Draft | 400 | 0 | 0 | 400 |
| Ready, same head | 423 | 178 | 121 | 722 |

The [draft run](https://github.com/lbliii/furatena/actions/runs/47577863974)
used 356 seconds for successful jobs plus 44 seconds for a contract run
whose external inventory request timed out. The retry reused the successful
fast and public-safety jobs. Count their identical start and end times once
across attempts. The ready sample includes [Pages checks](https://github.com/lbliii/furatena/actions/runs/47578588833),
[image proof](https://github.com/lbliii/furatena/actions/runs/47578588775), and
[PDF proof](https://github.com/lbliii/furatena/actions/runs/47578588784).
The draft consumed 322 fewer runner-seconds for this change. The August
baseline above covers a different workload and supports a separate
fleet-wide comparison.

The [first push](https://github.com/lbliii/furatena/actions/runs/47579173130)
was cancelled 17 seconds after the replacement run was created. Converting
the replacement PR to draft cancelled its [second push](https://github.com/lbliii/furatena/actions/runs/47579203795)
within 16 seconds. Its [draft run](https://github.com/lbliii/furatena/actions/runs/47579288694)
selected the three ordinary jobs and skipped heavy proof. In that December 5
sample, GitHub's default public-repository policy blocked the preview reporter
before any job started. [GitHub startup diagnostic](https://github.com/lbliii/furatena/actions/runs/47576721070)

On December 6, a repository Actions policy enabled `pull_request_target` for
`.github/workflows/preview-report.yml`. Its allowlist also includes the reporter's
existing `repository_dispatch` and `workflow_dispatch` events. The privileged
jobs run trusted default-branch code. [Reporter policy and verification](GITHUB_PREVIEW_REPORTING.md#when-the-reporter-fails-before-any-job-starts)

**Rollback:** Revert the workflow commits on `.github/workflows/pages.yml`,
`.github/workflows/private-image.yml`, and `.github/workflows/preview-report.yml`
together with their path manifest, event planner, and matched tests. No product runtime or schema migrations are involved.

## CI fan-out and measured runner occupancy

The fast gate tests the mandatory and maximum lanes for representative
diffs in `tests/test_ci_cost_ratchets.py`. Operator documentation reaches
three lanes. A standalone package verifier or one browser test reaches
four. Product policy and unknown paths reach all eleven. These are logical
proof owners. Eligibility still determines whether a trusted preview runs.

Use Python 3.11 or later with an authenticated, read-only `gh` session.
Select a completed interval by workflow creation time in UTC. This command
retrieves every workflow, every attempt and all pages of job records.

```sh
python3 scripts/ci_runner_usage.py window 2026-08-03T10:07:21Z 2026-08-04T15:17:52Z
```

A workflow's occupancy is the sum of the elapsed seconds for jobs reporting
an assigned runner, including failed and cancelled executions. Repeated
records for the same execution across attempts count once. Jobs with no
runner or a skipped result contribute zero. The report gives nearest-rank
p50/p95 for allocated jobs and for workflows, including zero-runner
workflows in the latter distribution. These figures measure reported runner
occupancy. GitHub applies its own billing and rounding rules.

| Sample | Workflows / jobs with a runner | Occupied seconds | Workflow p50 / p95 | Job p50 / p95 |
| --- | ---: | ---: | ---: | ---: |
| August 3–4 historical baseline | 966 / 1,506 | 130,973 | 89 / 480 s | 82 / 203 s |
| December 5 policy change, same head in draft and ready states | 7 / 15 | 1,279 | 125 / 646 s | 79 / 177 s |

The original August audit reported 2,471 minutes. Across those same 3,491
job records, non-skipped timestamp intervals sum to 148,233 seconds
(2,470.55 minutes). Of that total, 16,900 seconds came from rows without
an assigned runner and 360 from allocations repeated across attempts.
Removing both gives 2,182.88 minutes. The baseline includes 342 workflow
runs without an allocation. [First baseline run](https://github.com/lbliii/furatena/actions/runs/30804269108) · [Last baseline run](https://github.com/lbliii/furatena/actions/runs/30923421099)

The December policy change consumed 341 seconds across the draft's workflows
and 938 across the ready revision (646 primary, 125 PDF, 167 image). These
two events give a calibration point before artifact-specific routing.
[Draft](https://github.com/lbliii/furatena/actions/runs/47582520714) · [Ready primary](https://github.com/lbliii/furatena/actions/runs/47582948247) · [Ready PDF](https://github.com/lbliii/furatena/actions/runs/47582948113) · [Ready image](https://github.com/lbliii/furatena/actions/runs/47582948188)

The first policy-changing draft under the new routing occupied 354 seconds
across four allocated jobs. The final ready revision reached all eleven
proof jobs and occupied 1,020 seconds (job p50 77 seconds, p95 201).
These runs calibrate full-policy changes. The mix of paths in ordinary
agent work requires a separate observation. [Routed draft](https://github.com/lbliii/furatena/actions/runs/47585862174) · [Routed ready](https://github.com/lbliii/furatena/actions/runs/47587176668)

### Comparable workload and the 60% target

Record consecutive, fully observed agent-work windows on either side of
rollout. Enumerate each revision's primary workflow first and include all
related workflows, including zero-runner failures. Group revisions by event,
PR lifecycle and affected path class, using the same rules on both sides.
Count superseded revisions, reruns, and all selected authorities. Record
missing or ineligible authorities explicitly. Downstream `workflow_run`
reporters may identify the default branch SHA even when triggered by a PR.
Account for those in a separate event cohort or report the unmatched
work explicitly before interpreting a comparison. Confirm mandatory proof ran
and any selected heavy proof completed successfully.

Save the scope and selected run IDs as a JSON object with this shape,
substituting the observed IDs. Each inner array is one revision event.

```json
{
  "scope": "Ready documentation changes, all PR workflows in the two recorded intervals",
  "baseline": {"ready-docs": [[101, 102], [103, 104]]},
  "candidate": {"ready-docs": [[201, 202]]}
}
```

Run `python3 scripts/ci_runner_usage.py compare cohorts.json`. The report
weights candidate mean seconds per revision by the baseline count in each
cohort and reports the reduction against original occupancy. The field
`meets_60_percent_target` compares the exact ratio before display rounding. Report the
sample counts, cohort definitions and p50/p95 alongside the result.
For each cohort, `job_occupancy` describes individual job durations and
`revision_occupancy` describes total runner time per revision.
A comparable post-routing window and a second observation after artifact
reuse are still required for [#590](https://github.com/lbliii/furatena/issues/590)
and [#594](https://github.com/lbliii/furatena/issues/594).

### Required check cutover and rollback

On December 26, branch protection required `Furatena CI` alongside
`Fast lint and unit checks` and `Hypermedia and diagnostic contracts`.
All three checks came from GitHub Actions, and the branch had to be up
to date. Keep these requirements in place while collecting the remaining
event and cost evidence for [#590](https://github.com/lbliii/furatena/issues/590).

1. Record the current rules, including strictness and the source GitHub App.
   Require `Furatena CI` **alongside** the existing contexts. Keep the P0
   contexts enforced throughout verification.
2. Verify actual eligible ready PRs, planned skips, a failed selected lane
   and the stable result on a merge-group candidate when using merge queue.
   Confirm mandatory fast, contract and public-safety results on the exact
   candidate. Verify the scheduled backstop and privileged main guards.
3. Retire the older required contexts only after the stable check is
   observed to block incorrect results and the acceptance evidence is signed
   off. Preserve strictness and the expected source app.
4. To roll back, restore the original required contexts while the stable one
   is still enforced, verify their actual results on an up-to-date revision,
   then remove the new requirement if needed. Revert routing independently
   and retain the full backstop.

## Orphaned workflow runs

[Inspect and clean orphaned Actions runs](https://github.com/lbliii/furatena/actions/workflows/orphan-runs.yml)
scans queued runs across this repository at 05:43 and 17:43 UTC. Dispatching
it manually on `main` always performs a read-only scan. The same report is
available locally with an authenticated GitHub CLI and Python 3.12 or newer.

```console
python3 scripts/ci_orphan_runs.py
```

The job summary links to empty runs. A warning appears after six hours without
activity. Check the affected workflow and trigger a replacement only if the
work is still needed. Cleanup never retries a deployment or cancels a job.

Only a scheduled scan on `main` can start the separate write job. It rechecks
up to ten candidates per scan. Both the run and its matching Actions check
suite must still be queued on the first attempt. The run must be
[over two weeks old](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/delete-a-workflow-run)
and idle for at least a day. Jobs across all attempts, check runs, artifacts,
pending deployments or review history each protect the record. A changed run
is skipped. Missing evidence or a failed API request blocks deletion of that
record and fails the job. An incomplete queue or a search at GitHub’s
1,000-result limit stops the scan before cleanup.

The schedule depends on GitHub Actions. If the repository’s scheduled workflows
were disabled for inactivity, re-enable them and verify a manual scan creates
a job. A run listed as queued can still have no job for GitHub to cancel.

## Repository hygiene

`make hygiene` validates Towncrier fragment names and content, requires
release-note intent on pull requests, rejects silent `except` paths through
Ruff `S110`/`S112`, and ratchets statically visible raise messages against
`docs/raise-message-baseline.txt`. It is a dependency of `make ci-fast`.

The reusable per-module coverage design is documented in
[COVERAGE_RATCHET.md](COVERAGE_RATCHET.md), including how to measure a module and raise
its floor when its coverage improves.

## Core coverage ratchets

`make ci-coverage` records branch coverage in `.coverage-core.json`, prints the
normal coverage report, and checks each foundational module against
`config/core-coverage.json`. It points artifact-dependent smoke tests at a fresh,
absent temporary frozen path so clean CI and developer workspaces execute the
same tests; pre-existing `app/frozen` output cannot inflate the measurement.
The policy stores the measured baseline and a
whole-number minimum separately. A change may raise a minimum after tests add
durable coverage, but must not lower one merely to make CI pass; a decrease
requires an explicit rationale in the pull request and an updated baseline.

The initial CPython 3.14t, GIL-disabled baselines recorded on 2026-07-06 are:

- `catalog/access.py`: 89.00% (minimum 88%)
- `catalog/export.py`: 90.18% (minimum 90%)
- `catalog/graph.py`: 86.67% (minimum 86%)
- `catalog/graph_schema.py`: 84.64% (minimum 84%)
- `catalog/loader.py`: 76.56% (minimum 76%)

The browser suite uses Playwright's async API. Playwright's synchronous API
crosses a greenlet bridge that segfaulted in the Linux 3.14t job with the GIL
disabled; direct asyncio calls avoid that bridge while preserving the same
browser coverage and the repository-wide free-threading requirement.

## Browser test tiers

For changes to page layout, test the rendered dimensions in a browser. Chirp checks
the hypermedia contract, Kida validates template blocks and inputs, and Plume
checks generated views. A valid view can still leave a blank strip. The smoke
test `test_marketing_heroes_fill_the_viewport` checks both viewport edges,
horizontal overflow and the centered homepage report from phone to wide desktop.
The frozen-site suite repeats the edge check for marketing headers. Keep these
assertions scoped to full-width regions so reading columns can stay narrow.

### Reader visual regression

Use `make verify-visual BASE=origin/main` for the official site. The interaction
cases in `scripts/verify/visual_matrix.json` include touch and keyboard use,
code copy and editing, search, navigation, API examples and layouts immediately
around both reader breakpoints. A viewport with `"touch": true` uses a coarse
pointer and taps for clicks. Follow an interaction with a `visible` step for
the resulting state so an unopened overlay cannot pass as a matching image.
Review changed pairs and any interaction errors in the generated report.

Run `PYTHON_GIL=0 uv run pytest tests/test_reader_visuals_browser.py` with
the locked Chromium installed. The smoke and full browser lanes render an
offline Atlas export. Every built-in view kind has a baseline. Extra states
cover the HTTP editor, Python and CLI references, section switcher, palette,
search with and without results, and recovery. A fresh browser context per
state isolates drafts and history. Desktop uses light mode at 1400 × 960 and
phone uses dark mode at 390 × 844. The responsive lane checks intermediate
widths separately.

Compare the tracked PNG in `tests/fixtures/reader/<platform>/` with
`browser-results/reader/<platform>/actual/` and the magenta overlay in
`diff/`. The Linux CI artifact and macOS references are separate because
system fonts and rasterization differ. Missing references fail the check.
Pixels count when any channel changes by more than 16 levels. More than
0.05% changed pixels fails the capture. A sensitivity test moves a button
four pixels to check that the comparison catches spacing changes.

For an intentional change, inspect the affected views at actual size, copy
only the approved PNGs from that run into the matching platform directory,
and explain the change in the PR. Re-run the check with a fresh export.
Neither local tests nor CI write to the tracked references.

### Library visual regression

Run `make ci-library-visuals` on Linux with the locked Chromium installed.
The Reader upgrades workflow runs this comparison independently of deployment
discovery. It builds the candidate wheel and replays the checked-in **current**
revisions from [the library manifest](../config/reader-baselines.json).
New upstream content therefore cannot move the visual references on a PR.
The Firefox jobs still follow actual current and previous deployments.

Each library covers the landing page, the open Docs actions menu and a
recovery search with results. The desktop is 1440 px wide. Phones use
390 px for the landing page and dark menu, and 320 px for dark search.
The [screen map](../tests/reader_visuals.py) pairs the captured files with
[reviewed references](../tests/fixtures/reader/libraries/linux/). Pixel
tolerance matches the Atlas checks above. Incomplete reports, mismatched
revisions and missing images fail the comparison.

Use the `library-visuals` artifact or `browser-results/libraries/` to inspect
each site’s captures and magenta overlays in `diff/`. When advancing pins,
review the dependency and content changes, inspect both viewport sizes and
copy only intentional changes to the corresponding reference filenames.
Run again from a fresh export. The comparison never updates references.

### Consumer theme stress checks

Chirp, Kida, Milo, Patitas, Pounce, Rosettes and Zoomies use the shared
[Docs theme action](../.github/actions/docs-theme-stress/action.yml) on the
staged Pages directory before publishing. It serves the library under its
production URL prefix on loopback. Plume exercises the landing page and Docs
reader in light and dark mode on phone and desktop with current, compact and
roomy profiles. Plume flags headings that split a word across lines and solid
wrapper colors exposed around rounded panels. Review the [limits of these
checks](https://lbliii.github.io/plume/docs/cli/#stress-test-a-theme) when
investigating a report. The action uses the Chromium installed for the Pages theme
audit. Keep its Playwright version aligned with that install.

The `docs-theme-stress` artifact contains an offline `index.html` and a
`report.json`. A failing check blocks publication. Compare text on artwork
and gradients by eye. The action never updates the pinned library screenshots.

To reproduce from this checkout with uv and a staged Kida export, run

```sh
uv run --no-project --python 3.14 --with playwright==1.66.0 playwright install chromium
python3 -I .github/actions/docs-theme-stress/run.py kida /path/to/guide/pages build/kida-stress
```

From a library checkout, run `./studio.sh` to build a temporary Pages export
with its pinned publisher and open the same home and reader matrix in Plume
Studio. Pass an existing Pages directory to reuse it. The library launchers
run this action’s standalone `run.py` from the revision pinned in their Pages
workflow. Local presentation CSS can be reviewed and patched. Shared assets
and generated presets are preview-only, including all of Vanilla on Zoomies.

### Automatic layout checks

`make ci-export` runs `make ci-layout` against the finished Pages build before
upload. A failed check fails the export job and the required Furatena CI result.
To repeat just the browser check after a change, run `make pages-build` followed
by `make ci-layout`. The check uses local files under the deployment prefix and
blocks external requests.

[The layout check](../scripts/ci_layout.py) discovers every HTML file in
`app/public`, including generated API references and recovery pages. Chromium
measures each page at 320, 390, 768, 1280 and 1680 CSS pixels after fonts load.
Failures identify the page, viewport and affected element. The same rules
apply to new pages automatically.

- The page frame, header and footer must be visible. Full-width sections must
  reach both edges. Centered wrappers can be narrow if their margins match.
- Content must fit the viewport. Headings, paragraphs and controls must fit
  their boxes. Intentional scrolling regions and screen-reader text are allowed.
- Navigation items, page regions and reader columns must not overlap their peers.

Use a shared template selector for each new layout role. Keep focused tests
for interactions and visual intent that geometry cannot establish, such as a
menu opened by keyboard or the presence of a specific illustration.

### Browser markers

Every real-browser test carries the base `browser` marker, the `browser_full`
regression marker, and at least one purpose marker. `tests/test_browser_tiers.py`
enforces that contract so new browser tests cannot silently bypass tiered runs.

| Tier | Marker | Command | Intended use |
| --- | --- | --- | --- |
| Smoke | `browser_smoke` | `make ci-browser-smoke` | PR checks for search, navigation, author reloads, full-width marketing headers and homepage report centering |
| Authoring | `browser_authoring` | `make ci-browser-authoring` | Preview reload, studio save, and draft creation workflows |
| Responsive | `browser_responsive` | `make ci-browser-responsive` | Mobile and responsive layout/interaction checks |
| htmx 4 preview | `browser_htmx4` | `make ci-browser-htmx4-preview` | Browser checks for the exact beta5 and 4.0.2 pins |
| Chrome | `browser_chrome` | `make ci-browser-chrome` | Header stability, rail density, and chrome slot placement |
| Full | `browser_full` | `make ci-browser-full` or `make ci-browser` | Complete browser regression set used by main CI |

### Chrome stability and density

`make check-chrome-slots` fails the fast lane when either shell nav template
loses `data-chrome="primary-nav"`, `data-chrome="search"`, or
`data-chrome="theme"`. `make ci-browser-chrome` then opens two packaged docs
pages and checks that the site header stays the same, visible rail labels stay
within 16 px type, 24 px line height and 40 px row height, and the header sits
outside the article swap target.

The browser job gets 10 minutes for pull requests and 20 minutes when it runs
the full suite. Both limits include installing Chromium and testing the pinned
htmx versions.

### Theme showcase destinations

The official `make ci-export` run uses `scripts/audit-showcase.sh` to fetch
the public home, docs and API pages for the four theme showcases over HTTPS.
It also fetches the search page and both linked results for each of the
eight homepage questions. The auditor checks section links against the
headings on those pages.
Each destination needs to return HTML directly with status 200. The URL
auditor checks references against these temporary sibling roots. Other
routes, canonical URLs and asset references still obey the normal base path
rules. Network failures fail this check. Local export itself stays offline.

## Migrated readers

Run `make ci-migrated-readers` with the development group and Playwright Chromium.
The [resolver](../scripts/reader_baselines.py) uses successful main-branch
Pages pushes and manual deployments for Chirp, Kida, Milo, Patitas, Pounce,
Rosettes and Zoomies. It reads each site's publisher files at the deployed
commit. Current is the most recently deployed version for that library.
Previous is the most recent deployment of a different version. A content
redeploy updates the source revision without displacing the previous release.
A new PyPI upload alone never advances a library.

The [matrix](../scripts/migrated_readers.py) fetches these exact Git objects
into a temporary directory. For offline source access, set `FURA_LIBRARY_REPOS`
to a directory containing local repositories named after the matrix keys,
including `milo-cli`. This uses the [reviewed pins](../config/reader-baselines.json)
unless a manifest is supplied. Local edits and current branches are ignored.

The [upgrade check](../scripts/reader_upgrade.py) verifies the consumer's
`site/publisher.txt` digest and the PyPI wheel hash. It installs two isolated
environments with the same locked dependencies, except that the candidate
also upgrades any locked dependency that no longer satisfies its requirements.
Each publisher exports a
separate copy of the same Git archive, including autodoc sources, under the
real deployment prefix. Missing sources, wheels, browser runtimes or required
routes fail the job. The archived fixture runs on the candidate only.

The lane compares routes, canonical URLs, catalog and search membership,
graph edges, HTML links and fragment targets across the full export. It checks
Markdown and per-page text downloads. Only versions through 0.6.3 allow removal of a
duplicate API title. Releases before 0.6.3 allow the new symbol browser and
generated parameter, field and return details. From 0.6.3 those details
must survive the upgrade. Only 0.6.1 allows corrections to Python signatures
and hidden special members. Old links to those members land at the public
owner without exposing the hidden text.
PDFs and the aggregate text corpus get path and nonempty checks only.

Run `FURA_READER_SNAPSHOT=previous make ci-migrated-readers` for the prior
version. Firefox CI checks both snapshots. To replay a run, download its
`reader-baselines` artifact and set `FURA_READER_MANIFEST` to the extracted
JSON file. This skips discovery. To replay the original historical comparisons
use `FURA_READER_MANIFEST=config/reader-baselines-legacy.json` with either snapshot.
A previous snapshot is skipped only when one of that library's site
presentation packs declares a valid `runtime` bound that excludes the Furatena
version under test, because that older site cannot build with the new runtime.
Each skip is a pytest skip with its reason, a job log notice, a line in the job
summary and a `skipped.txt` file in the uploaded reader reports. Current
snapshots are never skipped, and malformed or unknown bounds never cause a skip.
Both builds must run the Milo console and Pounce response trace on their homepages
and keep Plume Motion assets out of the reader.

For the Docs index, getting-started guide and available API index, the browser
compares titles, fragments and backlinks in both system modes. Independent
checks enforce the candidate column and title sizes, alignment, overflow,
link colors, open menu surface and keyboard focus. The candidate articles
and current homepages use the Pages theme audit to catch low contrast,
clipped code and toolbars covering examples before publication. Historical
releases remain comparison inputs and do not have to pass this audit. Generated Python
directories use the wider reference grid and symbol search in place of the
old outline. All original heading targets remain required. Authored indexes
keep the guide grid. Zoomies has authored reference guides and no generated API index.

Zoomies is the default reader test site. Its Pages build uses the released
publisher, Docs layout and Vanilla skin with only site identity, mounts and
content supplied by the library. Keep templates, navigation, recovery pages
and reader styling in Furatena. The [Plume journey for each library](../scripts/reader_journey.py)
runs against the candidate wheel on the current customer snapshot and again
on the public site after deployment. Historical comparisons keep their
original covers. The development group pins Plume's optional browser API.
Neither the customer site nor its publisher needs that dependency.

The theme audit, the official export layout check and the current reader journey
run Plume's wide-screen check on the homepage. The audit checks the cover even
when `--start` points to an article. Between 1440 and 5120 CSS pixels, look for
clipped headings, split words, isolated punctuation, added lines and text
columns losing more than 10% and 16 pixels of usable width. Reports identify
the URL, viewport and affected element. Fix the column padding or sizing before
forcing text onto one line.

The wheel includes the MIT-licensed Plume probe for offline checks. To refresh it,
copy `src/plume/static/wide-layout.js` from the tested Plume checkout to
`src/furatena/catalog/_wide_probe.js` unchanged, including its license. Run the
reader parity tests and `make ci-layout` after rebuilding the export. The probe
stays out of published browser assets.

The checks start with fresh contexts at 1440 × 768 and 390 × 844 in light
mode and 320 × 740 and 1366 × 768 in dark mode. They verify the packaged
presentation, visible appearance icon, install example before scrolling,
solid text contrast and document width on Zoomies. Custom sites must keep
their own main action in view, open its expected page on the first click
and retain visible search and theme controls. Check solid text and button
colors, including the update button on Chirp’s textured cover.

On an unknown URL the exported
recovery page must return HTTP 404. A library-specific query (such as
“Handshake” for Zoomies or “Verify” for Kida) must separate
the trail, title and section. The first click from the focused field must
reach the visible matching heading. A missing asset still fails. Gradients
that prevent a reliable contrast measurement require attention.

Inspect the stage, URL, engine and screenshot in the candidate or live report.
Home and recovery run independently, so a broken home does not hide a second
failure. To reproduce the candidate check locally after resolving the current
manifest, run the following from a development checkout.

```sh
PYTHON_GIL=0 uv run python scripts/reader_baselines.py --write build/reader-baselines.json
PYTHON_GIL=0 uv run playwright install chromium webkit
PYTHON_GIL=0 FURA_READER_MANIFEST=build/reader-baselines.json \
  FURA_READER_REPORT_DIR=build/readers FURA_READER_BROWSERS=chromium,webkit \
  uv run python -m pytest scripts/migrated_readers.py -k zoomies
```

The read-only [Firefox workflow](../.github/workflows/reader-upgrades.yml) runs
on Linux for relevant pull requests including drafts, merge groups, published
releases, manual runs and daily to catch library rollouts. It resolves one
manifest for the whole run and divides the pinned sites between jobs with `FURA_READER_SHARD`. Each artifact
contains per-library JSON with source and publisher hashes plus paired Docs
screenshots at 390px and 1440px. Inspect the changed measurements alongside the
images. Screenshot differences alone do not determine pass or failure.
To reproduce locally, install Playwright Firefox and run
`FURA_READER_BROWSERS=firefox FURA_READER_REPORT_DIR=build/readers make ci-migrated-readers`.

The release lane and package build set `FURA_READER_WHEEL_DIR=dist` to test
the wheel they upload. Omit it to build a fresh wheel locally. The package
build sets `FURA_READER_BROWSERS=chromium,webkit,firefox` before upload.
Chirp UI is deprecated, archived and excluded from releases. To reproduce
its old configuration locally, run
`FURA_INCLUDE_ARCHIVED_READERS=1 uv run python -m pytest scripts/migrated_readers.py -k chirp-ui`.

### Maintaining the reviewed pins

In GitHub Actions the resolver uses the read-only workflow token for Pages
history to avoid the shared anonymous API limit. The resolver omits credentials
on redirects, raw publisher files and PyPI requests. Browser tests receive
the resolved manifest without the token.

For a pinned library’s `site/publisher.in` or `site/publisher.txt`, a 502,
503 or 504 on the second raw download sends the final attempt to GitHub’s
Contents API. It requests the same file at the same commit without credentials.
The resolver still checks the publisher version, lock and published wheel.
A missing file or access error stops the read immediately.

Online runs write only `build/reader-baselines.json`. Failed lookups, conflicting
publisher files, changed reviewed wheel hashes and missing or yanked wheels
fail the run. The only automatic lock change allowed is the Furatena version.
For other dependency changes, review the new lock diff, publisher input, site
and published wheel before recording the reviewed hashes in the seed. Add new
migrated libraries to the resolver, manifests and coverage test.

To compare the offline pins with live deployments, run
`uv run python scripts/reader_baselines.py --check`. To refresh them explicitly,
run `uv run python scripts/reader_baselines.py --write config/reader-baselines.json`
and review the diff. Never derive the baseline from the candidate wheel.

### Production verification

[Library rollout](RELEASING.md#library-release-automation) checks the exact
deployment revision against the current regression baseline. It verifies the
GitHub Pages archive digest and compares the live homepage, Docs, getting
started, available API index and theme stylesheet byte for byte. The browser
then checks canonical URLs, headings, responsive layout, keyboard focus,
backlinks, Actions menus, code examples and interactive homepage playback.
Live title sizes follow the verified publisher version in `deployment.json`.
The candidate wheel uses the development layout even before its version bump.
When the layout changes, preserve the previous size expectations through the
last published version in [`title_size`](../scripts/migrated_readers.py).
For Rosettes, the browser waits for the selected engraving to decode before
comparing animation frames. A broken or invisible engraving still fails.
A failed site leaves evidence and does not prevent the other checks.

## Search discovery

After `make ci-export` the Pages workflow runs the [offline discovery audit](../.github/discovery/README.md) on `app/public` before assembling the separate redirect artifact. It measures the full exported link graph. The separate hosted checks cover production responses.

## Starter journey

The read-only Starter journey workflow tests the exact Git revision on Linux,
macOS and Windows. It creates a disposable project outside the checkout, edits
Markdown on disk, checks Chromium search at phone and desktop widths and
verifies the bookmarked section before and after a deliberate break. It also
checks that invalid configuration and a failed build preserve the previous output.
The final switch and rollback use two static directories served on loopback.
The workflow never publishes a package or changes a live deployment.

To repeat locally, install Chromium with `uv run playwright install chromium`
and run `uv run python scripts/check_starter_journey.py` on a pushed commit.
Set `STARTER_REVISION` to test a different full Git revision. The driver uses
the project's own environment for every starter command. The logged timing is
an automated smoke measurement. Record unassisted attempts separately.
