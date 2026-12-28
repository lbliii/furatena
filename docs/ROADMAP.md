# Furatena roadmap

**Prove that a developer and an agent can find the same correct instructions for the product they use.** Start with independently released products sharing one dependency. A support team needs one searchable collection, each product team needs control of its own schedule, and a reader needs a trustworthy citation. The [enterprise strategy](ENTERPRISE_STRATEGY.md) defines the buyer, release model, readiness evidence and commercial boundaries.

## Enterprise delivery order

| Stage | Deliverable | Exit evidence |
| --- | --- | --- |
| Now · Local diagnostics | [Release preview and MCP evidence check](ENTERPRISE_STRATEGY.md#run-the-pilots). Use the synthetic policy inventory and separately exercise the actual local catalog. | Reproduce a failed nightly, an old pinned guide and incomplete collection. Keep the release history discoverable and reject weak matches for an unavailable billing console. |
| Now · Public federation pilot | [Named scopes](RETRIEVAL_ARCHITECTURE.md#search-across-product-boundaries) let the live reader and MCP search the same product, family, group or collection. [Run the Bengal example](AGENT_WORKFLOWS.md#search-the-bengal-libraries). | The test portal exercises duplicate membership, independent pins, incomplete coverage and rollback. [Follow-up fetches](RETRIEVAL_ARCHITECTURE.md#fetch-the-publication-cited-by-search) with a remote fingerprint return the cited publication or abstain. The [Patitas pilot](PUBLIC_FEDERATION_PILOT.md) verified independent deployment. Rollout still needs production signature verification and signed cross-request receipts. |
| Then · Release automation | [Bengal candidates](AGENT_WORKFLOWS.md#verify-a-bengal-release) refresh selected sources and check citations before review. Next, preview policy changes against live references, run scheduled checks and support reviewed channel promotion. Keep retention decisions separate. | A failed build holds the previous channel. Replay one month of builds, inspect the dependency impact and prove old copies leave default discovery across search, exports and agents while immutable links still work. |
| Then · Hosted read-only MCP | Extend the optional public page citation check to one immutable context across products and follow-ups. Add task reports and privacy-controlled feedback. | Replay the local retrieval regressions through the hosted transport. Meet the [held-out pilot criteria](ENTERPRISE_STRATEGY.md#what-counts-as-agent-ready) and test real model answers against executable product examples. |
| Parallel prerequisite · Identity | Follow the [open, private and mixed access design](CONTRIBUTOR_ACCESS.md). Connect verified organizations to teams, scopes, provisioning and reviewed publication. Exercise recovery and audit export. | Onboard, transfer and offboard a team. Prove revocation across links, cached responses, exports, search and MCP before any restricted federation. |
| Expansion · Enterprise service | Add managed branding, usage budgets, customer-owned configuration and supported integrations. | An administrator can operate the service, restore a product and export its history without maintainer intervention. |

These stages are proposals. The pilots leave production defaults unchanged. Track improvements against the [feature inventory](feature-inventory/README.md) and the [competitive research](COMPETITIVE_RESEARCH.md).

## What a team needs to switch

| Team | What it would lose on switching today | What would justify the switch |
| --- | --- | --- |
| Mintlify team with writers and engineers | A browser editor with shared review, a managed site on its own domain, and visibility into searches and assistant conversations. Teams that rely on simultaneous editing also need a credible co-editing path. | A writer can ship a reviewed correction without an engineer. The team can see which reader question failed, fix the right edition, and verify that the correction reached the site and agent output. [Mintlify editor](https://www.mintlify.com/docs/editor) · [Mintlify analytics](https://www.mintlify.com/docs/analytics) |
| Fern team publishing a versioned API | An authenticated API Explorer, working examples aligned with generated SDKs, and cited answers scoped to the reader. Some teams also depend on a particular spec format or on Fern operating their SDK releases. | A developer can make a successful call and run a matching SDK example for the chosen release. The team can keep its current SDK pipeline while moving the docs. A shared catalog can then expose the same version, visibility and change history across outputs. [Fern API Explorer](https://buildwithfern.com/learn/docs/api-references/api-explorer) · [Fern SDKs](https://buildwithfern.com/learn/sdks/overview/introduction) · [Ask Fern](https://buildwithfern.com/learn/docs/ai-features/ask-fern/overview) |

## Adoption workflows

These proposed workflows complement the enterprise stages. Their order reflects how often the customer needs the workflow, the consequence of failure, and how much of it Furatena can deliver with the catalog it already has.

### 1. Publish a reviewed change

[Studio Releases](STUDIO_REVIEW.md#publish-from-studio) can promote one to twenty Markdown pages on a configured managed reader after checking independent GitHub approval, branch policy and the exact merged tree. The [offline rehearsal](../tests/test_studio_delivery.py) covers repeat publication, citations, recovery and a corrected release. The [live rehearsal](STUDIO_REVIEW.md#live-rehearsal-on-december-27-2026) exercised protected full-site previews, stale approval dismissal, publication, cited answers, rollback and a corrected release with separate GitHub accounts under automation on temporary HTTPS domains. Remaining evidence includes clean-account setup and a customer team completing the workflow on its own domain. [Authoring](AUTHORING.md) · [Publication workflow](PUBLICATION_WORKFLOW_SERVICE.md) · [Governed previews](GOVERNED_PR_PREVIEWS.md)

**The increment passes when** a writer and a different reviewer complete the flow in their browsers. Retrying submission creates one PR. A stale approval cannot publish a newer edit, an unauthorized reader cannot see the preview, and a failed submission leaves the source recoverable. For the pilot release, connect merge to publication on the team's domain, verify the approved revision and visibility in web and agent output, and restore the prior revision. Have the team ship a second correction without maintainer help. A clean-account deployment and working rollback are prerequisites for calling this a hosted replacement. [Projection inspection](PUBLIC_PROJECTION_INSPECTION.md) · [Preview evidence still needed](RAILWAY_PR_PREVIEW_EVIDENCE.md)

### 2. Answer a reader’s question and close the gap

[Public reader tools](AGENT_WORKFLOWS.md#hosted-reader-answers) and browser search share a passage selector. The [question inbox](AUTHORING.md#answer-a-reader-question) ranks explicit submissions by edition and lets editors claim and replay them. Next, take a shared question through a real team release and verify the improved answer in both clients. [Retrieval benchmarks](PERFORMANCE.md) · [Feedback events](../src/furatena/catalog/retrieval_feedback.py)

**Use the same corpus** to compare Furatena and the incumbent on held-out reader tasks. Record correct answer, correct edition, valid citation, time to resolution and appropriate abstention. Include restricted sources and an obsolete release with a plausible wrong answer. Keep the existing retrieval gates of at least 80% recall at three and zero private leaks. Verify that publishing a correction resolves a previously unanswered question. [Adoption gates](../content/furatena/docs/concepts/adoption-readiness-scorecard.md)

### 3. Complete the API reader’s first successful call

Start with one versioned OpenAPI operation, an authenticated sandbox request and an executable example from the team's existing SDK. Furatena already preserved 1,194 operations through reference generation and export in a public pilot. The remaining work is to get a reader from the reference page to a successful request and keep the sample in sync on the next release. **For an API-first Fern pilot, move this milestone directly after milestone 1.** [OpenAPI pilot](PLATFORM_PILOTS.md) · [Try-it contract](../src/furatena/catalog/autodoc/__init__.py)

**The pilot succeeds when** a new developer selects an edition, makes an authorized request, understands a failed request and runs the equivalent SDK example. Change the operation in the next release and verify the reference, sample and agent inventory agree in both editions. Static export must retain a useful example with no credentials. A team whose release process requires native SDK generation or an unsupported protocol needs a verified integration before cutover.

## Migration and later investments

Treat migration as a one-time cutover cost for each adopter. AI assistance can accelerate component conversion and content cleanup. The historical MDX pilot measured eligibility for a deterministic converter, so its manual-review count does not estimate AI-assisted labor. During a pilot, use the customer's preferred tools, measure actual reviewer time, and check important URLs and redirects, navigation, code samples, versions and access boundaries before moving traffic. Invest in importer tooling when the same blocker recurs across independent sites. [Migration evidence](MIGRATION_PILOTS.md) · [Real-repository pilots](https://github.com/lbliii/furatena/issues/123)

Full visual co-editing, native SDK generators, additional API protocols, hosted reviewer sign-in, automatic docs PRs and a broad connector catalog need a named adopter dependency or repeated evidence of lost use. A requirement can rule a buyer out today even if it ranks lower for the first cohort. The inventory records each capability's rating, evidence and next proof. [Filterable inventory](feature-inventory/capabilities.csv)

## Engineering work supporting these milestones

Sites own their presentation in Kida, HTML and CSS. Track implementation in the live issue hierarchy and give each increment a caller, an observable outcome and a focused check. [Issue backlog](https://github.com/lbliii/furatena/issues) · [Runtime and presentation saga](https://github.com/lbliii/furatena/issues/321)

## Runtime and presentation

| Surface | Shipped proof and next decision |
| --- | --- |
| Built-in site | Marketing, the shared shell, and content directives use Furatena-owned Kida, HTML and CSS. Clean wheel and source installs render and export without Chirp UI. [Marketing](https://github.com/lbliii/furatena/pull/622) · [Shell](https://github.com/lbliii/furatena/pull/643) · [Reader and legacy compatibility](https://github.com/lbliii/furatena/pull/646) |
| Browser runtime | The browser runtime is self-hosted htmx 4.0.2 with `hx-preload`. It is the only htmx build Furatena ships. The 4.0.2 replay covers boosted and fragment requests, URL and title history, one author reload with preserved editing state, and subpath exports. [Candidate and activation](HTMX4_CANDIDATE.md) · [Promotion](https://github.com/lbliii/furatena/issues/321) |
| Print and PDF | The physical PDF matrix covers live and frozen/static sites, paper sizes, grayscale, disclosure content and external link annotations. Retain the hosted artifact with its tested revision when updating the baseline. [Print proof](https://github.com/lbliii/furatena/pull/648) |
| Catalog boundaries | A fresh process can import catalog models without loading the app and CLI. An export that fails during setup restores the caller’s environment for the next site. Both behaviors have regression tests. [Import boundary](https://github.com/lbliii/furatena/pull/637) · [Export recovery](https://github.com/lbliii/furatena/pull/639) |

## CI priorities

Fast validation, the public-safety lane and the event gate now have recorded draft and ready runs. Use the impact manifest for lane ownership. Compare the routed jobs against the same workload before changing the required checks. The target is at least 60% lower comparable runner usage. Check protection changes separately after the existing and replacement checks have both produced green results. [CI guide](CI.md) · [Routing](https://github.com/lbliii/furatena/issues/589) · [Measurement and cutover](https://github.com/lbliii/furatena/issues/590)

## Federation and deployment

- A [Patitas tag push and independent download](PUBLIC_FEDERATION_PILOT.md) verified the archive digest and served the published guide from a separate reader with no local content. [Publisher](https://github.com/lbliii/furatena/issues/360) · [Remote mounts](https://github.com/lbliii/furatena/issues/361)
- Federated search met its measured scale criteria at eight and 100 mounts across four editions. Discovery follows the public hub index to a mount index and a Markdown document. The index can be read before a remote catalog loads, and protected mounts stay out of the public index. [Search measurements](PERFORMANCE.md#federated-shard-search-profile) · [Discovery](https://github.com/lbliii/furatena/issues/364)
- Hosted lifecycle and downstream canary work depends on public Chirp contracts. The contributor-factory guide records the required HTTP, browser and installed-site evidence. [Upstream dependencies](https://github.com/lbliii/furatena/issues/623) · [Contributor workflow](https://github.com/lbliii/furatena/pull/631)
- Use the public MIT repository and PyPI package for the Railway template. Clean-account deployment and rollback still require an operator receipt. Private images remain an optional operating profile. [Distribution decision](OSS_DISTRIBUTION_DECISION.md) · [Railway epic](https://github.com/lbliii/furatena/issues/452)
- Revisit hosted preview identity and organization content packs when an adopter needs them and the corresponding access or bootstrap contract has an owner. [Preview identity](https://github.com/lbliii/furatena/issues/512) · [Content packs](https://github.com/lbliii/furatena/issues/605)

The original 29 delivery waves are preserved in the [delivery history](ROADMAP_HISTORY.md).
