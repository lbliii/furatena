---
title: First GitHub Pages deploy
description: Publish Markdown with GitHub Actions, check your GitHub Pages URL and trace stale search results to a specific build.
weight: 35
lang: en
type: doc
tags: [github-pages, deploy, base-url, base-path, troubleshooting]
category: onboarding
---

# First GitHub Pages deploy

For a site made with `fura init`, the workflow is already in
`.github/workflows/docs.yml`. Put the contents of `my-docs` at the root
of your GitHub repository, including `.github/`. Choose **Settings → Pages →
GitHub Actions** and push to the default branch. When the deploy job finishes,
open its URL and search for `checkpoint` if you followed the
[first guide](/docs/get-started/one-edit/).

New starters include a [guide check](/docs/operations/check-and-lint/#test-a-guide-you-already-have)
in `questions.json`. Replace the sample destination when you replace the
starter guide. If copying the workflow to an existing site, add the file
next to `docs.yaml` before enabling the check.

To check the project URL locally before pushing, run these commands from
the project root. Replace `OWNER` and `REPOSITORY` with your GitHub names.

```sh
export FURA_BASE_URL="https://OWNER.github.io/REPOSITORY"
export FURA_BASE_PATH="/REPOSITORY"
uv run fura check --content-only --warnings-as-errors
uv run fura build --full
uv run python -m furatena.catalog.artifact_audit public \
  --site-url "$FURA_BASE_URL" --base-path "$FURA_BASE_PATH"
```

The detailed walkthrough below uses a repository with the site in `app/`.
For a root project, keep using `public/` and `frozen/` and omit `--app-root app`.

## 1. Verify the source locally

`fura` checks for free-threaded Python when it starts:

```bash
uv run fura --app-root app check --content-only --warnings-as-errors
```

Fix source diagnostics before building. A successful source check does not prove
that public URLs are based correctly, so the artifact gets a second verification
after export.

## 2. Set the public URL contract

Replace `OWNER` and `REPOSITORY` once in each value:

```bash
export FURA_BASE_URL="https://OWNER.github.io/REPOSITORY"
export FURA_BASE_PATH="/REPOSITORY"
```

`FURA_BASE_URL` is the canonical public origin, including the Pages project path.
`FURA_BASE_PATH` is the path prefix used by links and assets. For a user/organization
site at `https://OWNER.github.io/`, use an empty base path and that root URL instead.

## 3. Build the site from scratch

```bash
uv run fura build app/public \
  --full \
  --base-url "$FURA_BASE_URL" \
  --base-path "$FURA_BASE_PATH"
```

The build includes `.nojekyll`, HTML, hashed assets, search/catalog/agent sidecars,
`sitemap.xml`, and `channels.json`.

## 4. Crawl the exact production artifact

```bash
uv run python -m furatena.catalog.artifact_audit app/public \
  --site-url "$FURA_BASE_URL" \
  --base-path "$FURA_BASE_PATH"
```

The crawler follows HTML, JSON, XML, and navigable text references. It reports the
source artifact and public referrer for missing targets, escaped project paths,
repeated project paths, and incorrect canonical origins. This is the reliable local
verification step for a subpath deployment.

The crawler also checks links to sections on HTML pages. For projects that
share a host, add `--sibling-site /guide=../guide/public` to the command
for each sibling export. A link such as `https://example.github.io/guide/#install`
must reach a page and section in that local build. Unregistered project paths,
root-relative escapes, assets, canonical URLs and sitemaps stay subject to the
current project's base path. The crawler makes no network requests.

## 5. Add the Pages workflow

This is the workflow `fura init` writes, shown for an app in `app/`.
Sites made with `fura init` already have it as `.github/workflows/docs.yml`.

<!-- fura:commands github-pages-workflow layout=app -->
```yaml
name: docs

on:
  push:
  pull_request:
  workflow_dispatch:

permissions:
  contents: read

concurrency:
  group: docs-${{ github.event.pull_request.number || github.ref }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}

jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: astral-sh/setup-uv@v8.2.0
        with:
          python-version: "3.14t"
      - run: uv sync --python 3.14t
      - run: uv run fura --app-root app check --content-only --warnings-as-errors
      - name: Build for GitHub Pages
        env:
          FURA_BASE_URL: ${{ vars.FURA_BASE_URL }}
        run: |
          if [ -z "$FURA_BASE_URL" ]; then
            host="$(printf '%s' "$GITHUB_REPOSITORY_OWNER" | tr '[:upper:]' '[:lower:]').github.io"
            repo="${GITHUB_REPOSITORY#*/}"
            export FURA_BASE_URL="https://$host"
            if [ "$(printf '%s' "$repo" | tr '[:upper:]' '[:lower:]')" != "$host" ]; then
              export FURA_BASE_URL="$FURA_BASE_URL/$repo"
            fi
          fi
          uv run fura --app-root app build
      - name: Check guide destinations before publishing
        run: uv run fura --app-root app evals --questions app/questions.json --public-dir app/public
      - uses: actions/upload-pages-artifact@v5
        with:
          path: app/public

  deploy:
    if: github.event_name != 'pull_request' && github.ref_name == github.event.repository.default_branch
    needs: build
    runs-on: ubuntu-latest
    permissions:
      pages: write
      id-token: write
    outputs:
      page_url: ${{ steps.deployment.outputs.page_url }}
    environment:
      name: github-pages
      url: ${{ steps.deployment.outputs.page_url }}
    steps:
      - name: Deploy to GitHub Pages
        id: deployment
        uses: actions/deploy-pages@v5

  agent-score:
    needs: deploy
    if: github.event.repository.private == false && vars.FURA_AGENT_SCORE != 'off'
    runs-on: ubuntu-latest
    timeout-minutes: 10
    permissions: {}
    steps:
      - uses: lbliii/furatena/.github/actions/afdocs@e7c6982c82b410619c19015c4a4bfb0c39c4c58a
        with:
          url: ${{ vars.FURA_BASE_URL || needs.deploy.outputs.page_url }}
```
<!-- /fura:commands -->


In repository **Settings → Pages**, choose **GitHub Actions** as the source. Push
to the default branch. When the deploy job finishes, open its environment URL.

## 6. Check what an agent can read

On a public repository, the **agent-score** job reads the published sitemap,
then runs afdocs against up to six pages. Open the job summary for the score
or download the **agent-readiness** artifact for page URLs and fixes. A low
score does not undo a deployment.

GitHub Pages serves Markdown at explicit `.md` URLs. Expect a finding about
content negotiation even when those files work. For missing pages, check
[which guides belong in the index](/docs/operations/consume-agent-outputs/).
Set the repository variable `FURA_AGENT_SCORE` to `off` to skip the job.
Private repositories and pull requests skip it automatically.

## Troubleshooting

### A link contains `/REPOSITORY/REPOSITORY/`

This is a doubled prefix. Keep the repository name once in `FURA_BASE_URL` and
once in `FURA_BASE_PATH`; do not append the base path to command arguments or
content links. Rebuild from clean directories and rerun `artifact_audit`. Its
`repeated-base-path` finding names the offending file and link.

### The deployed site shows old pages or assets

Delete both `app/frozen/` and `app/public/` before rebuilding. A stale frozen graph
can preserve old content; a stale public directory can preserve removed routes or
hashed assets. The workflow above always cleans both. Confirm the Pages run uploaded
the artifact from the current commit rather than a previous successful run.

### The crawler reports `missing-target` or `escaped-base-path`

Run `fura check --content-only --warnings-as-errors` first to repair source links.
Then use the crawler's source/referrer pair to find generated-only failures. Root
links must resolve beneath `/REPOSITORY/`; links that intentionally leave the site
must use a complete `https://` URL. Rebuild and rerun the crawler before pushing.

### Canonical URLs point at localhost or the wrong repository

Set `FURA_BASE_URL` before `fura build` and pass the same value to the artifact
audit. Clear stale output and rebuild; canonical, Open Graph, sitemap, and JSON
URLs are generated from that value.

### Why does documentation search still show the old version?

Suppose a teammate can read your new upgrade instructions, but search keeps
sending them to the old command. Start with one heading you can follow from
Markdown to the deployed index. This separates a stale export from a stale
browser tab.

```text
Markdown commit ──► Pages build ──┬──► guide HTML
                                 └──► search.json
                                       │
                        same artifact ─┴──► Pages URL ──► search box
```

In a fresh `fura init` project, append this section to
`content/docs/guides/write-a-guide.md`. Use a heading that appears only once.

```markdown
## Archive checkpoint

Export your notes before upgrading.
```

Run `uv run fura build --full` from the project root. Save the following as
`check_search.py` next to `docs.yaml`. The check looks for the heading **on
the intended guide**. A match on an archived copy alone would be misleading.

```python
import json
from pathlib import Path
from urllib.parse import urlsplit

out = Path("public")
route = "docs/guides/write-a-guide/"
heading = "Archive checkpoint"
html = (out / route / "index.html").read_text(encoding="utf-8")
index = json.loads((out / "search.json").read_text(encoding="utf-8"))
expected = urlsplit(index["base_url"]).path.rstrip("/") + "/" + route
if heading not in html:
    raise SystemExit("Heading missing from guide HTML")
for entry in index["entries"]:
    if urlsplit(entry["url"]).path != expected:
        continue
    for section in entry["sections"]:
        if section["heading"] == heading:
            print(entry["url"] + "#" + section["anchor"])
            break
    else:
        continue
    break
else:
    raise SystemExit("Heading missing from the current search entry")
```

Run `uv run python check_search.py`. The printed URL ends in
`/docs/guides/write-a-guide/#archive-checkpoint`. Open it and confirm the
first sentence. To repeat the check on every push, insert this step in the
generated `.github/workflows/docs.yml` after **Build for GitHub Pages** and
before `actions/upload-pages-artifact`. For the `app/` layout above, change
`Path("public")` to `Path("app/public")`.

```yaml
      - name: Verify the guide and its search entry
        run: uv run python check_search.py
```

| Last place the heading appeared | Next check |
|---|---|
| Markdown only | Compare the workflow commit with your edit and confirm the guide is public. |
| HTML only | Check the active channel and the entry URL in `search.json`. Rebuild the full catalog from that commit. |
| Both files in Actions | Open `search.json` under the deployed project prefix. Compare the URL and heading with the artifact from the same run. |
| Both files on Pages | Reload with browser caching disabled and inspect the index requests in the Network tab. Check the selected version and search filters. |

Keep a stable heading from your own guide in the long-running check. This
test covers the site's own search export. External search engines refresh
their indexes independently.

## Next

Read [Deployment profiles](/docs/operations/deployment-profiles/) before moving
from static Pages to a live or self-hosted deployment.
