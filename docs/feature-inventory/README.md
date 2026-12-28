# Furatena feature inventory

The [capability inventory](capabilities.csv) rates 56 product capabilities and records the evidence, limits and next proof for each. Use the [product roadmap](../ROADMAP.md#build-order) for investment decisions. A capability can work well enough to support the next milestone while needing little new engineering.

## Reading the scores

| Maturity | Count | Evidence required | Examples |
| --- | ---: | --- | --- |
| 4 · Demonstrated | 10 | Working implementation plus a real corpus, deployed observation or physical-output exercise for the named capability | OpenAPI reference generation, editions, PDF, static export, public-output isolation |
| 3 · Tested | 26 | Usable entry point with focused behavioral checks | Studio source editing, hybrid search, localization, local MCP |
| 2 · Partial | 9 | Part of the journey works, with a material limitation in integration, correctness or operating evidence | Protected PR previews, authenticated API explorer, MDX conversion |
| 1 · Design | 2 | Contracts or enabling pieces exist and an end-to-end adopter journey remains to be demonstrated | Hosted reviewer identity, self-serve managed hosting |
| 0 · Gap | 9 | No shipping end-to-end implementation found in the assessed source | Visual co-editing, cited reader assistant, SDK generation, team analytics |

Filter `roadmap_use` for the [current build order](../ROADMAP.md#build-order). The priorities describe the adoption pilot. They do not change the historical maturity ratings.

| Filter | Decision |
| --- | --- |
| `p0-check` | Can a team catch a regression before changing hosts? |
| `p0-compare` | Do readers and agents succeed more often or at lower cost on the same releases? |
| `p1-correction` | Can a team publish and verify a second correction independently? |
| `p1-cutover` | Can the team preserve critical links and reverse the move? |
| `p2-api` | Can a committed API adopter complete an authenticated request and use its current SDK? |
| `preserve` | Keep existing behavior working through the pilot. |
| `demand-led` | Invest when a team identifies a switching blocker. |

## Scope and provenance

The December 6, 2026 assessment used main revision [05bad26](https://github.com/lbliii/furatena/commit/05bad26dc8fc77447f2f61cca1513a8681185d28). Source and test links in the CSV pin that revision. Where a row refers to a pilot or hosted observation, its evidence link supplies the conditions and date. The ratings apply to the assessed source. The separate [adoption scorecard](../adoption-scorecard-v1.json) records the latest checked-in beta decision and the gates still lacking adopter evidence.

The [contract-to-capability index](public-contracts.csv) maps all 545 public surface IDs in that assessment to their primary capability. It covers 52 CLI commands and subcommands, 258 configuration fields, 4 deployment profiles, 91 diagnostics, 10 MCP resources, 17 MCP tools, 78 routes and 35 sidecars. Routes and their sidecars have distinct IDs. The [generated public inventory](../public-surface-inventory.json) owns implementation metadata and documentation matches for each ID. Several capabilities, including PDF print fidelity and collaboration, require evidence beyond a public surface count.

## Updating the inventory

1. Record the assessed revision and run [the documented inventory command](../../content/furatena/docs/reference/public-surface-inventory.md). Compare the resulting surface IDs with `public-contracts.csv`, assigning new IDs and removing retired ones once their removal is verified.
2. Keep `capability_id` stable across wording changes. Change a score when its source, focused checks or adopter evidence meet the next definition. Update the evidence link, limiting condition and next proof together.
3. Review roadmap assignments separately. A new test may raise confidence without changing the build order. Record a change in switching priorities in the [roadmap](../ROADMAP.md) and update the affected CSV rows.
