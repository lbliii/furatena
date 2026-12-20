---
title: "Test whether AI agents find the right docs with Furatena"
description: "Check a documentation question against an expected source. Inspect a missed result, revise the guide and repeat the MCP search."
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

## Reproduce a retrieval check

From a Furatena checkout, run the packaged questions against the local documentation.

```bash
PYTHON_GIL=0 uv run fura evals --json
```

Find `navigate-release-history` in the results. The [test case](https://github.com/lbliii/furatena/blob/main/src/furatena/catalog/eval_datasets/v1/known_answers.json) asks “Where is the Furatena release history?” and expects `/releases/`. In our run, `relevant_rank` was 1 and `recalled_at_3` was true. The release page came first.

The earlier miss above used a shorter question. Keep the wording fixed when testing an edit. If the wrong reference wins, check that the release page is indexed, add “release history” to its opening sentence and rerun the same case. Compare ranks and open the returned page to confirm the answer is there.

[Interpret the agent readiness score](/docs/operations/agent-readiness-score/) · [Developer onboarding](/use-cases/developer-onboarding/) · [Get started](/start/)
