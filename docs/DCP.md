# Document Catalog Protocol (DCP) v3

DCP is the interchange format for Furatena' **format-agnostic catalog graph**. It
describes indexed documentation pages, typed edges, and normalized content structure
without requiring consumers to know the source authoring format.

See also [DUAL_IR.md](DUAL_IR.md) for how Content IR and Presentation IR align at
runtime, and [EDITIONS.md](EDITIONS.md) for immutable release shards, edition identity,
and lifecycle-aware composition. [FEDERATION_SHARDS.md](FEDERATION_SHARDS.md) defines
the accepted published-shard and remote hub extension.

## Design principles

1. **Catalog graph is format-neutral** — nodes, edges, search, and retrieve work the
   same whether the source was markdown, RST, HTML, or generated autodoc.
2. **Content IR is the semantic API** — agents and linters query headings, links, and
   extensions; they do not grep raw source.
3. **Native AST is optional** — format-specific trees (Patitas JSON, etc.) are sidecars
   for incremental diff; not required for protocol consumers.
4. **v2 compatibility** — v3 records include legacy `body_md`, `source`, `ast_path`,
   and `content.directives` aliases during transition.

## Content profiles

A v3 page may carry a lowercase `profile` identifier from explicit Markdown
front matter. A missing identifier means there is no convention to apply.
The identifier survives a frozen catalog reload. No v2 field changes.

The public search index can additionally include a page `profile` and
section `role` and `role_terms` fields. For example, a section headed
*Before you begin* can have role `prerequisites`. The existing section
anchor remains the link target. These fields describe indexed public
sections only. They carry no author checklist, private source report or
permission grant. Existing consumers can ignore the fields. Rebuild
older catalogs to populate them.

## Version policy

DCP follows a conservative compatibility model for external consumers:

| Change type | Policy |
|-------------|--------|
| Add optional top-level fields | Additive; allowed in the current major schema |
| Add optional page, edge, namespace, inventory, or content-IR fields | Additive; allowed in the current major schema |
| Add a new edge kind | Additive only when consumers can ignore unknown kinds; otherwise defer to a new major schema |
| Remove, rename, or change the type of a required field | Breaking; requires a new major schema |
| Change node id, URL, slug, mount, edition, or edge source/target semantics | Breaking; requires a new major schema |
| Make an optional field required | Breaking unless it is emitted for every supported frozen/exported catalog in a prior release |
| Tighten validation beyond what existing supported fixtures satisfy | Breaking; requires fixture migration and a new major schema |

The runtime currently validates DCP v2 and v3 sample exports. `fura check` always
validates the live merged catalog against the current schema and can also validate
compatibility fixtures or external sample exports:

```bash
fura check --content-only --dcp-fixtures
fura check --content-only --dcp-file path/to/catalog.json
```

Published artifact schema v1 preserves this proven v2/v3 reader window and requires
Content IR v3. It is an additive transport around DCP v3, so it does not trigger DCP
v4. Artifact and hub contracts version independently; DCP v4 remains reserved for a
breaking page, edge, namespace, or identity semantic change. See the federation RFC
for the staged #360/#361 migration plan and fail-closed reader algorithm.

Bundled compatibility fixtures live under `furatena.catalog/fixtures/dcp/`. Every
supported version covers edges, Content IR, inventories, and namespaces. DCP v3
fixtures additionally cover typed non-page `graph_nodes` such as API schemas.

Python producers use the `TypedDict` contracts in
`furatena.catalog.record_types` at export, graph-query, search-index, and MCP
payload boundaries. These annotations are checked in the fast CI lane; golden-byte
tests prevent the typing layer from changing serialized `catalog.json` or
`search.json` output.

## Three tiers

### Tier 1 — Catalog graph (required)

