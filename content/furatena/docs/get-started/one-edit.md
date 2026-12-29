---
title: Publish your first guide
description: Add a checkpoint to a Markdown guide and find it on the page, in search and in the catalog.
weight: 2
lang: en
type: doc
category: onboarding
---

A reader runs `mkdir reports`. Nothing happens on screen. Did it work?
Edit the starter page **Write a guide** to show writers how to help.

## Open the guide

Already have the default `fura init` starter? Open its directory and skip
to the edit. Otherwise, install [uv](https://docs.astral.sh/uv/) and Git.
The first command gets free-threaded Python 3.14 and pins the guided preview
to the revision you download.

<!-- fura:commands preview-install -->
```sh
uvx --python 3.14t --from git+https://github.com/lbliii/furatena.git@main fura init my-docs
```
<!-- /fura:commands -->

```sh
cd my-docs
```

## Edit the Markdown

Append this section to `content/docs/guides/write-a-guide.md`. Leave a blank
line above the heading.

```markdown
## Add a checkpoint

Show readers how to tell a command worked.
After `mkdir reports`, ask them to run `ls` and look for `reports`.
```

## Read the published page

Build the site and serve the files locally. You can see what a static host
will serve before you upload anything.

```sh
uv run fura build
uv run python -m http.server 8001 --bind 127.0.0.1 --directory public
```

Open [Write a guide](http://127.0.0.1:8001/docs/guides/write-a-guide/).
Look for **Add a checkpoint** and the two commands. The page on disk is
`public/docs/guides/write-a-guide/index.html`.

## Find the same edit

1. **Search** for `Add a checkpoint` on the site. Follow **Write a guide** back to
   the page. The search result takes you straight to the heading, recorded in `public/search.json`.
2. **Read the [Markdown copy](http://127.0.0.1:8001/docs/guides/write-a-guide.md)**.
   A tool can read the heading and commands without the menus. If your browser
   downloads the file, open it in your editor.
3. **Find the section link.** In a second terminal in `my-docs`, ask the
   catalog for the page address and heading.

```sh
uv run python - <<'PY'
import json
from pathlib import Path

pages = json.loads(Path("public/catalog.json").read_text())["pages"]
guide = next(p for p in pages if p["source_path"] == "docs/guides/write-a-guide.md")
for heading in guide["toc"]:
    if heading["text"] == "Add a checkpoint":
        print(guide["url"] + "#" + heading["anchor"])
PY
```

The result is [`/docs/guides/write-a-guide/#add-a-checkpoint`](http://127.0.0.1:8001/docs/guides/write-a-guide/#add-a-checkpoint).
A support tool can send someone straight to the instruction.

Change `reports` to `receipts` in both places. Run `uv run fura build`
again and refresh the page. The examples change. The section link still works
because you kept the heading.

[Turn this search into a release check](/use-cases/release-checks/). Rename the heading and see the check catch the broken link.

## Try Portable Markdown

The regular build already includes the `.md` file. If your editor or reader
supports **Portable Markdown**, try this experimental export in a new directory.

```sh
uv run fura pmd ./guide-pmd --page /docs/guides/write-a-guide/
```

Open the `.pmd` file in `guide-pmd/` as text. Look for
`## Add a checkpoint {#add-a-checkpoint}`. The heading carries its link target
with it. See [conversion limits](/docs/reference/cli/#portable-markdown)
before exporting a whole site.

## Publish or keep writing

Stop the server with Ctrl+C. Run `uv run fura check --content-only` to
check the source. For live updates while you write, use the
[quickstart](/docs/get-started/quickstart/).

To put the guide online, follow the [GitHub Pages guide](/docs/get-started/first-github-pages-deploy/).
For another host, build with its public URL. For example, a site under
`/manual` needs both `--base-path /manual` and `--base-url https://example.org/manual`.
Upload the contents of `public/` and keep the previous build for rollback.

Curious how a heading becomes a link? [See how Furatena reads a page](/docs/concepts/dual-ir/).
For a project that uses several libraries, [choose a stack project](/docs/get-started/stack/).
