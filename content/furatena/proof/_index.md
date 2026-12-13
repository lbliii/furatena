---
title: Follow a guide from source to search.
description: Inspect this site’s published files and reproduce a local search.
layout: marketing_page
type: page
weight: 50
draft: false
lang: en
keywords: [Furatena proof, documentation graph, agent artifacts, retrieval evaluation, documentation platform]
category: product
---

## Inspect the published files

Open the [documentation index](/docs/) and compare it with [the Markdown](/docs.md).
Pick a page in [the catalog](/catalog.json) and trace its headings in [the structure index](/structure.json).
Use [the semantic index](/semantic.json) to see which passages a search client can retrieve.

## Check what an agent can reach

[Discovery instructions](/llms.txt) and [tool descriptions](/tools.json) travel with a static export.
A static host serves files. Running a query requires a search client or a live service.
The [delivery guide](/docs/concepts/static-vs-live-agent-readiness/) explains the differences.

## Read the sample report

The [homepage report](/#report) shows three cases from the same public corpus in two recorded runs of the Furatena known-answer suite. Both used local MCP search on the latest edition.

| Task | Baseline | Recheck |
|---|---|---|
| Install Furatena | Installation guide ranked second | Ranked first |
| Find release notes | Release index absent from the top three | Ranked first |
| Ask for an unsupported feature | Unrelated sources returned | No sources returned |

The recheck included guides outside the docs directory and filtered weak matches. Rankings can change as the corpus changes.

## Run a search check

[Run the evaluation suite](/start/) from a checkout. Compare the top results with the guide you expected.
A good ranking tells you that the source is within reach. Verify the instructions separately on the target release.

[Explore the implementation](/docs/concepts/platform-proof/) · [Inspect the PDF fixture](/proof/pdf-stress/)
