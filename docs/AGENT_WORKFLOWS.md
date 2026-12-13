# Agent Workflow Recipes

Furatena exposes stable command recipes through `fura recipes`. Agents should read these recipes instead of inferring hidden state from terminal output.

```bash
fura recipes
fura recipes validate --json
```

Each recipe is safe to consume as JSON through the standard CLI envelope documented in [CLI_CONTRACT.md](CLI_CONTRACT.md).

## Recipes

- `init` — scaffold a new app, validate it, and start author preview.
- `inspect` — inspect an existing catalog, theme resolution, and graph sample before editing.
- `validate` — run strict content, view, API-surface, and deploy checks for CI or approval gates.
- `query` — retrieve nodes by Content IR filters, DCP graph filters, or MCP `query_graph`.
- `publish` — freeze catalog IR, export static HTML, and preview the frozen build before deployment.
- `repair` — collect diagnostics, preview risky rewrites, and require approval before mutating sources.
- `author-draft` — create and inspect a draft page with dry-run preview first.
- `author-edit-publish` — read, edit, validate, and publish through reviewable MCP tool results.
- `author-stale-repair` — inspect stale impact, preview a source fix, and validate after repair.
- `author-publish-remediation` — recover from failed publish attempts with diagnostics-first repairs.
- `author-archive` — inspect impact, dry-run archive metadata, and remove obsolete pages from public output after approval.
- `source-sync` — refresh git-backed sources, validate them, and rebuild frozen graph outputs.

## Agent Surfaces

Codex, Claude Code, and Cursor should prefer:

```bash
fura recipes <id> --json
```

CI should run the strict validation and publishing recipes:

```bash
fura check --deploy --agent --warnings-as-errors --json
fura evals --json
fura recipes publish --json
```

Local shell users can run `fura recipes <id>` for readable commands, then copy the relevant sequence and replace placeholders such as `<APP_ROOT>`, `<BASE_URL>`, and `<TEXT>`.
For graph traversal, the query recipe includes both HTTP DCP calls such as `/catalog/query.json?edge_kind=<EDGE_KIND>&target=<TARGET>` and the structured MCP `query_graph` tool.

## MCP Server

Agents that support MCP can connect to the local catalog server over stdio:

```bash
fura mcp --author
fura mcp --author --include-private --role reader --team platform
fura mcp --preview --frozen-dir app/frozen
fura mcp --remote --tenant acme --site docs --privileged-token <TOKEN>
fura mcp --describe --json
```

The server exposes catalog nodes, the DCP catalog graph, API/autodoc operations, structure indexes, inventories, source health, channel manifests, validation reports, and stale-impact reports as JSON resources. Operators should use `/healthz` only for process liveness and `/readyz` for safe-to-serve admission; `/catalog/operational-status.json` adds source/index freshness and freeze/export artifact ages.
Draft, private, internal, unlisted, and archived pages are hidden by default; `--include-private` is an explicit author-mode opt-in. Protected MCP results are still filtered by the trusted repeatable `--role` and `--team` subject claims; tool arguments cannot replace or elevate those claims.
The stdio transport is served through Milo's MCP runtime, while Furatena owns the catalog-specific resource and tool definitions.
Remote MCP sessions should start with `--remote` and stable `--actor`, `--tenant`, and `--site` metadata. Remote sessions deny sensitive authoring tools unless the request includes a valid `privileged_token`; remote `--include-private` only enables private content when a privileged token is configured.
The `fura://reports/audit` resource records sanitized tool calls with actor, tenant, site, tool name, redacted inputs, result status, duration, and the configured timeout. Authoring entries also include command, target path, previous/resulting state, diagnostics, dry-run state, and confirmation state for reviewable mutation trails. `--rate-limit`, `--tenant-rate-limit`, `--rate-limit-burst`, and `--sensitive-rate-limit` define actor, tenant, burst, and sensitive-tool bounds. Add `--rate-limit-store PATH` for restart-safe multi-worker SQLite counters; configured shared-store failures deny by default, while `--rate-limit-fallback memory` explicitly accepts process-local bypass risk. `--timeout` and `--max-output-chars` define timeout metadata and output truncation bounds for local and remote transports.
Run `fura check --agent --json` before publishing MCP changes; it lints tool/resource descriptions, input/output schemas, mutating-tool permission boundaries, Milo adapter parity, descriptions that feed llms/search exports, stale agent context, and private-content leakage across public agent surfaces.
Use `fura check --report-format github|junit|checkstyle|markdown` when CI or code review tools need annotations, XML reports, or markdown summaries from the same diagnostics.
Run `fura evals --json` for deterministic golden-path agent checks. The suite exercises the Milo MCP adapter for prose retrieval, API operation discovery, private-content boundaries, version/channel metadata, stale-impact reports, multi-mount hubs, tool selection, and non-mutating author workflows without paid model calls.

