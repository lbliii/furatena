# Furatena roadmap

**Catch a documentation error on the team’s current site before asking it to move.** Start with teams maintaining public Python guides for two supported releases. A release lead needs to know which instructions still work, a writer needs to fix a miss, and a developer needs the right command for the installed version.

## Soft launch first

Start with a small invitation to [break and repair one guide](../content/furatena/docs/operations/check-and-lint.md#try-a-broken-guide).
A maintainer can try the preview in a disposable folder, keep their host and stop
without migrating content. The Git preview and the stable package are separate
offers. PyPI 0.9.1 supports the publishing quickstart. Reserve the guide-check
pitch for a build that actually includes it.

| Before inviting anyone | Evidence to keep | Hold invitations if |
| --- | --- | --- |
| Install the advertised build in a clean directory | Record the revision, OS, Python, exact commands, elapsed time and help needed. Run the generated project from its own environment. | A dependency resolves to a different build, the handoff needs a checkout or the instructions fail. |
| Edit, find and repair a guide | Follow [one edit](../content/furatena/docs/get-started/one-edit.md) through desktop and phone search, Markdown and catalog. Rename a bookmarked heading, see the failure, then restore and rebuild. Target 15 minutes to the first useful failure. | A broken link passes, recovery fails, search opens the wrong passage or a skipped check claims success. |
| Check the public boundary | [Package qualification](../scripts/check_distributions.py) installs wheel and source independently. Keep a draft marker out of the public files. Verify the deployed subpath and the [public reader checks](CI.md). | Any private marker escapes, an unreviewed example runs or the public site is inaccessible. |
| Prepare support and recovery | Link a [public issue form](https://github.com/lbliii/furatena/issues/new?template=starter.yml) with redaction instructions. Record a known working revision and rehearse reverting a broken change. | There is no working fallback, or reproducing a failure requires private reports. |

[Rehearse the starter](../scripts/check_starter_journey.py) on Linux, macOS and
Windows. Keep the previous static release outside the published tree. Restore
that exact artifact if a deployment fails, then verify the old bookmark and
search before resuming invitations. The automated switch uses local directories.
It leaves the production host untouched.

For a Git preview, verify the exact pinned revision before sharing it. For a PyPI
launch, wait for [fresh-install verification](PYPI.md) after publication. On a
blocker, pause invitations, point people to the last verified path, fix the
smallest reproduction and repeat the failed journey. Track first attempts,
completions, time, help and abandonment with consent. Keep internal rehearsals
separate from customer evidence.

## Build order

| Priority | Outcome | Decision to advance |
| --- | --- | --- |
| P0 · Check existing docs | A maintainer catches and fixes a real regression with the installed package. | The team can repeat the check on its own repository and host. |
| After first adopters · Compare outcomes | Readers and agents try the same tasks on the current site and a Furatena preview. | Meet the evidence and safety criteria below and achieve the team’s agreed improvement. |
| P1 · Publish a correction | A writer turns a missed question into a permanent check. | The team reviews, publishes, restores and ships a second correction independently. |
| P1 · Move one section | Preserve links, appearance, editions and access during a reversible cutover. | The operator rehearses switching back and the team accepts the measured cost. |
| P2 · Expand | Address a recurring blocker for a team ready to adopt. | Fund the specific hosting, federation or API workflow that team needs. |

These are investment priorities. Keep current reliability, accessibility and visibility protections throughout. Record adoption evidence in the [real-repository pilot](https://github.com/lbliii/furatena/issues/123). Its packaging and beta criteria still apply separately.

## P0 · Check a guide before migration

[Documentation contracts](../content/furatena/docs/operations/documentation-contracts.md) can already check reviewed Python examples outside a Furatena project. The [browser walkthrough](../content/furatena/use-cases/release-checks/_index.md) checks a static search destination. The [packaged evaluations](AGENT_WORKFLOWS.md#versioned-known-answer-corpus) can be inapplicable on a new site. A successful general check alone tells the maintainer nothing about their own questions.

| Work in order | Deliverable |
| --- | --- |
| [Define site questions](https://github.com/lbliii/furatena/issues/987) | Let a team record an edition, acceptable sections or expected refusal, and optional reviewed examples. Name skipped checks and fail a required check with no cases. |
| [Check an existing preview](https://github.com/lbliii/furatena/issues/988) | Check the first search result and heading. When only a direct link is available, show that search remains untested. |
| [Report agent evidence and example outcomes](https://github.com/lbliii/furatena/issues/989) | Combine the results while keeping browser destination, cited passage and command outcome distinct. Never run unreviewed examples automatically. |
| [Ship the starter and workflow](https://github.com/lbliii/furatena/issues/990) | Show a broken heading and an incorrect output under a valid heading. Explain how to repair each and block publication on required failures. |

The linked implementation is on main. During the preview, time a maintainer from opening an existing repository to a useful finding. **Target 15 minutes** without cloning Furatena or changing hosts. Record any help needed and verify that the correction clears the failure.

## After first adopters · Compare outcomes on two releases

The [independent comparison](https://github.com/lbliii/furatena/issues/991) gates switching claims and migration investment. Run it once participating teams can consent. Reserve their questions before tuning. Three independent teams contribute 30 held-out support questions in total. Include paraphrases, incompatible commands, obsolete guides, unsupported features and controlled restricted sources. Keep tuning examples separate. Agree on the minimum improvement in task completion or staff time before running the trial.

[Compare both systems](https://github.com/lbliii/furatena/issues/992) on the same revisions and access scopes. Record the first browser link, ranked evidence, edition, citation and appropriate refusals. Score the actual agent answer separately. Have a reader try the instructions and assess useful alternate destinations. Measure resolution time and the effort to maintain each workflow.

**Decision.** Require [at least 27 of 30](ENTERPRISE_STRATEGY.md#what-counts-as-agent-ready) correct top-three evidence selections or justified refusals, with zero unauthorized disclosures, silent version switches or broken permanent links. Missing checks never count as refusals. Keep the existing [adoption gates](../content/furatena/docs/concepts/adoption-readiness-scorecard.md), including at least 80% recall at three and zero private leaks. Publish only approved aggregates. Advance with teams that also meet their agreed improvement. If the incumbent performs as well for less work, keep the standalone checker and pause expansion.

## Adoption workflows

### P1 · Publish a reviewed correction

The [question inbox](AUTHORING.md#answer-a-reader-question) supports assignment and local replay by edition. [Public reader tools](AGENT_WORKFLOWS.md#hosted-reader-answers) and browser search share a passage selector. Carry a consented, redacted question and its edition through review, save it as a recurring check and show the deployed result alongside the local one. Let the writer decide whether the instructions solve the problem.

[Studio Releases](STUDIO_REVIEW.md#publish-from-studio) can promote one to twenty Markdown pages on a configured managed reader after checking independent GitHub approval, branch policy and the exact merged tree. The [offline rehearsal](../tests/test_studio_delivery.py) covers repeat publication, citations, recovery and a corrected release. The [live rehearsal](STUDIO_REVIEW.md#live-rehearsal-on-december-27-2026) exercised protected full-site previews, stale approval dismissal, publication, cited answers, rollback and a corrected release with separate GitHub accounts under automation on temporary HTTPS domains. Remaining evidence includes clean-account setup and a customer team completing the workflow on its own domain. [Authoring](AUTHORING.md) · [Publication workflow](PUBLICATION_WORKFLOW_SERVICE.md) · [Governed previews](GOVERNED_PR_PREVIEWS.md)

**Advance when** a writer and a separate reviewer complete the flow in their browsers on a team-controlled domain. Retrying submission creates one PR. A stale approval cannot publish a newer edit, an unauthorized reader cannot see the preview, and a failed submission leaves the source recoverable. For the pilot release, connect merge to publication on the team's domain, verify the approved revision and visibility in web and agent output, and restore the prior revision. Have the team ship a second correction without maintainer help. A clean-account deployment and working rollback are prerequisites for calling this a hosted replacement. [Projection inspection](PUBLIC_PROJECTION_INSPECTION.md) · [Preview evidence still needed](RAILWAY_PR_PREVIEW_EVIDENCE.md)

### P1 · Move one section and rehearse the return

Inventory the current site during the trial. Preview a high-traffic section with a difficult component and two editions alongside the existing site. Compare navigation, branding, mobile layout, search, fragments and visibility. Measure reviewer time and estimate when recurring savings repay the move. Keep the original host available through the next release. Rehearse returning traffic within the team's recovery window. Restoring a Studio generation only changes the managed reader.

Check important URLs and redirects, navigation, samples and access before moving traffic. The historical MDX pilot measured eligibility for deterministic conversion. Measure actual labor with the team’s chosen tools and invest in importer work when the same blocker recurs across sites. [Migration evidence](MIGRATION_PILOTS.md) · [Real-repository pilots](https://github.com/lbliii/furatena/issues/123)

## P2 · Expand when a team needs it

If setup consumes the team's savings, simplify one deployment profile before adding more hosting options. If multiple products depend on different revisions of one guide, use the [enterprise delivery order](#enterprise-delivery-order). If teams return only for the checks, test demand for that standalone workflow.

### Complete the API reader’s first successful call

Start with one versioned OpenAPI operation, an authenticated sandbox request and an executable example from the team's existing SDK. Furatena already preserved 1,194 operations through reference generation and export in a public pilot. The remaining work is to get a reader from the reference page to a successful request and keep the sample in sync on the next release. For an API-first adopter that needs this workflow, demonstrate it before cutover. [OpenAPI pilot](PLATFORM_PILOTS.md) · [Try-it contract](../src/furatena/catalog/autodoc/__init__.py)

**The pilot succeeds when** a new developer selects an edition, makes an authorized request, understands a failed request and runs the equivalent SDK example. Change the operation in the next release and verify the reference, sample and agent inventory agree in both editions. Static export must retain a useful example with no credentials. A team whose release process requires native SDK generation or an unsupported protocol needs a verified integration before cutover.

Full visual co-editing, native SDK generators, additional API protocols, hosted reviewer sign-in, automatic docs PRs and a broad connector catalog need a named adopter dependency or repeated evidence of lost use. A requirement can rule a buyer out today even if it ranks lower for the first cohort. The inventory records each capability's rating, evidence and next proof. [Filterable inventory](feature-inventory/capabilities.csv)

## What a team needs to switch

| Team | What it would lose on switching today | What would justify the switch |
| --- | --- | --- |
| Mintlify team with writers and engineers | A browser editor with shared review, a managed site on its own domain, and visibility into searches and assistant conversations. Teams that rely on simultaneous editing also need a credible co-editing path. | A writer can ship a reviewed correction without an engineer. The team can see which reader question failed, fix the right edition, and verify that the correction reached the site and agent output. [Mintlify editor](https://www.mintlify.com/docs/editor) · [Mintlify analytics](https://www.mintlify.com/docs/analytics) |
| Fern team publishing a versioned API | An authenticated API Explorer, working examples aligned with generated SDKs, and cited answers scoped to the reader. Some teams also depend on a particular spec format or on Fern operating their SDK releases. | A developer can make a successful call and run a matching SDK example for the chosen release. The team can keep its current SDK pipeline while moving the docs. A shared catalog can then expose the same version, visibility and change history across outputs. [Fern API Explorer](https://buildwithfern.com/learn/docs/api-references/api-explorer) · [Fern SDKs](https://buildwithfern.com/learn/sdks/overview/introduction) · [Ask Fern](https://buildwithfern.com/learn/docs/ai-features/ask-fern/overview) |

## Enterprise delivery order

| Stage | Deliverable | Exit evidence |
| --- | --- | --- |
| Existing · Local diagnostics | [Release preview and MCP evidence check](ENTERPRISE_STRATEGY.md#run-the-pilots). Use the synthetic policy inventory and separately exercise the actual local catalog. | Reproduce a failed nightly, an old pinned guide and incomplete collection. Keep the release history discoverable and reject weak matches for an unavailable billing console. |
| Existing · Public federation pilot | [Named scopes](RETRIEVAL_ARCHITECTURE.md#search-across-product-boundaries) let the live reader and MCP search the same product, family, group or collection. [Run the Bengal example](AGENT_WORKFLOWS.md#search-the-bengal-libraries). | The test portal exercises duplicate membership, independent pins, incomplete coverage and rollback. [Follow-up fetches](RETRIEVAL_ARCHITECTURE.md#fetch-the-publication-cited-by-search) with a remote fingerprint return the cited publication or abstain. The [Patitas pilot](PUBLIC_FEDERATION_PILOT.md) verified independent deployment. Rollout still needs production signature verification and signed cross-request receipts. |
| Then · Release automation | [Bengal candidates](AGENT_WORKFLOWS.md#verify-a-bengal-release) refresh selected sources and check citations before review. Next, preview policy changes against live references, run scheduled checks and support reviewed channel promotion. Keep retention decisions separate. | A failed build holds the previous channel. Replay one month of builds, inspect the dependency impact and prove old copies leave default discovery across search, exports and agents while immutable links still work. |
| Then · Hosted read-only MCP | Extend the optional public page citation check to one immutable context across products and follow-ups. Add task reports and privacy-controlled feedback. | Replay the local retrieval regressions through the hosted transport. Meet the [held-out pilot criteria](ENTERPRISE_STRATEGY.md#what-counts-as-agent-ready) and test real model answers against executable product examples. |
| Parallel prerequisite · Identity | Follow the [open, private and mixed access design](CONTRIBUTOR_ACCESS.md). Connect verified organizations to teams, scopes, provisioning and reviewed publication. Exercise recovery and audit export. | Onboard, transfer and offboard a team. Prove revocation across links, cached responses, exports, search and MCP before any restricted federation. |
| Expansion · Enterprise service | Add managed branding, usage budgets, customer-owned configuration and supported integrations. | An administrator can operate the service, restore a product and export its history without maintainer intervention. |

These stages are proposals. The pilots leave production defaults unchanged. Track improvements against the [feature inventory](feature-inventory/README.md) and the [competitive research](COMPETITIVE_RESEARCH.md).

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
