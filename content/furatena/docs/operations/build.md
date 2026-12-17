---
title: Build
owner: platform-docs
reviewed_at: "2026-12-17"
description: fura build turns source into a deployable static site
draft: false
weight: 20
lang: en
type: doc
tags: [build, static, github-pages]
category: operations
---

`fura build` turns your content into a browsable static site in `app/public/`
for GitHub Pages, S3, or any static host. It reuses pages that have not changed
since the last build.

```bash
uv run fura build
# rebuild everything:
uv run fura build --full
# parallel writes:
uv run fura build --workers 8
```

Set the public origin before building:

```bash
FURA_BASE_URL=https://docs.example.com uv run fura build
```

Canonical URLs, Open Graph tags, and sitemap entries use this base.

## What it writes

`app/public/` holds the site. Along the way the build also writes the catalog
to `app/frozen/`. You do not edit it, but `fura serve --preview` and hosted
images read it:

| Artifact | Purpose |
|----------|---------|
| `catalog.json` | DCP v3 graph export |
| `semantic.json` | Embedding index for search |
| `structure.json` | Directive + heading index |
| `mounts/*/pages/` | Per-page HTML shards |
| `mounts/*/ast/` | Patitas AST sidecars |
| `assets/` | Bundled CSS fingerprints |
| `inventories/` | `objects.inv` for reference clients |
| `registry.json` | Federated mount registry (v2) |

The build validates **`catalog.json`** against the shipped JSON Schema and fails on mismatch.

Serve the built site the way production does, without re-indexing:

```bash
fura serve --preview
```

A hosted image that only runs `fura serve --preview` can skip the static HTML
with `fura build --catalog-only`.

## GitHub Pages workflow

Furatena is the sole Pages builder. Typical CI:

1. `uv sync --group dev`
2. `FURA_BASE_URL=https://<user>.github.io/<repo> fura build`
3. Upload `app/public/` as the Pages artifact

See `.github/workflows/pages.yml` in the repository.

## Next

→ [[docs/operations/check-and-lint|Check and lint]] — validate links, directives, and theme config.
