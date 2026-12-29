---
title: "Check documentation links and themes with fura check"
owner: platform-docs
reviewed_at: "2026-07-07"
description: "Run content checks locally and choose when CI needs the full application, theme and schema checks."
draft: false
weight: 30
lang: en
type: doc
tags: [check, lint, ci, validation]
category: operations
nav_title: "Check and lint"
---

Run `uv run fura check --content-only` after a Markdown edit. Run `uv run fura check` before deploying to include the application contracts checked by Chirp.

## Basic usage

```bash
uv run fura check                  # full check
uv run fura check --content-only   # skip hypermedia — content + views + theme
```

Exit code is non-zero when errors are found — suitable for CI.

## Content lint

Runs on every indexed page via Content IR:

| Rule | Example failure |
|------|-----------------|
| Broken internal links | `[missing](/docs/no-such-page/)` |
| Heading increment | `###` immediately after `#` |
| Empty links / headings | `[](url)` or `##` with no text |
| Directive contracts | Unclosed tabs, invalid step nesting |
| Unknown directives | `:::{unknown}` |
| Front matter | Unknown `collection:` id, invalid view kind |
| Cross-edition links | Link to a page on a different release channel |

Federated mounts: links like `/docs/foo` from a prefixed mount (e.g. shared at `/shared/`)
resolve against the correct mount prefix during check.

Strict edition mismatches:

```bash
fura check --strict-edition-links
```

## Hypermedia check

When not using `--content-only`, Furatena runs Chirp **`app.check()`**:

- Route references from templates (`hx-get`, `action`, …)
- Fragment target contracts
- Boosted-link audit — internal links must get `hx-boost` via `boost_doc_links`

## Theme lint

Validates `docs.yaml` theme config:

- Unknown `theme.id` or missing docs-core pack
- Missing vendor assets, favicon
- Kida view template context contracts

List installed theme packs:

```bash
fura theme list
```

## DCP validation

Live **`/catalog.json`** export is validated against **`catalog-v3.schema.json`**
shipped in `src/furatena/catalog/schemas/`.

## Try a broken guide

