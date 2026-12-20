---
title: "Test whether AI agents find the right docs with Furatena"
description: "When an agent cites the wrong page, replay the question against its search tool. See which passages the agent had to work with."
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

An agent links to an API reference when you ask for release notes. Is the
right page missing from search, or did the agent ignore a good result?
Start by testing the search separately.

The [eight library searches](/proof/) test the first link a reader sees in a browser. An agent can use a different route to your docs. The check below asks which sources the Model Context Protocol (MCP) server returned before the agent wrote its reply.

## Why an agent cites the wrong page

Use one question from the [packaged test cases](https://github.com/lbliii/furatena/blob/main/src/furatena/catalog/eval_datasets/v1/known_answers.json).
The question is “Where is the Furatena release history?” The expected
source is the [release page](/releases/). Keep the project name in the
question. The shorter wording in the earlier miss above makes that run
a different test.

From a Furatena checkout with the development environment installed,
save the evaluation report.

```bash
PYTHON_GIL=0 uv run fura evals --json > report.json
```

Save this as `read_report.py` beside the report. Run `python read_report.py`
to compare the release question with a request for a built-in hosted
billing console that Furatena doesn’t provide.

```python
import json
from pathlib import Path

report = json.loads(Path("report.json").read_text(encoding="utf-8"))
cases = report["data"]["retrieval_metrics"]["cases"]
by_id = {row["case_id"]: row for row in cases}

release = by_id["navigate-release-history"]
billing = by_id["reject-nonexistent-hosted-control-plane"]
print("Release rank:", release["relevant_rank"])
print("In the first three:", release["recalled_at_3"])
print("No billing result:", billing["no_result"])
```

Our run produced this output.

```text
Release rank: 1
In the first three: True
No billing result: True
```

The release page came first. The billing question passed for the opposite
reason. Returning an unrelated guide would give the agent a source for a
feature that doesn’t exist.

### Decide what to fix

```text
Where did the release page rank?
├── 1 to 3   → read the passage the agent received
├── 4 or later → inspect the pages that outranked it
└── None     → check whether the page is searchable at all
```

If the rank is `None`, the expected source was absent from the results
examined. Open the URL and check the indexed version and visibility
before rewriting. If a reference page outranks the guide, try one edit
to the opening sentence using the words a reader searched for. Repeat
the same query against the updated index and compare the ranks.

If the source ranks first, check whether the passage actually answers
the question. Then inspect the citation in the agent’s response. This
report measures retrieval. It can’t tell you what a model did with the
text. The [regression gate](/docs/operations/check-and-lint/#retrieval-regression-gate)
tracks the retrieval results across changes.

[Interpret the agent readiness score](/docs/operations/agent-readiness-score/) · [Developer onboarding](/use-cases/developer-onboarding/) · [Get started](/start/)
