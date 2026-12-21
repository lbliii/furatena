---
title: "How Furatena connects documents in a catalog graph"
description: "See how a DocNode represents a page and how links and mounts connect it to other documentation."
draft: false
weight: 10
lang: en
type: doc
tags: [catalog, graph, dcp]
category: concepts
nav_title: "Catalog graph"
---

To link to **Add a checkpoint** in [your first guide](/docs/get-started/one-edit/),
look up the guide’s source path in `catalog.json`. Its `url` gives the page
address. Its `toc` gives the anchor for each heading.

When you serve or build a site, Furatena reads the files under `content/`.
Each indexed page becomes a **node** (`DocNode`). Each relationship between
pages becomes an **edge**. Together they form the catalog graph.

## Nodes

Each markdown file becomes a node with:

- **slug** — stable id (`docs/get-started/quickstart`)
- **url** — public path (`/docs/get-started/quickstart/`)
- **mount** — which corpus it belongs to (`furatena`, `chirp`, …)
- **Content IR** — headings, links, directives from Patitas parse
- **body_html** — rendered HTML for display and search

## Edges

The graph records typed relationships:

| Edge | Meaning |
|------|---------|
| `parent` | Section hierarchy from folder structure |
| `link` | Internal wikilinks and markdown links |
| `nav_next` / `nav_prev` | Linear reading order within a section |
| `tag` | Shared tags across pages |

Exports: [`/catalog.json`](/catalog.json) (DCP v3), [`/search.json`](/search.json), [`/tools.json`](/tools.json).

## Mounts

`app/docs.yaml` federates multiple corpora into one registry. The **default** mount serves `/` without a prefix; others use `url_prefix` (for example `/shared/`).

## Editions and channels

Release notes under `releases/` and `doc_version` front matter enable version channels. Set `FURA_CHANNEL=latest` or a specific release id.

## Next

→ [[docs/concepts/dual-ir|Dual IR]] — structure at index time, not regex on HTML.
