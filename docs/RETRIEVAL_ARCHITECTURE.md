# How Furatena retrieves evidence for agents

A developer asks, “Where is the release history?” The guide can exist, render
correctly and still be absent from every result. To diagnose that failure,
follow the page from the source tree to the passage an agent can cite.

This describes the code in this checkout. The [developer walkthrough](AGENT_WORKFLOWS.md#verify-a-retrieval-change)
replays the example. The [enterprise strategy](ENTERPRISE_STRATEGY.md) and
[roadmap](ROADMAP.md) cover proposed capabilities.

## Search across product boundaries

An author can put an optional [search-scopes.json](../config/pilots/bengal/search-scopes.json)
beside the live app's `docs.yaml`. The registry compiles it once per instance.
Each product names its own mount and edition, plus any dependency editions
it needs. A family joins products, a group joins families or products, and a
collection can span all three. Names must be unique. Membership can refer
only to an earlier level, so cyclic definitions fail at startup.

```json
{
  "products": {
    "robotics": {"robotics": "latest", "networking": "2.8"},
    "compute": {"compute": "latest", "networking": "3.1"}
  },
  "families": {"field": ["robotics"]},
  "groups": {"platform": ["compute"]},
  "collections": {"support": ["field", "platform"]}
}
```

A search for `networking` within `field` reaches 2.8. A search within
`support` reaches both editions. Changing the compute pin to 2.8 collapses
the two sources into one, with both consumers recorded. Restart the app to
apply a reviewed change. Use concrete editions for compatibility. A floating
`latest` follows the configured source and can move between queries.

[Scope resolution](../src/furatena/catalog/federated_scopes.py) precedes
ranking. It applies mount access, edition and lifecycle constraints, resolves
remote aliases against verified manifests, deduplicates by mount and concrete
edition, and checks the remote fan-out limit before fetching indexes. Each
remote query and its page materialization use the same descriptor. Local
search uses the edition's catalog snapshot and embedding index. Both paths
check page eligibility and merge results with the usual keyword-first ranking
before applying the final limit.

`/search`, `/search/suggest`, `/search.json`, `/search/semantic` and MCP
`semantic_search` accept a named `scope`. Omit it to retain normal behavior.
A bad scope returns HTTP 400 or MCP invalid parameters. An additional
`mount` or `edition` narrows the selected set. An empty intersection returns
no hits. An empty scoped JSON query never dumps the full index.

Scoped JSON includes `coverage.sources` with the resolved mount, edition,
consumer products and a fingerprint for each remote source. A missing
configured source, missing pin or unavailable remote index or catalog sets
`coverage.complete` to false. The reader displays a partial-results notice.
Access exclusions and lifecycle filters do not count as failed sources.
Coverage describes the eligible search space, not the quality of an answer.
Use public names for scopes. A collection grants no access.

### Fetch the publication cited by search

Copy both `node_id` and `shard_fingerprint` from a scoped remote hit into
MCP `retrieve_node`. For HTTP, pass the same values as `id` and
`shard_fingerprint` to `/catalog/retrieve`. The fingerprint covers the
published inventory, including the search index and catalog. The response
returns the same fingerprint with the passage. A node ID alone requests
the currently served copy of that edition. Remote fetches limit backlinks
to that publication and omit suggestions from the local similarity index.

For example, a result from networking 2.8 still retrieves its original
passage after the default advances to 4.0 if the hub still serves that
publication. Replacing 2.8 under the same node ID, withdrawing the shard or
losing access yields HTTP 404 or MCP `unknown node_id`. Run a new search
before citing a replacement. Current access and end-of-life checks apply to
every fetch. The fingerprint grants no access and carries no signature.

Reproduce the in-memory pilot with
`uv run pytest tests/test_remote_shards.py -k product_scopes`.

The [Bengal walkthrough](AGENT_WORKFLOWS.md#search-the-bengal-libraries)
uses real Git sources. A [release candidate](AGENT_WORKFLOWS.md#verify-a-bengal-release)
pins each library independently, freezes the catalog, then removes its Git
cache before reading. For each test query the gate compares ordered reader
links with API URLs, checks the API and in-process MCP node order and coverage,
verifies the source refs and opens the first result with a matching passage.
A failed check blocks the new directory from replacing a working reader.
The manifest digest identifies the tested artifact. It does not prove who
published it.

The [remote contract test](../tests/test_remote_shards.py)
publishes test artifacts in memory and uses a test verifier. The
[Patitas pilot](PUBLIC_FEDERATION_PILOT.md) separately verified a tag-published
artifact on an independent reader without local content. Static exports keep
their existing indexes. Production publisher verification, signed receipts for
later fetches, automatic promotion and managed private federation remain on the
[roadmap](ROADMAP.md).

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

A wiki link such as `[[releases/0.4.0]]` first uses the usual documentation
and federated lookup. When both miss, the scanner checks the exact public
slug in the same library. Qualified links retain their existing mount
selection. The resolved destination enters Content IR before ranking, so
the graph and rendered page agree even when a project keeps releases outside
its docs directory.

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
