---
title: Review the change in context.
description: Make a correction in the browser, save it and share a revision for review. Keep the author’s draft separate from public documentation.
layout: marketing_page
type: page
weight: 23
draft: false
lang: en
keywords:
- Studio
- Editorial review
category: product
---

## One instruction, before and after.

Step through a sample Studio correction. This demo never publishes to your repository.

::::{tabs}
:::{tab} Draft
Setup / Local draft

**Start the app**

A new contributor followed the command outside the checkout.

```text
uv run fura serve
```
:::{/tab}
:::{tab} Revision
Setup / Saved revision

**Explain where to run it**

The writer adds the missing prerequisite to the same page.

```text
From the repository root, run
uv run fura serve
```
:::{/tab}
:::{tab} Review
Setup / Review record

**Ready for another reader**

A reviewer can check the saved revision. Publication is a separate action.

```text
Page       Setup
Change     Working directory clarified
State      Awaiting review
```
:::{/tab}
::::{/tabs}

1. **Give feedback a home** Turn a reader’s failed step into an edit to a specific guide.
2. **Keep a revision** Review the text that was actually saved. Recheck it when the writer makes a new change.
3. **Separate approval from release** Local Studio records review submissions. Your release process still controls publication.

[Migration](/migration/) · [Get started](/start/)
