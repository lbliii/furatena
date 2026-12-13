---
title: Try Furatena on your machine.
description: Use the Furatena documentation site as a working example. Browse it, edit a guide, then run the evaluation suite.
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

Use Git, uv and free-threaded Python 3.14. Run the evaluation in another terminal from the same directory while the site is running. The commands use macOS or Linux shell syntax.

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
