---
title: Choose a homepage
description: Give a site or collection a searchable front door, a directory or a product introduction.
draft: false
weight: 15
lang: en
type: doc
tags: [theming, layouts, collections]
category: theming
---

For a new site, give the site a name and add a root document such as
`content/_index.md`. With the built-in docs or vanilla layout, an unconfigured
homepage shows a search field, quick links and the document body. You can
keep the body empty. Existing projects with a configured home keep their
previous view until they choose a preset.

## Pick a starting point

Set `site.home.layout` in `docs.yaml`. Keep `presentation.layout` for the
complete layout pack, which also supplies your article, search and error pages.

| Preset | Best for | Reader experience |
| --- | --- | --- |
| `search` | People who know what to look for | Centered search with up to four shortcuts |
| `library` | Browsing a collection | Search and a directory of sections or collection members |
| `product` | Evaluating a library | Headline, actions, optional example switch and related pages |
| `platform` | Multiple entry points | A product introduction with catalog search and a wider directory |

```yaml
presentation:
  layout: vanilla
site:
  name: Field notes
  home:
    layout: library
```

Change `vanilla` to `docs` to keep the same homepage content in a different
shell. A platform with fewer than two destinations falls back to product.
Without a headline, description or example, product falls back to library.
A library without destinations falls back to search. Set `site.home.search`
to `false` to leave out the homepage search form. The body and available
links remain usable. Search covers the catalog.

## Introduce a product

This example compares two fixed strings. The browser switches between them
without running code. Give both samples distinct labels. Omit the whole
`example` field for a text-only introduction.

```yaml
site:
  name: Field notes
  home:
    layout: product
    hero:
      title: Find a trail.
      emphasis: Take the map with you.
      description: Save a walking route for an offline trip.
    cta_primary:
      label: Plan a walk
      href: /docs/walks/
    example:
      - label: Command
        code: trails show ridge
      - label: Result
        code: Ridge walk · 4 km
```

Use local catalog URLs for actions. The preset selects destinations from the
current mount and language, filtered for public access. If a configured action
doesn't match a destination, the first available link can take its place.
To choose which links appear first, supply `site.home.explore.links` as a list
of `label` and `href` pairs. You can share homepage settings through
`site.home.data`, a path to a YAML mapping relative to the app root.
Inline settings replace fields of the same name.

## Give a collection its own entrance

Add a page alongside the existing collection. Set its front matter to use
the collection ID from your `compose.collection.data` file.

```yaml
---
title: Weekend walks
layout: home
home_layout: library
collection: weekend
---
```

The directory follows the member order. Missing or inaccessible members are
omitted. An empty or unknown collection shows no unrelated shortcuts. The
regular `layout: collection` page continues to show the combined articles.

## Preview, customize and share

Run these commands from the site root.

```bash
fura theme list --json
fura theme inspect views/home.html --json
fura serve
```

Check the selected preset, template source and project override in
`data.home`. A local `templates/views/home.html` takes precedence over
the pack. To retain a custom shell and use the shared homepage, include
`partials/landing.html` in its home content block when `landing` is present.
Inspection detects direct includes. For indirect includes, verify the result
in a browser.

Create a shareable local layout with the built-in workflow.

```bash
fura theme init presentation/field --type layout --id field
fura theme check presentation/field
fura theme preview presentation/field
fura theme conformance presentation/field
```

Select `presentation.layout: field` in the site and preview your own pages
with `fura serve`. The pack preview uses reference content. Commit the pack
with the site or distribute it through the `furatena.presentation_packs`
entry point. See [[docs/theming/customization-cli|Customization CLI]] for
inspecting local changes.
