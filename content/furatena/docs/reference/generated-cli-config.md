---
title: Generated CLI and configuration reference
owner: platform-docs
reviewed_at: "2026-07-07"
description: Parser-derived commands, options, defaults, config fields, and environment controls.
weight: 35
lang: en
type: doc
category: reference
reference_layout: cli
---

# Generated CLI and configuration reference

This page is generated from the active CLI parser, configuration dataclasses, and
environment lookups. Edit the implementation or generator, then run
`uv run fura docs-reference --output content/furatena/docs/reference/generated-cli-config.md`;
do not hand-edit the tables.

## CLI commands and options

### `fura`

Fura — CLI for Furatena (hypermedia docs catalog)

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `--version` | no | — | — | `bool` | show program's version number and exit |
| `--app-root` | no | — | — | `str` | Furatena app root containing docs.yaml |
| `--config` | no | — | — | `str` | Path to docs.yaml |
| `--autodoc-config` | no | — | — | `str` | Path to autodoc.yaml |

### `fura activation`

Measure opt-in new-site and imported-site activation journeys

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|

### `fura activation mark`

Record an activation milestone

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `--session` | yes | — | — | `str` | Local session JSON path |
| `--event` | yes | — | `clean-migration`, `first-edit`, `first-publish` | `str` | — |
| `--automated-seconds` | no | `0.0` | — | `float` | — |
| `--manual-seconds` | no | `0.0` | — | `float` | — |
| `--replace` | no | false | — | `bool` | Replace an existing milestone |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura activation report`

Aggregate sanitized activation durations

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `--session` | yes | — | — | `str` | Session JSON path |
| `--output` | no | — | — | `str` | Write the sanitized report JSON |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura activation start`

Start a local opted-in measurement session

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `--journey` | yes | — | `imported-site`, `new-site` | `str` | — |
| `--session` | yes | — | — | `str` | Local session JSON path |
| `--consent` | no | false | — | `bool` | Explicitly consent to local duration-only measurement |
| `--replace` | no | false | — | `bool` | Replace an existing session file |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura agent-diff`

Compare versioned agent-output fixtures for semantic compatibility

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `old` | yes | — | — | `str` | Previous agent contract JSON fixture |
| `new` | yes | — | — | `str` | Candidate agent contract JSON fixture |
| `--decision` | no | — | — | `str` | Explicit compatibility decision required when breaking changes are present |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura api-diff`

Compare two OpenAPI specs for operation changes

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `old` | yes | — | — | `str` | Old OpenAPI YAML/JSON spec |
| `new` | yes | — | — | `str` | New OpenAPI YAML/JSON spec |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura author`

Local author lifecycle operations

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|

### `fura author archive`

Archive a page

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `target` | yes | — | — | `str` | Source path or page slug |
| `--mount` | no | — | — | `str` | Mount id from docs.yaml |
| `--source-revision` | no | — | — | `str` | SHA-256 revision returned by author status/read |
| `--dry-run` | no | false | — | `bool` | Preview without writing |
| `--yes` | no | false | — | `bool` | Confirm source mutation |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura author draft`

Mark a page as draft/private preview

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `target` | yes | — | — | `str` | Source path or page slug |
| `--mount` | no | — | — | `str` | Mount id from docs.yaml |
| `--source-revision` | no | — | — | `str` | SHA-256 revision returned by author status/read |
| `--dry-run` | no | false | — | `bool` | Preview without writing |
| `--yes` | no | false | — | `bool` | Confirm source mutation |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura author edit`

Apply an exact-text edit to a source page

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `target` | yes | — | — | `str` | Source path or page slug |
| `--old-text` | yes | — | — | `str` | Exact source span to replace |
| `--new-text` | yes | — | — | `str` | Replacement source text |
| `--source-revision` | no | — | — | `str` | SHA-256 revision returned by author status/read |
| `--mount` | no | — | — | `str` | Mount id from docs.yaml |
| `--dry-run` | no | false | — | `bool` | Preview without writing |
| `--yes` | no | false | — | `bool` | Confirm source mutation |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura author inspect-public`

Simulate every anonymous public output for an exact source transition

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `target` | yes | — | — | `str` | Source path or page slug |
| `--operation` | no | `publish` | `publish`, `unpublish`, `archive` | `str` | Lifecycle transition to project without applying it |
| `--mount` | no | — | — | `str` | Mount id from docs.yaml |
| `--no-autodoc` | no | false | — | `bool` | Skip Python autodoc while projecting |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura author new`

Create a draft page

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `slug` | yes | — | — | `str` | Page slug under the selected mount, e.g. docs/new-page |
| `--profile` | no | — | — | `str` | Generate headings from a content profile |
| `--title` | no | — | — | `str` | Page title (default from slug) |
| `--mount` | no | — | — | `str` | Mount id from docs.yaml |
| `--dry-run` | no | false | — | `bool` | Preview without writing |
| `--yes` | no | false | — | `bool` | Confirm source mutation |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura author profiles`

List section conventions and report local coverage

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `--json` | no | false | — | `bool` | Emit profiles, headings and findings |

### `fura author publish`

Mark a page as public

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `target` | yes | — | — | `str` | Source path or page slug |
| `--mount` | no | — | — | `str` | Mount id from docs.yaml |
| `--source-revision` | no | — | — | `str` | SHA-256 revision returned by author status/read |
| `--dry-run` | no | false | — | `bool` | Preview without writing |
| `--yes` | no | false | — | `bool` | Confirm source mutation |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura author status`

Inspect lifecycle status for a page

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `target` | yes | — | — | `str` | Source path or page slug |
| `--mount` | no | — | — | `str` | Mount id from docs.yaml |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura author unpublish`

Move a public page back to draft

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `target` | yes | — | — | `str` | Source path or page slug |
| `--mount` | no | — | — | `str` | Mount id from docs.yaml |
| `--source-revision` | no | — | — | `str` | SHA-256 revision returned by author status/read |
| `--dry-run` | no | false | — | `bool` | Preview without writing |
| `--yes` | no | false | — | `bool` | Confirm source mutation |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura author validate`

Validate a source page

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `target` | yes | — | — | `str` | Source path or page slug |
| `--mount` | no | — | — | `str` | Mount id from docs.yaml |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura build`

Build the deployable site (catalog + static HTML)

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `output` | no | — | — | `str` | Site output directory (default FURA_OUTPUT_ROOT/public or APP_ROOT/public) |
| `--full` | no | false | — | `bool` | Rebuild everything instead of reusing unchanged pages |
| `--catalog-only` | no | false | — | `bool` | Write only the catalog that `fura serve --preview` reads (hosted images) |
| `--frozen` | no | — | — | `str` | Render this existing catalog as-is instead of rebuilding one (default FURA_FROZEN_DIR) |
| `--audience` | no | `public` | `public`, `reader` | `str` | Build public HTML or a protected reader snapshot requiring authenticated hosting |
| `--team` | no | — | — | `str` | Reader membership to include in this exact edition (repeatable) |
| `--base-path` | no | — | — | `str` | Public path prefix (defaults to the base URL path) |
| `--base-url` | no | — | — | `str` | Public site URL or origin (defaults to FURA_BASE_URL or local preview) |
| `--release-feed` | no | false | — | `bool` | Publish rss.xml for dated public release notes |
| `--no-index-txt` | no | false | — | `bool` | — |
| `--incremental` | no | false | — | `bool` | Rewrite only changed site files |
| `--workers` | no | — | — | `int` | Parallel workers |
| `--allow-lifecycle-errors` | no | false | — | `bool` | Build even when lifecycle safety checks find draft/private leaks |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura check`

Run Chirp contract + content checks

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `app` | no | — | — | `str` | Optional app import string |
| `--content-only` | no | false | — | `bool` | — |
| `--all-owners` | no | false | — | `bool` | Also report findings owned by Furatena, its themes, or Chirp |
| `--agent` | no | false | — | `bool` | Include agent MCP/resource contract lint |
| `--agent-only` | no | false | — | `bool` | Run only agent MCP/resource contract lint |
| `--warnings-as-errors` | no | false | — | `bool` | — |
| `--deploy` | no | false | — | `bool` | — |
| `--strict-edition-links` | no | false | — | `bool` | — |
| `--dcp-file` | no | — | — | `str` | Validate an exported DCP catalog JSON file; may be repeated |
| `--dcp-fixtures` | no | false | — | `bool` | Validate bundled DCP compatibility fixture exports |
| `--report-format` | no | — | `github`, `junit`, `checkstyle`, `markdown` | `str` | Emit a CI report format instead of human-readable output |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura content`

Manage durable adopter content generations

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|

### `fura content reconcile`

Repair state and optionally refresh on startup

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|

### `fura content refresh`

Fetch one exact commit and promote content

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `--expected-active-commit` | yes | — | — | `str` | Current 40-character active commit, or 'none' before first activation |
| `--requested-commit` | yes | — | — | `str` | Exact reachable Git commit |
| `--idempotency-key` | yes | — | — | `str` | — |

### `fura content rollback`

Select the last-known-good generation

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `--reason` | yes | — | — | `str` | — |

### `fura content status`

Report active and last-known-good generations

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|

### `fura contracts`

Discover documentation contracts and verify reviewed examples

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `paths` | yes | — | — | `Path` | Local Markdown files or directories |
| `--probe` | no | — | — | `str` | Import a trusted installed package and documented submodules (repeatable) |
| `--run` | no | false | — | `bool` | Execute eligible Python examples in trusted files only. Not sandboxed. |
| `--python` | no | — | — | `str` | Path to the Python executable under test |
| `--timeout` | no | `10.0` | — | `float` | Seconds per example or import batch |
| `--strict` | no | false | — | `bool` | Also fail on pending checks or no contracts |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura docs-inventory`

Inventory public surfaces and documentation coverage

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `--docs-root` | no | — | — | `str` | Documentation root |
| `--baseline` | no | — | — | `str` | Prior JSON inventory for stale detection |
| `--output` | no | — | — | `str` | Write the plain inventory JSON to this path |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura docs-quality`

Gate orphan, navigation, link, and public-feature coverage

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `--docs-root` | no | — | — | `str` | Documentation root |
| `--exemptions` | no | — | — | `str` | Reasoned exemption JSON path |
| `--inventory-baseline` | no | — | — | `str` | Prior inventory used to detect stale public-feature coverage |
| `--freshness-days` | no | `180` | — | `int` | Maximum age of reviewed_at metadata for operations/reference pages |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura docs-reference`

Generate or verify CLI/config reference

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `--output` | yes | — | — | `str` | Generated markdown path |
| `--check` | no | false | — | `bool` | Fail if the output differs |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura evals`

