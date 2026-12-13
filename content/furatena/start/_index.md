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
- From the repository
category: product
---

## Start with a working site.

Use Git, uv and free-threaded Python 3.14. Run each step in the same checkout. The environment syntax below is for macOS and Linux.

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

**Preview the docs**

Open http://127.0.0.1:8001/ in your browser.

```text
PYTHON_GIL=0 uv run fura serve
```
:::{/tab}
:::{tab} Evaluate
Second terminal

**Check the results**

From the same repository, review the results for each test question.

```text
PYTHON_GIL=0 uv run fura evals --json
```
:::{/tab}
::::{/tabs}

1. **Read the quickstart** Find the instructions for starting the server.
2. **Edit the guide** Save a change in content/furatena/docs/get-started/quickstart.md and check the preview.
3. **Run the checks again** Compare the sources returned before and after your edit.

[Developer onboarding](/use-cases/developer-onboarding/) · [Installation guide](/docs/get-started/installation/)