| Field | Description |
|-------|-------------|
| `node_id` | `mount:edition:slug` |
| `url`, `slug` | Routing |
| `title`, `description`, `section`, `weight`, `tags` | Metadata |
| `source_path` | Relative path or synthetic id |
| `source_kind` | `filesystem` \| `generated` |
| `source_provider`, `source_repo`, `source_ref` | Source provenance for impact reports |
| `generated_from` | Source/API/spec identifier that produced the node, when generated |
| `owner`, `team`, `tenant`, `workspace`, `site` | Ownership and tenancy grouping keys |
| `output_channel`, `last_indexed_at` | Export channel and index timestamp for stale analysis |
| `provenance` | Normalized provenance object with provider, repo, ref, path, owner/team, tenant/workspace/site, mount, edition, channel, and timestamp |
| `content_format` | Open string, e.g. `patitas-markdown`, `docutils-rst` |
| `api_operation` | Operation projection with id, method, path, summary, tags, schemas, examples, auth, environments, and source spec |
| `api_try_it` | Static-safe API playground contract with static/mock/live modes, tenant/site/mount boundaries, base URL env references, server-only auth token refs, and static-export fallback |
| `mount`, `edition`, `section_root` | Federation |
| `lang`, `translation_key` | i18n (v3.1+) |
| `edges[]` | Typed semantic relationships (see taxonomy below) |
| `graph_nodes[]` | Typed non-page graph targets such as API schemas, examples, auth schemes, environments, releases, source files, tags, responses, and operation ids |
| `namespaces[]` | Mount metadata |

## Tenant, Workspace, and Site Identity

Every app maps to one tenant/workspace/site by default so solo projects keep a
simple configuration while enterprise deployments can add stable boundaries.
`docs.yaml` may set the identity explicitly:

```yaml
identity:
  tenant: acme
  workspace: platform
  site: developer-docs
```

The loader resolves identity in this order:

1. Page front matter (`tenant`, `workspace`, `site`) wins for a specific page.
2. `docs.yaml` `identity.*` or `enterprise.*` defines site-wide defaults.
3. Top-level `tenant`, `workspace`, `site_id`, or `site.id` are compatibility aliases.
4. Missing values default to `default`.

DCP pages, provenance records, stale-impact reports, and `namespaces[]` include
the resolved identity. Node ids remain `mount:edition:slug` in DCP v3 for
compatibility; tenant-aware URL/cache namespaces are a separate routing layer.

### Edge taxonomy

| Kind | Typical source → target | Purpose |
|------|-------------------------|---------|
| `parent` | page → page | Hierarchical section membership |
| `link` | page → page | Resolved prose/content link |
| `nav_next`, `nav_prev` | page → page | Ordered navigation |
| `tag` | page → `tag:name` | Faceting and topic grouping |
| `translation` | localized page → anchor page | i18n sibling grouping |
| `explains` | prose page → `api:*`, `cli:*`, page, or `ref:*` | Conceptual documentation coverage |
| `implements` | page/API node → `schema:*`, `cli:*`, `sdk:*`, page, or `ref:*` | Implementation relationship |
| `api_tag` | API operation/page → `api-tag:name` | API tag grouping |
| `api_schema` | API operation/page → `schema:name` | Request/response schema dependency |
| `api_request_body` | API operation/page → `request-body:name` | Request payload model |
| `api_response` | API operation/page → `response:code-or-name` | Response model/status grouping |
| `api_example` | API operation/page → `example:name` | Runnable or documented API example |
| `api_auth` | API operation/page → `auth:scheme` | Required auth scheme |
| `api_environment` | API operation/page → `environment:name` | Available or required API environment |
| `generated_from` | generated output page → `source:*`, `api:*`, or page | Source-to-output provenance |
| `supersedes` | release/change page → older page/change | Replacement history |
| `breaks` | release/change page → API/schema/SDK target | Breaking-change impact |
| `available_in` | page/API/SDK node → `release:*` or channel id | Version availability |
| `owned_by` | page → `owner:team` | Routing findings to teams |
| `requires` | page/API/SDK node → dependency target | Dependency and prerequisite analysis |
| `validates` | test/check/report page → target | Evidence that a target is covered |

Front matter can add semantic edges with keys matching the edge names, for example
`implements: api:get-user`, `requires: /docs/auth/`, `generated_from: specs/openapi.yaml`,
`api_schemas: [User, Error]`, `api_auth: oauth2`, `api_environments: [prod, sandbox]`,
or `owner: docs-platform`. Existing links, tags, nav order, parents, and translations
continue to map into the same graph automatically.

Every source-backed catalog page also emits a `generated_from` edge to
`source:<source_path>`. Explicit `generated_from` front matter can add additional
provenance, such as an OpenAPI file, generated SDK source, or migration input.

### Graph node records

`graph_nodes[]` is an additive inventory for typed graph targets that are not
normal catalog pages. It lets static/headless consumers inspect API graph entities
without parsing edge target prefixes.

