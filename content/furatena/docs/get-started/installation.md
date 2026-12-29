---
title: "Installation with uv for a new Furatena site"
description: "Create a documentation project with fura init, check its Python environment and decide when you need a repository checkout."
draft: false
weight: 10
lang: en
type: doc
tags: [installation, setup]
keywords: [install, uv, pip, fura]
category: onboarding
nav_title: "Installation"
---

Install [uv](https://docs.astral.sh/uv/) and Git to try the guided starter.
The preview pins a Git revision and includes the bookmark check. You can
keep your system Python, even if it’s older than 3.14.

<!-- fura:commands preview-install -->
```sh
uvx --python 3.14t --from git+https://github.com/lbliii/furatena.git@main fura init my-docs
```
<!-- /fura:commands -->

Run `cd my-docs`. You can now [publish one guide](/docs/get-started/one-edit/#edit-the-markdown)
or [start live preview](/docs/get-started/quickstart/#start-the-server).
Keep this project separate from the libraries you document so their dependencies can change independently.

## Prerequisites

The starter pins Furatena in `pyproject.toml` and requests free-threaded Python 3.14
in `.python-version`. Use `uv run` inside the project to pick up both.

## Published package

For basic publishing without the preview, start in a separate directory.
PyPI 0.9.1 omits the guided bookmark check and its `questions.json` file.

<!-- fura:commands install -->
```sh
uvx --python 3.14t --from furatena fura init my-docs
```
<!-- /fura:commands -->

## Clone and sync

Only clone the repository to work on Furatena itself. You’ll need Git and uv.

```bash
git clone https://github.com/lbliii/furatena.git
cd furatena
uv sync --locked --group dev
```

This installs the `fura` command in the checkout’s own environment.

## Verify the install

Run these commands in your new site or in the development checkout.

```bash
uv run fura --help
uv run fura theme list
```

The first command lists the available commands. The second shows the
**docs-core** id `furatena` and skin pack `vanilla`.

## Optional bare command

Install an editable uv tool when you explicitly want to type `fura` without `uv run`:

```bash
uv tool install --editable .
fura --help
fura serve
```

The tool remains linked to this checkout. If `fura` is not found after installation,
run `uv tool update-shell`, restart the shell, and retry. `uv tool dir --bin` prints
the executable directory for manual `PATH` inspection.

## Optional: local Chirp co-development

Furatena depends on released **`bengal-chirp`** from PyPI. To develop against a sibling
Chirp checkout, uncomment the `bengal-chirp` entry under `[tool.uv.sources]` in `pyproject.toml`.

## Next

[Preview your first edit](/docs/get-started/quickstart/).