### Compare Content IR across editions

Use the Content IR diff when answering what changed between two documentation
editions. A page comparison returns typed section, heading, directive, and link
changes; omit `slug` for the paginated mount rollup of added, removed, changed,
and unchanged pages.

```text
GET /catalog/diff?mount=docs&slug=guide&from=1.0.0&to=latest&limit=100

MCP diff_content_ir {
  "mount": "docs",
  "slug": "guide",
  "from_edition": "1.0.0",
  "to_edition": "latest",
  "limit": 100,
  "offset": 0
}
```

Both transports return the same `content-ir-diff-v1` payload with explicit mount,
edition, lifecycle, node, and source provenance. Equal structural hashes return
`unchanged` without allocating detail. Changed pages paginate typed `changes`; mount
rollups paginate `pages` and continue from `next_offset`. The service compares
normalized Content IR and section records only—never rendered HTML. Access policy is
applied independently in both editions, and an end-of-life edition fails unless the
caller deliberately sets `include_eol` to true.

Versioned public and trusted-author contract fixtures live under `tests/fixtures/agent-contracts/`. Run `fura agent-diff OLD.json NEW.json --json` to review semantic contract changes without treating keyed-array reordering as drift. Breaking removals, type/version changes, and URL or URI changes require an explicit `--decision` describing the major-version or migration policy.

The [MCP Apps contract](MCP_APPS_CONTRACT.md) defines opt-in capability negotiation,
versioned `ui://` identity, tool links, deny-by-default browser metadata, access and
redaction policy, deterministic gateway rewriting, and structured non-App fallback.
Negotiating hosts can render the bundled public catalog-search App; other hosts keep
the same semantic-search text and `structuredContent` results. The App composes public
search, node retrieval, and graph query tools without enabling WebMCP or bypassing
existing MCP authorization and audit paths.

Run `fura evals --include-private --category author_workflows --json` to verify author drafting, publish preview, validation-error repair, failed-publish remediation, and publish/unpublish retrieval boundaries. The suite uses dry-run or intentionally unconfirmed writes for most cases; the validation repair and publish round-trip cases perform confirmed writes against a private fixture and restore the original source before finishing.

## Versioned known-answer corpus

`furatena.catalog.eval_datasets/v1/known_answers.json` is the stable retrieval
quality input. Version 1 records the corpus revision and per-source SHA-256
provenance alongside navigational, factual, troubleshooting, negative, and
access-restricted questions. Expected evidence names node IDs, URLs, heading
anchors, acceptable alternatives, and the browser/DCP/sidecar/MCP surfaces
where each answer must remain consistent.

`fura evals --json` reports the packaged dataset ID, version, corpora, case
count, and query classes. Dataset provenance tests fail when a source changes
without an intentional dataset revision, preventing quality baselines from
silently drifting with the documentation corpus.

The same command executes the fixed cases and reports Recall@3, mean reciprocal
rank (MRR), no-result rate, stale-answer failures, and private leaks overall,
by corpus, and by query class. The packaged `thresholds.json` ratchets the
current CPython free-threaded baseline. An unapproved regression exits with a
validation error. For an intentional transition, pass
`--approve-retrieval-regression "reason"`; the non-empty reason is recorded in
the JSON report. Use `--retrieval-thresholds path/to/policy.json` to test a
proposed policy before changing the packaged ratchet.

`semantic.json` schema version 2 identifies the embedding provider interface,
provider/model versions, deterministic/external behavior, chunk count, and a
stable index fingerprint. `LocalTfidfProvider` remains the dependency-free
default. Integrators can inject `ExternalEmbeddingProvider` with the same build,
query, serialization, and structured failure contracts; Furatena does not
couple that adapter to a hosted service.

Hybrid search reports `ranking: keyword_guarded`. The default ranks keyword hits
before semantic fallback. Exact qualified names and single-word headings that
start with a query word of five or more letters receive extra weight. When a
site has a `docs/` tree, an author can include an outside page such as release
notes by explicitly setting `type: doc`. Normal edition, language and access
filters still apply. Newly frozen mounts and release shards preserve this
selection independently of the source checkout. Older artifacts retain their
original selection until rebuilt.

For English requests beginning with “How do I”, “How can we”, “How to” and
similar forms, the default hybrid search drops the introductory phrase from
keyword scoring. With at least three distinct topic words after the action
verb and filler words, each candidate must contain two thirds of those words
including a neighboring pair from the question. The words can occur in
different parts of the page. A paraphrase can miss the vocabulary of the
guide. Try shorter keywords when a task returns no evidence. An empty result
does not establish that a feature is absent.

