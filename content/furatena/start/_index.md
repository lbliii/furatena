---
title: Try Furatena with one guide.
description: Add a section to a Markdown guide. Open the page, find it in search and get a link to the section from the catalog.
layout: marketing_page
type: page
weight: 29
draft: false
lang: en
keywords:
- Local setup
- From a checkout
category: product
---

## Run the example catalog.

To work on Furatena itself, [clone this repository](https://github.com/lbliii/furatena) with Git and use uv to install free-threaded Python 3.14. Run the evaluation in another terminal from the same directory while the site is running. The commands use macOS or Linux shell syntax.

[Installation guide](/docs/get-started/installation/)

::::{tabs}
:::{tab} Setup
Terminal

**Clone the repository**

Install the development dependencies.

```text
git clone https://github.com/lbliii/furatena.git
cd furatena
uv sync --group dev
```
:::{/tab}
:::{tab} Serve
Terminal

**Preview the site**

Open the local URL printed in the terminal. Look for the installation guide in search.

```text
PYTHON_GIL=0 uv run fura serve
```
:::{/tab}
:::{tab} Evaluate
Second terminal

**Check the evidence**

Inspect the known questions and ranking results. This local check requires no model key.

```text
PYTHON_GIL=0 uv run fura evals --json
```
:::{/tab}
::::{/tabs}