Run deterministic agent retrieval and tool-selection evals

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `--category` | no | — | — | `str` | Run one eval category or case id; may be repeated |
| `--include-private` | no | false | — | `bool` | Exercise include-private author MCP evals |
| `--no-autodoc` | no | false | — | `bool` | Skip autodoc slice |
| `--workers` | no | — | — | `int` | Parallel index workers |
| `--retrieval-thresholds` | no | — | — | `str` | Path to a retrieval threshold policy JSON file |
| `--approve-retrieval-regression` | no | — | — | `str` | Explicitly approve threshold regressions with a recorded reason |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |
| `--questions` | no | — | — | `Path` | Version 1 site question JSON. Use --category to select case IDs. |
| `--preview` | no | — | — | `str` | Trusted browser preview base URL. Requires Playwright and Chromium. |
| `--public-dir` | no | — | — | `Path` | Check direct heading links in this static output directory. |
| `--reader` | no | — | — | `str` | Anonymous public MCP reader origin for cited answers. |
| `--search-path` | no | — | — | `str` | Site-relative search URL with {question} and optional {edition}. |
| `--result-selector` | no | — | — | `str` | First search result link selector. |
| `--empty-selector` | no | — | — | `str` | Visible explicit no-results indicator selector. |
| `--run-reviewed` | no | — | — | `Path` | Execute Python examples in this trusted file only. Repeatable. Not sandboxed. |
| `--baseline` | no | — | — | `Path` | Compare with a prior site evaluation JSON report. |

### `fura impact`

Report stale content impact for agents and CI

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `--slug` | no | — | — | `str` | Optional slug used to scope stale-impact entries |
| `--frozen` | no | — | — | `str` | Frozen catalog directory (default app/frozen) |
| `--include-private` | no | false | — | `bool` | Include private graph context |
| `--no-autodoc` | no | false | — | `bool` | Skip autodoc slice |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura init`

Scaffold a standalone Furatena app

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `directory` | no | `.` | — | `str` | Target app directory (default current directory) |
| `--name` | no | `Documentation` | — | `str` | Site name |
| `--starter` | no | `minimal` | `minimal`, `api-portal`, `multi-mount`, `governed-preview` | `str` | Maintained repository profile (default: minimal) |
| `--skin` | no | `vanilla` | `none`, `vanilla` | `str` | Presentation skin (default: vanilla on Docs; none selects the standalone vanilla layout) |
| `--updates` | no | `pinned` | `automatic`, `review`, `pinned` | `str` | Opt into scheduled GitHub update PRs (default: pinned) |
| `--with-og-images` | no | false | — | `bool` | Opt into generated Open Graph social cards in docs.yaml |
| `--with-develop` | no | false | — | `bool` | Opt into the /develop/ catalog export preview pages in docs.yaml |
| `--with-pdf` | no | false | — | `bool` | Opt into PDF export in docs.yaml |
| `--force` | no | false | — | `bool` | Overwrite scaffold files |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura mcp`

Run a local MCP server over stdio

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `--preview` | no | false | — | `bool` | Serve the catalog written by `fura build` instead of live source |
| `--frozen-dir` | no | — | — | `str` | Frozen catalog directory (default app/frozen) |
| `--no-autodoc` | no | false | — | `bool` | Skip autodoc slice |
| `--base-url` | no | — | — | `str` | Public origin for absolute search URLs |
| `--workers` | no | — | — | `int` | Parallel index workers |
| `--include-private` | no | false | — | `bool` | In author mode, expose draft/private nodes through MCP resources and tools |
| `--standards` | no | false | — | `bool` | Expose approved local guidance or a credentialed remote read tool without granting private catalog access |
| `--remote` | no | false | — | `bool` | Apply remote MCP auth, audit, and safety policy |
| `--actor` | no | — | — | `str` | Actor id recorded in MCP audit events |
| `--role` | no | — | `anonymous`, `reader`, `contributor`, `publisher`, `admin` | `str` | Trusted MCP session role; may be repeated (remote defaults to anonymous) |
| `--team` | no | — | — | `str` | Trusted MCP session team; may be repeated |
| `--tenant` | no | — | — | `str` | Tenant id recorded in MCP audit events |
| `--workspace` | no | — | — | `str` | Trusted workspace for remote standards access |
| `--site` | no | — | — | `str` | Site id recorded in MCP audit events |
| `--audit-store` | no | — | — | `str` | Persist sanitized MCP audit events to this JSONL path |
| `--audit-retention-days` | no | `90` | — | `int` | Retain MCP audit events for this many days (default 90) |
| `--privileged-token` | no | — | — | `str` | Token required by remote MCP clients before sensitive authoring tools can run |
| `--rate-limit` | no | `120` | — | `int` | Maximum MCP tool calls per actor per minute |
| `--tenant-rate-limit` | no | `600` | — | `int` | Maximum MCP tool calls per tenant per minute across actors |
| `--rate-limit-burst` | no | `20` | — | `int` | Maximum MCP tool calls per actor in a one-second burst |
| `--sensitive-rate-limit` | no | `30` | — | `int` | Maximum sensitive MCP tool calls per actor per minute |
| `--rate-limit-store` | no | — | — | `str` | Share restart-safe MCP rate limits through this SQLite path |
| `--rate-limit-fallback` | no | `deny` | `deny`, `memory` | `str` | Behavior when a configured shared rate-limit store is unavailable |
| `--timeout` | no | `15.0` | — | `float` | Declared MCP tool timeout in seconds for audit and client policy metadata |
| `--max-output-chars` | no | `200000` | — | `int` | Maximum serialized characters returned by one MCP tool before truncation |
| `--describe` | no | false | — | `bool` | Describe MCP resources/tools and exit |
| `--json` | no | false | — | `bool` | With --describe, emit the standard command result JSON |

### `fura migrate`

Lower MDX JSX to Patitas directives

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `paths` | no | — | — | `str` | Optional .mdx files |
| `--report` | no | false | — | `bool` | Report migration readiness risks without writing files |
| `--hugo` | no | — | — | `str` | Import a Hugo documentation site and emit a migration dry-run report |
| `--apply-safe` | no | false | — | `bool` | Create reversible canonical siblings only for conflict-free MDX conversions |
| `--output` | no | — | — | `str` | Target directory for imported Furatena project (--hugo) |
| `--locales` | no | — | — | `str` | Comma-separated locale codes to import (--hugo) |
| `--section` | no | — | — | `str` | Optional content subdirectory to import, e.g. docs (--hugo) |
| `--build` | no | false | — | `bool` | Run Furatena static export after Hugo import |
| `--build-output` | no | — | — | `str` | Output directory for static export (--hugo --build) |
| `--hugo-link-map` | no | — | — | `str` | JSON map of unresolved source paths to reviewed local or HTTPS destinations |
| `--hugo-public` | no | — | — | `str` | Existing Hugo public directory for verifying source-hosted links |
| `--hugo-sitemap` | no | — | — | `str` | Local XML sitemap of source URLs for missing pages (repeatable, no network access) |
| `--report-dir` | no | — | — | `str` | Directory for dry-run-report.{md,json} (--hugo) |
| `--no-fallback` | no | false | — | `bool` | Disable default-language fallback (--hugo) |
| `--include-drafts` | no | false | — | `bool` | Include Hugo draft pages (--hugo) |
| `--config` | no | false | — | `bool` | Apply versioned configuration migrations, such as inlining mounts.yaml into docs.yaml |
| `--to-version` | no | — | — | `str` | With --config, apply only migrations introduced up to this Furatena version |
| `--dry-run` | no | false | — | `bool` | — |
| `--keep-mdx` | no | false | — | `bool` | — |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura pdf`

Export catalog pages to PDF artifacts

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `--page` | no | — | — | `str` | Page URL or slug to export |
| `--collection` | no | — | — | `str` | Collection, section, or mount to export |
| `output` | no | — | — | `str` | Output directory (default app/public/pdf) |
| `--base-url` | no | — | — | `str` | Public origin for channel manifest URLs |
| `--paper` | no | `letter` | `letter`, `a4` | `str` | Physical PDF page size (default letter) |
| `--grayscale` | no | false | — | `bool` | Render a grayscale publication profile |
| `--frozen` | no | — | — | `str` | Frozen catalog directory to use for deterministic PDF generation |
| `--live` | no | false | — | `bool` | Build PDFs directly from current source content |
| `--no-autodoc` | no | false | — | `bool` | Skip autodoc slice |
| `--no-channels` | no | false | — | `bool` | Do not refresh channels.json with generated PDF artifacts |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura pmd`

Export public pages as Portable Markdown (experimental)

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `--page` | no | — | — | `str` | Public page URL or slug |
| `--collection` | no | — | — | `str` | Public collection, section or mount |
| `output` | no | — | — | `Path` | New directory (default app/public/pmd) |
| `--base-url` | no | — | — | `str` | Public site URL for resolving links |
| `--font` | no | — | — | `Path` | Embed a TrueType font for PMD viewers |
| `--strict` | no | false | — | `bool` | Write nothing on conversion warnings |
| `--frozen` | no | — | — | `Path` | Use a frozen catalog instead of current sources |
| `--no-autodoc` | no | false | — | `bool` | Skip autodoc slice |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura promotion`

Read current artifact, immutable history, and promotion operation status

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|

### `fura promotion current`

Read one environment's current artifact

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `--environment` | yes | — | `preview`, `staging`, `production` | `str` | — |
| `--state-root` | yes | — | — | `str` | Private durable publication-promotion state directory |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura promotion history`

Read immutable promotion history

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `--environment` | yes | — | `preview`, `staging`, `production` | `str` | — |
| `--state-root` | yes | — | — | `str` | Private durable publication-promotion state directory |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura promotion status`

Read one promotion operation receipt

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `--operation-id` | yes | — | — | `str` | — |
| `--state-root` | yes | — | — | `str` | Private durable publication-promotion state directory |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura publish-shard`

Freeze and publish one public federation shard

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `--mount` | yes | — | — | `str` | Public mount id |
| `--edition` | yes | — | — | `str` | Frozen release edition id |
| `--public-base-url` | yes | — | — | `str` | Public HTTPS prefix immediately above the sha256 object-set directory |
| `--repository-url` | no | — | — | `str` | Optional assertion against the repository URL recorded by the catalog build |
| `--verification` | yes | — | — | `str` | JSON containing signature and attestation references for the shard fingerprint |
| `--s3-endpoint` | yes | — | — | `str` | S3-compatible HTTPS endpoint |
| `--s3-bucket` | yes | — | — | `str` | S3 bucket |
| `--s3-prefix` | no | `shards` | — | `str` | Object key prefix |
| `--s3-region` | no | `AWS_REGION or us-east-1` | — | `str` | SigV4 region |
| `--frozen-dir` | no | — | — | `str` | Freeze output directory |
| `--full` | no | false | — | `bool` | Force a full catalog rebuild |
| `--workers` | no | — | — | `int` | Parallel catalog build workers |
| `--lifecycle-status` | no | `legacy` | `legacy`, `deprecated`, `preview`, `eol` | `str` | Immutable release lifecycle status |
| `--release-date` | no | — | — | `str` | ISO release date |
| `--end-of-life` | no | — | — | `str` | ISO end-of-life date |
| `--retention-days` | no | `365` | — | `int` | Minimum retention |
| `--pinned-by` | no | `hub:public-docs` | — | `str` | Retention pin |
| `--hub-entry-output` | no | — | — | `str` | Write exact hub shards[key] JSON |
| `--json` | no | false | — | `bool` | Emit standard command result JSON |

### `fura query`

Query catalog content IR

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `--directive` | no | — | — | `str` | — |
| `--heading` | no | — | — | `str` | — |
| `--mount` | no | — | — | `str` | — |
| `--edition` | no | — | — | `str` | — |
| `--tag` | no | — | — | `str` | — |
| `--url-prefix` | no | — | — | `str` | — |
| `--json` | no | false | — | `bool` | — |
| `--no-autodoc` | no | false | — | `bool` | — |

### `fura reader`

