---
title: "Add tabs, cards and callouts to Markdown in Furatena"
description: "Choose a Patitas directive for a warning, a group of examples or a set of links and see how the markup renders."
draft: false
weight: 20
lang: en
type: doc
tags: [directives, patitas, cards, tabs]
category: authoring
nav_title: "Directives"
---

Directives are **rich blocks inside markdown**. Furatena renders these blocks with Kida templates and records directive names in Content IR for lint and agent queries. See the [[docs/reference/components|Kida component reference]] for working examples.

## Admonitions

```markdown
:::{note}
Front matter `layout: doc` selects the standard documentation view.
:::

:::{tip}
Run `fura check --content-only` while authoring — catches broken links early.
:::

:::{warning}
Unknown directive names produce `fura check` warnings.
:::
```

Variants include `note`, `tip`, `important`, `warning`, `caution`, and `danger`.

## Cards

Grid of linked or static cards — used heavily on the [home page](/):

```markdown
:::{cards}
:columns: 2
:gap: medium

:::{card} Get Started
:icon: rocket
:link: /docs/get-started/
Install Furatena and run your first docs site.
:::{/card}

:::{card} Concepts
:icon: layers
:link: /docs/concepts/
Catalog graph, views, and dual IR.
:::{/card}

:::{/cards}
```

Use `:columns: 1-2` for one column on phones and two from 40rem.
With `:columns: 1-2-3`, a third column appears from 64rem.
Both options work with `cards` and `child-cards`.

## Tabs

````markdown
::::{tabs}
:::{tab} uv
```bash
uv run fura serve
```
:::{/tab}
:::{tab} make
```bash
make serve
```
:::{/tab}
::::{/tabs}
````

Synced code tabs use `::::{code-tabs}` with `:sync:` keys.

## Steps

Multi-step procedures with stable anchors:

```markdown
:::{steps}

:::{step} Install dependencies
Run `uv sync --group dev` from the repository root.
:::{/step}

:::{step} Start the server
Run `uv run fura serve` and open http://127.0.0.1:8001/
:::{/step}

:::{/steps}
```

## Glossary embed

Pull terms from `data/glossary.yaml`:

```markdown
:::{glossary}
:tags: furatena, catalog
:collapsed: true
:::
```

## Related and child cards

```markdown
:::{related}
- /docs/concepts/catalog-graph/
- /docs/operations/check-and-lint/
:::

:::{child-cards}
:columns: 2
:::
```

`child-cards` lists direct public children by weight and then title.
Choose `:include: pages` for individual pages, `:include: sections` for
section indexes and Python packages, or `:include: all` for both.
Use `:fields: title` for a compact list or add `description` and `icon`
separated by commas. Markdown downloads keep the selected links and descriptions.

An authored API index can introduce generated packages with these cards.
The authored introduction takes precedence over the automatic index.

A `related` block without a body lists incoming links from public pages.
A card linking to `./install` on a section index counts once, even when
that page also links to the guide in prose. If no links point to the page,
the checker warns and the reader omits the empty list.

## Embed an API request

Use a generated OpenAPI operation ID to add a collapsible request editor to a
guide. A reader can preview a request, try it if the publisher permits it, or
open the full API explorer. The editor opens with the suggested query. Expand
**Show request code** to copy a request. Opening the explorer in the same tab
keeps edited GET parameters in local preview or **Try API** without sending them.

```markdown
:::{api-playground} searchDocuments
:query: q=installation
:::{/api-playground}
```

For portable Markdown, use a fenced block. The operation and query stay readable
when a viewer displays the block as code.

````markdown
```api-playground
searchDocuments?q=installation
```
````

Choose one public operation in the same mount, edition and language. Omit the
query to use examples from the operation when available. Use URL-encoded
values and only documented query names. Keep credentials out of both forms.
The publisher controls the gateway and permitted operations. Opening an
example never executes a request.

### Try a ranked search

Search for `installation` and copy a result’s `node_id`. Use that ID with
`GET /catalog/retrieve` to fetch one document. Local preview sends nothing.
When **Try API** is available, choose it and send the request to see real results.

```api-playground
searchDocuments?q=installation
```

## Validation

`fura check` validates directive nesting contracts (tabs inside tabs, step ordering, etc.)
via `catalog/content_lint.py`. Unknown directive names produce warnings.

Query indexed directives across the corpus:

```bash
fura query --directive cards
fura query --directive tabs --mount furatena
```

## Next

→ [[docs/authoring/navigation|Navigation]] — weight, sections, and sidebar scoping.
