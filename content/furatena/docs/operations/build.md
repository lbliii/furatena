---
title: "Build a static documentation site with Furatena"
owner: platform-docs
reviewed_at: "2026-12-17"
description: "Find the exported HTML and frozen catalog, reuse unchanged pages or request a clean build before a release."
draft: false
weight: 20
lang: en
type: doc
tags: [build, static, github-pages]
category: operations
nav_title: "Build"
---

Run `uv run fura build` in the directory containing `docs.yaml`. In a site
created with `fura init`, the static files go to `public/` and the frozen catalog
goes to `frozen/`. In Furatena’s own checkout, both live under `app/`.
The build reuses unchanged pages.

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

Upload only the contents of `public/`. For example,
`docs/guides/write-a-guide/index.html` and `docs/guides/write-a-guide.md`
are two ways to read the same guide.

The separate `frozen/` directory holds the catalog for `fura serve --preview`
and hosted images.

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
uv run fura serve --preview
```

A hosted image that only runs `fura serve --preview` can skip the static HTML
with `fura build --catalog-only`.

## GitHub Pages workflow

New sites include a [Pages workflow](/docs/get-started/first-github-pages-deploy/).
For this repository, the steps are

1. `uv sync --group dev`
2. `FURA_BASE_URL=https://example.github.io/manual uv run fura build`
3. Upload `app/public/` as the Pages artifact

See `.github/workflows/pages.yml` in the repository.

## Next

→ [[docs/operations/check-and-lint|Check and lint]] — validate links, directives, and theme config.