Serve a protected export with browser and agent authentication

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `snapshot_root` | yes | — | — | `Path` | Directory containing reader-manifest.json |
| `--accounts-file` | no | — | — | `Path` | Reload a private reader account directory at each request |
| `--team-snapshot` | no | — | — | `str` | Exact comma-separated team set and protected root (repeatable) |
| `--host` | no | `127.0.0.1` | — | `str` | Bind address for the local reader |
| `--port` | no | — | — | `int` | Listen port (default PORT or 8000) |
| `--session-seconds` | no | `28800` | — | `int` | Fixed browser session lifetime in seconds |
| `--certfile` | no | — | — | `Path` | TLS certificate chain for direct HTTPS |
| `--trust-proxy` | no | false | — | `bool` | Require a trusted TLS terminator that overwrites X-Forwarded-Proto |
| `--keyfile` | no | — | — | `Path` | Private TLS key for direct HTTPS |
| `--audit-file` | no | — | — | `Path` | Append reader decisions to a private JSON Lines file |
| `--audit-db` | no | — | — | `Path` | Retain reader events in a private SQLite database |
| `--audit-retention-days` | no | — | — | `int` | Database retention window in days (new default 90) |
| `--audit-max-events` | no | — | — | `int` | Most recent events to retain (new default 100000) |
| `--audit-stdout` | no | false | — | `bool` | Write reader audit JSON Lines to stdout |

### `fura reader-account`

Manage individual reader credentials locally

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `action` | yes | — | `add`, `rotate`, `revoke`, `set-teams` | `str` | Account operation |
| `account_id` | yes | — | — | `str` | Unique lowercase reader ID |
| `--accounts-file` | yes | — | — | `Path` | Private JSON account directory |
| `--key-file` | no | — | — | `Path` | New owner-only key file for add or rotate |
| `--expires-at` | no | — | — | `str` | UTC expiration in YYYY-MM-DDTHH:MM:SSZ format |
| `--team` | no | — | — | `str` | Reader team for add or set-teams (repeatable) |
| `--clear-teams` | no | false | — | `bool` | Remove all memberships with set-teams |
| `--audit-file` | no | — | — | `Path` | Append reader decisions to a private JSON Lines file |
| `--audit-db` | no | — | — | `Path` | Retain reader events in a private SQLite database |
| `--audit-retention-days` | no | — | — | `int` | Database retention window in days (new default 90) |
| `--audit-max-events` | no | — | — | `int` | Most recent events to retain (new default 100000) |
| `--audit-stdout` | no | false | — | `bool` | Write reader audit JSON Lines to stdout |

### `fura reader-audit`

Review or expire private reader audit records locally

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `operation` | yes | — | `status`, `query`, `purge`, `export` | `str` | Local audit operation |
| `--audit-db` | yes | — | — | `Path` | Existing private SQLite reader audit database |
| `--event-id` | no | — | — | `str` | Match one event ID for query |
| `--actor` | no | — | — | `str` | Match a trusted audit actor for query |
| `--outcome` | no | — | `allow`, `deny`, `error` | `str` | Match a decision outcome for query |
| `--limit` | no | — | — | `int` | Maximum query rows (default 20, maximum 1000) |
| `--output` | no | — | — | `Path` | New JSON Lines file for export |
| `--json` | no | false | — | `bool` | Print the structured operator result |

### `fura reader-audit-ref`

Resolve a document reference against a trusted reader manifest

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `snapshot_root` | yes | — | — | `Path` | Protected edition containing reader-manifest.json |
| `reference` | yes | — | — | `str` | Opaque document reference from a reader audit event |
| `--json` | no | false | — | `bool` | Print the structured result |

### `fura recipes`

Show stable agent workflow recipes

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `recipe` | no | — | — | `str` | Optional recipe id, e.g. init, inspect, validate, query, publish, repair, source-sync |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura scorecard`

Evaluate the versioned beta adoption-readiness gates

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `--input` | yes | — | — | `str` | Versioned evidence manifest JSON |
| `--output` | no | — | — | `str` | Write the scorecard report JSON |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura serve`

Run the Furatena app

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `--host` | no | — | — | `str` | Bind host (default 127.0.0.1) |
| `--port` | no | — | — | `int` | Bind port (default 8001) |
| `--preview` | no | false | — | `bool` | Serve the catalog written by `fura build` instead of live source |
| `--no-autodoc` | no | false | — | `bool` | Skip autodoc slice |
| `--channel` | no | — | — | `str` | Version channel (FURA_CHANNEL) |
| `--base-url` | no | — | — | `str` | Public origin (FURA_BASE_URL) |
| `--workers` | no | — | — | `int` | Parallel index workers |
| `--json` | no | false | — | `bool` | Emit preflight as standard command result JSON |

### `fura stop`

Stop a stray Furatena dev server for this workspace

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `--host` | no | — | — | `str` | Bind host (default 127.0.0.1) |
| `--port` | no | — | — | `int` | Bind port (default 8001) |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura theme`

List installable theme packs

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|

### `fura theme check`

Validate a site presentation or a presentation pack

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `directory` | no | `.` | — | `str` | Site or pack directory relative to the app root |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura theme conformance`

Check a Docs reader or a pack's cross-surface contracts

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `directory` | no | `.` | — | `str` | Site or pack directory relative to the app root |
| `--output` | no | `.fura-conformance` | — | `str` | Generated report directory (default: PACK/.fura-conformance) |
| `--check` | no | false | — | `bool` | Fail without writing if the report drifted |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura theme diff`

Diff a local override against upstream

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `path` | yes | — | — | `str` | Logical path, e.g. views/doc.html |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura theme eject`

Copy a resolved theme file into local overrides

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `path` | no | — | — | `str` | Logical path, e.g. views/doc.html |
| `--all` | no | false | — | `bool` | Eject every inspectable template/asset |
| `--force` | no | false | — | `bool` | Overwrite existing local files |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura theme init`

Scaffold a project skin pack directory

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `directory` | no | `theme-skin` | — | `str` | Output directory relative to the app root (default: theme-skin) |
| `--force` | no | false | — | `bool` | Overwrite existing scaffold files |
| `--type` | no | `skin` | `layout`, `skin`, `override` | `str` | Presentation pack type (default: skin) |
| `--id` | no | — | — | `str` | Manifest identity (default: normalized directory name) |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura theme inspect`

Show resolved theme templates/assets

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `path` | no | — | — | `str` | Logical path, e.g. views/doc.html |
| `--verbose` | no | false | — | `bool` | Show full resolution chain |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura theme list`

Show furatena.themes entry points

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura theme preview`

Preview a Docs site or render reference fixtures for a pack

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `directory` | no | `.` | — | `str` | Site or pack directory relative to the app root |
| `--output` | no | `.fura-preview` | — | `str` | Generated output directory (default: PACK/.fura-preview) |
| `--check` | no | false | — | `bool` | Fail without writing if generated output drifted |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

### `fura upgrade`

Check for Furatena releases, opt in to updates or rebuild a site

| Argument or option | Required | Default | Choices | Type | Purpose |
|---|---:|---|---|---|---|
| `--enable` | no | — | `automatic`, `review`, `pinned` | `str` | Set an update policy and install the GitHub workflow unless pinned or local |
| `--disable` | no | — | — | `bool` | Pause scheduled updates at the current version |
| `--apply` | no | false | — | `bool` | Validate, update the project pin and lock, and rebuild |
| `--scheduled` | no | false | — | `bool` | Apply only automatic local patches, respecting site policy |
| `--prepare-pr` | no | false | — | `bool` | Build a candidate in a disposable GitHub checkout under the site's policy |
| `--local` | no | false | — | `bool` | Save preferences for a local scheduler without installing a GitHub workflow |
| `--to` | no | — | — | `str` | Select an exact newer release, required for custom themes or possible breaking changes |
| `--rollout` | no | — | — | `Path` | Run a managed deploy, health and rollback adapter |
| `--json` | no | false | — | `bool` | Emit the standard command result JSON |

## Configuration fields

Paths use dotted docs.yaml notation; `mounts[]` identifies one inline mount entry in docs.yaml.

