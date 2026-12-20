---
title: Furatena documentation
description: Write a Markdown guide, preview a site and publish it with search and a catalog.
draft: false
weight: 10
lang: en
type: doc
keywords: [furatena, content control plane, documentation graph, agent documentation, fura]
category: overview

cascade:
  type: doc
---

[Publish your first guide](/docs/get-started/one-edit/). Add a heading in
Markdown, open the page and find the section in search. Use the same edit
to try Portable Markdown and get a link from the catalog.

Already have a project? [Preview a change](/docs/get-started/quickstart/) or
[look up a command](/docs/reference/cli/).

## How this site is organized

| Task | Start here |
|---|---|
| Adopt | [Create a site](/docs/get-started/) or [move existing docs](/migration/) |
| Author | [Write Markdown](/docs/authoring/), [order the sidebar](/docs/authoring/navigation/) or [change the theme](/docs/theming/) |
| Publish | [Build and check the files](/docs/operations/) or [deploy to GitHub Pages](/docs/get-started/first-github-pages-deploy/) |
| Operate | [Run the server](/docs/operations/serve-and-author/) or [recover from a bad release](/docs/operations/observability-and-recovery/) |
| Integrate | [Read the catalog or use MCP](/docs/operations/consume-agent-outputs/) and [test retrieval](/agents/) |

## Reference

[Commands and configuration](/docs/reference/) · [HTTP API](https://furatena.dev/http/) ·
[Python API](https://furatena.dev/api/) · [Page index](/llms.txt) · [Bengal libraries](/docs/get-started/stack/)

## Start with the control-plane model

When several tools need the same guide, the [catalog](/docs/concepts/catalog-graph/)
records its address, sections and links. See [one example from this site](/platform/)
or [how the renderer uses that structure](/docs/concepts/dual-ir/).
