---
title: Standalone site
description: Start a Furatena docs app without copying this repository's app directory.
weight: 18
lang: en
type: doc
tags: [standalone, init, cli]
category: onboarding
---

# Standalone site

The [first guide](/docs/get-started/one-edit/) uses the default `minimal` starter.
Install [uv](https://docs.astral.sh/uv/) and Git for the guided preview.
The other starter examples below use the published package.

| Starter | Audience | First path |
|---------|----------|------------|
| `minimal` | Solo maintainers and small product teams that want the shortest Markdown-to-static path | Edit `content/docs/get-started.md`, then check and build |
| `governed-preview` | Teams that run temporary review sites in their own Railway project | [Configure PR previews and the GitHub reporter](/platform/governed-pr-previews/) |
| `api-portal` | DevRel and API teams combining guides with an OpenAPI reference | Edit the guide and `specs/openapi.yaml`; inspect `/api/rest/` |
| `multi-mount` | Platform documentation teams federating separately owned product, SDK, and operations trees | Edit one mount, verify cross-mount navigation, then build the combined catalog |

<!-- fura:commands preview-quickstart -->
```sh
uvx --python 3.14t --from git+https://github.com/lbliii/furatena.git@main fura init my-docs
cd my-docs
uv run fura serve
```

Open the printed URL and edit a page under `content/`.

Build the static site into `public/`:

```sh
uv run fura build
```
<!-- /fura:commands -->

The scaffold writes:

| Path | Purpose |
|------|---------|
| `docs.yaml` | Site, theme, view, and mount configuration |
| `content/` | Markdown corpus |
| `theme/` | Branding assets for the built-in layout |
| `pyproject.toml` | Free-threaded Python 3.14 and exact Furatena release dependency |
| `.python-version` | Pins uv to free-threaded Python 3.14 |
| `.github/workflows/docs.yml` | Builds every push and deploys the default branch to GitHub Pages |

The generated workflow installs free-threaded CPython `3.14t`, runs check and
build, and deploys the result to GitHub Pages. The dependency is pinned to the same Furatena version that
generated the repository.

## API portal starter

```bash
uvx --python 3.14t --from furatena fura init api-docs --name "Acme API" --starter api-portal
cd api-docs
uv run fura check --content-only --warnings-as-errors
uv run fura build
```

`config/autodoc.yaml` projects `specs/openapi.yaml` into the API reference,
search index, static site, and agent artifacts. The included operation is a
complete, lint-clean example rather than placeholder prose.

## Multi-mount starter

```bash
uvx --python 3.14t --from furatena fura init platform-docs --name "Acme Platform" --starter multi-mount
cd platform-docs
uv run fura check --content-only --warnings-as-errors
uv run fura build
```

The default product mount owns `/`; the SDK and operations mounts publish at
`/sdk/` and `/operations/`. Each source tree remains independently owned while
one generated catalog and static artifact preserve cross-mount navigation.

## Target another app root

Every command can target an app root explicitly:

```bash
fura --app-root ./docs-site serve
fura --app-root ./docs-site check --content-only
fura --app-root ./docs-site query --heading "Get started"
```

Use `--config path/to/docs.yaml` when the config file does not live at
`APP_ROOT/docs.yaml`.

## Why this matters

The dogfood repository keeps a rich `app/` for Furatena itself, but a product team should
not need that structure. A standalone app only needs configuration, content, and optional
theme overrides; the catalog runtime, directives, search, and agent exports come from the
installed package.

## Customize the theme

Inspect a template before editing it:

```bash
fura theme inspect views/doc.html
fura theme eject directives/callout.html
fura theme diff directives/callout.html
```

See [[docs/theming/customization-cli|Customization CLI]] for the full override workflow.
