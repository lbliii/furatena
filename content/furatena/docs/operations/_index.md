---
title: "Run and publish a Furatena site"
owner: docs-product
reviewed_at: "2026-07-07"
description: "Choose the commands for live preview, content validation, a static build or deployment to a host."
draft: false
weight: 40
lang: en
type: doc
category: operations
icon: rocket

cascade:
  type: doc
nav_title: "Operations"
---

For a starter site, run `uv run fura build` in the directory with `docs.yaml`.
Upload the contents of `public/` to a static host. For GitHub Pages, use the
[included workflow](/docs/get-started/first-github-pages-deploy/).

## Guides

| Page | Covers |
|------|--------|
| [[docs/operations/serve-and-author|Serve and author]] | Live index, reload, serve modes |
| [[docs/operations/build|Build]] | `fura build`, GitHub Pages |
| [[docs/operations/check-and-lint|Check and lint]] | `fura check`, content lint, theme lint |
| [[docs/operations/documentation-contracts|Test the examples in a guide]] | Check imports, assertions and expected output |
| [[docs/operations/docs-quality|Gate documentation completeness]] | Orphans, navigation, links, public coverage, and reasoned exemptions |
| [[docs/operations/migrate-from-js-docs|Migrate from JS docs]] | MDX lowering and platform migration path |
| [[docs/operations/consume-agent-outputs|Consume agent outputs and MCP]] | llms, page indexes, sidecars, channels, and MCP |
| [[docs/operations/agent-readiness-score|Continuous agent-readiness scoring]] | Static/live Agent Score evidence and regression policy |
| [[docs/operations/deployment-profiles|Deployment profiles]] | Local, static, cloud, and self-hosted operating paths |
| [[docs/operations/observability-and-recovery|Observability and incident recovery]] | Structured events, telemetry, rollout, rollback, backup, and recovery |
| [Live previews for pull requests](/platform/governed-pr-previews/) | Connect Railway, protect the review build and post the link to GitHub |
| [[docs/operations/deploy|Deploy]] | `FURA_BASE_URL`, channels, CI |

## Command cheat sheet

```bash
uv run fura serve              # author mode — live index from source
uv run fura serve --preview    # read the frozen catalog
uv run fura build              # write public/ in a starter site
uv run fura check              # hypermedia + content + theme lint
uv run fura check --content-only  # check the source only
```

Set **`FURA_BASE_URL`** before `fura build` so canonical and Open Graph URLs point at
your public origin.