Run `make retrieval-benchmark` to compare ranking modes and
`PYTHON_GIL=0 uv run python scripts/check_mcp_evidence.py` to verify local
public citations. The latter uses an answer key to check passage availability.
A model still needs to select and use the right passage.

Browser search, DCP `catalog.json`, search and semantic sidecars, and MCP search
share stable node IDs, URLs, mount/edition identities, tags, and provenance.
Ranked semantic JSON and MCP results also expose the selected ranking, scores,
chunk IDs, and the effective `mount`, `edition`, `tag`, `url_prefix`, and access
filters. Free-threaded conformance tests keep those identities aligned and
verify that private and archived pages remain absent from every public surface.

Retrieval feedback is opt-in. Inject a `RetrievalFeedbackCollector` into
`DocsApp` or `FuraMCPServer`; the default collector is disabled and emits
nothing. An enabled policy records query/zero-result, selection, and tool
outcome events. Query text defaults to a salted SHA-256 digest, raw text
requires `query_mode="raw"`, token-shaped metadata is redacted, and
`sample_rate` plus `retention_days` bound collection. The memory sink supports
tests, while `JsonlRetrievalFeedbackSink` provides a hosted-service-free local
sink with hashed per-tenant files, retention pruning, and locks for
free-threaded writes. Call `record_selection` from the consuming UI or client
when a result is opened; browser queries and MCP tool outcomes are wired in.

MCP tools return both text content and `structuredContent` payloads:

- `semantic_search` — hybrid keyword and semantic search over pages and chunks.
- `retrieve_node` — node metadata, chunks, backlinks, and similar chunks.
- `query_graph` — paginated DCP graph projection by mount, tag, format, owner, locale, edge kind, source, and target (`limit` defaults to 100; continue from `next_offset`).
- `traverse_graph` — backlinks, child pages, outbound links, and neighboring pages.
- `diff_content_ir` — structural page diff or mount rollup across two explicit editions; read-only, lifecycle-aware, and paginated.
- `inspect_source_health` — mount roots, tracked extensions, page counts, and channels.
- `run_checks` — structured validation errors and warnings.
- `explain_stale_impact` — stale entries, affected chunks, graph context, refresh targets, repair tasks, and owner/source/mount/tenant/workspace/site/output-channel groupings for author workflows.
- `author_create_draft` — create a draft source file; dry-run by default.
- `author_read_source` — read source only from an include-private author MCP session.
- `author_propose_edit` — preview an exact-text source edit without writing files.
- `author_apply_edit` — apply an exact-text source edit after explicit confirmation.
- `author_validate` — run validation, optionally scoped to one author target.
- `author_publish` / `author_unpublish` / `author_archive` — change lifecycle state; dry-run by default.
- Existing-source writes require the `source_revision` returned by
  `author_read_source`; conflicts include the current revision and require a
  reread/merge/retry cycle.
- `author_inspect_publication_impact` — return lifecycle status, validation, stale impact, and the exact read-only public projection for a publish, unpublish, or archive plan.

CI and local automation can use `fura impact --json` for the same stale-impact contract without opening MCP. The report includes affected chunks, graph context, changed graph edges touching each DCP node, provenance, output channels, recommended remediation, and GitHub-issue-ready repair task markdown.

Authoring MCP tools require `fura mcp --author --include-private`. Mutating tools default to dry-run behavior and return `isError: true` if a write is requested without `confirmed: true`.

## Author Lifecycle

For local source mutations, agents should use `fura author` with `--dry-run --json` before writing and `--yes --json` only after confirmation:

```bash
fura author new docs/proposed-page --title "Proposed page" --dry-run --json
fura author edit docs/proposed-page --old-text "Draft" --new-text "Reviewed draft" --dry-run --json
fura author edit docs/proposed-page --old-text "Draft" --new-text "Reviewed draft" --yes --json
fura author publish docs/proposed-page --dry-run --json
fura author publish docs/proposed-page --yes --json
fura author archive docs/proposed-page --dry-run --json
fura author archive docs/proposed-page --yes --json
```

Lifecycle responses include operation id, target path, mount id, previous/resulting visibility, changed files, diagnostics, diff preview, and next actions. Transition responses also include `publication_impact` so agents can see whether navigation, search, export, and public retrieval/LLM surfaces are affected before writing. `fura author edit` uses exact source span replacement, so run `fura author status` or `author_read_source` first and pass the exact `--old-text` value to avoid stale edits.

## Approval Behavior

Recipe steps include `dry_run` and `requires_confirmation` flags in JSON. Agents should run dry-run steps before writes and pause for explicit approval before any step marked `requires_confirmation`.
