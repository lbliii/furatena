---
title: Quickstart
description: Run fura serve and edit your first documentation page
draft: false
weight: 20
lang: en
type: doc
tags: [quickstart, fura, serve]
keywords: [fura serve, author mode, htmx]
category: onboarding
---

Create a new site with one command, preview it, and build it.

<!-- fura:commands quickstart -->
```sh
uvx --python 3.14t --from furatena fura init my-docs
cd my-docs
uv run fura serve
```

Open the printed URL and edit a page under `content/`.

Build the static site into `public/`:

```sh
uv run fura build
```
<!-- /fura:commands -->

## Work in this repository

Run the default Furatena app and edit markdown with live author reload.

## Start the server

From the repository root:

```bash
uv run fura serve
```

Or use the app wrapper:

```bash
./app/run
```

Both `make serve` and `./app/run` delegate to `uv run fura serve`. The wrapper defaults
to the fast dogfood setting `CHIRP_SKIP_CONTRACT_CHECKS=1`; set the variable explicitly
to override it. All serve flags pass through unchanged.

Open http://127.0.0.1:8001/

The default instance dogfoods this documentation corpus under `content/furatena/`.

## Edit a page

1. Open `content/furatena/docs/get-started/quickstart.md` in your editor
2. Change a paragraph and save
3. With the page open in the browser, Furatena swaps updated fragments via htmx — no manual refresh loop

## Useful commands

```bash
uv run fura check              # broken links + content lint + theme lint
uv run fura check --content-only
uv run fura build              # static site + catalog artifact
```

## Serve modes

| Mode | Command | Use when |
|------|---------|----------|
| Author (default) | `uv run fura serve` | Editing content — live index + reload |
| Author forced | `uv run fura serve --author` | Ignore frozen cache |
| Preview | `uv run fura serve --preview` | Prod-like — frozen only |

## Next

→ [[docs/get-started/project-layout|Project layout]] — where config, content, and theme live.

→ [[docs/get-started/first-github-pages-deploy|First GitHub Pages deploy]] — turn the
page you just edited into a verified public artifact.
