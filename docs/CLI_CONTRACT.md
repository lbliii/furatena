# Fura CLI Automation Contract

The CLI is composed from one module per top-level command under
`furatena.cli.commands`. Each module owns its arguments, help text, runner, and
result shaping, exposed through the immutable `CommandModule` registration
contract. `cli/main.py` contains only global parser options, command
registration, parsing, and dispatch.

Python callers and command tests can bypass presentation with
`furatena.cli.main.run_command(argv)`. It returns the command's structured
`CommandResult` directly and does not write terminal or JSON output. The
console entry point applies presentation and exit-code behavior afterward.
This keeps command logic fast and deterministic in-process while a small
subprocess smoke suite verifies the installed `fura` entry point itself.

## Export audiences

`fura build` defaults to `--audience public`. For a single authenticated
audience, use [the protected reader snapshot](RBAC.md#build-a-protected-reader-snapshot).
`fura build --audience reader --base-path "" --json` reports `output_dir`,
`page_count`, `audience` and `requires_authentication`. This export always
rebuilds from local sources at the application root. Omit positional output,
frozen and incremental options, feed and lifecycle overrides, and output
redirection. Without teams the destination is `APP_ROOT/protected`.
Repeated `--team ID` values select a single authenticated edition and
add a sorted `teams` list to the result. For teams A and B named `a`
and `b`, the destination is `APP_ROOT/protected-a+b`. Public exports
reject team options. Keep every protected directory off public hosts.

## Incremental public builds

Use `fura build --incremental` after publishing once to the same destination.
The CLI reports the pages and sidecars it wrote. An unchanged site can report
zero for both. In `export.manifest.json`, `page_count` remains the total number
of published routes. The `sync` section separates `rendered_page_count` and
`reused_page_count`. A changed or missing cached file triggers regeneration.
Search chunks are reusable only as a complete set matching the published
`search.json` and the projection version.

For a self-contained site with one filesystem mount, the site build can also
reuse the frozen catalog after verifying the local inputs and frozen file
contents. The private digest lives in the application state directory.
Deleting it causes a rebuild. Managed sites, remote mounts, autodoc and
external inventories use the regular indexing path. Public export still
checks lifecycle and visibility. Use `fura build --full` for a fresh build.

When both the local catalog and the published files are unchanged, the CLI
verifies the output in place. The first incremental run updates the deployment
manifest atomically. Later identical runs leave even that file untouched.
A cache miss uses a separate staging directory. Incremental preview checks
reuse a verified page only when the URL, page type, HTML and both social images
match. The sitemap and image uniqueness checks still cover the entire site.
A full build and the standalone preview audit always validate from scratch.

## Reader host

`fura reader protected` starts a long-running server. Set `GUIDE_ORIGIN` and
`AGENT_HASH`. Choose exactly one browser credential source among
`--accounts-file`, `READER_ACCOUNTS_JSON` and `READER_HASH`.
Choose direct TLS with `--certfile` and
`--keyfile` or an isolated trusted ingress with `--trust-proxy`. The CLI
uses `--host`, `--port` (overrides `PORT`) and `--session-seconds`.
See [the authenticated host guide](RBAC.md#serve-a-protected-reader-snapshot)
for key generation requirements, the WSGI deployment contract and revocation.

`fura reader-account add|rotate|revoke|set-teams ID --accounts-file PATH` updates
the [private account directory](RBAC.md#manage-individual-reader-accounts).
Add and rotate require a fresh `--key-file PATH` and accept an optional
`--expires-at YYYY-MM-DDTHH:MM:SSZ`. The CLI writes the credential only
to the new file. Revoke and set-teams accept neither key nor expiry options.
Use repeated `--team ID` values with add or set-teams. To remove all
memberships supply `--clear-teams` with set-teams. Register each
[team edition](RBAC.md#serve-team-editions) with the reader host using
`--team-snapshot a,b=PATH`. Repeat once per distinct team combination.

## Reader audit records

`fura reader` and `fura reader-account` accept the mutually exclusive
`--audit-file PATH` and `--audit-db PATH` options. Use `--audit-stdout`
by itself or as a secondary mirror with `--audit-db`. All are off by default.
With the stream option, reader audit events use JSON Lines on stdout and
diagnostics go to stderr. See the [reader audit guide](RBAC.md#audit-protected-reader-access)
for privacy boundaries, decision fields and failure handling.

`fura reader-audit-ref ROOT REFERENCE [--json]` resolves an approved
document against a local protected manifest. JSON output contains
`data.url` and `data.document_ref`. Keep this operator output private.

## Retained reader decisions

Configure SQLite retention on creation with `--audit-retention-days`
and `--audit-max-events`. The defaults are 90 days and 100000 records.
Existing databases keep their policy on reopen. See the
[operator retention guide](RBAC.md#retain-reader-decisions-across-restarts)
for worker maintenance, backup boundaries and private file requirements.

`fura reader-audit status|query|purge|export --audit-db PATH --json`
requires an existing database. Status reports `count`, `retention_days`,
`max_events`, `oldest_timestamp`, `newest_timestamp` and `newest_event_id`.
Query supports `--actor`, `--outcome`, `--event-id` and `--limit` and returns
`data.events`. Purge reports `data.removed`. Export requires a new
`--output PATH` and reports `data.exported`. The lightweight
`python -m furatena.reader_retention` operator command uses the same data
fields with a minimal JSON envelope.

## Authoring conventions

`fura author profiles --json` is a local source inventory. Its `data`
contains resolved `profiles`, counts for `total`, `profiled` and `conforming`,
and a `pages` list of matched headings and findings. The count covers source
pages across the configured mounts, including drafts. Keep that report private.
Use `fura check --content-only --json` as the gate. Profile diagnostic IDs
start with `fura.profile.`. See the
[content profiles guide](../content/furatena/docs/authoring/content-profiles.md)
for examples and the draft command.

## JSON results

Fura commands that support `--json` emit one stable JSON object:

```json
{
  "ok": true,
  "command": "check",
  "exit_code": 0,
  "summary": "check completed with 0 error(s), 0 warning(s), and 0 info finding(s)",
  "diagnostics": [],
  "data": {}
}
```

## Exit codes

- `0` success
- `1` warning-level automation failure, such as no query matches or warnings promoted to failure
- `2` validation error in content, migrated sources, catalog data, or app contracts
- `3` configuration error
- `4` source or sync failure
- `70` internal error

## Diagnostics

Diagnostics are structured for CI and agents:

```json
{
  "severity": "error",
  "message": "unknown directive: beta",
  "source_path": "content/docs/page.md",
  "line": 12,
  "rule_id": "fura.content",
  "next_action": "Fix the content validation error and rerun fura check."
}
```

Fields such as `source_path`, `line`, `mount`, `node_id`, `rule_id`, and `next_action` are present when Fura can determine them. Commands must not require screen scraping of human text when `--json` is used.

Normal `fura check` runs compose Chirp's structured hypermedia findings into
this same diagnostic array. Chirp categories use stable `chirp.<category>` rule
ids, template or route origins populate `source_path`, and Chirp details (or a
category-specific fallback) populate `next_action`. `data` reports total and
Chirp-specific error, warning, and info counts plus routes/templates checked.
Info findings never fail the command; warnings fail when the configured
warning threshold applies, including `--warnings-as-errors` and Chirp's deploy
posture. Terminal, JSON, and CI report formats render this one composed result,
so no finding is counted or printed twice.

`fura serve` is a blocking server command with a phase-aware startup result. Normal
author startup runs the Chirp contract suite exactly once; successful warnings
are summarized while fatal findings retain their `chirp.<category>` rule, template or
route origin, and remediation. Human preflight output uses stderr. Pounce owns readiness,
so Furatena never renders an early `Ready` line. Released Pounce 0.9.2 still emits two
readiness events in reload-enabled author mode—after binding and after lifespan startup—
and the one-ready contract remains blocked on an upstream fix and release; Furatena does
not filter either event. `fura serve --json` writes one command envelope to stdout with
summary `serve preflight passed` or `serve preflight failed`; `data.phase` is `preflight`,
`data.ready` is `false`, and `data.configured_url` is explicitly not a readiness claim.
The payload also includes mode, catalog counts, stale-freeze state, effective reload
behavior, check counts and elapsed milliseconds. Structured server logging keeps the
corresponding `furatena.serve.preflight` event and Pounce logs on stderr.

`tests/fixtures/diagnostics.json` is the versioned golden dataset for this
contract. Its clean, warning-only, and error cases preserve each finding's id,
severity, message, origin, and remediation, then verify matching summaries and
exit codes in both terminal and JSON modes.

## Current JSON commands

- `fura init --json`
- `fura upgrade --json`
- `fura serve --json`
- `fura stop --json`
- `fura check --json`
- `fura check --agent --json`
- `fura contracts PATH... [--probe PACKAGE] [--run] [--python PATH] [--timeout SECONDS] [--strict] --json`
- `fura docs-inventory --json`
- `fura docs-reference --output PATH --json [--check]`
- `fura api-diff OLD.yaml NEW.yaml --json`
- `fura agent-diff OLD.json NEW.json --json [--decision TEXT]`
- `fura query --json`
- `fura build --json`
- `fura pdf --json`
- `fura pmd --json`
- `fura promotion current|history|status --state-root PATH --json`
- `fura migrate --json`
- `fura activation start|mark|report --json`
- `fura scorecard --json`
- `fura recipes --json`
- `fura evals --json`
- `fura evals --questions questions.json --public-dir public --json`
- `fura mcp --describe --json`
- `fura author new|status|validate|inspect-public|edit|draft|publish|unpublish|archive --json`
- `fura theme list --json`
- `fura theme inspect --json`
- `fura theme eject --json`
- `fura theme diff --json`
- `fura theme init --json`

`fura migrate --report --json` is read-only and emits `data.migration_report` with `summary`, `groups`, `findings`, and a `remediation_plan`. The groups cover severity, source path, owner, construct, and next action; playbook groups add ecosystem and risk. Findings compose `fura check` diagnostics with format compatibility findings for embedded MDX JSX, RST directives/roles, and MyST directives/roles.

`fura migrate --apply-safe [PATH ...] --json` creates canonical `.md` siblings only for deterministic, parse-clean MDX conversions with no unmapped JSX and no conflicting target. Sources are never removed and existing targets are never overwritten. `--dry-run` previews the same decisions without writing. Manual items emit `fura.migration.remediation.manual` and warning exit code `1`.

`fura init --starter minimal|api-portal|multi-mount|governed-preview` creates a
maintained standalone repository profile. Every profile includes an exact
dependency on the generating Furatena release, CPython `3.14` compatibility, a
`3.14t`/`PYTHON_GIL=0` GitHub workflow, friendly starter content under the
packaged `docs` presentation layout with the Vanilla skin by default,
starter-specific `site.home` and `site.navigation`, branding assets, documented
audience and first edit, and serve-first plus check/freeze/export commands.
`--skin none` selects the restrained `vanilla` layout instead. The API portal
adds a lint-clean OpenAPI projection; the multi-mount profile adds independently
rooted product, SDK, and operations mounts.

When installed from the official GitHub repository, `fura init` pins that
exact Git commit in the starter so CI uses the same publisher. Release and
local installs use the package version. Static export checks link previews
automatically before replacing the previous output. If deployment modifies
the files, run `python -m furatena.catalog.preview_audit OUTPUT --site-url URL`
on the staged directory before upload.

### Site upgrades

`fura upgrade --json` is a read-only check against the PyPI release index.
`--to X.Y.Z` plans an explicit target without discovery. A plan reports
`current`, `policy`, `runner` and `action` (pinned, current, review or automatic).
An available update adds `target`, `change`, `requires_explicit_target` and
`overrides`. A successful rebuild adds `applied: true`. Only `--apply` authorizes
manual application. Require an explicit target for custom presentation files,
a major boundary or a pre-1.0 minor boundary.

`--enable [automatic|review|pinned]` configures an existing site offline and
returns `files` for the operator to commit. `--disable` selects pinned. The
default for new sites is pinned unless `fura init --updates` opts in.
`--scheduled` runs local policy only, and `--prepare-pr` builds proposals
including review-only updates in a disposable GitHub checkout. Pinned and
mismatched runners are successful no-ops. Project and upgrade failures
return a configuration diagnostic. No command changes remote repository
settings. See [site updates](../content/furatena/docs/get-started/upgrades.md)
for the provider contract and rollback.

### Executable documentation contracts

[`fura contracts`](../content/furatena/docs/operations/documentation-contracts.md)
reads local Markdown. This is an author command. Reports can name private paths and
symbols. Keep them with the source. No build, preview or public endpoint executes
a fence. Import probes and execution are separate opt-ins for trusted inputs.

The version 1 report in `data` provides a summary and ordered `contracts`.
Each check includes `path`, one-based `line`, `kind`, `subject`, `status`,
`reason`, `inferred` and optional `example_line`. Selection errors apply to the
command as a whole. Status is `passed`, `failed`, `blocked` or `pending`.
Exit 2 means validation failed. Exit 3 means an invalid input or runner configuration.
Use `--strict` to require all discovered checks. The default timeout is ten seconds
per import batch or example. Isolated Python workers inherit no publishing credentials
from the parent environment. They are not a sandbox.

### Documentation inventory

`fura docs-inventory --json` derives public CLI commands, routes, config fields,
MCP tools/resources, sidecars, diagnostic rule ids, and deployment profiles from
runtime metadata. Records link stable identifiers to matching documentation and
include implementation/documentation fingerprints. A prior `--baseline`, or an
existing `--output` file, marks implementation changes with unchanged docs as
stale; missing and stale ids are emitted as explicit machine-readable lists.

`fura docs-reference --output PATH` renders every active command and parser option,
docs.yaml/docs.yaml (inline mounts) field and default, plus source-observed FURA_/CHIRP_
environment controls. `--check` compares the generated bytes with the committed
page and returns validation exit code `2` with `fura.docs_reference.drift` and a
regeneration action when they differ.

`fura promotion current|history|status` reads the versioned provider-neutral
promotion store. `current` and `history` require a deployed `--environment`;
`status` requires the immutable `--operation-id`. All three require an explicit
private `--state-root`, use the standard JSON envelope, and remove actor and
idempotency identity. There are intentionally no CLI promotion or rollback mutation
commands: only trusted deployment automation receives deploy authority.

`fura mcp` without `--describe` runs an MCP stdio server on Milo's MCP runtime. Its `tools/call` responses include `structuredContent` alongside text content so agents do not need to parse prose. `fura mcp --describe --json` includes `policy`, `audit`, `rate_limit`, `resources`, and `tools`; the resources include `fura://reports/audit` for sanitized tool-call audit events. `--audit-store PATH` enables restart-safe JSONL persistence and `--audit-retention-days` bounds retained history; without a path, audit events remain in a thread-safe process-local store. Both backends record event/correlation identity, actor, tenant, action, target, and outcome, redact secrets plus authored/query content before storage, and support filtered reads and JSON export through the provider-neutral audit-store interface. `--rate-limit-store PATH` enables transactional shared SQLite counters that survive restarts and serialize workers. The policy combines per-actor burst and sustained limits, an aggregate tenant limit, and a lower sensitive-tool limit. Shared-backend errors fail closed by default; `--rate-limit-fallback memory` is an explicit availability tradeoff that is not safe against multi-worker bypass. API operation resources include a `try_it` contract that separates static render-only, local mock/sample, and authenticated live-proxy behavior while keeping token references server-only. Public exports mirror that structure through `/catalog/api-operations.json`, API-aware `search.json` entries, API hints in `llms.txt`, and `tools.json` metadata for `list_api_operations`. Authoring MCP tools require `--author --include-private`, default mutating operations to dry-run, and include audit metadata for actor, command, target path, state transition, diagnostics, dry-run state, and confirmation state. Author lifecycle transition responses include `publication_impact` with affected navigation, search, export, and agent surfaces. Stale-impact responses include owner, source, mount, tenant, workspace, site, and output-channel groupings so reports can route repair work without scraping page records. Remote sessions should use `--remote` with actor/tenant/site metadata, rate/output bounds, durable audit and rate-limit paths, and a `--privileged-token` before sensitive authoring tools or private content are exposed.

`fura check --agent --json` extends normal validation with agent-facing contract lint for MCP resources, MCP tool schemas, Milo adapter parity, llms/search descriptions, and agent-safety checks for stale or private context. `fura check --agent-only --json` runs just the fast MCP/resource contract gate for local surface checks. Normal content checks also lint OpenAPI specs referenced by autodoc config for invalid specs, missing operation metadata, broken examples, unresolved schema references, rendering-head contract warnings for unsupported directives or missing head fields, and delivery config errors for unknown heads or theme packs.

`fura check --report-format github|junit|checkstyle|markdown` renders the same diagnostics as GitHub Actions annotations, JUnit XML, checkstyle XML, or a markdown summary. The command keeps the same exit-code behavior as normal checks, so CI can fail on errors or on warnings when `--warnings-as-errors` is set while still surfacing warnings in review tools.

`fura api-diff OLD.yaml NEW.yaml --json` compares two OpenAPI specs by operation and reports added, removed, changed, and breaking operation summaries. Terminal output is readable for release notes; JSON output preserves the same counts and per-operation change reasons for CI or changelog automation.

The comparison includes effective path and operation parameters, inherited security,
required request bodies and response fields, media types, and changes to types and
enums in object properties and array items. It follows local JSON pointers and
counts an affected operation once even when multiple fields change. A narrower
request enum or a wider response enum can break an existing client. The command
reports findings in the result and keeps its normal success exit status on a
completed comparison. Check `data.summary.breaking` in JSON when gating a release.

Bundle external references before comparison. Manually review unresolved pointers,
composition keywords, constraints, and authorization scope changes. A zero count
does not certify full OpenAPI compatibility.


`fura agent-diff OLD.json NEW.json --json` compares versioned agent-output fixtures by stable record identity instead of byte order. It reports added, removed, changed, and breaking paths across sidecars and MCP contracts. Breaking removals, type/version changes, and URL or URI changes return validation exit code `2` until `--decision` records the explicit compatibility or migration decision.

`fura pmd --json` writes one experimental Portable Markdown file per public
Markdown page in a new directory. Its `data` contains `output_dir`, `paths`
and `node_count`. Omitted formats and conversion warnings appear in
`diagnostics` under `fura.pmd`. With `--strict`, a conversion warning exits
with 1 and leaves the directory unpublished. An unavailable translator,
an existing destination or a selection with no exportable pages exits with 3.

`fura pdf --json` exports one public page (`--page`), one public collection (`--collection`), or the full public site as PDF artifacts. The JSON `data` includes `output_dir`, `target`, generated `paths`, physical-sheet `page_count`, selected-catalog `node_count`, `byte_count`, and whether `channels.json` was refreshed. `--paper letter|a4` selects the page box and `--grayscale` uses the print-safe grayscale palette. By default artifacts are written under `app/public/pdf/` and the public channel manifest is updated with available PDF outputs. Consumers that previously treated `page_count` as selected nodes must migrate to `node_count`.

`fura author inspect-public TARGET --operation publish|unpublish|archive --json` simulates every anonymous HTML, navigation, search, DCP, static, sitemap, PDF, text, Markdown, LLM, tools, channel, and MCP projection. It is bound to the exact source and projection-plan digests and never mutates source or delivery state.

`fura impact --json` emits a CI-friendly stale-content impact report without requiring an MCP session. The payload includes stale entries, affected chunks, graph context, changed graph edges touching each DCP node, provenance, owner/source/channel groupings, recommended remediation, and GitHub-issue-ready `repair_tasks` plus `task_markdown`. It combines live author invalidations with frozen public-output freshness checks so local, static, and deployed workflows can route repair work from the same structured contract.

Operational HTTP contracts separate process liveness from serving safety. `/healthz` returns HTTP 200 whenever the process can answer and does not inspect catalogs or artifacts. `/readyz` returns 200 only when mount source/index checks and any preview catalog requirement passes; otherwise it returns 503 with failed checks and remediation. `/catalog/freshness.json` reports source-to-freeze-to-export drift, `/catalog/artifacts.json` reports manifests, paths, generation timestamps and ages, and `/catalog/operational-status.json` combines all four versioned contracts.

`FURA_STRUCTURED_LOGS=1` emits privacy-safe JSON operational events with stable name, event/correlation identity, UTC timestamp, severity, status, and attributes. `FURA_TELEMETRY=opentelemetry` optionally maps the same envelope to spans and the `furatena.operational.events` counter when the OpenTelemetry API plus an operator-configured SDK/exporter are installed; `none` is the default. Telemetry never changes the canonical event names or redaction boundary.

Sync, freeze, and export use renewable cross-process filesystem leases. `FURA_OPERATION_LOCK_TIMEOUT` (30 seconds) bounds acquisition and reports the current owner on timeout; `FURA_OPERATION_LEASE_SECONDS` (3600 seconds) bounds crashed-worker recovery while active workers heartbeat. Freeze/export build in sibling pending trees and atomically promote completed output. Restart reconciliation restores orphaned backups, removes partial pending trees, and preserves the last complete deployment manifest.

`fura activation` implements the opt-in activation measurement protocol. `start` requires explicit `--consent` and records only a local monotonic origin, a random local session id, and the `new-site` or `imported-site` journey. `mark` records elapsed duration for first edit, first publish, or clean migration plus separately supplied automated and manual remediation seconds. `report` removes session ids, origins, and file paths, never transmits data, and aggregates the two journey types separately against the documented first-edit targets.

`fura scorecard --input EVIDENCE.json --output SCORECARD.json` evaluates the versioned beta adoption-readiness policy. The strict input manifest records a decision date, all six evidence areas, and an owner plus remediation for every area. The report includes the policy version, canonical input SHA-256, all fixed gates, and a `go` or `no-go` decision. Missing measurements are explicit `null` values and fail their gate; no target is inferred from the input. A no-go result uses exit code `2` and emits one structured diagnostic per unmet gate.

Recoverable domain failures use `CatalogError` subclasses and the same JSON
diagnostic envelope. The base code is `fura.catalog`; specialized codes are
`fura.config`, `fura.source_sync`,
`fura.content_parse`, `fura.access`, `fura.access_denied`, `fura.catalog_load`,
and `fura.export`. `data.error.context` carries available `path`, `mount`, `slug`,
and `operation` fields. Compatibility is preserved: configuration/content/access
policy errors remain `ValueError` subclasses, missing frozen catalogs remain a
`FileNotFoundError`, denied access remains a `PermissionError`, and source/export
failures remain `RuntimeError` subclasses.

[`fura evals --questions FILE`](../content/furatena/docs/operations/check-and-lint.md#test-a-guide-you-already-have) selects the standalone version 1 site suite. It reports `data.coverage` by check and `data.site_cases` by ID. Required skips and check failures return validation errors. Invalid input and unmatched case filters return configuration errors. Network and execution are opt-in. Treat raw reports and previous observations as private. The [field trial](SITE_TRIAL.md) uses separate human judgments to assess outcomes.

`fura evals --json` runs deterministic, fixture-style agent evaluations through the Milo MCP adapter. The lightweight suite covers prose retrieval, API operation discovery, private-content boundaries, version/channel metadata, stale-impact reports, multi-mount hubs, tool selection, and author workflows without paid model calls. Use `--include-private --category author_workflows` to exercise draft dry-run, publish preview, validation-error repair, failed-publish remediation, and a reversible publish/unpublish retrieval-boundary check.

See [AGENT_WORKFLOWS.md](AGENT_WORKFLOWS.md) for stable command sequences over these JSON-capable commands.

## Inspect homepage capabilities

`fura theme list --json` includes `data.home_layouts`, an ordered list of
preset names, components and the next fallback (null for search).
`fura theme inspect views/home.html --json` includes `data.home` with
`layout_pack`, `skin_pack`, configured `preset`, `template`, `source`,
`project_override`, `shared_partial` and `presets`. The latter list describes
direct use of the shared partial. An empty list means support is unconfirmed.
The configured preset can differ from a page’s effective preset after applying
front matter and content fallbacks. The shared article exposes the effective
value in `data-home-layout`.
