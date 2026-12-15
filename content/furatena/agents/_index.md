---
title: What did the agent actually find?
description: Check the questions your docs need to answer. Follow each search result to a source passage and spot gaps before release.
layout: marketing_page
type: page
weight: 21
draft: false
lang: en
keywords:
- Agent readiness
- Retrieval and MCP
category: product
---

## Read the evidence behind a result.

Compare the expected guide with what local MCP search actually returned in an earlier run.

::::{tabs}
:::{tab} Found
Installation / Verify the install

**How do I verify the install?**

The installation guide was in the top three. Its verification section contained the commands.

```text
uv run fura --help
uv run fura theme list
```
:::{/tab}
:::{tab} Missed
Expected / Releases

**Where is the release history?**

An internal API reference outranked the release page. Inspect which pages search includes.

```text
Expected   /releases/
Returned   /api/…/operation_lease/
```
:::{/tab}
:::{tab} Unexpected
Expected / No results

**What if the feature does not exist?**

The feature did not exist. Unrelated hits gave the agent no basis for an answer.

```text
Expected   No matching source
Returned   /docs/
```
:::{/tab}
::::{/tabs}

1. **Check the published files** Inspect the index, page text and links an agent can actually read.
2. **Exercise the tools** Run the packaged questions through local search. Review the ranking and citations.
3. **Verify the outcome** Try the retrieved commands on the target release. Retrieval alone cannot establish that a model will succeed.

[Developer onboarding](/use-cases/developer-onboarding/) · [Get started](/start/)
