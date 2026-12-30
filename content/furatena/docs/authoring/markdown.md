---
title: "Set page metadata in Furatena Markdown files"
description: "Write YAML front matter for a guide, add links to other pages and label fenced code examples."
draft: false
weight: 10
lang: en
type: doc
tags: [markdown, front-matter, patitas]
category: authoring
nav_title: "Markdown and front matter"
---

A guide has two parts. YAML between the first pair of `---` lines sets the title
and other page details. Write the rest in Markdown. Furatena uses Patitas to
read headings, links and directives.

## File layout

In a starter site, `content/docs/guides/write-a-guide.md` becomes
`/docs/guides/write-a-guide/`. Furatena’s own site uses this directory tree.

```
content/furatena/
├── _index.md              → /
└── docs/
    ├── get-started/
    │   ├── _index.md      → /docs/get-started/
    │   └── quickstart.md  → /docs/get-started/quickstart/
    └── reference/
        └── cli.md         → /docs/reference/cli/
```

- **`_index.md`** — section or site root page
- **Folder structure** — becomes slug path and parent edges in the graph
- **`.md` extension** — indexed as `patitas-markdown`

## Common front matter

```yaml
---
title: Page title
description: One-line summary for search, OG tags, and doc lists
layout: doc          # view kind — doc, doc_list, home, collection, page
weight: 10           # sort order within a section (lower first)
draft: false         # omit from nav and search when true
lang: en
tags: [concepts, catalog]
keywords: [furatena, graph]
category: authoring  # optional grouping label
icon: book-open      # sidebar / card icon name
---
```

### View kind (`layout` or `kind`)

Selects which Kida view renders the page. See [[docs/concepts/views-and-shell|Views and shell]].

| Kind | Typical use |
|------|-------------|
| `doc` | Standard documentation page |
| `doc_list` | Section index (also inferred for section roots with children) |
| `home` | Site root marketing page |
| `collection` | Multi-node read-through pillar |
| `page` | Simple app-surface page |

Override the template explicitly when needed:

```yaml
view: views/page.html   # bypasses docs.yaml views map
```

### Cascade

Apply defaults to a subtree:

```yaml
cascade:
  type: doc
  layout: doc
```

Child pages inherit unset keys from the nearest ancestor `_index.md`.

## Reference layouts

Generated OpenAPI pages, Python modules and the generated CLI reference select
their own layouts. To use a reference layout for a whole section, put this in
its `_index.md` front matter.

```yaml
cascade:
  reference_layout: cli
```

Choose `api`, `cli` or `python`. The nearest section default applies to ordinary
documents. Set `reference_layout: article` on a guide to keep its reading layout,
including its table of contents. A page can also select a different reference
layout directly. Interactive controls use the corresponding generator’s data.
A layout by itself cannot turn prose into commands, symbols or API operations.

## Links

**Wikilinks** — resolve against the federated catalog:

```markdown
[[docs/get-started/quickstart|Quickstart]]
[[docs/concepts/catalog-graph]]
```

**Markdown links** — internal paths validated by `fura check`:

```markdown
[CLI reference](/docs/reference/cli/)
```

**Cross-mount links** — include mount id when targeting another corpus:

```markdown
[[shared:reference/reference-inventories|Reference inventories]]
```

## Code blocks

Give a fenced code block a language for syntax highlighting. For a Python
example readers can run in the browser, include the inputs and print the result.
Choose **Run** below. Change `3` to `4` with the pencil and run it again to see
one more page number.

```python
def page_numbers(n):
    return list(range(1, n + 1))

print(page_numbers(3))
```

The reader uses MicroPython by default. Keep snippets that need your app,
local files or a server as examples to copy.

### Titles and tabs

Use a title to tell readers where to save the code.

````markdown
```python title="serve.py"
from furatena.catalog.docs_app import DocsApp
```
````

Use `::::{code-tabs}` for tabbed install snippets (see [[docs/authoring/directives|Directives]]).

## Mermaid diagrams

Fenced blocks with the `mermaid` language render as diagrams that inherit your theme
colors and re-render when you switch light/dark mode:

````markdown
```mermaid
flowchart TD
  A[Markdown] --> B[Catalog graph]
  B --> C[HTML fragment]
```
````

Mermaid loads lazily from `/docs-vendor/` only on pages that contain a diagram.

## Plain text export

Each doc page exposes author markdown at `{url}index.txt` — useful for agents and diffing.

## Next

→ [[docs/authoring/directives|Directives]] — rich blocks inside prose.
