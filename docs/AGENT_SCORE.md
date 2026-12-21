# Agent-readiness score operations

Furatena measures a local static export and the public Railway site with
`afdocs@0.18.7`. The workflow is pinned because afdocs is pre-1.0 and its check
IDs, scoring, and output contract may change between minor releases.

This scorecard checks whether clients can consume the published site. To
measure which sources a question retrieves, see [retrieval architecture](RETRIEVAL_ARCHITECTURE.md)
and [the local MCP walkthrough](AGENT_WORKFLOWS.md#verify-a-retrieval-change).
Neither check executes a developer task with a model.

## Check the stack

[Stack agent readiness](https://github.com/lbliii/furatena/actions/workflows/stack-agent-score.yml)
runs daily and on demand. Open a site's job summary for the score. Download
its `afdocs-<site>` artifact for the sampled URLs, diagnostics and fixes.
The first run used the homepage, docs index, installation, quickstart,
architecture and reference pages. Plume uses its getting started, pages,
format and CLI guides for the last four slots.

| Site | Score floor | Coverage reported by afdocs |
| --- | ---: | ---: |
| Chirp | 95 | 92% |
| Kida | 96 | 87% |
| Milo | 96 | 86% |
| Patitas | 96 | 92% |
| Plume | 95 | 84% |
| Pounce | 95 | 79% |
| Rosettes | 96 | 97% |
| Zoomies | 95 | 68% |

Coverage uses the site's full public sitemap. It answers a different question
from the page sample. On December 20, 2026, afdocs flagged 147 of 1,379 sitemap
entries across these sites. Of those, 131 were release URLs. Direct inspection
found 49 of the flagged pages already linked, including 46 release notes.
After stripping `.md`, afdocs can mistake a version suffix for a file
extension or treat a page named `index` as its parent. Check the mount
index and follow the link before assuming a page is missing.

The stack workflow checks each score floor. `scripts/check_stack_scores.py`
also compares each check against the static contract with the starting
warnings and failures for that site. An improvement in one check cannot
hide a regression in another. For a new library, add its name and measured
floor to the matrix and review its evidence. The tests compare this list
with the active reader rollout plus Plume.

## Audit a public deployment

The [reusable action](../.github/actions/afdocs/action.yml) accepts a
trusted HTTPS publication URL. Keep the project prefix, such as `/kida`.
The action reads public sitemap entries under that URL and chooses up to
six pages. It follows only the site's own mount sitemaps. For a custom
sitemap or a stable comparison across releases, set `paths` to a
comma-separated list such as `/,/docs/,/docs/install/`. The action
adds the project prefix. Set `minimum` to fail below a chosen score,
or leave it at zero for reporting. Invalid reports and execution errors
fail even without a minimum. Each job retains its JSON for 30 days.

Use a clean runner with no credentials. The auditor requests the public
site and runs a pinned npm package. Never pass a preview token or a URL
supplied by a pull request. A public score cannot establish that private
documentation is isolated. Keep the access and visibility tests.

## What a new site gets

An unchanged minimal starter scored **100/100** in frozen preview and
**96/100** when served locally as static files with the same ten-minute cache
header as GitHub Pages. Both checks used afdocs 0.18.7 and sampled six of the
starter's seven pages. These measurements apply to the starter’s example content.
The author server includes editing controls and is unsuitable for a public audit.

| Furatena supplies | You supply |
| --- | --- |
| HTML, Markdown downloads and links between them | The title, a useful description and the actual guide in Markdown |
| Sitemaps and public mount indexes behind `llms.txt` | The production URL, including any path prefix, and which pages count as documentation |
| Markdown negotiation in live mode | Hosting that preserves the request and response headers |
| An audit job in new GitHub Pages workflows | A public Pages deployment, or a job in your existing deployment workflow |

When you have a `docs/` directory, an article outside it can join the
documentation index with `type: doc`. This affects search, too. Check
whether release notes belong in the results before changing their type.

In temporary Zoomies exports with the same hosting and sample, afdocs
recognized 19 of 28 sitemap pages by default. Marking the release pages as
documentation added the links, but afdocs recognized only 20 pages.
Advertising the existing `/index.md` files for dotted names brought the
count to 27 and the score from 95 to 96. The homepage remained outside the
documentation collection. The published Zoomies site was unchanged.

### Existing repositories

Add a separate job after your deployment. This example runs only on a
public repository’s default branch. Replace the example URL with the public
address that appears in the sitemap. The audit needs no repository checkout,
API key or publishing permission.

```yaml
  agent-score:
    needs: deploy
    if: github.event.repository.private == false && github.event_name == 'push' && github.ref_name == github.event.repository.default_branch
    runs-on: ubuntu-latest
    permissions: {}
    steps:
      - uses: lbliii/furatena/.github/actions/afdocs@e7c6982c82b410619c19015c4a4bfb0c39c4c58a
        with:
          url: https://example.github.io/guide
```

For another CI provider, use the same [Python runner](../.github/actions/afdocs/score.py)
after deployment with Python 3.14 and Node 24 available. From this checkout:

```sh
python3 -I .github/actions/afdocs/score.py https://example.github.io/guide --output afdocs.json
```

The runner fetches the site and runs afdocs through `npx`. Keep the JSON with
the deployment. Ordinary local builds do not run the auditor.

## Current baseline

The score and check thresholds in `config/afdocs-baseline.json` come from GitHub
Actions run `29110881180` on 2026-07-10. Six equivalent curated pages were
checked on each channel against Agent-Friendly Documentation Spec v0.5.0.

See [`STATIC_VS_LIVE_AGENT_READINESS.md`](STATIC_VS_LIVE_AGENT_READINESS.md)
for the channel capability analysis and publishing recommendation behind this
scorecard.

| Channel | URL | Score | Grade | Pass | Fail | Skip |
| --- | --- | ---: | --- | ---: | ---: | ---: |
| Static | `http://127.0.0.1:8765/furatena` | 96 | A | 19 | 1 | 3 |
| Live | `https://furatena.dev` | 98 | A | 19 | 1 | 3 |

The live check uses the public host named in the sitemap. The July run used
Railway’s service alias. Both serve the same app, but afdocs only counts sitemap
URLs on the host it checks. Changing the host preserves the July thresholds.

The workflow builds a fresh static site under `/furatena` and serves it
on the runner’s loopback interface with HTTP/1.1. The comparison uses
the same six paths, score floor and individual checks as the original
Pages deployment. The Pages redirect files are separate from this build.

The workflow requires live requests with `Accept: text/markdown` to return
Markdown. The static server returns HTML at the page URL. The July baseline
also recorded a live cache-header failure. Improvements are allowed. A lower
score, a worse check result, a changed check list, a tool or spec change, or
loss of the negotiation split fails the job.

## Workflow

`.github/workflows/agent-score.yml` runs:

- after a successful `main` validation and Pages deployment;
- every Monday at 06:17 UTC;
- by manual dispatch; and
- on pull requests that change the score workflow, comparator, baseline, or tests.

The workflow runs afdocs in a GitHub-hosted Node.js 24 runner. It uses a curated
six-page sample so results are repeatable and page-level scores remain meaningful.
The CLI may exit nonzero for known failed checks; the comparator, rather than the
raw CLI exit code, owns the regression decision.

Every run uploads a 90-day `agent-score-<run>-<attempt>` artifact containing:

- raw afdocs JSON for each channel;
- each raw CLI exit code as JSON;
- a combined report with scores, categories, diagnostics, and per-check details;
- a machine-readable regression result; and
- in record mode, a candidate baseline.

The GitHub job summary shows both scores and any regression messages. The job
itself fails when `scripts/check_afdocs_scores.py` reports a regression.

## Updating the baseline

Do not edit scores or statuses merely to make CI pass. A baseline update is a
review decision tied to a deliberate site, afdocs, or specification change.

1. Change the pinned afdocs version or deployed behavior in its own PR.
2. Run record mode after the workflow exists on the default branch:

   ```console
   gh workflow run agent-score.yml -f mode=record
   ```

3. Download the run artifact and inspect both raw reports, the combined report,
   and `afdocs-baseline.candidate.json`.
4. Confirm the live channel still passes content negotiation and the static export
   remains a documented non-pass.
5. Replace `config/afdocs-baseline.json` with the reviewed candidate and rerun
   the workflow in `check` mode.

Score improvements and check-status improvements do not require a baseline
change. Keeping the older floor preserves the ratchet; update it later only when
the team intentionally wants the stronger result to become mandatory.
