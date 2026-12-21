---
title: "Configure Furatena deployment URLs and release channels"
owner: security-operations
reviewed_at: "2026-07-07"
description: "Set the public URL and channel before exporting so links and canonical metadata point to the deployed version."
draft: false
weight: 40
lang: en
type: doc
tags: [deploy, github-pages, seo, channels]
category: operations
nav_title: "Deploy"
---

Set `FURA_BASE_URL` to the public site address and `FURA_CHANNEL` to the version you plan to publish. Set both **before** you freeze a live Chirp app or build the static site. Otherwise the exported links can point to your development server.

For a first project-site deployment with a complete GitHub Actions workflow and
recovery steps, follow [[docs/get-started/first-github-pages-deploy|First GitHub Pages deploy]].

For a private review link before publication, follow
[Live previews for pull requests](/platform/governed-pr-previews/).
You can keep the released site on Pages.

## Environment variables

| Variable | Purpose |
|----------|---------|
| **`FURA_BASE_URL`** | Public origin for canonical, OG, sitemap, and JSON exports |
| **`FURA_CHANNEL`** | Active release channel (`latest` or a release id) |
| **`FURA_WORKERS`** | Parallel indexing pool size (default `min(cpu, 8)`) |
| **`FURA_SERVER_WORKERS`** | Pounce serving-process count (`1` for the volume-backed Railway private image; unset/automatic locally) |
| **`FURA_FROZEN=1`** | Legacy alias for preview mode |
| **`FURA_MODE=author`** | Legacy alias for author mode |

Example:

```bash
export FURA_BASE_URL=https://lbliii.github.io/furatena
export FURA_CHANNEL=latest
uv run fura build --workers 8
```

## Rebuild after a paragraph edit

Run `fura build --incremental` with the same URL, base path and output options
as the previous build. A local single-mount project can reuse the frozen pages
when one Markdown body changes and the structure and dependencies stay intact.
A heading, link, front matter or configuration change can trigger a full catalog
rebuild. Use `fura build --full` to rebuild from source before a release.

The first eligible edit makes a staging copy. Subsequent edits can use the
previous publication kept in `.docs-cache/export-stage/`. Allow space for one
extra copy of the site. Furatena checks the cached files before writing and
falls back to fresh staging if they differ. A full build clears this cache.
Publish only `public/`. The private cache can contain older page versions.

## Keep release dates and subscribers

For an existing release feed, add `--release-feed` to `fura build`. This
writes `rss.xml` at the project root and advertises it in the HTML head. Leave
the flag off for sites without a feed. For example, save this release as
`releases/1.2.0.md` in the content directory.

```markdown
---
title: Release 1.2.0
description: Faster builds for large projects
type: doc
date: 2026-06-15
---

Incremental builds now reuse unchanged pages.
```

A valid calendar `date` becomes `datePublished` in the page's TechArticle
metadata, even without a feed. Rebuild old catalogs with `fura build --full`
to capture the dates. The feed includes dated public pages under `releases/`
in the active edition. It uses midnight UTC and orders the newest days first.
The item link includes the full origin. The item ID is the project-prefixed
path, such as `/REPOSITORY/releases/1.2.0/`. Keep that path stable for subscribers.
Changing `date` does not schedule publication or grant access to a draft.

If a staging script already creates RSS or edits JSON-LD, remove those steps
when adopting the flag. Check the staged feed and a release link before publishing.

## Check navigation during a migration

Run these optional checks on the directory you will actually upload, including
any standalone HTML added after export. Set `FURA_BASE_PATH` to the project
path, such as `/REPOSITORY`, or leave it empty at the domain root.

```bash
uv run python -m furatena.catalog.artifact_audit app/public \
  --site-url "$FURA_BASE_URL" --base-path "$FURA_BASE_PATH" \
  --search-coverage --check-boost
```

`--search-coverage` compares public catalog and search entries by node ID.
It reports missing pages by section, excluding the homepage. A landing page
can be absent by design. For a release or tutorial outside `docs/`, set
`type: doc` on the individual page and rebuild. Check its visibility and
edition if it is still absent. The report does not change search or fail the build.

The guide shell uses boosted navigation to replace just `#page-root`.
A standalone HTML page can open directly but appear empty after a click if
it lacks that element. Use a full browser navigation at that boundary.

```html
<a href="/REPOSITORY/tags/1.2.0/" hx-boost="false">Version 1.2.0</a>
```

`--check-boost` fails on boosted links that select `#page-root` from a local
HTML target without it. It checks the exported markup. Also click through to
the standalone page and back with JavaScript enabled.

## URL rewrites

Legacy deploy prefixes map to app routes via **`data/url_rewrites.yaml`**:

```yaml
prefixes:
  - from: /furatena/docs/
    to: /docs/
  - from: /furatena/
    to: /
```

Useful when GitHub Pages serves under a subpath but local dev uses root paths.

## Federated deploys

Multi-mount sites export a **`registry.json`** with per-mount shards under
`frozen/mounts/<id>/`. The default mount serves `/`; secondary mounts use `url_prefix`
(for example `/shared/`).

## Machine-readable endpoints

Agents and tooling can consume live or frozen exports:

