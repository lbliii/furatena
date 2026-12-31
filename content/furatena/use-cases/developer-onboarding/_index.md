---
title: Get developers to a working example.
description: A complete quickstart answers three questions. What do I need, what do I run, and how do I know it worked?
layout: marketing_page
type: page
weight: 24
draft: false
lang: en
keywords:
- Developer onboarding
- First successful run
category: product
---

## From checkout to a running site.

Use these commands in the Furatena repository. The example assumes free-threaded Python 3.14 and uv.

::::{tabs}
:::{tab} Install
01 / Local environment

**Prepare the environment**

Start in a fresh checkout of Furatena. Install the project dependencies.

```text
uv sync --group dev
```
:::{/tab}
:::{tab} Verify
02 / CLI help

**Confirm the CLI is available**

The help text lists available commands. A global install is unnecessary.

```text
uv run fura --help
```
:::{/tab}
:::{tab} Serve
03 / Local preview

**Open the quickstart**

Start the site, then open the address the command prints.

```text
uv run fura serve
```
:::{/tab}
::::{/tabs}

1. **Write the prerequisites** Say where commands run and which tools they expect.
2. **Cite the exact step** Give the setup guide stable headings that search clients can cite.
3. **Run it from scratch** Repeat the instructions in a clean checkout before you publish.

[Agent Score (AFDocs)](/agents/) · [Get started](/start/)
