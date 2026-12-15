---
title: Keep the guides. Plan the move.
description: Inspect a migration before committing to it. Find out which pages convert cleanly and which custom components need an editorial decision.
layout: marketing_page
type: page
weight: 27
draft: false
lang: en
keywords:
- Migration
- Moving existing docs
category: product
---

## Account for the hard parts first.

Explore an illustrative MDX migration. The CLI reports compatibility so you can review exceptions before cutover.

::::{tabs}
:::{tab} Source
Migration / Source

**Start with a real page**

Choose a guide that includes both standard Markdown and an interactive component.

```text
## Configure a project
<ExampleRunner />
```
:::{/tab}
:::{tab} Review
Migration / Dry run

**Review custom components**

Inspect the conversion report. Decide how to replace your custom example runner.

```text
fura migrate --dry-run
```
:::{/tab}
:::{tab} Validate
Migration / Check

**Check the result**

Check links and headings, then compare important source and destination URLs.

```text
fura check
```
:::{/tab}
::::{/tabs}

1. **Inventory critical URLs** Save the entry points that search, support and API clients use today.
2. **Prove a difficult page** Take a representative interactive page all the way through conversion and review.
3. **Rehearse the cutover** Verify redirects and generated files on a preview host before switching traffic.

[Publishing](/platform/) · [Get started](/start/)
