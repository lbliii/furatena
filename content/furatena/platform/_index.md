---
title: Publish one guide. Compare the files.
description: See how the command in Quickstart appears on this site, in the Markdown download and in the catalog.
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

**Quickstart**

Run fura serve and edit your first documentation page

```text
{
  "title": "Quickstart",
  "edition": "latest",
  "url": "/docs/get-started/quickstart/"
}
```
:::{/tab}
::::{/tabs}

1. **Keep Git as the source** Review a correction in the same repository as the product.
2. **Preview the change** Check the guide locally or share a [pull-request preview](/platform/governed-pr-previews/).
3. **Publish a snapshot** Freeze the catalog and export portable files for your own host.

## Where does the site run?

Publish the static files on [GitHub Pages](/docs/get-started/first-github-pages-deploy/)
or run the live application in your own cloud. A team can use both, with a
temporary server for each review and static files for the public release.
A paid, Furatena-operated service is planned for teams that want us to
manage hosting and deployments.

[Compare deployment options](/docs/operations/deployment-profiles/) · [Agent readiness](/agents/) · [Get started](/start/)