See how a release can build successfully and still break a reader’s bookmark.
This preview needs [uv](https://docs.astral.sh/uv/) and Git. PyPI 0.9.1 can
publish a guide but lacks this check. Start in a directory without a
`guide-preview` folder. The starter pins the Git revision it installs in
`pyproject.toml` so the local project and its Pages workflow use the same code.

<!-- fura:commands guide-preview -->
```sh
uvx --python 3.14t --from git+https://github.com/lbliii/furatena.git@main fura init guide-preview
cd guide-preview
uv run fura build
uv run fura evals --questions questions.json --public-dir public
```
<!-- /fura:commands -->

Look for **link: passed**. The other checks say **skipped** because this
run uses local HTML without a browser, a reader server or permission to run code.

1. Open `content/docs/guides/write-a-guide.md` and rename **Count the steps** to **Count each step**.
2. Repeat the last two commands. The build succeeds. The check fails on `#count-the-steps`, the link a reader saved.
3. Restore **Count the steps**. Repeat the build and check. Confirm the link passes again.

If you see `unrecognized arguments: --questions`, check `uv run fura evals --help`
inside the new directory. Keep an existing project intact and try the preview in
a fresh directory. A locally built wheel can share a version number with an older
PyPI package. Running the project can then install that older release.

[Report a problem](https://github.com/lbliii/furatena/issues/new) with the command,
the expected result, your OS and the package version or Git revision. Use a
minimal public example. Omit private questions, raw reports and credentials.

## Test a guide you already have

Use a Furatena build that lists `--questions` in `fura evals --help`. You
can keep your current Markdown repository and host. Start with a real reader
question and the page and heading that answer it. Save this as `questions.json`
beside your existing static output directory.

```json
{
  "version": 1,
  "cases": [{
    "id": "check-install",
    "edition": "2.8",
    "question": "How can I tell if the install worked?",
    "targets": ["/guides/install/#verify"],
    "source": "guides/install.md",
    "required": ["link"],
    "optional": ["search", "agent"]
  }]
}
```

Replace the example paths and edition. Check the generated HTML in `public/`.
Keep reports outside published files.

```sh
fura evals --questions questions.json --public-dir public --json > before.json
```

Rename the heading and rebuild. Repeat the command without redirecting output,
adding `--baseline before.json`. Restore the heading or deliberately change
the expected target after reviewing inbound links. A direct link check uses
the first target. It checks the file and requires a unique heading ID outside
templates, scripting fallbacks and HTML marked hidden. Use a browser preview
to check CSS visibility. A direct link cannot establish search
rank or the correctness of the instructions.

### Check a search result

Install Playwright in the same environment as Furatena, install Chromium with
`python -m playwright install chromium` and start a trusted preview.
For a search page under a project subpath, try the following command.

```sh
fura evals --questions questions.json --preview http://127.0.0.1:8001/manual \
  --search-path '/search/?q={question}&edition={edition}' \
  --result-selector 'a.result' --empty-selector '.no-results'
```

Set the selectors to the first result link and the visible empty state on
your site. Omit the selector and search path flags for the default static
Furatena reader. For versioned sites, use a preview pinned to the edition
or pass the edition in the search URL. Targets are relative to the preview
base. List other acceptable destinations in `targets`. For a question with
no supporting evidence replace `targets` with `"abstain": true` and require
`search` or `agent`. A timeout or missing tool cannot satisfy that case.

### Check the cited passage and example

Add `--reader https://docs.example.org` to check the public reader’s first
answer and fetch its citation at the returned revision. This requires the
public MCP tools on a live server. A static export has no agent endpoint.
The report can contain questions, destinations and quoted passages. Use
approved public questions and keep the results private.

For a Python guide, add `"example": "guides/install.md"` and include
`"example"` in the checks. Paths are relative to the question file. Review
**every example in the file** before opting in with
`--run-reviewed guides/install.md` from the repository root. Execution uses
your permissions. Keep it off untrusted contributions. Change an expected
output while keeping the heading to see the difference between navigation
and [executable examples](/docs/operations/documentation-contracts/).

Use `--category check-install` to select a case ID. For `fura.evals.input`,
check the file version, case IDs, required checks and target paths. A failed check, an
unavailable required check or an empty selection exits nonzero. An optional
check can be skipped when unavailable. Move a check into `required` to insist
on coverage before publication.

## Retrieval regression gate

When a check fails, [read a release query and a no-result case side by side](/agents/#why-an-agent-cites-the-wrong-page)
before changing the threshold. A missing result can be the expected outcome.

`fura evals` compares the versioned known-answer dataset with its packaged
Recall@3, MRR, no-result, stale-answer, and private-leak thresholds. An
unapproved regression emits `fura.evals.retrieval_regression` and exits with a
validation error. Restore the metric or pass
`--approve-retrieval-regression "reason"` for an intentional, auditable
transition.

## Query and structure

Inspect indexed structure without opening the browser:

```bash
fura query --directive tabs
fura query --mount furatena --tag concepts
```

At freeze, **`structure.json`** captures a flat directive + heading index with source lines.

## Migration readiness

Before switching a corpus over, run:

```bash
fura migrate --report --json
```

The migration report reuses `fura check` diagnostics and adds format compatibility
findings for MDX, RST, and MyST. JSON output groups findings by severity, source
path, construct, and suggested action so teams can triage unsupported constructs
and risky links before applying migrations.

For a browser view while authoring locally, run `fura serve` and open
`/docs/_author/dashboard`. The dashboard lists mounts, source formats, page counts,
freshness, and lint blockers without requiring cloud services.

## Recommended CI job

```bash
uv sync --group dev
uv run fura check --content-only   # fast corpus gate
uv run fura check                  # full gate before release
```

## Next

→ [[docs/operations/deploy|Deploy]] — environment variables and production URLs.
