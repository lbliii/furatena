# Maintenance Baseline (60-Day GitHub Actions Snapshot)

Captured on **2026-12-24** from `lbliii/furatena` GitHub Actions history (up to the most recent 100 completed runs per workflow within the last 60 days). Use this baseline for weekly flaky-test, CI-speed, and tech-debt maintenance routines.

## 1. CI workflow duration baseline (p50 / p90)

Durations are measured from `run_started_at` to `updated_at` for completed runs (`success` or `failure`).

| Workflow | File | Runs sampled | Date window (UTC) | Pass / Fail | Reruns (`attempt > 1`) | p50 | p90 |
|---|---|---:|---|---:|---:|---:|---:|
| Validate and deploy Furatena | `pages.yml` | 60 | 2026-12-20 .. 2026-12-24 | 42 / 18 | 4 | 14.2m (853s) | 21.1m (1266s) |
| Reader upgrades | `reader-upgrades.yml` | 76 | 2026-12-20 .. 2026-12-24 | 70 / 6 | 3 | 4.3m (260s) | 6.2m (372s) |
| Portable Markdown | `portable-stack.yml` | 64 | 2026-12-20 .. 2026-12-21 | 64 / 0 | 0 | 7.8m (471s) | 10.4m (625s) |
| Report Furatena PR preview | `preview-report.yml` | 79 | 2026-12-20 .. 2026-12-21 | 67 / 12 | 5 | 3.7m (221s) | 6.2m (371s) |
| Publish proprietary image | `private-image.yml` | 100 | 2026-12-15 .. 2026-12-21 | 97 / 3 | 0 | 4.2m (250s) | 4.7m (281s) |
| Rehearse next Furatena release | `release-rehearsal.yml` | 39 | 2026-12-19 .. 2026-12-22 | 32 / 7 | 0 | 7.4m (445s) | 10.9m (652s) |
| Track agent-readiness scores | `agent-score.yml` | 20 | 2026-12-20 .. 2026-12-24 | 20 / 0 | 1 | 0.9m (55s) | 2.2m (135s) |
| Monitor live deployment SLOs | `live-slo.yml` | 29 | 2026-12-13 .. 2026-12-24 | 29 / 0 | 0 | 0.3m (20s) | 0.6m (35s) |

*Note:* High commit velocity means the 100-run API page covers ~4–11 days for high-frequency workflows. Weekly routines should query by `created=>=YYYY-MM-DD` if a wider window is needed.

## 2. Flaky-test and flaky-job inventory

Signals included: (a) runs that failed on attempt 1 and passed on rerun (`attempt > 1`), and (b) identical `(workflow, head_sha)` pairs that both failed and passed without code changes.

### A. Failed then passed on rerun (`attempt > 1`)
| Date (UTC) | Run ID | Workflow | Event | SHA | Failed job(s) on attempt 1 | Attempt 2+ |
|---|---|---|---|---|---|---|
| 2026-12-18 | `50411002077` | Validate and deploy Furatena | `push` | `59f5d0f6` | `PDF` (plus deterministic `Author browser flows`) | `PDF` passed on attempt 2; `Author browser flows` failed again |
| 2026-12-21 | `50722923135` | Validate and deploy Furatena | `pull_request` | `8c45b632` | `Image` | Passed |
| 2026-12-21 | `50719701663` | Validate and deploy Furatena | `pull_request` | `5ec7bc44` | `Fast lint and unit checks` | Passed |
| 2026-12-21 | `50703595183` | Validate and deploy Furatena | `pull_request` | `50cbfc95` | `Package and CLI smoke` | Passed |
| 2026-12-20 | `50685426232` | Validate and deploy Furatena | `pull_request` | `797453da` | `Fast lint and unit checks` | Passed |
| 2026-12-21 | `50703595337` | Reader upgrades | `pull_request` | `50cbfc95` | `Firefox on migrated libraries (current, 1/3)` | Passed |
| 2026-12-20..21 | `50719701633`, `50700963920`, `50696027989`, `50691861933`, `50685424446` | Report Furatena PR preview | `pull_request_target` | various | Preview report transient failures (5 reruns) | Passed |

### B. Same `(workflow, SHA)` passed and failed across separate runs
| Workflow | SHA | Failing run(s) | Passing run(s) | Failed job |
|---|---|---|---|---|
| Validate and deploy Furatena | `73e164aa` | `51051820676` (`schedule`) | `50735195732`, `50798440254`, `51324312737`, `51579332787` | `Author browser flows` |
| Reader upgrades | `73e164aa` | `50805146712` (`schedule`) | `51059479670`, `51329651831`, `51584182246` | `Firefox on migrated libraries (previous, 3/3)` |
| Inspect and clean orphaned Actions runs | `73e164aa` | `50928830893`, `51186496242`, `51334990728`, `51450765754` | `50812272006`, `51063571107`, `51588295029` | Scheduled cleanup job |
| Report Furatena PR preview | `76ff396e` | `50697542406` | `50697041823` | Preview report |

## 3. CI parity analysis (PR #867 post-merge failure)

- **Incident:** PR #867 passed all checks at `4fd71947`, then push run `50411002077` on squash-merge commit `59f5d0f6` failed on `Author browser flows` and `PDF`.
- **Root cause 1 (`Author browser flows` — real PR vs push gap):**
  - `.github/workflows/pages.yml` runs `make ci-browser-smoke` (`-m "browser and browser_smoke"`) on `pull_request` (10m timeout) and `make ci-browser-full` (`-m "browser and browser_full"`) on `push` / `merge_group` / `schedule` (20m timeout).
  - `test_reader_palette_and_sibling_navigation` (`tests/test_reader_parity.py:437`) is marked `browser_responsive` + `browser_full`, **not** `browser_smoke`. It never ran on PR #867.
  - Running `ci-browser-full` directly on `pull_request` currently conflicts with `tests/test_ci_lanes.py:155`, which asserts the 10-minute PR timeout, while `Author browser flows` full-lane runs take **9.5–11.4 minutes** on `ubuntu-latest` (e.g. `50411002077`: 9m33s, `50735195732`: 11m22s, `51579332787`: 10m09s).
- **Root cause 2 (`PDF` — flaky):**
  - `make ci-pdf-proof` runs identically on `pull_request` and `push`. On `50411002077`, `PDF` failed on attempt 1 and passed on attempt 2 without code changes.
- **Recommendation — enable GitHub Merge Queue on `main`:**
  - `pages.yml` and `scripts/ci_event_plan.py` **already implement `merge_group`**, which runs `make ci-browser-full` under the 20-minute timeout.
  - Currently `gh api repos/lbliii/furatena/rulesets` returns `[]` (no active ruleset or merge queue).
  - Enabling a GitHub merge queue on `main` requiring the `Furatena CI` gate closes the `ci-browser-full` parity gap before merge **without** slowing down every PR push or weakening `tests/test_ci_lanes.py`.
  - Alternative (if a merge queue is not desired): explicitly approve updating `tests/test_ci_lanes.py` to raise the PR `browser` timeout to 20 minutes and run `make ci-browser-full` on `pull_request`.
