---
title: "One Furatena catalog for HTML, search and agent access"
description: "Trace a single guide from a source mount to a static page, a search result and a machine-readable catalog."
weight: 55
lang: en
type: doc
tags: [demo, agent-exports, static-export, search]
category: concepts
nav_title: "Platform proof"
---

# One Furatena catalog for HTML, search and agent access

When you change a guide, which copy will a search result quote? Furatena builds the page and its search records from one catalog. Start with the source mount, then follow the same guide to each output.

## One corpus

Authors edit markdown, MDX, HTML, or RST through configured mounts:

```yaml
mounts:
  - id: docs
    content_root: content
    default: true
    extensions: [".md", ".mdx", ".html"]
```

The scanner adapts each source into `DocNode` records with Content IR: headings, links,
directives, plain text, sections, backlinks, and mount metadata.

## Four surfaces

| Surface | Command or URL | Why it matters |
|---------|----------------|----------------|
| Live authoring | `fura serve` | Edit content and refresh only affected page regions |
| Static hosting | `fura build` | Ship HTML to GitHub Pages or any static host |
| Human search | `/search` and `/search.json` | Query the same graph, not a separately generated Lunr build |
| Agent access | `/catalog.json`, `/tools.json`, `/llms-full.txt` | Give agents structure, retrieval, and source context |

## Validation loop

```bash
fura check --content-only --warnings-as-errors
fura query --heading "Four surfaces"
fura serve
```

Those commands prove the important parts: the corpus parses, the graph is queryable, and
the same data can render a browser page.

<span id="why-it-beats-a-split-stack"></span>

## How a saved edit reaches each output

Follow the updated guide through the catalog.

1. Source adapters produce normalized content.
2. The catalog graph resolves navigation, links, references, and chunks.
3. Views render HTML fragments for live and static delivery.
4. Export endpoints serialize the same graph for tools and agents.

If the published page changes but search still finds the old heading, [check which index was deployed](/docs/get-started/first-github-pages-deploy/#why-does-documentation-search-still-show-the-old-version).