| URL | Format |
|-----|--------|
| `/catalog.json` | DCP v3 graph |
| `/search.json` | Keyword search index |
| `/semantic.json` (frozen) | Embedding vectors |
| `/tools.json` | Agent tool manifest |
| `/channels.json` | Publication channel manifest for live, static, agent, and PDF outputs |
| `/deployment-profiles.json` | Local, static, cloud, and self-hosted deployment profiles |
| `/llms.txt` | Page index for LLMs |
| `/robots.txt` | Crawler rules and absolute sitemap URLs |
| `/sitemap.xml` | Sitemap index for the current documentation |
| `/objects.inv` | Sphinx-compatible inventory |

Set **`FURA_BASE_URL`** so these URLs resolve correctly in exported JSON.

`channels.json` records the active docs channel, site identity, public/protected page
counts, source/catalog/theme fingerprints, canonical URLs, and output artifacts. It
uses deployment manifest schema v3, the same `furatena.deployment` envelope used by
`freeze.manifest.json`, `export.manifest.json`, and PDF `manifest.json`: inspect
`target`, `mode`, `artifacts`, `fingerprints`, and `sync` before target-specific
fields. PDF is advertised as `planned` until PDF artifacts exist, then the PDF
channel lists the generated files.

### Does a renamed chapter update llms.txt?

Your first chapter is called **Install**. You change the title and heading
to **Quick start** but keep the filename `install.md`. A link checker
still gets a successful response from the old list. Anyone looking for
“Quick start” in that list comes up empty.

If you curate the list by hand, the rename needs a second edit. Furatena
builds the chapter list from the same catalog as the manual. Here is what
changed on a fresh export of a one-page handbook.

| Where you look | First build | After the rename |
|---|---|---|
| Saved copy of the original list | Install | Install |
| Generated chapter list | Install | Quick start |
| Chapter address | `/install.md` | `/install.md` |

Follow the link one level deeper than the root file to see the change.

```text
/llms.txt             Handbook
    └─ /llms/manual.txt   Quick start
           └─ /install.md
```

[Open the one-page handbook](https://github.com/lbliii/lbliii/tree/main/labs/examples/furatena).
Follow the checker link in its README to switch between the two builds.
To reproduce them locally, download the example from the checker,
unzip it and run `uv run --python 3.14t --script run.py` inside the folder.
The script builds both versions and checks the new label and the exported
file. On your own site, rebuild and publish the indexes together with the
pages. If you want a short, editorial reading list, keep that separate
from the generated inventory.

## Crawler discovery

Serve `/robots.txt` at the root of the public host. Live sites and static exports
allow crawlers to follow public links. The first sitemap covers the current docs.
Versioned sites also list canonical release indexes such as `/v1.0.0/sitemap.xml`
for legacy and deprecated releases available on the public default mount.
Redirects such as `/stable/` and `/latest/` do not get duplicate entries.
A release shared by multiple public mounts is omitted if any marks it as
preview or end of life.

Omitting a sitemap does not prevent crawling or protect a page. Keep access
controls in place for restricted documentation. Pull request previews retain
their authentication and return a disallow-all policy to authorized readers.

For a site hosted under a path such as `/project/`, set `FURA_BASE_URL` to the
full public URL including that path. Copy the generated `Sitemap` lines into the
host's root `/robots.txt` if you control it. Crawlers do not use a project's
nested `robots.txt` to set policy for the host.

## PDF artifacts

Use `fura pdf` to publish a page, collection, or full-site PDF bundle:

```bash
uv run fura pdf --page /docs/get-started/
uv run fura pdf --collection docs
uv run fura pdf
uv run fura pdf --page /docs/get-started/ --paper a4
```

By default the command writes to `app/public/pdf/`, writes a PDF `manifest.json`,
and refreshes `app/public/channels.json` so deploy tooling can discover generated
PDF outputs. Pass an explicit output directory for a custom artifact location, or
`--no-channels` when a job should not update the public channel manifest.

Native PDFs preserve source order from the catalog's stored Patitas AST, including
headings, inline emphasis and links, lists, tables with repeated headers, code, and
callout fallbacks. They include searchable text, clickable annotations, a document
outline, canonical source identity, and semantic marked-content tags. `--paper` selects
Letter or A4. `page_count` and the manifest's `physical_page_count` always report actual
PDF sheets; CLI `node_count` and manifest `source_node_count` separately report selected
catalog pages. This split is the compatibility migration path for consumers that formerly
interpreted `page_count` as a document count.

## Branding at deploy time

Product name, nav copy, and home hero come from **`site:`** in `app/docs.yaml` — no template
edits required for a rebrand.

Branding assets (favicon, web manifest) live in **`app/theme/assets/branding/`**.

## Static vs live

| Approach | Best for |
|----------|----------|
| **Static export** (`fura build`) | GitHub Pages, CDN, immutable hosting |
| **Live Chirp app** (`fura serve` behind Pounce) | Author mode, dynamic search, always-fresh index |

This repository dogfoods both: CI exports static Pages; local dev runs author mode.

## Next

→ [[docs/reference/docs-yaml|docs.yaml reference]] — full app configuration.
