---
title: "Choose where to host Furatena documentation"
owner: security-operations
reviewed_at: "2026-12-14"
description: Choose a self-managed setup for local writing, GitHub Pages, live previews or private hosting and see what managed hosting would cover.
draft: false
weight: 45
lang: en
type: doc
tags: [deploy, profiles, mcp, enterprise]
category: operations
nav_title: "Deployment profiles"
---

## Choose who operates the site

**Self-managed is available today.** Furatena is open source under the MIT
license. You can install the Python package, run a container or deploy to
your own Railway project. Using a provider template still leaves your team
in charge of access, credentials, costs, backups and releases.

**Managed hosting is planned as a paid option.** The intended setup is to
sign in, create an organization and teams, connect repositories through an
official Furatena GitHub App and choose who can review and publish. Furatena
would operate the builds, review sites and deployments. There is no managed
signup, installable Furatena preview app or published price today.
Contributor sign-in on an individual site gives access to a draft workspace.
It does not enroll a team in a hosting service.

## Start small and add services when you need them

| Your goal | What to run | What changes when you grow |
| --- | --- | --- |
| Write and check the first page | [A standalone project](/docs/get-started/standalone-site/) on your machine | Keep the Markdown and configuration in Git. |
| Publish public documentation on a small budget | [GitHub Pages](/docs/get-started/first-github-pages-deploy/) from a public repository | The build runs in Actions. Readers load static files. |
| Review a change before release | [Protected PR previews](/platform/governed-pr-previews/) in your Railway project | Pay for temporary compute. Keep your existing production host. |
| Serve live requests or operate privately | A frozen reader on your infrastructure | Manage updates, storage, authentication and monitoring. |

Previewing and publishing are separate decisions. A successful preview
verifies a proposed revision. Your release workflow decides which revision
reaches readers.

## Profile summary

| Profile | Best for | Publishing |
|---------|----------|------------|
| **Local authoring** | Solo authors and fast product-doc edits | None until freeze/export |
| **Static publishing** | GitHub Pages, CDNs, immutable public docs | `app/public/` |
| **Cloud live app** | Team previews, live search, app-hosted MCP | Live Chirp routes |
| **Self-hosted enterprise** | Private multi-team docs and governance | Reviewed live/static/PDF/agent channels |

The default remains **local authoring**: `uv run fura serve` reads the checkout,
indexes local content, and exposes author tools only from the local process.

## Local authoring

Required services:

- Python runtime
- local filesystem
- browser

Storage is the repository checkout, with `app/frozen/` only when preview snapshots
are useful. Auth is local-process trust: do not expose author routes directly to
the public internet.

Happy path:

```bash
uv sync
uv run fura serve
```

Tradeoff: this is the safest and fastest loop, but it is not a deployment until
you freeze or export public artifacts.

## Static publishing

For an eligible public repository, [GitHub Free includes Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/what-is-github-pages).
This path needs no paid Furatena plan or running application server. Check
[Pages limits](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits)
and your Actions usage. Only publish material intended for public access.

Follow [First GitHub Pages deploy](/docs/get-started/first-github-pages-deploy/)
for a complete workflow, including the project URL prefix and the publishing step.

Required services:

- Python build runner
- static host, CDN, or object storage

Storage is split between `app/frozen/` for portable catalog IR and `app/public/`
for the deployable site. Public export excludes protected, draft, and private
content.

Happy path:

```bash
export FURA_BASE_URL=https://example.com/docs
uv run fura build
```

Tradeoff: static output has the lowest operational burden, but no live authoring
or privileged MCP tools.

## Review a change before publishing

In a trusted checkout of the proposed change, run the following commands
before setting the Pages URL variables. Open the local address printed by
the server, find your changed page and try search.

```bash
export PYTHON_GIL=0
uv run fura build --full
uv run fura serve --preview
```

For a shareable review link, add [live PR previews](/platform/governed-pr-previews/).
Railway runs the temporary site in your account. Your Pages workflow
continues to publish from `main`.

## Cloud live app

Required services:

- Python app service
- reverse proxy
- git or filesystem source mount

For a read-only site, build the frozen catalog and serve it behind your
HTTPS proxy. Keep the author server on a trusted network.

```bash
export PYTHON_GIL=0
export FURA_BASE_URL=https://docs.example.com
uv run fura build --full
uv run fura serve --preview
```

Tradeoff: live app and deployed MCP surfaces need service health, access control,
and source-sync operations.

## Self-hosted enterprise

Required services:

- Python app service
- identity provider or gateway auth
- source sync
- observability

Storage is tenant-scoped source mounts, frozen/public artifacts, and audit/report
outputs. Sensitive author MCP tools require trusted sessions and privileged tokens.

Happy path:

```bash
uv run fura check --agent --json
uv run fura mcp --include-private
```

Tradeoff: this profile supports private content, governance, and multi-team scale,
but it carries the most operational responsibility.

## Machine-readable profile contract

`/deployment-profiles.json` exposes the same profiles for agents, deployment
tooling, and product packaging. Static exports include it beside `channels.json`
so static-only deployments can still advertise their supported operating model.
