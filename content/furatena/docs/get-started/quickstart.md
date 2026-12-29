---
title: "Furatena Quickstart for live Markdown preview"
description: "Start the local server, save a heading in a Markdown guide and watch the open page update."
draft: false
weight: 4
lang: en
type: doc
tags: [quickstart, fura, serve]
keywords: [fura serve, author mode, htmx]
category: onboarding
nav_title: "Quickstart"
---

Use live preview to see changes as you save. To inspect the files you’ll
publish, [build the same guide](/docs/get-started/one-edit/).

Already have a site? Open its directory and skip to **Start the server**.
For the guided preview, install [uv](https://docs.astral.sh/uv/) and Git.
Create a new project pinned to the revision you download.

<!-- fura:commands preview-install -->
```sh
uvx --python 3.14t --from git+https://github.com/lbliii/furatena.git@main fura init my-docs
```
<!-- /fura:commands -->

```sh
cd my-docs
```

## Start the server

Run this from `my-docs` or the root of your existing project.

```bash
uv run fura serve
```

## Edit a page

Open [Write a guide](http://127.0.0.1:8001/docs/guides/write-a-guide/).
Append this to `content/docs/guides/write-a-guide.md` and save.

```markdown
## Add a checkpoint

Show readers how to tell a command worked.
After `mkdir reports`, ask them to run `ls` and look for `reports`.
```

The open page updates with **Add a checkpoint**. If you’ve already added
the section, change `reports` to `receipts` instead. Stop the server with Ctrl+C.

## Useful commands

```sh
uv run fura check --content-only
uv run fura build
```

The first command checks the source. The second writes your site to `public/`.
Use `uv run fura check` for theme and application checks too.

## Serve modes

| To see | Run |
|---|---|
| Your latest save | `uv run fura serve` |
| The frozen catalog from your last build | `uv run fura serve --preview` |
| The actual static files | `uv run python -m http.server 8001 --bind 127.0.0.1 --directory public` |

## Work in this repository

If you’re contributing to Furatena, follow the [checkout instructions](/docs/get-started/installation/#clone-and-sync).
Run `uv run fura serve` at the repository root and edit
`content/furatena/docs/get-started/quickstart.md` to change this page.
The export goes to `app/public/`.

Both `make serve` and `./app/run` call the same command. The wrapper forwards
all flags and defaults to `CHIRP_SKIP_CONTRACT_CHECKS=1`. Set it to `0` to
enable contract checks.

## Next

[Find your settings](/docs/get-started/project-layout/) or
[deploy to GitHub Pages](/docs/get-started/first-github-pages-deploy/).