| Field | Required | Type | Default | Implementation source |
|---|---:|---|---|---|
| `shell` | no | `str` | `shell.html` | `furatena.catalog.config:DocsConfig.shell` |
| `views` | no | `dict[str, str]` | `{}` | `furatena.catalog.config:DocsConfig.views` |
| `overrides` | no | `dict[str, str]` | `{}` | `furatena.catalog.config:DocsConfig.overrides` |
| `compose` | no | `dict[str, ComposeConfig]` | `{}` | `furatena.catalog.config:DocsConfig.compose` |
| `compose[].data` | no | `Path \| None` | — | `furatena.catalog.config:ComposeConfig.data` |
| `theme` | no | `ThemeConfig` | `ThemeConfig(id='furatena', use=None, tokens='theme/tokens.css', styles='theme/styles.css', templates='theme/templates', effects=ThemeEffectsConfig(code='flat', cards='flat', hero='wash'), measure=ThemeMeasureConfig(prose='80ch', reading='76ch', docs='80ch', container='90rem'), fonts=ThemeFontsConfig(sans='Inter', display='Inter'), overrides=ThemeOverridesConfig(tokens=None, styles=None, directives=None, js=None, fonts=None, templates=None))` | `furatena.catalog.config:DocsConfig.theme` |
| `theme.id` | no | `str` | `furatena` | `furatena.catalog.config:ThemeConfig.id` |
| `theme.use` | no | `str \| None` | — | `furatena.catalog.config:ThemeConfig.use` |
| `theme.tokens` | no | `str` | `theme/tokens.css` | `furatena.catalog.config:ThemeConfig.tokens` |
| `theme.styles` | no | `str` | `theme/styles.css` | `furatena.catalog.config:ThemeConfig.styles` |
| `theme.templates` | no | `str` | `theme/templates` | `furatena.catalog.config:ThemeConfig.templates` |
| `theme.effects` | no | `ThemeEffectsConfig` | `ThemeEffectsConfig(code='flat', cards='flat', hero='wash')` | `furatena.catalog.config:ThemeConfig.effects` |
| `theme.effects.code` | no | `str` | `flat` | `furatena.catalog.config:ThemeEffectsConfig.code` |
| `theme.effects.cards` | no | `str` | `flat` | `furatena.catalog.config:ThemeEffectsConfig.cards` |
| `theme.effects.hero` | no | `str` | `wash` | `furatena.catalog.config:ThemeEffectsConfig.hero` |
| `theme.measure` | no | `ThemeMeasureConfig` | `ThemeMeasureConfig(prose='80ch', reading='76ch', docs='80ch', container='90rem')` | `furatena.catalog.config:ThemeConfig.measure` |
| `theme.measure.prose` | no | `str` | `80ch` | `furatena.catalog.config:ThemeMeasureConfig.prose` |
| `theme.measure.reading` | no | `str` | `76ch` | `furatena.catalog.config:ThemeMeasureConfig.reading` |
| `theme.measure.docs` | no | `str` | `80ch` | `furatena.catalog.config:ThemeMeasureConfig.docs` |
| `theme.measure.container` | no | `str` | `90rem` | `furatena.catalog.config:ThemeMeasureConfig.container` |
| `theme.fonts` | no | `ThemeFontsConfig` | `ThemeFontsConfig(sans='Inter', display='Inter')` | `furatena.catalog.config:ThemeConfig.fonts` |
| `theme.fonts.sans` | no | `str` | `Inter` | `furatena.catalog.config:ThemeFontsConfig.sans` |
| `theme.fonts.display` | no | `str` | `Inter` | `furatena.catalog.config:ThemeFontsConfig.display` |
| `theme.overrides` | no | `ThemeOverridesConfig` | `ThemeOverridesConfig(tokens=None, styles=None, directives=None, js=None, fonts=None, templates=None)` | `furatena.catalog.config:ThemeConfig.overrides` |
| `theme.overrides.tokens` | no | `str \| None` | — | `furatena.catalog.config:ThemeOverridesConfig.tokens` |
| `theme.overrides.styles` | no | `str \| None` | — | `furatena.catalog.config:ThemeOverridesConfig.styles` |
| `theme.overrides.directives` | no | `str \| None` | — | `furatena.catalog.config:ThemeOverridesConfig.directives` |
| `theme.overrides.js` | no | `str \| None` | — | `furatena.catalog.config:ThemeOverridesConfig.js` |
| `theme.overrides.fonts` | no | `str \| None` | — | `furatena.catalog.config:ThemeOverridesConfig.fonts` |
| `theme.overrides.templates` | no | `str \| None` | — | `furatena.catalog.config:ThemeOverridesConfig.templates` |
| `presentation` | no | `PresentationConfig` | `PresentationConfig(layout=None, skin=None, overrides=(), trusted_capabilities=frozenset(), variant=None)` | `furatena.catalog.config:DocsConfig.presentation` |
| `presentation.layout` | no | `str \| None` | — | `furatena.catalog.config:PresentationConfig.layout` |
| `presentation.skin` | no | `str \| None` | — | `furatena.catalog.config:PresentationConfig.skin` |
| `presentation.overrides` | no | `tuple[str, ...]` | — | `furatena.catalog.config:PresentationConfig.overrides` |
| `presentation.trusted_capabilities` | no | `frozenset[str]` | — | `furatena.catalog.config:PresentationConfig.trusted_capabilities` |
| `presentation.variant` | no | `str \| None` | — | `furatena.catalog.config:PresentationConfig.variant` |
| `site` | no | `SiteConfig` | `SiteConfig(name='Documentation', tagline='', description='Documentation', mark='D', home=SiteHomeConfig(aria_label='Overview', hero_points=(), cta_primary=SiteCtaConfig(label='Browse documentation', href='/portal/'), cta_secondary=SiteCtaConfig(label='Search', href='/search'), metrics=(), metrics_head=None, visual=SiteHomeVisualConfig(aria_label='Product preview', eyebrow='', title='', description='', proof_tags=(), feature_title='', feature_body='', cta_label='Browse collections', cta_href='/portal/'), ideas=None, explore=None, pipeline=None, deployments=None, sources=None, exports=None, quick_start=None, workflows=None, brand=None, stack=None, cta=None, layout='search', hero=HomeHero(title='', emphasis='', description=''), example=(), search=True), navigation=None, navigation_explicit=False)` | `furatena.catalog.config:DocsConfig.site` |
| `site.name` | no | `str` | `Documentation` | `furatena.catalog.config:SiteConfig.name` |
| `site.tagline` | no | `str` | — | `furatena.catalog.config:SiteConfig.tagline` |
| `site.description` | no | `str` | `Documentation` | `furatena.catalog.config:SiteConfig.description` |
| `site.mark` | no | `str` | `D` | `furatena.catalog.config:SiteConfig.mark` |
| `site.home` | no | `SiteHomeConfig` | `SiteHomeConfig(aria_label='Overview', hero_points=(), cta_primary=SiteCtaConfig(label='Browse documentation', href='/portal/'), cta_secondary=SiteCtaConfig(label='Search', href='/search'), metrics=(), metrics_head=None, visual=SiteHomeVisualConfig(aria_label='Product preview', eyebrow='', title='', description='', proof_tags=(), feature_title='', feature_body='', cta_label='Browse collections', cta_href='/portal/'), ideas=None, explore=None, pipeline=None, deployments=None, sources=None, exports=None, quick_start=None, workflows=None, brand=None, stack=None, cta=None, layout='search', hero=HomeHero(title='', emphasis='', description=''), example=(), search=True)` | `furatena.catalog.config:SiteConfig.home` |
| `site.home.aria_label` | no | `str` | `Overview` | `furatena.catalog.config:SiteHomeConfig.aria_label` |
| `site.home.hero_points` | no | `tuple[str, ...]` | — | `furatena.catalog.config:SiteHomeConfig.hero_points` |
| `site.home.cta_primary` | no | `SiteCtaConfig` | `SiteCtaConfig(label='Browse documentation', href='/portal/')` | `furatena.catalog.config:SiteHomeConfig.cta_primary` |
| `site.home.cta_primary.label` | yes | `str` | — | `furatena.catalog.config:SiteCtaConfig.label` |
| `site.home.cta_primary.href` | yes | `str` | — | `furatena.catalog.config:SiteCtaConfig.href` |
| `site.home.cta_secondary` | no | `SiteCtaConfig` | `SiteCtaConfig(label='Search', href='/search')` | `furatena.catalog.config:SiteHomeConfig.cta_secondary` |
| `site.home.cta_secondary.label` | yes | `str` | — | `furatena.catalog.config:SiteCtaConfig.label` |
| `site.home.cta_secondary.href` | yes | `str` | — | `furatena.catalog.config:SiteCtaConfig.href` |
| `site.home.metrics` | no | `tuple[SiteMetricConfig, ...]` | — | `furatena.catalog.config:SiteHomeConfig.metrics` |
| `site.home.metrics[].value` | yes | `str` | — | `furatena.catalog.config:SiteMetricConfig.value` |
| `site.home.metrics[].label` | yes | `str` | — | `furatena.catalog.config:SiteMetricConfig.label` |
| `site.home.metrics[].hint` | yes | `str` | — | `furatena.catalog.config:SiteMetricConfig.hint` |
| `site.home.metrics_head` | no | `SiteHomeMetricsHeadConfig \| None` | — | `furatena.catalog.config:SiteHomeConfig.metrics_head` |
| `site.home.metrics_head.eyebrow` | no | `str` | — | `furatena.catalog.config:SiteHomeMetricsHeadConfig.eyebrow` |
| `site.home.metrics_head.title` | no | `str` | — | `furatena.catalog.config:SiteHomeMetricsHeadConfig.title` |
| `site.home.metrics_head.subtitle` | no | `str` | — | `furatena.catalog.config:SiteHomeMetricsHeadConfig.subtitle` |
| `site.home.visual` | no | `SiteHomeVisualConfig` | `SiteHomeVisualConfig(aria_label='Product preview', eyebrow='', title='', description='', proof_tags=(), feature_title='', feature_body='', cta_label='Browse collections', cta_href='/portal/')` | `furatena.catalog.config:SiteHomeConfig.visual` |
| `site.home.visual.aria_label` | no | `str` | `Product preview` | `furatena.catalog.config:SiteHomeVisualConfig.aria_label` |
| `site.home.visual.eyebrow` | no | `str` | — | `furatena.catalog.config:SiteHomeVisualConfig.eyebrow` |
| `site.home.visual.title` | no | `str` | — | `furatena.catalog.config:SiteHomeVisualConfig.title` |
| `site.home.visual.description` | no | `str` | — | `furatena.catalog.config:SiteHomeVisualConfig.description` |
| `site.home.visual.proof_tags` | no | `tuple[str, ...]` | — | `furatena.catalog.config:SiteHomeVisualConfig.proof_tags` |
| `site.home.visual.feature_title` | no | `str` | — | `furatena.catalog.config:SiteHomeVisualConfig.feature_title` |
| `site.home.visual.feature_body` | no | `str` | — | `furatena.catalog.config:SiteHomeVisualConfig.feature_body` |
| `site.home.visual.cta_label` | no | `str` | `Browse collections` | `furatena.catalog.config:SiteHomeVisualConfig.cta_label` |
| `site.home.visual.cta_href` | no | `str` | `/portal/` | `furatena.catalog.config:SiteHomeVisualConfig.cta_href` |
| `site.home.ideas` | no | `SiteHomeIdeasConfig \| None` | — | `furatena.catalog.config:SiteHomeConfig.ideas` |
| `site.home.ideas.eyebrow` | yes | `str` | — | `furatena.catalog.config:SiteHomeIdeasConfig.eyebrow` |
| `site.home.ideas.title` | yes | `str` | — | `furatena.catalog.config:SiteHomeIdeasConfig.title` |
| `site.home.ideas.subtitle` | yes | `str` | — | `furatena.catalog.config:SiteHomeIdeasConfig.subtitle` |
| `site.home.ideas.features` | yes | `tuple[SiteHomeFeatureConfig, ...]` | — | `furatena.catalog.config:SiteHomeIdeasConfig.features` |
| `site.home.ideas.features[].eyebrow` | yes | `str` | — | `furatena.catalog.config:SiteHomeFeatureConfig.eyebrow` |
| `site.home.ideas.features[].title` | yes | `str` | — | `furatena.catalog.config:SiteHomeFeatureConfig.title` |
| `site.home.ideas.features[].body` | yes | `str` | — | `furatena.catalog.config:SiteHomeFeatureConfig.body` |
| `site.home.ideas.features[].code` | yes | `str` | — | `furatena.catalog.config:SiteHomeFeatureConfig.code` |
| `site.home.ideas.features[].action` | no | `SiteCtaConfig \| None` | — | `furatena.catalog.config:SiteHomeFeatureConfig.action` |
| `site.home.ideas.features[].action.label` | yes | `str` | — | `furatena.catalog.config:SiteCtaConfig.label` |
| `site.home.ideas.features[].action.href` | yes | `str` | — | `furatena.catalog.config:SiteCtaConfig.href` |
| `site.home.ideas.features[].reverse` | no | `bool` | false | `furatena.catalog.config:SiteHomeFeatureConfig.reverse` |
| `site.home.explore` | no | `SiteHomeExploreConfig \| None` | — | `furatena.catalog.config:SiteHomeConfig.explore` |
| `site.home.explore.title` | yes | `str` | — | `furatena.catalog.config:SiteHomeExploreConfig.title` |
| `site.home.explore.links` | yes | `tuple[SiteCtaConfig, ...]` | — | `furatena.catalog.config:SiteHomeExploreConfig.links` |
| `site.home.explore.links[].label` | yes | `str` | — | `furatena.catalog.config:SiteCtaConfig.label` |
| `site.home.explore.links[].href` | yes | `str` | — | `furatena.catalog.config:SiteCtaConfig.href` |
| `site.home.pipeline` | no | `SiteHomePipelineConfig \| None` | — | `furatena.catalog.config:SiteHomeConfig.pipeline` |
| `site.home.pipeline.eyebrow` | yes | `str` | — | `furatena.catalog.config:SiteHomePipelineConfig.eyebrow` |
| `site.home.pipeline.title` | yes | `str` | — | `furatena.catalog.config:SiteHomePipelineConfig.title` |
| `site.home.pipeline.subtitle` | yes | `str` | — | `furatena.catalog.config:SiteHomePipelineConfig.subtitle` |
| `site.home.pipeline.current_step` | yes | `int` | — | `furatena.catalog.config:SiteHomePipelineConfig.current_step` |
| `site.home.pipeline.steps` | yes | `tuple[SiteHomePipelineStepConfig, ...]` | — | `furatena.catalog.config:SiteHomePipelineConfig.steps` |
| `site.home.pipeline.steps[].id` | yes | `str` | — | `furatena.catalog.config:SiteHomePipelineStepConfig.id` |
| `site.home.pipeline.steps[].label` | yes | `str` | — | `furatena.catalog.config:SiteHomePipelineStepConfig.label` |
| `site.home.pipeline.modes` | yes | `tuple[SiteHomeModeConfig, ...]` | — | `furatena.catalog.config:SiteHomePipelineConfig.modes` |
| `site.home.pipeline.modes[].title` | yes | `str` | — | `furatena.catalog.config:SiteHomeModeConfig.title` |
| `site.home.pipeline.modes[].subtitle` | yes | `str` | — | `furatena.catalog.config:SiteHomeModeConfig.subtitle` |
| `site.home.pipeline.modes[].body` | yes | `str` | — | `furatena.catalog.config:SiteHomeModeConfig.body` |
| `site.home.pipeline.modes[].variant` | no | `str` | — | `furatena.catalog.config:SiteHomeModeConfig.variant` |
| `site.home.deployments` | no | `SiteHomeDeploymentsConfig \| None` | — | `furatena.catalog.config:SiteHomeConfig.deployments` |
| `site.home.deployments.eyebrow` | yes | `str` | — | `furatena.catalog.config:SiteHomeDeploymentsConfig.eyebrow` |
| `site.home.deployments.title` | yes | `str` | — | `furatena.catalog.config:SiteHomeDeploymentsConfig.title` |
| `site.home.deployments.subtitle` | yes | `str` | — | `furatena.catalog.config:SiteHomeDeploymentsConfig.subtitle` |
| `site.home.deployments.options` | yes | `tuple[SiteHomeDeploymentOptionConfig, ...]` | — | `furatena.catalog.config:SiteHomeDeploymentsConfig.options` |
| `site.home.deployments.options[].label` | yes | `str` | — | `furatena.catalog.config:SiteHomeDeploymentOptionConfig.label` |
| `site.home.deployments.options[].title` | yes | `str` | — | `furatena.catalog.config:SiteHomeDeploymentOptionConfig.title` |
| `site.home.deployments.options[].body` | yes | `str` | — | `furatena.catalog.config:SiteHomeDeploymentOptionConfig.body` |
| `site.home.deployments.future` | no | `SiteHomeDeploymentFutureConfig \| None` | — | `furatena.catalog.config:SiteHomeDeploymentsConfig.future` |
| `site.home.deployments.future.label` | yes | `str` | — | `furatena.catalog.config:SiteHomeDeploymentFutureConfig.label` |
| `site.home.deployments.future.items` | yes | `tuple[str, ...]` | — | `furatena.catalog.config:SiteHomeDeploymentFutureConfig.items` |
| `site.home.sources` | no | `SiteHomeSourcesConfig \| None` | — | `furatena.catalog.config:SiteHomeConfig.sources` |
| `site.home.sources.eyebrow` | yes | `str` | — | `furatena.catalog.config:SiteHomeSourcesConfig.eyebrow` |
| `site.home.sources.title` | yes | `str` | — | `furatena.catalog.config:SiteHomeSourcesConfig.title` |
| `site.home.sources.subtitle` | yes | `str` | — | `furatena.catalog.config:SiteHomeSourcesConfig.subtitle` |
| `site.home.sources.formats` | yes | `tuple[SiteHomeSourceFormatConfig, ...]` | — | `furatena.catalog.config:SiteHomeSourcesConfig.formats` |
| `site.home.sources.formats[].label` | yes | `str` | — | `furatena.catalog.config:SiteHomeSourceFormatConfig.label` |
| `site.home.sources.formats[].detail` | yes | `str` | — | `furatena.catalog.config:SiteHomeSourceFormatConfig.detail` |
| `site.home.sources.formats[].body` | yes | `str` | — | `furatena.catalog.config:SiteHomeSourceFormatConfig.body` |
| `site.home.sources.note` | no | `str` | — | `furatena.catalog.config:SiteHomeSourcesConfig.note` |
| `site.home.exports` | no | `SiteHomeExportsConfig \| None` | — | `furatena.catalog.config:SiteHomeConfig.exports` |
| `site.home.exports.title` | yes | `str` | — | `furatena.catalog.config:SiteHomeExportsConfig.title` |
| `site.home.exports.subtitle` | yes | `str` | — | `furatena.catalog.config:SiteHomeExportsConfig.subtitle` |
| `site.home.exports.action` | yes | `SiteCtaConfig` | — | `furatena.catalog.config:SiteHomeExportsConfig.action` |
| `site.home.exports.action.label` | yes | `str` | — | `furatena.catalog.config:SiteCtaConfig.label` |
| `site.home.exports.action.href` | yes | `str` | — | `furatena.catalog.config:SiteCtaConfig.href` |
| `site.home.quick_start` | no | `SiteHomeQuickStartConfig \| None` | — | `furatena.catalog.config:SiteHomeConfig.quick_start` |
| `site.home.quick_start.eyebrow` | yes | `str` | — | `furatena.catalog.config:SiteHomeQuickStartConfig.eyebrow` |
| `site.home.quick_start.title` | yes | `str` | — | `furatena.catalog.config:SiteHomeQuickStartConfig.title` |
| `site.home.quick_start.commands` | yes | `str` | — | `furatena.catalog.config:SiteHomeQuickStartConfig.commands` |
| `site.home.quick_start.caption` | yes | `str` | — | `furatena.catalog.config:SiteHomeQuickStartConfig.caption` |
| `site.home.workflows` | no | `SiteHomeWorkflowsConfig \| None` | — | `furatena.catalog.config:SiteHomeConfig.workflows` |
| `site.home.workflows.eyebrow` | yes | `str` | — | `furatena.catalog.config:SiteHomeWorkflowsConfig.eyebrow` |
| `site.home.workflows.title` | yes | `str` | — | `furatena.catalog.config:SiteHomeWorkflowsConfig.title` |
| `site.home.workflows.items` | yes | `tuple[SiteHomeWorkflowItemConfig, ...]` | — | `furatena.catalog.config:SiteHomeWorkflowsConfig.items` |
| `site.home.workflows.items[].text` | yes | `str` | — | `furatena.catalog.config:SiteHomeWorkflowItemConfig.text` |
| `site.home.workflows.items[].link` | no | `SiteHomeWorkflowLinkConfig \| None` | — | `furatena.catalog.config:SiteHomeWorkflowItemConfig.link` |
| `site.home.workflows.items[].link.label` | yes | `str` | — | `furatena.catalog.config:SiteHomeWorkflowLinkConfig.label` |
| `site.home.workflows.items[].link.href` | yes | `str` | — | `furatena.catalog.config:SiteHomeWorkflowLinkConfig.href` |
| `site.home.brand` | no | `SiteHomeBrandConfig \| None` | — | `furatena.catalog.config:SiteHomeConfig.brand` |
| `site.home.brand.eyebrow` | yes | `str` | — | `furatena.catalog.config:SiteHomeBrandConfig.eyebrow` |
| `site.home.brand.title` | yes | `str` | — | `furatena.catalog.config:SiteHomeBrandConfig.title` |
| `site.home.brand.body` | yes | `str` | — | `furatena.catalog.config:SiteHomeBrandConfig.body` |
| `site.home.stack` | no | `SiteHomeStackConfig \| None` | — | `furatena.catalog.config:SiteHomeConfig.stack` |
| `site.home.stack.eyebrow` | yes | `str` | — | `furatena.catalog.config:SiteHomeStackConfig.eyebrow` |
| `site.home.stack.title` | yes | `str` | — | `furatena.catalog.config:SiteHomeStackConfig.title` |
| `site.home.stack.intro` | yes | `str` | — | `furatena.catalog.config:SiteHomeStackConfig.intro` |
| `site.home.stack.footer` | yes | `str` | — | `furatena.catalog.config:SiteHomeStackConfig.footer` |
| `site.home.stack.rows` | yes | `tuple[SiteHomeStackRowConfig, ...]` | — | `furatena.catalog.config:SiteHomeStackConfig.rows` |
| `site.home.stack.rows[].mark` | yes | `str` | — | `furatena.catalog.config:SiteHomeStackRowConfig.mark` |
| `site.home.stack.rows[].name` | yes | `str` | — | `furatena.catalog.config:SiteHomeStackRowConfig.name` |
| `site.home.stack.rows[].description` | yes | `str` | — | `furatena.catalog.config:SiteHomeStackRowConfig.description` |
| `site.home.stack.rows[].href` | no | `str \| None` | — | `furatena.catalog.config:SiteHomeStackRowConfig.href` |
| `site.home.stack.rows[].here` | no | `bool` | false | `furatena.catalog.config:SiteHomeStackRowConfig.here` |
| `site.home.cta` | no | `SiteHomeCtaBandConfig \| None` | — | `furatena.catalog.config:SiteHomeConfig.cta` |
| `site.home.cta.title` | yes | `str` | — | `furatena.catalog.config:SiteHomeCtaBandConfig.title` |
| `site.home.cta.body` | yes | `str` | — | `furatena.catalog.config:SiteHomeCtaBandConfig.body` |
| `site.home.cta.secondary` | yes | `SiteCtaConfig` | — | `furatena.catalog.config:SiteHomeCtaBandConfig.secondary` |
| `site.home.cta.secondary.label` | yes | `str` | — | `furatena.catalog.config:SiteCtaConfig.label` |
| `site.home.cta.secondary.href` | yes | `str` | — | `furatena.catalog.config:SiteCtaConfig.href` |
| `site.home.layout` | no | `str \| None` | `search` | `furatena.catalog.config:SiteHomeConfig.layout` |
| `site.home.hero` | no | `HomeHero` | `HomeHero(title='', emphasis='', description='')` | `furatena.catalog.config:SiteHomeConfig.hero` |
| `site.home.hero.title` | no | `str` | — | `furatena.catalog.homepage:HomeHero.title` |
| `site.home.hero.emphasis` | no | `str` | — | `furatena.catalog.homepage:HomeHero.emphasis` |
| `site.home.hero.description` | no | `str` | — | `furatena.catalog.homepage:HomeHero.description` |
| `site.home.example` | no | `tuple[Sample, ...]` | — | `furatena.catalog.config:SiteHomeConfig.example` |
| `site.home.example[].label` | yes | `str` | — | `furatena.catalog.homepage:Sample.label` |
| `site.home.example[].code` | yes | `str` | — | `furatena.catalog.homepage:Sample.code` |
| `site.home.search` | no | `bool` | true | `furatena.catalog.config:SiteHomeConfig.search` |
| `site.navigation` | no | `SiteNavigationConfig \| None` | — | `furatena.catalog.config:SiteConfig.navigation` |
| `site.navigation.documentation` | yes | `SiteNavSectionConfig` | — | `furatena.catalog.catalog_nav:SiteNavigationConfig.documentation` |
| `site.navigation.documentation.menu_label` | yes | `str` | — | `furatena.catalog.catalog_nav:SiteNavSectionConfig.menu_label` |
| `site.navigation.documentation.dropdown_href` | yes | `str` | — | `furatena.catalog.catalog_nav:SiteNavSectionConfig.dropdown_href` |
| `site.navigation.documentation.overview_href` | yes | `str` | — | `furatena.catalog.catalog_nav:SiteNavSectionConfig.overview_href` |
| `site.navigation.documentation.overview_kicker` | yes | `str` | — | `furatena.catalog.catalog_nav:SiteNavSectionConfig.overview_kicker` |
| `site.navigation.documentation.overview_title` | yes | `str` | — | `furatena.catalog.catalog_nav:SiteNavSectionConfig.overview_title` |
| `site.navigation.documentation.overview_blurb` | yes | `str` | — | `furatena.catalog.catalog_nav:SiteNavSectionConfig.overview_blurb` |
| `site.navigation.documentation.links` | yes | `tuple[SiteNavLinkConfig, ...]` | — | `furatena.catalog.catalog_nav:SiteNavSectionConfig.links` |
| `site.navigation.documentation.links[].href` | yes | `str` | — | `furatena.catalog.catalog_nav:SiteNavLinkConfig.href` |
| `site.navigation.documentation.links[].label` | yes | `str` | — | `furatena.catalog.catalog_nav:SiteNavLinkConfig.label` |
| `site.navigation.documentation.links[].blurb` | yes | `str` | — | `furatena.catalog.catalog_nav:SiteNavLinkConfig.blurb` |
| `site.navigation.documentation.links[].icon` | no | `str` | `file-text` | `furatena.catalog.catalog_nav:SiteNavLinkConfig.icon` |
| `site.navigation.develop` | yes | `SiteNavSectionConfig` | — | `furatena.catalog.catalog_nav:SiteNavigationConfig.develop` |
| `site.navigation.develop.menu_label` | yes | `str` | — | `furatena.catalog.catalog_nav:SiteNavSectionConfig.menu_label` |
| `site.navigation.develop.dropdown_href` | yes | `str` | — | `furatena.catalog.catalog_nav:SiteNavSectionConfig.dropdown_href` |
| `site.navigation.develop.overview_href` | yes | `str` | — | `furatena.catalog.catalog_nav:SiteNavSectionConfig.overview_href` |
| `site.navigation.develop.overview_kicker` | yes | `str` | — | `furatena.catalog.catalog_nav:SiteNavSectionConfig.overview_kicker` |
| `site.navigation.develop.overview_title` | yes | `str` | — | `furatena.catalog.catalog_nav:SiteNavSectionConfig.overview_title` |
| `site.navigation.develop.overview_blurb` | yes | `str` | — | `furatena.catalog.catalog_nav:SiteNavSectionConfig.overview_blurb` |
| `site.navigation.develop.links` | yes | `tuple[SiteNavLinkConfig, ...]` | — | `furatena.catalog.catalog_nav:SiteNavSectionConfig.links` |
| `site.navigation.develop.links[].href` | yes | `str` | — | `furatena.catalog.catalog_nav:SiteNavLinkConfig.href` |
| `site.navigation.develop.links[].label` | yes | `str` | — | `furatena.catalog.catalog_nav:SiteNavLinkConfig.label` |
| `site.navigation.develop.links[].blurb` | yes | `str` | — | `furatena.catalog.catalog_nav:SiteNavLinkConfig.blurb` |
| `site.navigation.develop.links[].icon` | no | `str` | `file-text` | `furatena.catalog.catalog_nav:SiteNavLinkConfig.icon` |
| `site.navigation_explicit` | no | `bool` | false | `furatena.catalog.config:SiteConfig.navigation_explicit` |
| `catalog` | no | `CatalogNavConfig` | `CatalogNavConfig(sections=(), append_unlisted=True)` | `furatena.catalog.config:DocsConfig.catalog` |
| `catalog.sections` | no | `tuple[CatalogSectionConfig, ...]` | — | `furatena.catalog.catalog_nav:CatalogNavConfig.sections` |
| `catalog.sections[].id` | yes | `str` | — | `furatena.catalog.catalog_nav:CatalogSectionConfig.id` |
| `catalog.sections[].label` | no | `str \| None` | — | `furatena.catalog.catalog_nav:CatalogSectionConfig.label` |
| `catalog.sections[].icon` | no | `str \| None` | — | `furatena.catalog.catalog_nav:CatalogSectionConfig.icon` |
| `catalog.sections[].mark` | no | `str \| None` | — | `furatena.catalog.catalog_nav:CatalogSectionConfig.mark` |
| `catalog.sections[].sections` | no | `tuple[str, ...]` | — | `furatena.catalog.catalog_nav:CatalogSectionConfig.sections` |
| `catalog.sections[].pages` | no | `tuple[str, ...]` | — | `furatena.catalog.catalog_nav:CatalogSectionConfig.pages` |
| `catalog.sections[].href` | no | `str \| None` | — | `furatena.catalog.catalog_nav:CatalogSectionConfig.href` |
| `catalog.sections[].hidden` | no | `bool` | false | `furatena.catalog.catalog_nav:CatalogSectionConfig.hidden` |
| `catalog.sections[].order` | no | `float \| None` | — | `furatena.catalog.catalog_nav:CatalogSectionConfig.order` |
| `catalog.append_unlisted` | no | `bool` | true | `furatena.catalog.catalog_nav:CatalogNavConfig.append_unlisted` |
| `identity` | no | `CatalogIdentityConfig` | `CatalogIdentityConfig(tenant='default', workspace='default', site='default')` | `furatena.catalog.config:DocsConfig.identity` |
| `identity.tenant` | no | `str` | `default` | `furatena.catalog.config:CatalogIdentityConfig.tenant` |
| `identity.workspace` | no | `str` | `default` | `furatena.catalog.config:CatalogIdentityConfig.workspace` |
| `identity.site` | no | `str` | `default` | `furatena.catalog.config:CatalogIdentityConfig.site` |
| `delivery` | no | `DeliveryConfig` | `DeliveryConfig(head='live-shell', theme=DeliveryThemeConfig(id=None, use=None), mounts={})` | `furatena.catalog.config:DocsConfig.delivery` |
| `delivery.head` | no | `str` | `live-shell` | `furatena.catalog.config:DeliveryConfig.head` |
| `delivery.theme` | no | `DeliveryThemeConfig` | `DeliveryThemeConfig(id=None, use=None)` | `furatena.catalog.config:DeliveryConfig.theme` |
| `delivery.theme.id` | no | `str \| None` | — | `furatena.catalog.config:DeliveryThemeConfig.id` |
| `delivery.theme.use` | no | `str \| None` | — | `furatena.catalog.config:DeliveryThemeConfig.use` |
| `delivery.mounts` | no | `dict[str, DeliveryMountConfig]` | `{}` | `furatena.catalog.config:DeliveryConfig.mounts` |
| `delivery.mounts[].head` | no | `str \| None` | — | `furatena.catalog.config:DeliveryMountConfig.head` |
| `delivery.mounts[].theme` | no | `DeliveryThemeConfig` | `DeliveryThemeConfig(id=None, use=None)` | `furatena.catalog.config:DeliveryMountConfig.theme` |
| `delivery.mounts[].theme.id` | no | `str \| None` | — | `furatena.catalog.config:DeliveryThemeConfig.id` |
| `delivery.mounts[].theme.use` | no | `str \| None` | — | `furatena.catalog.config:DeliveryThemeConfig.use` |
| `extras` | no | `ExtrasConfig` | `ExtrasConfig(og_images=True, develop=True, pdf=True)` | `furatena.catalog.config:DocsConfig.extras` |
| `extras.og_images` | no | `bool` | true | `furatena.catalog.config:ExtrasConfig.og_images` |
| `extras.develop` | no | `bool` | true | `furatena.catalog.config:ExtrasConfig.develop` |
| `extras.pdf` | no | `bool` | true | `furatena.catalog.config:ExtrasConfig.pdf` |
| `mounts` | no | `tuple[MountConfig, ...]` | — | `furatena.catalog.config:DocsConfig.mounts` |
| `mounts[].id` | yes | `str` | — | `furatena.catalog.mounts:MountConfig.id` |
| `mounts[].label` | yes | `str` | — | `furatena.catalog.mounts:MountConfig.label` |
| `mounts[].content_root` | yes | `Path` | — | `furatena.catalog.mounts:MountConfig.content_root` |
| `mounts[].url_prefix` | no | `str` | — | `furatena.catalog.mounts:MountConfig.url_prefix` |
| `mounts[].default` | no | `bool` | false | `furatena.catalog.mounts:MountConfig.default` |
| `mounts[].source` | no | `MountSourceConfig` | `MountSourceConfig(extensions=frozenset({'.md'}), index_files=frozenset({'_index.md'}), format_map={'.md': 'patitas-markdown', '.markdown': 'patitas-markdown'}, default_format='patitas-markdown', provider='filesystem', git=None)` | `furatena.catalog.mounts:MountConfig.source` |
| `mounts[].source.extensions` | no | `frozenset[str]` | `.md` | `furatena.catalog.sources.types:MountSourceConfig.extensions` |
| `mounts[].source.index_files` | no | `frozenset[str]` | `_index.md` | `furatena.catalog.sources.types:MountSourceConfig.index_files` |
| `mounts[].source.format_map` | no | `dict[str, str]` | `{'.md': 'patitas-markdown', '.markdown': 'patitas-markdown'}` | `furatena.catalog.sources.types:MountSourceConfig.format_map` |
| `mounts[].source.default_format` | no | `str` | `patitas-markdown` | `furatena.catalog.sources.types:MountSourceConfig.default_format` |
| `mounts[].source.provider` | no | `str` | `filesystem` | `furatena.catalog.sources.types:MountSourceConfig.provider` |
| `mounts[].source.git` | no | `GitSourceConfig \| None` | — | `furatena.catalog.sources.types:MountSourceConfig.git` |
| `mounts[].source.git.repo` | yes | `str` | — | `furatena.catalog.sources.types:GitSourceConfig.repo` |
| `mounts[].source.git.ref` | no | `str` | `HEAD` | `furatena.catalog.sources.types:GitSourceConfig.ref` |
| `mounts[].source.git.path` | no | `str` | — | `furatena.catalog.sources.types:GitSourceConfig.path` |
| `mounts[].source.git.sync_root` | no | `str \| None` | — | `furatena.catalog.sources.types:GitSourceConfig.sync_root` |
| `mounts[].source.git.resolved_ref` | no | `str \| None` | — | `furatena.catalog.sources.types:GitSourceConfig.resolved_ref` |
| `mounts[].source.git.source_url` | no | `str \| None` | — | `furatena.catalog.sources.types:GitSourceConfig.source_url` |
| `mounts[].access` | no | `AccessPolicy` | `AccessPolicy(visibility='public', roles=frozenset(), teams=frozenset(), admin_only=False)` | `furatena.catalog.mounts:MountConfig.access` |
| `mounts[].access.visibility` | no | `str` | `public` | `furatena.catalog.access:AccessPolicy.visibility` |
| `mounts[].access.roles` | no | `frozenset[AccessRole]` | — | `furatena.catalog.access:AccessPolicy.roles` |
| `mounts[].access.teams` | no | `frozenset[str]` | — | `furatena.catalog.access:AccessPolicy.teams` |
| `mounts[].access.admin_only` | no | `bool` | false | `furatena.catalog.access:AccessPolicy.admin_only` |
| `mounts[].editions` | no | `GitEditionPolicy \| None` | — | `furatena.catalog.mounts:MountConfig.editions` |
| `mounts[].editions.source` | no | `str` | `tags` | `furatena.catalog.sources.types:GitEditionPolicy.source` |
| `mounts[].editions.count` | no | `int` | `0` | `furatena.catalog.sources.types:GitEditionPolicy.count` |
| `mounts[].editions.pattern` | no | `str` | `v*` | `furatena.catalog.sources.types:GitEditionPolicy.pattern` |
| `mounts[].editions.strip_prefix` | no | `str` | `v` | `furatena.catalog.sources.types:GitEditionPolicy.strip_prefix` |
| `mounts[].editions.sort` | no | `str` | `semver-desc` | `furatena.catalog.sources.types:GitEditionPolicy.sort` |
| `mounts[].editions.include_prereleases` | no | `bool` | false | `furatena.catalog.sources.types:GitEditionPolicy.include_prereleases` |
| `mounts[].editions.aliases` | no | `dict[str, str]` | `{'latest': 'latest', 'stable': 'latest'}` | `furatena.catalog.sources.types:GitEditionPolicy.aliases` |
| `mounts[].editions.overrides` | no | `dict[str, GitEditionOverride]` | `{}` | `furatena.catalog.sources.types:GitEditionPolicy.overrides` |
| `mounts[].editions.overrides[].status` | no | `str` | `legacy` | `furatena.catalog.sources.types:GitEditionOverride.status` |
| `mounts[].editions.overrides[].release_date` | no | `str \| None` | — | `furatena.catalog.sources.types:GitEditionOverride.release_date` |
| `mounts[].editions.overrides[].end_of_life` | no | `str \| None` | — | `furatena.catalog.sources.types:GitEditionOverride.end_of_life` |
| `mounts[].editions.overrides[].banner` | no | `str \| None` | — | `furatena.catalog.sources.types:GitEditionOverride.banner` |
| `rewrites` | no | `Path \| None` | — | `furatena.catalog.config:DocsConfig.rewrites_path` |
| `inventories` | no | `Path \| None` | — | `furatena.catalog.config:DocsConfig.inventories_path` |
| `i18n` | no | `DocsI18nConfig` | `DocsI18nConfig(default_language='en', fallback_to_default=True, languages=(DocsLanguage(code='en', name='English', hreflang='', rtl=None, weight=0),), strategy='subdir', locale_content_dir='_locale')` | `furatena.catalog.config:DocsConfig.i18n` |
| `i18n.default_language` | no | `str` | `en` | `furatena.catalog.i18n:DocsI18nConfig.default_language` |
| `i18n.fallback_to_default` | no | `bool` | true | `furatena.catalog.i18n:DocsI18nConfig.fallback_to_default` |
| `i18n.languages` | no | `tuple[DocsLanguage, ...]` | `DocsLanguage(code='en', name='English', hreflang='', rtl=None, weight=0)` | `furatena.catalog.i18n:DocsI18nConfig.languages` |
| `i18n.languages[].code` | yes | `str` | — | `furatena.catalog.i18n:DocsLanguage.code` |
| `i18n.languages[].name` | yes | `str` | — | `furatena.catalog.i18n:DocsLanguage.name` |
| `i18n.languages[].hreflang` | no | `str` | — | `furatena.catalog.i18n:DocsLanguage.hreflang` |
| `i18n.languages[].rtl` | no | `bool \| None` | — | `furatena.catalog.i18n:DocsLanguage.rtl` |
| `i18n.languages[].weight` | no | `int` | `0` | `furatena.catalog.i18n:DocsLanguage.weight` |
| `i18n.strategy` | no | `str` | `subdir` | `furatena.catalog.i18n:DocsI18nConfig.strategy` |
| `i18n.locale_content_dir` | no | `str` | `_locale` | `furatena.catalog.i18n:DocsI18nConfig.locale_content_dir` |
| `locales_dir` | no | `Path \| None` | — | `furatena.catalog.config:DocsConfig.locales_dir` |
| `profiles` | no | `dict[str, ContentProfile]` | `{}` | `furatena.catalog.config:DocsConfig.profiles` |
| `profiles[].extends` | no | `str` | — | `furatena.catalog.content_profiles:parse_profiles` |
| `profiles[].sections` | no | `tuple[SectionRule, ...]` | — | `furatena.catalog.content_profiles:ContentProfile.sections` |
| `profiles[].sections[].role` | yes | `str` | — | `furatena.catalog.content_profiles:SectionRule.role` |
| `profiles[].sections[].title` | no | `str` | — | `furatena.catalog.content_profiles:SectionRule.title` |
| `profiles[].sections[].aliases` | no | `tuple[str, ...]` | — | `furatena.catalog.content_profiles:SectionRule.aliases` |
| `profiles[].sections[].required` | no | `bool` | false | `furatena.catalog.content_profiles:SectionRule.required` |
| `profiles[].sections[].repeatable` | no | `bool` | false | `furatena.catalog.content_profiles:SectionRule.repeatable` |
| `profiles[].severity` | no | `str` | `warning` | `furatena.catalog.content_profiles:ContentProfile.severity` |
| `brand` | no | `Path \| None` | — | `furatena.catalog.config:DocsConfig.brand_path` |
| `standards` | no | `Path \| None` | — | `furatena.catalog.config:DocsConfig.standards_path` |
| `settings_review` | no | `bool` | false | `furatena.catalog.config:DocsConfig.settings_review` |
| `mounts[].id` | yes | `str` | — | `furatena.catalog.mounts:MountConfig.id` |
| `mounts[].label` | yes | `str` | — | `furatena.catalog.mounts:MountConfig.label` |
| `mounts[].content_root` | yes | `Path` | — | `furatena.catalog.mounts:MountConfig.content_root` |
| `mounts[].url_prefix` | no | `str` | — | `furatena.catalog.mounts:MountConfig.url_prefix` |
| `mounts[].default` | no | `bool` | false | `furatena.catalog.mounts:MountConfig.default` |
| `mounts[].source` | no | `MountSourceConfig` | `MountSourceConfig(extensions=frozenset({'.md'}), index_files=frozenset({'_index.md'}), format_map={'.md': 'patitas-markdown', '.markdown': 'patitas-markdown'}, default_format='patitas-markdown', provider='filesystem', git=None)` | `furatena.catalog.mounts:MountConfig.source` |
| `mounts[].source.extensions` | no | `frozenset[str]` | `.md` | `furatena.catalog.sources.types:MountSourceConfig.extensions` |
| `mounts[].source.index_files` | no | `frozenset[str]` | `_index.md` | `furatena.catalog.sources.types:MountSourceConfig.index_files` |
| `mounts[].source.format_map` | no | `dict[str, str]` | `{'.md': 'patitas-markdown', '.markdown': 'patitas-markdown'}` | `furatena.catalog.sources.types:MountSourceConfig.format_map` |
| `mounts[].source.default_format` | no | `str` | `patitas-markdown` | `furatena.catalog.sources.types:MountSourceConfig.default_format` |
| `mounts[].source.provider` | no | `str` | `filesystem` | `furatena.catalog.sources.types:MountSourceConfig.provider` |
| `mounts[].source.git` | no | `GitSourceConfig \| None` | — | `furatena.catalog.sources.types:MountSourceConfig.git` |
| `mounts[].source.git.repo` | yes | `str` | — | `furatena.catalog.sources.types:GitSourceConfig.repo` |
| `mounts[].source.git.ref` | no | `str` | `HEAD` | `furatena.catalog.sources.types:GitSourceConfig.ref` |
| `mounts[].source.git.path` | no | `str` | — | `furatena.catalog.sources.types:GitSourceConfig.path` |
| `mounts[].source.git.sync_root` | no | `str \| None` | — | `furatena.catalog.sources.types:GitSourceConfig.sync_root` |
| `mounts[].source.git.resolved_ref` | no | `str \| None` | — | `furatena.catalog.sources.types:GitSourceConfig.resolved_ref` |
| `mounts[].source.git.source_url` | no | `str \| None` | — | `furatena.catalog.sources.types:GitSourceConfig.source_url` |
| `mounts[].access` | no | `AccessPolicy` | `AccessPolicy(visibility='public', roles=frozenset(), teams=frozenset(), admin_only=False)` | `furatena.catalog.mounts:MountConfig.access` |
| `mounts[].access.visibility` | no | `str` | `public` | `furatena.catalog.access:AccessPolicy.visibility` |
| `mounts[].access.roles` | no | `frozenset[AccessRole]` | — | `furatena.catalog.access:AccessPolicy.roles` |
| `mounts[].access.teams` | no | `frozenset[str]` | — | `furatena.catalog.access:AccessPolicy.teams` |
| `mounts[].access.admin_only` | no | `bool` | false | `furatena.catalog.access:AccessPolicy.admin_only` |
| `mounts[].editions` | no | `GitEditionPolicy \| None` | — | `furatena.catalog.mounts:MountConfig.editions` |
| `mounts[].editions.source` | no | `str` | `tags` | `furatena.catalog.sources.types:GitEditionPolicy.source` |
| `mounts[].editions.count` | no | `int` | `0` | `furatena.catalog.sources.types:GitEditionPolicy.count` |
| `mounts[].editions.pattern` | no | `str` | `v*` | `furatena.catalog.sources.types:GitEditionPolicy.pattern` |
| `mounts[].editions.strip_prefix` | no | `str` | `v` | `furatena.catalog.sources.types:GitEditionPolicy.strip_prefix` |
| `mounts[].editions.sort` | no | `str` | `semver-desc` | `furatena.catalog.sources.types:GitEditionPolicy.sort` |
| `mounts[].editions.include_prereleases` | no | `bool` | false | `furatena.catalog.sources.types:GitEditionPolicy.include_prereleases` |
| `mounts[].editions.aliases` | no | `dict[str, str]` | `{'latest': 'latest', 'stable': 'latest'}` | `furatena.catalog.sources.types:GitEditionPolicy.aliases` |
| `mounts[].editions.overrides` | no | `dict[str, GitEditionOverride]` | `{}` | `furatena.catalog.sources.types:GitEditionPolicy.overrides` |
| `mounts[].editions.overrides[].status` | no | `str` | `legacy` | `furatena.catalog.sources.types:GitEditionOverride.status` |
| `mounts[].editions.overrides[].release_date` | no | `str \| None` | — | `furatena.catalog.sources.types:GitEditionOverride.release_date` |
| `mounts[].editions.overrides[].end_of_life` | no | `str \| None` | — | `furatena.catalog.sources.types:GitEditionOverride.end_of_life` |
| `mounts[].editions.overrides[].banner` | no | `str \| None` | — | `furatena.catalog.sources.types:GitEditionOverride.banner` |

