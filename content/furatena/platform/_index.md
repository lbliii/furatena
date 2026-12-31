---
title: One Markdown source, every format.
description: One Markdown edit updates the page, the Markdown download and the catalog. Use the catalog’s section links to check where search takes a reader.
layout: marketing_page
type: page
weight: 20
draft: false
lang: en
keywords:
- Publishing
- One source, many formats
category: product
---

## One edit travels with the page.

Compare the same quickstart excerpt in three formats. The catalog example shows selected fields.

::::{tabs}
:::{tab} Web page
[Quickstart](/docs/get-started/quickstart/) / Start the server

**Start the server**

Run this from `my-docs` or the root of your existing project.

```text
uv run fura serve
```
:::{/tab}
:::{tab} Markdown
[quickstart.md](/docs/get-started/quickstart.md)

**Markdown source**

````text
## Start the server

Run this from `my-docs` or the root of your existing project.

```bash
uv run fura serve
```
````
:::{/tab}
:::{tab} Catalog
catalog.json

**Furatena Quickstart for live Markdown preview**

Start the local server, save a heading in a Markdown guide and watch the open page update.

```text
{
  "title": "Furatena Quickstart for live Markdown preview",
  "edition": "latest",
  "url": "/docs/get-started/quickstart/"
}
```
:::{/tab}
::::{/tabs}

1. **Keep Git as the source** Review a correction in the same repository as the product.
2. **Preview the change** Check the guide locally or share a [pull-request preview](/platform/governed-pr-previews/).
3. **Publish a snapshot** Freeze the catalog and export portable files for your own host.

## Test the link after an edit

In [your first guide](/docs/get-started/one-edit/), the catalog records the page URL and the anchor `add-a-checkpoint`. Save that address before you edit. Search for `checkpoint` on the rebuilt site. Does the first result still take you to the two commands?

The page can still exist after a heading changes. [Run a browser check](/use-cases/release-checks/) to catch a missing section. The [two representations of a guide](/docs/concepts/dual-ir/) explain how Furatena keeps the published page and its searchable content connected.

## Where does the site run?

Publish the static files on [GitHub Pages](/docs/get-started/first-github-pages-deploy/)
or run the live application in your own cloud. A team can use both, with a
temporary server for each review and static files for the public release.
A paid, Furatena-operated service is planned for teams that want us to
manage hosting and deployments.

[Compare deployment options](/docs/operations/deployment-profiles/) · [Agent Score (AFDocs)](/agents/) · [Get started](/start/)
