---
title: Can readers find the right guide?
description: We asked one question on each of eight library sites. The intended guide came first on one site before the search update and on all eight afterward.
layout: marketing_page
type: page
weight: 50
draft: false
lang: en
keywords: [Furatena proof, documentation graph, agent artifacts, retrieval evaluation, documentation platform]
category: product
---

## What changed for readers?

In Kida, a question about passing data to a slot moved the guide from twelfth to first. In Pounce, the guide already ranked first. The fix opened it at the advice on worker counts instead of a later section about database limits.

These are the recorded results for Furatena 0.8.2 and 0.8.3. Each library contributed one question. You can [inspect every question and expected link](https://github.com/lbliii/furatena/blob/v0.8.3/tests/fixtures/reader-questions.json), [run the same checks](https://github.com/lbliii/furatena/blob/v0.8.3/tests/README.md#reader-questions-across-libraries) or [write a check for a different site](/use-cases/release-checks/).

## Inspect the published files

Open the [documentation index](/docs/) and compare it with [the Markdown](/docs.md).
Pick a page in [the catalog](/catalog.json) and trace its headings in [the structure index](/structure.json).
Use [the semantic index](/semantic.json) to see which passages a search client can retrieve.

## Check what an agent can reach

[Discovery instructions](/llms.txt) and [tool descriptions](/tools.json) travel with a static export.
A static host serves files. Running a query requires a search client or a live service.
The [delivery guide](/docs/concepts/static-vs-live-agent-readiness/) explains the differences.

## Read the sample report

This separate test compares three cases across two runs of the Furatena known-answer suite. Both runs used local MCP search on the same public corpus in the latest edition.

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
