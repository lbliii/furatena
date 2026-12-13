# How Furatena retrieves evidence for agents

A developer asks, “Where is the release history?” The guide can exist, render
correctly and still be absent from every result. To diagnose that failure,
follow the page from the source tree to the passage an agent can cite.

This describes the code in this checkout. The [developer walkthrough](AGENT_WORKFLOWS.md#verify-a-retrieval-change)
replays the example. The [enterprise strategy](ENTERPRISE_STRATEGY.md) and
[roadmap](ROADMAP.md) cover proposed capabilities.

## From source to citation

```mermaid
flowchart TD
    Source["Source and front matter"] --> Adapter["Format adapter"]
    Adapter --> Node["DocNode with Content IR and provenance"]
    Node --> Live["Live catalog"]
    Node --> Freeze["Export eligible pages and document scope"]
    Freeze --> Frozen["Reopened frozen catalog"]
    Freeze --> Static["Static catalog and search indexes"]
    Live --> Select["Select documents for the query and caller"]
    Frozen --> Select
    Select --> Rank["Combine keyword and passage matches"]
    Rank --> Browser["Browser search"]
    Rank --> MCP["MCP semantic_search"]
    MCP --> Fetch["retrieve_node checks access for the selected node"]
    Fetch --> Cite["Passage text and source URL"]
```

The diagram follows local documents. A static index is a portable data source.
Reading it does not run the server's ranking algorithm. Remote indexes have
a separate [public federation contract](FEDERATION_SHARDS.md).

### 1. Preserve meaning and identity

[The loader](../src/furatena/catalog/loader.py) constructs a page node from
the adapter's output. The node carries its mount, edition, slug, locale and
source metadata. [Content IR](DUAL_IR.md) preserves structure such as headings
and links. [Chunk creation](../src/furatena/catalog/chunks.py) uses section
text when available and has a body fallback. A section has a chunk ID and a
URL fragment. The page ID identifies the document, while a section link
locates the passage within it.

An edition can move. A URL under `latest` alone cannot reproduce yesterday's
evidence. Record the resolved source revision or artifact digest when comparing
builds. See [edition identity and aliases](EDITIONS.md).

### 2. Separate catalog membership from search eligibility

On a mount with a `docs/` directory, the local document list includes pages in
that tree, generated API reference and pages explicitly marked `type: doc`.
Without a docs tree, the loader considers the broader page set. Edition and
language rules still apply. A page's default rendering layout does not opt it
into the document list.

The [release index](../content/furatena/releases/_index.md) lives outside the
docs tree. Its explicit type lets search find it without also treating the
site's marketing pages as guides. An entry in [DCP](DCP.md) or a vector in
the embedding index alone says little about whether a query can return it.

[Search authorization](../src/furatena/catalog/access.py) applies independently.
The caller's search access, selected mount, edition, lifecycle and other
filters constrain eligible results. A direct node fetch checks retrieval
access again. A page label, a known ID or a higher score grants no permission.

### 3. Keep the same document set after freezing

A frozen service can run without the original source directory. Rechecking
the filesystem alone would give a different answer. Newly built [mounts](../src/furatena/catalog/freeze.py)
and [release shards](../src/furatena/catalog/edition_shards.py) save
[`document-scope.json`](../src/furatena/catalog/freeze_documents.py) alongside
the shard catalog. This internal file records whether the docs tree existed
and the IDs of explicitly typed documents present in the export projection.
It carries no page bodies and adds no fields to DCP.

The frozen loader restores that selection. A live author overlay checks the
working tree. Older builds without the file retain directory-based selection.
Rebuild a disposable catalog to test the new behavior. Keep published immutable
artifacts intact. A malformed scope must fail loading instead of widening the
selection.

### 4. Rank candidates and fetch the evidence

[Keyword search](../src/furatena/catalog/search.py) gives additional weight
to qualified identifiers and matching task headings. [Hybrid search](../src/furatena/catalog/semantic.py)
combines those hits with passage matches. The default ranking favors qualifying
keyword matches. Its English how-to filter can drop candidates that mention
only scattered parts of a requested feature. The [ranking rules](AGENT_WORKFLOWS.md#versioned-known-answer-corpus)
describe the threshold and the risk of missing paraphrases.

The [browser](../src/furatena/catalog/search_experience.py) and
[local MCP server](../src/furatena/catalog/mcp.py) share this search path.
For equivalent requests, compare the effective filters first. An MCP client
can pass the returned node ID to `retrieve_node` and select a passage.
The diagnostic uses an answer key to make that selection. A real agent
still has to decide which source supports its claim.

## What the evidence establishes

| Question | Evidence | Limit |
| --- | --- | --- |
| Can a client read the published site? | [Deployment scorecard](AGENT_SCORE.md) for sampled pages and channels | A well-formed page can still describe the wrong release. |
| Can search find the expected guide? | [Known-answer evaluation](../src/furatena/catalog/retrieval_metrics.py) with positive, negative and restricted cases | A relevant page can omit the needed step. |
| Can MCP fetch the expected passage? | [Local evidence check](../scripts/check_mcp_evidence.py) for public questions on `latest` | A usable citation cannot establish that a model used it correctly. |
| Can the developer finish the task? | Proposed held-out tasks with pinned builds, a specified client and model, and an independently checked outcome | No current retrieval metric answers this question. |

For the unsupported billing-console question the expected observation is
an empty result set. That demonstrates restraint by the search system on
this example. A model can still invent a feature, and an empty result can
also mean missing coverage.

## Where release policy fits

The [release planner](../scripts/plan_release_channels.py) is an independent
simulation. It can explain why Robotics needs an older Networking guide while
Compute uses a newer one. Its decisions do not change live search, aliases,
retention or access.

The proposed next step is to bind each authorized product to a verified build
and its dependency revisions, then reuse those choices across search and
follow-up reads. A release comparison would replay identical tasks against
both builds and identify the first changed source, affected consumers and
responsible owner. Hosted MCP, automatic promotion and model-driven task
verification remain [roadmap work](ROADMAP.md#enterprise-delivery-order).