```json
{
  "id": "schema:User",
  "kind": "api_schema",
  "label": "User",
  "mount": "furatena",
  "edition": "latest"
}
```

Supported graph node kinds are `api_operation`, `api_tag`, `api_schema`,
`api_request_body`, `api_response`, `api_example`, `api_auth`, `api_environment`,
`release`, and `source_file`.

### Edition projection extension

Versioned mounts add `available_in` and `supersedes` edges without changing the DCP v3
page or edge identity contract. Page availability targets
`release:<mount>:<edition>`. Page-level replacement edges target another public
`mount:edition:slug`; release chronology uses release nodes at both endpoints.
`GET /catalog/query.json`, HTTP `QUERY /catalog/query.json`, and MCP `query_graph`
accept the existing `edge_kind`, `source`, and `target` filters for these edges.

Freeze and static export also ship `edition-projection.json`, validated by
`schemas/edition-projection/v1/projection.schema.json`. The independently versioned
sidecar owns shared semantic-content identities, exact source-member provenance,
edition ordering, resolver indices, and direct/fallback metrics. It does not replace
DCP page records and cannot change public `mount:edition:slug` identity. This is an
additive DCP v3 extension; a DCP v4 bump is unnecessary because the two edge kinds,
release nodes, and cross-edition page targets were already part of v3.

### Tier 2 — Content IR (recommended)

Normalized semantics any adapter must populate:

```json
{
  "headings": [{"level": 2, "text": "Install", "anchor": "install", "line": 12}],
  "links": [{"href": "/docs/foo/", "text": "Foo", "line": 20}],
  "extensions": [{"name": "note", "options": {}, "line": 24}],
  "directives": [{"name": "note", "options": {}, "line": 24}]
}
```

Index-time derived fields (v3):

| Field | Description |
|-------|-------------|
| `body_text` | Plain text for search and LLM export |
| `sections[]` | `{id, heading, depth, text}` heading-bounded slices |
| `body_source` | Authoring source body |
| `body_md` | Legacy alias when source is markdown |

### Tier 3 — Native AST (optional)

```json
{
  "native_ast": {
    "format": "patitas-markdown",
    "path": "docs/get-started.json"
  },
  "ast_path": "docs/get-started.json"
}
```

In frozen mounts, both paths name the same file relative to the mount's
`ast/` directory. Follow the recorded path instead of deriving it from the slug.
A `.json.gz` suffix denotes gzip-compressed UTF-8 JSON. Writers use deterministic
compression for large documents and plain JSON for small documents and those
over the 32 MiB decoded limit. A catalog can contain both encodings. Readers
that only need search text and section metadata can ignore this optional tier.

## Registered content formats (initial)

| `content_format` | Adapter | Status |
|------------------|---------|--------|
| `patitas-markdown` | `PatitasMarkdownAdapter` | Shipped |
| `html` | `HtmlAdapter` | Shipped |
| `docutils-rst` | `RstAdapter` | Shipped (requires `docutils`) |
| `mdx` | `MdxAdapter` | Shipped (JSX lowered to extension blocks) |
| `myst-markdown` | `MystMarkdownAdapter` | Shipped (MyST directives/roles lowered to Patitas markdown) |
| `autodoc-python` | Autodoc provider | Shipped (synthetic) |

`fura check` includes compatibility diagnostics for non-canonical formats. MDX
JSX components are classified as mapped when their lowercase name matches a
registered directive, otherwise they warn with source line and migration action.
RST admonitions are mapped to Content IR directive metadata; unsupported RST
directives and inventory-like roles warn with their source line and adapter
behavior. MyST directive fences are lowered to registered Patitas directives
when possible; unsupported MyST directives and roles warn with source line and
adapter behavior.

### MyST mapping contract

