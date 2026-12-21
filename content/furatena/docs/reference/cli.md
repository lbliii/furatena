---
title: "Furatena CLI commands and flags"
owner: platform-docs
reviewed_at: "2026-07-07"
description: "Find the fura subcommand and options for serving a site, validating content or exporting static files."
draft: false
weight: 10
lang: en
type: doc
tags: [cli, fura]
category: reference
nav_title: "CLI reference"
---

In a starter site, prefix each command with `uv run` to use the version
pinned by the project. For example, `uv run fura build` writes `public/`.
Paths that start with `app/` below refer to Furatena’s own checkout.
See [all flags and defaults](/docs/reference/generated-cli-config/).

## Global flags

```bash
fura --app-root ./docs-site --config ./docs-site/docs.yaml <command>
```

| Flag | Effect |
|------|--------|
| `--app-root PATH` | App root containing `docs.yaml` |
| `--config PATH` | Explicit `docs.yaml` path |
| `--autodoc-config PATH` | Explicit autodoc config |

## Init

```bash
fura init ./docs-site --name "Acme Docs"
```

Creates a project with `docs.yaml`, Markdown guides, branding assets, pinned
dependencies and a GitHub Pages workflow. See [starter options](/docs/get-started/standalone-site/).

## Upgrade

```bash
fura upgrade                   # Check available releases
fura upgrade --enable review   # Request update PRs with previews
fura upgrade --apply           # Validate and rebuild a local site
fura upgrade --disable         # Pause scheduled upgrades
```

The [existing site guide](/docs/get-started/upgrades/)
includes the opt-in command for projects pinned to older versions, automatic
patches, local scheduling and rollback.

## Serve

```bash
fura serve [--preview] [--workers N] [--port PORT]
```

| Flag | Effect |
|------|--------|
| `--preview` | Serve the catalog `fura build` wrote instead of live source |
| `--workers N` | Parallel indexing pool size |

## Build

```bash
fura build [--full] [--incremental] [--workers N] [--catalog-only]
fura pdf [--page /docs/get-started/ | --collection docs] [--paper letter|a4]
```

`fura pdf` writes PDF artifacts for one public page, one collection, or the full
public site. The default output is `app/public/pdf/`; successful runs also refresh
`app/public/channels.json` unless `--no-channels` is set. The default paper size is
Letter; use `--paper a4` for A4 publication output.

## Portable Markdown

The normal build includes a Markdown copy of each guide. For an editable
`.pmd` file with explicit heading IDs, use the experimental `fura pmd` command.
Try it in a starter site after the [first build](/docs/get-started/one-edit/).

```sh
uv run fura pmd ./guide-pmd --page /docs/guides/write-a-guide/
```

Furatena 0.8.0 with Patitas 0.6.0 supports this example.
The translator requires `patitas.export.export_pmd`, absent in Patitas 0.5.0.
For local development with adjacent checkouts, run this from Furatena.

```bash
uv run --with-editable ../patitas fura pmd ./guide-pmd --page /docs/get-started/
```

Each public Markdown page becomes a separate editable PMD 0.1 file.
Choose a new directory for every run. Omit the directory to use
`app/public/pmd`. Replace `--page` with `--collection docs` or omit both for
the whole catalog. Pass `--frozen PATH` to use a frozen snapshot.

Use `--base-url https://example.org` to resolve relative links. Without an
absolute destination or matching local heading, links become text. Images
become descriptions or links. Non-Markdown pages are omitted with a warning.
Use `--strict` to stop before publishing on any conversion warning.

The default output contains metadata and body text. For a paginated preview,
pass `--font PATH` with an embeddable TrueType font covering your text.
The reference viewer needs a font and supports a limited range of scripts.
The exporter does not record a fixed layout or change the site channel manifest.

## Validate

```bash
fura check [--content-only] [--strict-edition-links]
fura query --directive tabs
fura docs-inventory --output docs/public-surface-inventory.json
```

`fura docs-inventory` derives CLI, route, configuration, MCP, sidecar,
diagnostic, and deployment-profile coverage from implementation metadata. It
links stable identifiers to existing docs and emits explicit missing/stale lists.
An existing output file is used as the default prior baseline for stale detection.

`fura docs-reference --output PATH` generates the exhaustive parser/configuration
reference. Add `--check` in CI to fail with `fura.docs_reference.drift` when the
committed page differs from active commands, options, defaults, config fields, or
environment controls.

## Migrate

```bash
fura migrate [--dry-run] [--keep-mdx]
fura migrate --report [--json]
```

`fura migrate --report` is read-only. It groups migration readiness findings by
severity, source path, construct, and suggested action before source files are
changed.

## Theme

```bash
fura theme list
fura theme inspect [PATH]
fura theme eject PATH
fura theme eject --all
fura theme diff PATH
fura theme init theme-skin [--type layout|skin|override] [--id PACK_ID]
fura theme check PACK
fura theme preview PACK [--output DIR] [--check]
fura theme conformance PACK [--output DIR] [--check]
```

| Command | Effect |
|---------|--------|
| `theme list` | List docs-core ids (`theme.id`) and skin packs (`theme.use`) |
| `theme inspect [PATH]` | Show the active source and override target for templates/assets |
| `theme eject PATH` | Copy the resolved source into the local override path |
| `theme eject --all` | Copy every inspectable template/asset into local overrides |
| `theme diff PATH` | Compare a local override with the next upstream source |
| `theme init DIR` | Scaffold a manifest-valid layout, skin (default), or sparse override |
| `theme check PACK` | Validate compatibility, templates, assets, tokens, scripts, and paths |
| `theme preview PACK` | Render deterministic full/fragment reference fixtures and responsive frames |
| `theme conformance PACK` | Exercise accessibility, static, PDF, and presentation-independent agent outputs |

Examples:

```bash
fura theme inspect views/doc.html
fura theme eject directives/callout.html
fura theme diff directives/callout.html
fura theme init presentation/product-layout --type layout --id product-layout
fura theme preview presentation/product-layout --check
```

## Environment

| Variable | Purpose |
|----------|---------|
| `FURA_BASE_URL` | Public origin for canonical/OG URLs |
| `FURA_APP_ROOT` | Default app root when `--app-root` is omitted |
| `FURA_CHANNEL` | Version channel (`latest` or release id) |
| `FURA_FROZEN=1` | Legacy alias for preview mode |
| `FURA_WORKERS` | Default worker count for indexing |
| `FURA_SERVER_WORKERS` | Pounce serving-process count; unset selects automatic sizing |
