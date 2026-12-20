---
title: Test your docs with real questions.
description: Choose a question and the passage that answers it. Run the same search after each edit to catch a guide that slips out of reach.
layout: marketing_page
type: doc
weight: 19
draft: false
lang: en
category: product
---

## What counts as a good result?

A Kida reader asks, “How do I pass data to a slot?” The answer lives in Scoped Slots. See what changed when we tested that question against two versions of site search.

::::{tabs}
:::{tab} Before
Kida / Furatena 0.8.2

**The guide ranked 12th**

Search sent the reader to `TokenType.DATA`, a name in the API reference. It tells you nothing about passing a value back to a caller.
:::{/tab}
:::{tab} After
Kida / Furatena 0.8.3

**Scoped Slots ranked first**

The first result opens the section that shows how to use `let`. We kept the question and expected section the same.
:::{/tab}
:::{tab} Try it
Kida / Live search

**Where does it lead today?**

[Run the question on Kida](https://lbliii.github.io/kida/search/?q=How+do+I+pass+data+to+a+slot%3F). Open the first result and compare it with [Scoped Slots](https://lbliii.github.io/kida/docs/advanced/scoped-slots/#scoped-slots).
:::{/tab}
::::{/tabs}

1. **Pick a question** Copy the words a reader used in a support ticket. Keep the wording even if the guide uses a different term.
2. **Choose the answer** Link to the heading where a reader can act. A page can rank first and still open at the wrong paragraph.
3. **Repeat the search** Check the first link in a browser against that address. If it changes, read the new passage before accepting it.

## What does a passing check tell you?

A browser check tells you where the first link leads. To check what an AI agent can retrieve, [inspect the sources returned by MCP](/agents/). To check the advice itself, [run the example](/docs/operations/documentation-contracts/) on the release your reader uses.

[Write a release check](/use-cases/release-checks/) · [Compare eight searches](/proof/)