| MyST construct | Furatena behavior |
|----------------|-------------------|
| `.myst` files | Indexed as `myst-markdown` by default |
| `.md` files with `format_map: {".md": myst-markdown}` | Indexed as MyST-flavored markdown |
| MyST backtick directive fence, for example ```` ```{note}```` | Lowered to `:::{note}` Patitas directive fences |
| `:::{note}` MyST colon directive fences | Parsed directly by Patitas and reported as mapped |
| MyST ref role, for example ``{ref}`Section <section-target>` `` | Lowered to `[Section](#section-target)` and included in Content IR links |
| MyST doc role, for example ``{doc}`Other <docs/other>` `` | Lowered to `[Other](/docs/other/)` and included in Content IR links |
| Unsupported roles such as ``{term}`Content IR` `` | Rendered by Patitas role handling but reported as compatibility warnings |
| Ordinary fenced code blocks | Preserved as markdown code blocks |

## Mount configuration

```yaml
# docs.yaml (inline mounts) — mixed-format mount example
mounts:
  - id: chirp
    content_root: ../../content/chirp
    extensions: [".md", ".rst", ".html", ".mdx", ".myst"]
    index_files: ["_index.md", "index.rst", "index.html", "index.myst"]
    format_map:
      ".md": patitas-markdown
      ".rst": docutils-rst
      ".html": html
      ".mdx": mdx
      ".myst": myst-markdown
    default_format: patitas-markdown
```

## HTTP export

| Endpoint | Schema |
|----------|--------|
| `GET /catalog.json` | DCP v3 (default) |
| `GET /catalog/query.json` | Filtered DCP graph projection |
| `QUERY /catalog/query.json` | Versioned body-shaped graph projection; see [HTTP QUERY](HTTP_QUERY.md) |
| `GET /graph/query.json` | Alias for filtered graph consumers |
| `GET /meta.json` | Compact page index with static impact-report provenance |
| `GET /search.json` | Search index with `sections` |
| `GET /catalog/api-operations.json` | Agent/SDK-friendly API operation inventory grouped by API tag |
| `GET /catalog/retrieve?id=` | Node + chunks + backlinks |
| `GET /catalog/diff?from=&to=&slug=` | Paginated structural Content IR diff across two mount-scoped editions; omit `slug` for a mount rollup |
| `GET /catalog/source-health.json` | Mount/source sync and index health for CI and admin UI |
| `GET /catalog/operational-status.json` | Combined process health, serving readiness, freshness, and artifact-age contract |
| `GET /healthz` / `GET /readyz` | Distinct liveness (always 200 when responsive) and safe-to-serve readiness (200/503) probes |

Operational observations can emit the same contracts as structured JSON events.
`FURA_STRUCTURED_LOGS=1` enables logs; `FURA_TELEMETRY=opentelemetry`
optionally projects them to OpenTelemetry spans and counters without changing
event identity or requiring a telemetry vendor in the base runtime.

Local reference inventories publish only records available to an anonymous export, including mount restrictions. The live `/objects.inv` endpoint, the named inventory endpoint, frozen builds and static exports share that policy. An author can still resolve an in-process reference to an unpublished item. A rebuild recomputes local records from the current catalog. An external Sphinx inventory can reuse its matching frozen copy when its source cache is unavailable.

GET query parameters and versioned QUERY request content accept these filters:

| Query parameter | Description |
|-----------------|-------------|
| `mount` | Match page mount id |
| `tag` | Match a page tag |
| `format` | Match `content_format`, `source`, or `source_kind` |
| `owner` / `team` | Match page ownership metadata or provenance |
| `locale` / `lang` | Match page language |
| `edge_kind` / `edge` / `kind` / `link_edge` | Match graph edge kind such as `link`, `requires`, or `owned_by` |
| `source` / `from` / `linked_from` | Match an edge source by node id, slug, or URL |
| `target` / `to` / `linked_to` | Match an edge target by node id, slug, URL, or external target id |
| `limit` | Maximum source pages returned; defaults to 100 and is capped at 500 |
| `offset` | Zero-based source-page offset; defaults to 0 |
| `include_private=1` | Author-mode only; include private and draft nodes |

The response is DCP-shaped and contains `schema_version`, `channel`, `query`,
`page_count`, `edge_count`, `total`, `edge_total`, `limit`, `offset`, `next_offset`,
`pages`, `edges`, `graph_nodes`, and `namespaces`. Counts describe the returned page;
totals describe all filter matches. Page filters narrow the source page set, then
pagination bounds source pages and their outgoing edge neighborhood so a head or agent
can traverse relationships without downloading the full catalog.

`/meta.json` keeps the page index compact but preserves the same impact-routing
provenance needed by static/offline consumers: `source_path`, `source_provider`,
`source_repo`, `source_ref`, `generated_from`, `owner`, `team`, `tenant`,
`workspace`, `site`, `mount`, `edition`, `output_channel`, `last_indexed_at`, and the normalized
`provenance` object. API operation pages also include compact `api_operation` and
`api_try_it` projections so headless agents can inspect method/path/schema/example
metadata and playground safety boundaries without scraping rendered HTML.

Access policy is evaluated with the shared RBAC model in [RBAC.md](RBAC.md).
Mounts can declare `access` in `docs.yaml (inline mounts)`; pages can declare `access` in
front matter. Public output surfaces treat pages with role, team, or admin-only
policy as non-public unless a trusted author/private viewer is explicitly used.

`/catalog/api-operations.json`, `search.json`, `tools.json`, and `llms.txt` expose
API operation summaries as first-class agent metadata. Operation records include
method/path, `operation_id`, examples, schemas, auth, environments, source-spec
provenance, and try-it safety boundaries for SDK generation or MCP tool planning.
`fura api-diff` uses the same operation identity model to produce API changelog
inputs: added, removed, changed, and breaking operation summaries.

JSON Schema for v3 exports ships with the runtime at
``catalog/schemas/catalog-v3.schema.json`` (validated by ``fura check`` and freeze).
`surface.json` also exports rendering-head contracts for live shell, static
document, embedded fragment, and paged output consumers so heads can validate
required catalog fields and unsupported directives before rendering.
When the app config includes `delivery` settings, `surface.json` includes the
resolved global and per-mount head/theme selections used by live routing and
static export.

Deployment manifests use the shared `furatena.deployment` schema (version 3).
`channels.json`, `freeze.manifest.json`, `export.manifest.json`, and the PDF
`manifest.json` all expose the same required envelope:

| Field | Contract |
|---|---|
| `manifest_type` | Always `furatena.deployment`. |
| `target` / `mode` | Producer (`channels`, `freeze`, `static`, or `pdf`) and publication mode. |
| `page_count` | Target-owned page metric. Static/freeze targets report public catalog pages; PDF reports physical sheets. |
| `artifacts` | Normalized `path`, optional byte size/media type, and optional fingerprint records. |
| `fingerprints` | Renderer, route, catalog, source, theme, or artifact digests owned by the target. |
| `sync` | Incremental, skipped, dirty-mount, renderer-change, and source-status state. |

Target-specific fields remain alongside the envelope for compatibility. For
example, `channels.json` still lists live, static, agent, and PDF channels with
canonical URLs; `export.manifest.json` retains `paths`, `base_path`, and
`sidecars`; and `freeze.manifest.json` retains `dirty_mounts`, `mounts`, and
`mount_status`. Readers accept the earlier channel v1 and freeze/static v2
shapes, but all new writes use v3. This is the only intentional artifact-byte
change in the v3 migration; rendered pages and sidecars remain byte-stable.

Static exports put a `sha256:<lowercase hex>` digest in each artifact’s
`fingerprint` for generated JSON, XML, text and inventory files and for theme
assets. The hash covers the final file bytes, including base-path rewrites.
The separate route fingerprints govern incremental rendering. When reusing a
sidecar, the exporter checks its previous digest, and it restores changed theme
assets from their sources. Cache-backed theme mounts export only the selected
stylesheet, so unrelated cached files stay out of the public tree. Rebuild
older static exports before bundling them.

Keep the original `export.manifest.json` from the trusted build. Verify files
before repackaging them. A hash detects a change relative to that manifest.
It cannot establish which deployment is current or authenticate the manifest.

For a local filesystem application, `fura build --full` also records
`fingerprints.build` under schema `furatena.static-inputs.v1`. The fields
cover mount contents, Python and OpenAPI autodoc inputs, site configuration,
theme, templates, local data, configured inventory caches, dependency manifests,
renderer packages and export options. Only hashes and a schema tag are public.
The exporter compares inputs before freeze and before committing the staged
output. A first freeze may populate the inventory cache.

Use the standard docs and autodoc configuration in a trusted local checkout.
Incremental exports, reused freezes, managed applications and remote mounts
carry no such guarantee. A verifier needs the original checkout and the same
Python environment. Compare the recomputed build fields as well as the
individual artifact hashes. This identifies local input drift. It does not
establish that a checkout matches a remote branch or that an inventory is
the latest available online.

To reproduce machine-readable output across checkouts, set
`SOURCE_DATE_EPOCH` to the same Unix timestamp during each build and
verification. It supplies the filesystem index timestamp in exported metadata.
Without it, filesystem modification times remain visible. HTML can still
contain random request nonces. Keep those values unpredictable.

PDF manifests add a `pdf` extension with `physical_page_count`,
`source_node_count`, `paper`, `grayscale`, canonical source URLs, and named
tagging/outline policies. `page_count` remains the compatibility field and now
equals `physical_page_count`; consumers that previously inferred selected
catalog nodes from it must migrate to `source_node_count`. The CLI mirrors this
split as `page_count` (physical sheets) and `node_count` (selected catalog nodes).

Freeze, static export, and PDF export write through the shared interface so CI,
deploy tooling, preview serve mode, publication channels, and PDF tooling can
discover outputs without target-specific JSON parsing.

## Adapter contract

Source ingestion is represented by a `SourceProvider` contract so filesystem,
git, archive, and future SaaS mounts can feed the same graph model. A provider
must enumerate source pages, read a source body, fingerprint a source, and
return provenance with provider, repo/ref when available, source path, mount,
and last-sync/index timestamp. The bundled filesystem provider is the default
implementation and projects its metadata into `source_provider` and
`provenance` fields during live scans.

Live and frozen builds persist the same source boundary. `GET
/catalog/source-health.json` reports each configured mount as `healthy`,
`degraded`, or `unavailable`, including provider, source repo/ref/url, source
root existence, tracked extensions, file count, page count, loaded shard
origin, channel coverage, structured sync/index errors, and bounded broken
cross-shard link evidence. Its `link_reconciliation` member reports the
identity-scoped persistent index size, pending cold remote shards, load errors,
and measured last-update neighborhood rather than asserting that an update was
incremental. Frozen builds also
record `source_status`/`mount_status` entries in `registry.json` and
`freeze.manifest.json` (both the compatibility field and shared `sync` field)
with provider, content fingerprint, previous
fingerprint, page count, renderer fingerprint, final freeze status (`frozen`,
`skipped`, or `failed`), and explicit drift reasons such as `content`,
`renderer`, `missing_source_fingerprint`, `source_unavailable`, or
`full_rebuild`. Public manifests intentionally omit local source-root paths.

Git-backed mounts use the same contract with a `source` block in `docs.yaml (inline mounts)`:

```yaml
mounts:
  - id: product
    label: Product Docs
    url_prefix: /product
    source:
      provider: git
      repo: https://github.com/example/product-docs.git
      ref: main
      path: docs
    extensions: [".md", ".mdx"]
```

Furatena syncs the repository into `.docs-cache/sources/<mount>/repo`, indexes
the configured `path`, and records the resolved commit SHA plus browser/source
URL in page provenance and frozen mount status. Filesystem mounts without a
`source.provider: git` block keep their existing local `content_root` behavior.

Git sync uses a staged snapshot and atomic swap, so failure never replaces the
active last-known-good repository. Durable state under
`.docs-cache/source-sync-state/` records attempt/error/retry/quarantine/reconciled
history, exponential backoff, sanitized errors, repair actions, and the last
reconciled ref/path. `/catalog/source-health.json` exposes this as
`source.sync_state`; retry and quarantine remain degraded until reconciliation.

Cross-process filesystem leases serialize each mount sync and the shared
freeze/export deployment boundary. Active workers renew their leases; crashed
workers become reclaimable only after `FURA_OPERATION_LEASE_SECONDS`. Completed
freeze/export trees and manifests are promoted atomically, while restart
reconciliation restores orphaned backups and discards partial pending output.

Ingestion follows: **scan → adapt → graph**.

```
FilesystemScanner / SourceProvider
        │
        ▼
   PageSource (content_format, meta, body)
        │
        ▼
   ContentAdapter.adapt() → AdaptedContent
        │
        ▼
   DocNode → graph edges → catalog.json
```

Implementing a new format requires:

1. Register `content_format` in mount `format_map`
2. Implement `ContentAdapter` (parse, adapt, invalidation_regions)
3. Populate Tier 1 + Tier 2 fields on `DocNode`

**Optional dependencies:**

| Format | Python package |
|--------|----------------|
| `.rst` | `docutils` (`pip install 'furatena[formats]'`) |
| `.md`, `.mdx` | `patitas[syntax]` (already required for Furatena) |

No changes to graph export, search, or agent endpoints are required.
