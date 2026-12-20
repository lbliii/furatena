---
title: Project layout
description: Where app config, content corpora, and the Furatena library live
draft: false
weight: 30
lang: en
type: doc
tags: [layout, configuration]
keywords: [app, content, docs.yaml, docs.yaml (inline mounts)]
category: onboarding
---

In a site created with `fura init`, open the directory that contains `docs.yaml`.

| To change | Edit |
|---|---|
| Site name and homepage links | `docs.yaml` under `site:` |
| Homepage text | `content/_index.md` |
| The docs overview | `content/docs/_index.md` |
| The starter guide | `content/docs/guides/write-a-guide.md` |
| Favicon and web manifest | `theme/assets/branding/` |
| GitHub Pages deployment | `.github/workflows/docs.yml` |

Run `uv run fura build` here. It creates `public/` for your host and `frozen/`
for preview. Edit the source files, since the next build replaces generated files.

## Furatena’s own checkout

This site puts configuration in `app/` and keeps its guides in `content/furatena/`.

```
app/           Default deployment (docs.yaml, theme, mounts)
content/       Markdown corpora (content/furatena = this site)
data/          Collections, glossary, URL rewrites
src/furatena/  Catalog runtime, directives, CLI
docs/          Furatena design notes (Dual IR, views, roadmap)
tests/         Catalog and runtime tests
```

## App configuration

| File | Role |
|------|------|
| `app/docs.yaml` | Shell, views, theme, **site branding**, compose hooks |
| `app/docs.yaml` | Content mounts — which corpus is default, URL prefixes |
| `app/theme/` | Shell, views, branding assets, template overrides |
| `app/inventories.yaml` | External reference inventories |

### Site branding (`site:` in docs.yaml)

Product name, home hero CTAs, and top navigation copy live in `app/docs.yaml`:

```yaml
site:
  name: Furatena
  tagline: Live documentation from markdown
  mark: "𐂛"
  home:
    cta_primary:
      label: Get started
      href: /docs/get-started/
```

Templates read `site_name`, `site_home`, and `site_nav` — no hardcoded product strings in the theme.

## Content mounts

Each mount points at a directory under `content/`:

```yaml
mounts:
  - id: furatena
    content_root: ../content/furatena
    default: true
  - id: shared
    content_root: content/shared
    url_prefix: /shared
```

The default mount serves `/` and `/docs/…`. Additional mounts get a URL prefix.

## Theme tiers

| Tier | Config | What it controls |
|------|--------|------------------|
| docs-core | `theme.id: furatena` | Bundled `.chirp-theme-*` CSS + icons |
| skin pack | `presentation.skin: vanilla` | Tokens, skin and directive styles |
| app branding | `site:` + `theme/assets/branding/` | Name, favicon, web manifest |

See `docs/THEMING.md` in the repository for theme customization.

## Next

→ [[docs/concepts/catalog-graph|Catalog graph]] — how pages become nodes and edges.
