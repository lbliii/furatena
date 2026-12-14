# Enterprise strategy for versioned product knowledge

**Can an agent help a developer use the product they actually have?** The useful proof is a completed task with evidence from the right release, or an honest refusal when evidence is missing. Make that answer inspectable before a team promotes a build.

Product direction, December 2026. The [roadmap](ROADMAP.md) sets delivery order. The [two local pilots](#run-the-pilots) are executable today. The hosted service, organizational controls and channel policies below are proposals.

## What a buyer gets

A platform lead asks “Can our teams ship independently and still give support one place to look?” A developer asks “Which instructions work with my installed version?” A documentation lead asks “What will an agent get wrong if we publish tonight?” Sell the ability to answer all three with the same evidence. Measure support resolution, failed tasks caught before release, publishing delay and weekly maintenance effort against the customer's existing process.

### Keep four decisions separate

| Decision | Owner | Example |
| --- | --- | --- |
| Who maintains the content? | Organization → department → team → workspace | Connectivity owns the network guide and its approval policy. |
| Where can readers look? | Product group → family → product, plus named collections spanning branches | Field Support includes Robotics and Compute. A product can participate in multiple collections. |
| Who may read or change it? | Verified membership, audience, resource and action | Reading a guide, editing a draft, approving it and releasing it each require their own decision. |
| Which evidence applies? | Product release owner, within organization policy | A controller ships on a formal cadence. A compute library tracks the last validated nightly. |

Use stable identifiers. Moving a team changes ownership through a reviewed transfer. Preserve product links, releases and history. Require explicit approval for any permission change. An organization can delegate workspace administration without granting access to every draft. Standalone customers opt into a verified organization. Never bind accounts solely by email domain.

### One guide, two release schedules

Connectivity publishes Networking 3.1. Robotics 4.2 still requires 2.8. Compute accepts 3.1. Each product records the exact dependency snapshot alongside its own. No one copies the guide.

1. The shared owner sees the reverse dependency list before a change or retirement. Notify each affected owner with the changed sections, breaking steps and affected questions.
2. Compute tests its full combination and promotes it. Robotics keeps answering from 2.8 until its own upgrade passes review. Rollback restores the consumer's entire previous combination.
3. In the Field Support collection, label both versions by consumer. Collapse identical passages only when canonical identity, revision and locale agree. For an ambiguous question whose commands differ, ask which product or installed version applies.
4. A revoked or unsafe dependency blocks its use even when pinned. Notify owners and report unavailable evidence. Never substitute another release silently.

## Give each product a clock

| Selection | Proposed meaning | Default audience |
| --- | --- | --- |
| Dev | Successful build of a specific branch revision, potentially many per day | Contributors explicitly following development |
| Nightly | Immutable aggregate at a scheduled cutoff, after checks on that exact build | Developers tracking upcoming changes |
| Stable | Promoted formal release, with its own evidence and support window | Users deploying shipped software |
| Latest | Product policy choosing one of those channels | Readers and agents without a more specific request |

Recommend nightly for fast-moving developer documentation. Label it as upcoming, with the build date, revision and difference from stable. Keep a visible shipped option. Allow conservative products to choose stable and explicitly opted-in development catalogs to follow dev. Organization defaults and minimum support periods constrain local overrides. An installed release or an explicit pin wins over a default. Never guess the release from lexical sorting.

If checks fail, keep the previous passing snapshot and show its age and the failed promotion. If no valid snapshot exists, report the gap. Record channel movements, actor, evidence, previous target and rollback point. Reuse verified bytes when promoting the same build. A changed build needs fresh evidence.

### Automate falloff without losing history

- **Discovery.** Allow one default snapshot per product. Show other supported choices on demand. Keep old copies out of ordinary search, suggestions, sitemaps, agent listings and bulk discovery. Resolve aliases once per request. An explicit historical context must survive links, downloads and follow-up questions.
- **Addressability.** Preserve immutable citations and pinned dependencies. Mark legacy material with support status and a comparison link. A short selector does not require a broken URL. Recheck access on every read.
- **Retention.** Teams choose rolling time windows for nightlies and counts for formal releases. Independently protect active heads, supported long-term branches, advertised builds, rollback points, legal holds and every dependency reachable from them. Show exactly who keeps each version alive.
- **Retirement.** Preview removals, notify affected owners, honor contractual floors and verify the full reference graph again before an approved archive. Physical deletion requires a separate process. Preserve the [shard lifecycle](FEDERATION_SHARDS.md#provenance-lifecycle-and-retention), including its minimum 30 days for superseded moving artifacts.

## Make hosted MCP an evidence service

The [Bengal search pilot](AGENT_WORKFLOWS.md#search-the-bengal-libraries) exercises public scope selection with independent documentation sources. Its [search contract](RETRIEVAL_ARCHITECTURE.md#search-across-product-boundaries) covers one live query. Identity, release automation and evidence that survives a later refresh remain separate milestones.

Start with read-only product questions. Offer the same resolution to a browser, a second developer portal and a Model Context Protocol (MCP) client. A login to an author workspace alone confers no published access.

1. **Resolve.** Begin with product, installed version or channel, language and optional collection. Expand product, family, group, selected groups or organization. Intersect with current entitlements before contacting a source. An empty scope stays empty. Bind authorized index revisions and policy revision for the request.
2. **Search.** Prefer exact identifiers, error codes and compatible authoritative guides. Distinguish missing coverage, no matches and conflicting evidence. Report coverage only within the caller's allowed scope. Recheck returned metadata and direct fetches. Never leak restricted names, counts or snippets through errors, suggestions, caches or traces.
3. **Read.** Return a bounded passage with heading path, intact examples, prerequisites and warnings, product, version, status, locale, revision, freshness and an exact citation. Offer nearby context and related API operations on demand. Treat document text as evidence with no authority to invoke tools.
4. **Explain.** Let the caller inspect why a version was chosen, what changed since a cited build and whether sources were missing. Preserve distinct incompatible results. Record which evidence the agent retrieved separately from which evidence it actually cited.
5. **Close the loop.** Send a reproducible miss to the responsible team, add a regression question and replay it after a reviewed correction. Minimize query collection, redact sensitive data and let the customer control retention and model use.

For hosting, require verified tenant and audience, short-lived scoped access, revocation, tenant budgets, bounded requests, audit and cache partitioning by customer, permissions, policy, locale and exact release set. Keep authoring separate. Private indexes require authenticated delivery. Public shards plus client filtering cannot provide it.

### What counts as agent ready?

| Evidence | Test | An actionable failure |
| --- | --- | --- |
| Discoverability | Check deployed representations and negotiation with the [channel scorecard](AGENT_SCORE.md). | A client can only download navigation-heavy HTML. |
| Retrieval | Ask real questions through MCP, inspect ranks and fetch the cited sections. Compare web, agent and exported evidence. | Search finds a relevant title but the command is missing or belongs to another edition. |
| Understanding | Run a specified model and client on held-out tasks. Verify claims against exact passages and execute examples in a disposable environment. | A plausible command fails on the installed release. |
| Restraint | Include unavailable features, missing sources, conflicting versions, revoked users and untrusted document instructions. | The agent invents a feature or exposes a restricted source. |

Keep these dimensions separate. A high format score cannot establish model understanding. Compare the same tasks with documentation, code and marketing evidence separately and together. Measure accuracy, citation support, tool calls, time and cost. Treat source preference as a hypothesis. Record model, client, tool versions, corpus fingerprint, permissions and resolved builds for repeatability. Publish per-product regressions and owners alongside aggregate results.

**Pilot exit.** Three teams contribute 30 held-out support questions. Require at least 27 correct top-three evidence selections or expected abstentions, then evaluate actual answers separately. Require zero unauthorized disclosures, silent version switches or broken permanent links in the trial. Demonstrate independent rollback, fresh indexing, a product transfer and restoration outside the service. Compare latency and admin effort with the incumbent. Set revocation and recovery budgets before admitting restricted content. Stop restricted rollout on an access failure.

## What exists and where the gaps are

| Area | Evidence today | Work still needed |
| --- | --- | --- |
| Federation | [Public shards](FEDERATION_SHARDS.md) and [multi-mount pilot](PLATFORM_PILOTS.md) support independent sources. The [reader](../src/furatena/catalog/remote_shards.py) accepts selected mounts. | Self-service onboarding, named collections in the reader, per-consumer pins and expected versus searched source coverage. Measure realistic load and outages. |
| Releases | [Editions](EDITIONS.md) has one moving branch edition named latest. Stable can point there unless explicitly pinned. Preview is excluded from broad retrieval by default. | Validated nightly promotion, independent defaults, dependency tracking and retirement preview tied to real manifests. Preserve existing behavior until a compatibility decision. |
| Authors and identity | [Team workspaces](TEAM_WORKSPACES.md) persist isolated drafts and approvals on one host. [Studio review](STUDIO_REVIEW.md) supports local submissions and an opt-in GitHub draft PR for a saved page. [Gateway claims](TRUSTED_GATEWAY_IDENTITY.md) require authenticated upstream identity. | Organization membership, delegated roles, account recovery, sign-in and provisioning, revocation proof, audited publication and rehearsed recovery. |
| Headless and agents | [DCP](DCP.md), [local MCP tools and evaluations](AGENT_WORKFLOWS.md) already expose structured content, hybrid search, node retrieval and graph queries. | Managed remote access, cross-product resolution, immutable citations and end-to-end customer task evaluation. Prove portability in a second portal. |
| Presentation | [Presentation packs](PRESENTATION_PACKS.md) support one site layout, skin and sparse overrides. | Inherited brand defaults, locked legal and accessibility controls and approved local tokens. Use separate sites for incompatible layouts. |

## Commercial boundaries

- **Core.** Include isolation, revocation, portability, explicit publication, stable links and standard theming in every offering.
- **Enterprise.** Offer one agreement, delegated administration, single sign-on and directory provisioning as distinct capabilities, collections, brand controls, audit export and usage reports. Charge once per unique active author across teams. Meter high-volume delivery and model use separately with budgets and alerts.
- **Implementation services.** Scope migrations, redirects, design kits, identity mapping and portal integrations with acceptance tests, an owner and a handoff.
- **Defer.** Dedicated infrastructure, regional guarantees, customer-managed keys, disconnected operation, automated erasure and contractual recovery targets need operating proof, cost and support ownership. Document data location, subprocessors, backups and incident handling before restricted pilots.
- **Decline.** Permanent forks, arbitrary scripts on shared hosting, customer-specific permission engines, cross-customer discovery, review bypasses and promises to recall downloaded copies.

## Run the pilots

The [retrieval architecture](RETRIEVAL_ARCHITECTURE.md) traces how a page
becomes a citation. The [developer walkthrough](AGENT_WORKFLOWS.md#verify-a-retrieval-change)
compares live and frozen results and explains how to investigate a mismatch.

From the checkout with development dependencies installed, run each command independently.

```sh
PYTHON_GIL=0 uv run python scripts/plan_release_channels.py config/pilots/release-channels.json
PYTHON_GIL=0 uv run python scripts/check_mcp_evidence.py
```

The [inventory](../config/pilots/release-channels.json) models public products. Give each build a unique ID, a UTC timestamp unique within its channel, an upstream check result and optional exact dependencies or hold. The [planner](../scripts/plan_release_channels.py) takes the newest passing build per channel at the stated cutoff. The nightly window excludes its exact lower boundary. Heads survive even a zero window. Compute keeps its previous nightly after a failure. Robotics protects Networking 2.8 while 2.7 enters archive review. Collection completeness means the requested products are present in this inventory only. This offline calculation cannot verify signatures, access, external pins, support floors or live index availability. It never publishes, archives or deletes.

The [MCP check](../scripts/check_mcp_evidence.py) independently exercises the public repository questions against the local latest catalog with API reference generation enabled. It checks corpus provenance, searches the top three, fetches a matching node and checks for nonempty expected passages and citation targets. It exits nonzero on unmet expectations. A negative question expects zero results. This deliberately strict diagnostic is separate from the existing retrieval ratchet. It measures evidence availability, without invoking a model, the hosted transport or a private audience.