## Environment controls

Read/write modes and defaults are derived from package source. `None` means the
implementation treats absence as significant or supplies behavior elsewhere.

| Variable | Modes | Observed defaults | Implementation sources |
|---|---|---|---|
| `CHIRP_DEBUG` | read | '' | `furatena/catalog/conditional_response.py:215` |
| `CHIRP_ENV` | read | None | `furatena/catalog/docs_app.py:267` |
| `CHIRP_SECRET_KEY` | read | None | `furatena/catalog/docs_app.py:273` |
| `CHIRP_SKIP_CONTRACT_CHECKS` | read, write | '', None | `furatena/catalog/docs_app.py:559`, `furatena/catalog/static_export.py:1358`, `furatena/catalog/static_export.py:489`, `furatena/catalog/static_export.py:499`, `furatena/catalog/static_export.py:500`, `furatena/cli/commands/serve.py:100`, `furatena/cli/commands/serve.py:107`, `furatena/cli/commands/serve.py:121` |
| `CHIRP_TRACEBACK` | read | '' | `furatena/catalog/dev_reload.py:261` |
| `FURA_ACTIVE_CONTENT_GENERATION` | read | '', None | `furatena/catalog/content_deployment.py:260`, `furatena/cli/commands/serve.py:142` |
| `FURA_APP_ROOT` | read | None | `furatena/cli/commands/_shared.py:60`, `furatena/cli/commands/upgrade.py:29` |
| `FURA_AUTODOC` | read | '1' | `furatena/catalog/docs_app.py:2692` |
| `FURA_BASE_PATH` | read, write | '', None | `furatena/catalog/route_registrars.py:2439`, `furatena/catalog/route_registrars.py:2458`, `furatena/catalog/static_export.py:191`, `furatena/catalog/static_export.py:485`, `furatena/catalog/static_export.py:494`, `furatena/catalog/static_provenance.py:199` |
| `FURA_BASE_URL` | read, write | '', None | `furatena/catalog/seo.py:26`, `furatena/catalog/static_export.py:1341`, `furatena/catalog/static_export.py:195`, `furatena/catalog/static_export.py:484`, `furatena/catalog/static_export.py:492`, `furatena/catalog/studio_preview.py:67`, `furatena/cli/commands/pdf.py:27`, `furatena/cli/commands/serve.py:48` |
| `FURA_BUILD_GIT_SHA` | read | '', None | `furatena/catalog/build_identity.py:88`, `furatena/catalog/content_deployment.py:338`, `furatena/catalog/content_deployment.py:604`, `furatena/catalog/content_deployment.py:721`, `furatena/catalog/content_refresh.py:515`, `furatena/catalog/operational_status.py:177`, `furatena/catalog/preview_security.py:141` |
| `FURA_CHANNEL` | read, write | 'latest', None | `furatena/catalog/versions.py:39`, `furatena/cli/commands/serve.py:46` |
| `FURA_CONTENT_GITHUB_TOKEN` | read | '' | `furatena/catalog/content_deployment.py:799`, `furatena/catalog/studio_preview.py:43` |
| `FURA_CONTENT_REPOSITORY` | read | '', None | `furatena/catalog/build_identity.py:46`, `furatena/catalog/operational_status.py:157`, `furatena/catalog/site_upgrade.py:385`, `furatena/cli/commands/serve.py:70` |
| `FURA_CONTENT_RESTART_AFTER_PROMOTION` | read | '1' | `furatena/catalog/route_registrars.py:191`, `furatena/cli/commands/serve.py:143` |
| `FURA_CONTENT_STATE_ROOT` | read | '/data/furatena' | `furatena/catalog/build_identity.py:36`, `furatena/cli/commands/content.py:124` |
| `FURA_DISTRIBUTION` | read | '', 'source' | `furatena/catalog/build_identity.py:98`, `furatena/catalog/docs_app.py:302` |
| `FURA_ENV` | read | None | `furatena/catalog/docs_app.py:267` |
| `FURA_EXPORT_WORKERS` | read | '' | `furatena/catalog/static_export.py:1221` |
| `FURA_FROZEN` | read | None | `furatena/cli/commands/serve.py:63` |
| `FURA_FROZEN_DIR` | read | '', None | `furatena/catalog/site_upgrade.py:387`, `furatena/cli/commands/build.py:338`, `furatena/cli/commands/build.py:67`, `furatena/cli/commands/serve.py:62` |
| `FURA_GITHUB_CLIENT_ID` | read | '' | `furatena/catalog/signin_provider.py:156` |
| `FURA_GITHUB_CLIENT_SECRET` | read | '' | `furatena/catalog/signin_provider.py:157` |
| `FURA_IMAGE_CHANNEL` | read | 'development' | `furatena/catalog/build_identity.py:101` |
| `FURA_IMAGE_DIGEST` | read | '', 'unknown' | `furatena/catalog/build_identity.py:102`, `furatena/catalog/content_deployment.py:336`, `furatena/catalog/content_deployment.py:602`, `furatena/catalog/content_deployment.py:719`, `furatena/catalog/content_refresh.py:513`, `furatena/catalog/operational_status.py:175` |
| `FURA_IMAGE_VERSION` | read | 'development' | `furatena/catalog/build_identity.py:103` |
| `FURA_KEEP_ALIVE_TIMEOUT` | read | '5' | `furatena/catalog/docs_app.py:283` |
| `FURA_LANG` | read | '' | `furatena/catalog/i18n.py:112` |
| `FURA_MCP_STANDARDS_TOKEN` | read | '' | `furatena/cli/commands/mcp.py:71` |
| `FURA_MODE` | write | None | `furatena/cli/commands/serve.py:65` |
| `FURA_OIDC_AUTHORIZE_URL` | read | '' | `furatena/catalog/signin_provider.py:159` |
| `FURA_OIDC_CLIENT_ID` | read | '' | `furatena/catalog/signin_provider.py:162` |
| `FURA_OIDC_CLIENT_SECRET` | read | '' | `furatena/catalog/signin_provider.py:163` |
| `FURA_OIDC_GROUP` | read | '' | `furatena/catalog/signin_provider.py:164` |
| `FURA_OIDC_ISSUER` | read | '' | `furatena/catalog/signin_provider.py:158` |
| `FURA_OIDC_JWKS_URL` | read | '' | `furatena/catalog/signin_provider.py:161` |
| `FURA_OIDC_TOKEN_URL` | read | '' | `furatena/catalog/signin_provider.py:160` |
| `FURA_OPERATION_LEASE_SECONDS` | read | '3600' | `furatena/catalog/operation_lease.py:281` |
| `FURA_OPERATION_LOCK_TIMEOUT` | read | '30' | `furatena/catalog/operation_lease.py:276` |
| `FURA_OUTPUT_ROOT` | read | None | `furatena/catalog/site_upgrade.py:386` |
| `FURA_PLATFORM_ROOT` | read | '', '/app/app' | `furatena/catalog/content_deployment.py:937`, `furatena/catalog/renderer_fingerprint.py:68` |
| `FURA_PLAYGROUND_CONFIG` | read | None | `furatena/cli/commands/serve.py:174` |
| `FURA_PLAYGROUND_HOST` | read | '0.0.0.0' | `furatena/catalog/playground.py:286` |
| `FURA_PLAYGROUND_URL` | read | '' | `furatena/catalog/render_context.py:100` |
| `FURA_PORT` | read, write | '8001', None | `furatena/catalog/dev_reload.py:180`, `furatena/cli/commands/serve.py:124`, `furatena/cli/commands/serve.py:50`, `furatena/cli/commands/stop.py:17` |
| `FURA_PREVIEW_AUTH_TOKEN` | read | '' | `furatena/catalog/preview_security.py:197` |
| `FURA_PREVIEW_ORIGIN` | read | '' | `furatena/catalog/preview_security.py:143` |
| `FURA_PREVIEW_PR_NUMBER` | read | '', None | `furatena/catalog/preview_security.py:139`, `furatena/catalog/route_registrars.py:407` |
| `FURA_PREVIEW_REVIEW_URL` | read | '' | `furatena/catalog/preview_security.py:142` |
| `FURA_PREVIEW_SHA` | read | '' | `furatena/catalog/preview_security.py:140` |
| `FURA_PR_PREVIEW` | read | '', None | `furatena/catalog/preview_security.py:138`, `furatena/catalog/route_registrars.py:406` |
| `FURA_QUESTION_INBOX` | read | '' | `furatena/catalog/_studio_questions.py:102`, `furatena/catalog/_studio_questions.py:32` |
| `FURA_READER_MCP` | read | None | `furatena/catalog/route_registrars.py:1518` |
| `FURA_RELOAD_SRC` | read | '' | `furatena/catalog/dev_banner.py:117`, `furatena/catalog/dev_reload.py:205` |
| `FURA_SERVER_WORKERS` | read | '' | `furatena/catalog/docs_app.py:300` |
| `FURA_SESSION_SECRET` | read | None | `furatena/catalog/docs_app.py:273` |
| `FURA_SIGNIN_ORIGIN` | read | '', None | `furatena/catalog/route_registrars.py:358`, `furatena/catalog/signin_provider.py:154` |
| `FURA_STATIC` | read, write | None | `furatena/catalog/_studio_questions.py:28`, `furatena/catalog/docs_app.py:893`, `furatena/catalog/route_registrars.py:1519`, `furatena/catalog/static_export.py:488`, `furatena/catalog/static_export.py:498` |
| `FURA_STRUCTURED_LOGS` | read | '' | `furatena/catalog/observability.py:136` |
| `FURA_STUDIO_DELIVERY_TOKEN` | read | '' | `furatena/catalog/author_review.py:608` |
| `FURA_STUDIO_PREVIEW_ORIGIN` | read | '' | `furatena/catalog/author_review.py:606` |
| `FURA_STUDIO_PREVIEW_SECRET` | read | '' | `furatena/catalog/author_review.py:607` |
| `FURA_STUDIO_REVIEWER_IDS` | read | '' | `furatena/catalog/author_review.py:609` |
| `FURA_STUDIO_REVIEW_BASE` | read | '' | `furatena/catalog/author_review.py:598` |
| `FURA_STUDIO_REVIEW_BASE_SHA` | read | '' | `furatena/catalog/author_review.py:610` |
| `FURA_STUDIO_REVIEW_CHANGELOG` | read | '' | `furatena/catalog/author_review.py:600` |
| `FURA_STUDIO_REVIEW_LIVE_ORIGIN` | read | '' | `furatena/catalog/author_review.py:603` |
| `FURA_STUDIO_REVIEW_PREFIX` | read | '' | `furatena/catalog/author_review.py:605` |
| `FURA_STUDIO_REVIEW_PUBLIC_PATH` | read | '' | `furatena/catalog/author_review.py:604` |
| `FURA_STUDIO_REVIEW_REPOSITORY` | read | '' | `furatena/catalog/author_review.py:597` |
| `FURA_STUDIO_REVIEW_SECRET` | read | '' | `furatena/catalog/author_review.py:602` |
| `FURA_STUDIO_REVIEW_TOKEN` | read | '' | `furatena/catalog/author_review.py:601` |
| `FURA_STUDIO_REVIEW_TRANSPORT` | read | '' | `furatena/catalog/author_review.py:599` |
| `FURA_TEAM_DB` | read | '' | `furatena/catalog/route_registrars.py:337` |
| `FURA_TELEMETRY` | read | 'none' | `furatena/catalog/observability.py:142` |
| `FURA_WORKERS` | read, write | '', None | `furatena/catalog/workers.py:20`, `furatena/cli/commands/build.py:42`, `furatena/cli/commands/serve.py:52` |

## Error and remediation examples

All JSON-capable commands return `ok`, `exit_code`, `summary`, `diagnostics`,
and `data`. Validation failures use exit code 2; configuration failures use 3;
source conflicts use 4. Each diagnostic includes a stable `rule_id` where available
and a `next_action` remediation.

```json
{
  "ok": false,
  "exit_code": 2,
  "summary": "check completed with 1 error(s)",
  "diagnostics": [{
    "severity": "error",
    "rule_id": "fura.content",
    "message": "broken internal link /missing/",
    "next_action": "Fix the target or update the link, then rerun fura check."
  }]
}
```

For mutation conflicts, rerun `fura author status`, review the new source revision,
and repeat the dry run. Do not retry with a stale revision or discard diagnostics.
