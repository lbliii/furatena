# Dual-IR alignment

Furatena sits between two analyzable intermediate representations:

```
Markdown ──Patitas──► Content IR (structure) ──render──► body_html
                              │
                              └── headings, links, directives

Kida templates ──compile──► Presentation IR (composition) ──render──► views/shell
                              │
                              └── blocks, regions, context contracts
```

The catalog graph connects source structure to rendered views through `DocNode`, edges, backlinks and search chunks. Live Markdown pages share the immutable Patitas document with the incremental parser. `DocNode.has_ast` reports availability without serialization. Reading `DocNode.ast_json` produces JSON on demand, so callers that need it repeatedly can save the string locally. Freeze workers write one sidecar at a time. Lazy frozen catalogs validate compressed sidecars at load time and retain their bytes when smaller. Reading the JSON preserves the original formatting even if a later build replaces the file. View validation reads the compiled Kida template’s block metadata. [Markdown adapter](../src/furatena/catalog/sources/adapters/markdown.py) · [Catalog loader](../src/furatena/catalog/loader.py) · [View validation](../src/furatena/catalog/view_lint.py)

See also [delivery history](ROADMAP_HISTORY.md) for the original waves, [VIEWS.md](VIEWS.md) for the presentation layer, and [DCP.md](DCP.md) for the format-agnostic catalog protocol.

## How agents use the catalog

A source page can render correctly while remaining absent from search.
The [retrieval architecture](RETRIEVAL_ARCHITECTURE.md) traces the release
guide through document selection, audience checks, ranking and passage
retrieval. [Compare live and frozen evidence](AGENT_WORKFLOWS.md#verify-a-retrieval-change)
when changing any of those steps.

## Wave 10 baseline

| Concern | Before | Wave 10 |
|---------|--------|---------|
| Parse | `Markdown()` → HTML, AST discarded | `parse()` → Content IR → `render(doc)` |
| TOC | Regex on `body_md` | Patitas `Heading` nodes (explicit IDs respected) |
| Link graph | Regex on `body_html` | Content IR links + HTML union (directives still emit HTML links) |
| Directives | Transient at render | Indexed by name + options on `DocNode.content_ir` |
| Export | Metadata only | `content` block in `/catalog.json` |
| Check | `chirp check` (hypermedia contracts) | + broken internal links, view config warnings |

## Target architecture

```
                    ┌─────────────────┐
                    │   DocCatalog    │
                    │  nodes + edges  │
                    └────────┬────────┘
              ┌──────────────┼──────────────┐
              ▼              ▼              ▼
      Content IR       body_html      Kida block map
      (Patitas)        (rendered)     (presentation)
              │              │              │
              └──── lint / diff / context_paths ──────┘
                              │
                    incremental invalidation
```

The catalog also serves agent queries directly. A client can look up a
passage without rendering a template or triggering an author edit.

## Waves

The following milestones record the original implementation sequence.
References to future waves describe the plan at that point in the project.

### Wave 10 — Content IR (Patitas) ✅

**Goal:** Stop throwing away structure at index time.

- `catalog/content_ir.py` — walk Patitas `Document`, extract headings, links, directives
- `DocsRenderer` — parse once, render from AST
- `DocNode.content_ir` — typed field on every indexed page
- TOC + link edges prefer Content IR
- Export `content` summary in `catalog.json`
- `catalog/check.py` — broken internal link validation
- `fura check` runs content + view config checks after hypermedia check

Wave 10 introduced the structural index. Later waves added AST persistence and incremental invalidation.

### Wave 11 — Content validation ✅

**Goal:** `fura check` as a corpus linter.

- Content lint rules — heading increment, empty links, empty headings (`catalog/content_lint.py`)
- `DirectiveContract` validation across all pages (steps, tabs, cards nesting)
- Unknown directive name warnings
- Front matter checks — unknown collections, empty `doc_version` (`catalog/frontmatter_lint.py`)
- `ViewRegistry.validate_config()` warnings in check output
- `fura check --content-only` — skip hypermedia check, run content lint only

**Not in scope yet:** Patitas upstream `lint()` (not shipped); full AST JSON persistence (Wave 12).

### Wave 12 — Incremental invalidation ✅

**Goal:** O(change) re-index on author edits.

- AST JSON on `DocNode.ast_json` + freeze sidecars at `frozen/mounts/*/ast/` (plain JSON or gzip per the recorded path)
- `diff_documents()` + `context_paths_for()` → invalidation regions (`catalog/incremental.py`)
- Selective graph rebuild — body-only edits skip backlink recompute in author mode
- `DocCatalog.invalidation_hints(slug)` → htmx swap targets (`page-root`, `toc-panel`, `head-meta`)
- `catalog.json` records `ast_path` for lazy AST restore in frozen mode

**Not in scope yet:** wire invalidation hints into live htmx author reload (Wave 13+).

### Wave 13 — Presentation IR (Kida) ✅

**Goal:** Run Kida analysis on the docs app like Chirp runs on product apps.

- `catalog/view_lint.py` — `block_metadata()` + `check_context_contract()` (K-CTX-002 errors) per view kind
- `view_kinds.py` — required context/blocks map for catalog + app surfaces
- `check_catalog()` + `fura check --content-only` run view template lint
- `CatalogRegistry.invalidation_hints()` / `clear_invalidation_hints()` / `author_stale_entries()`
- Selective author reload — `_render_author_reload()` uses Wave 12 hints (`page-root`, `toc-panel`, `docs-sidebar`, `head-meta`)
- `GET /docs/_author/events` — SSE invalidation stream for dirty slugs in author auto-reload mode
- `GET /docs/_author/stale` — JSON fallback for dirty slugs when SSE is unavailable
- OOB partials — `toc_panel_oob.html`, `docs_sidebar_oob.html`; `#toc-panel` on catalog TOC asides
- Author reload script in `docs_runtime_scripts.html` prefers htmx SSE and falls back to polling when needed

**Not in scope yet:** `extract_literal_attributes()` boosted-link audit (Wave 14); full K-CTX-001 strictness on inherited layouts.

### Wave 14 — Agent-native catalog

**Goal:** Query structure, not grep markdown.

- Graph edges from `Link` + `Directive` nodes (drop HTML regex entirely)
- Agent exports: `directives: [{name, page, line}]`, `headings` index
- `fura query --directive glossary` CLI
- Semantic chunk boundaries from AST sections (replace regex in `chunks.py`)
- Cross-mount link validation with edition/channel awareness

## Design decisions

### Content IR vs full AST JSON

`DocNode.content_ir` stores headings, links and extensions used by navigation,
validation and retrieval. When a native syntax tree is available, the frozen
catalog can also store it in a separate file and load it on demand.

### Markdown edits

The live catalog keeps the previous source alongside its Patitas tree.
Workers share the configured Markdown instance so Patitas can verify that
an edit uses the same registry. Furatena reports the changed range in Python
character offsets. Patitas reparses eligible prose in context and falls back
to a full parse when boundaries, settings or source locations are uncertain.
A restored tree has no live parser identity.

Backlink discovery and rendering share one batch of trees for built-in
Markdown. A body that stays the same can keep its syntax while related pages
and includes render again against current targets. The renderer still builds
fresh HTML and content IR, including source-backed fences and heading IDs.

### HTML link union

Directive handlers emit links only in HTML (glossary entries, child-cards, etc.). Until Wave 14, link edges union Content IR links with HTML extraction. Backlinks stay accurate for directive-generated references.

### Kida fallback

Views stay plain Kida (`{% extends %}`, `{% include %}`). Local component macros are params-only `{% def %}` calls. We do not force `Page.mounted()` + app shell where the theme never wanted persistent chrome. Presentation IR analysis complements that model; it does not replace it.

### Frozen catalog

[DCP v3](DCP.md) carries structured page content in `catalog.json`. New
frozen shards also record document selection in `document-scope.json`.
That internal file lets a reader without the checkout recover explicitly
typed documents outside the docs tree. See [frozen selection](RETRIEVAL_ARCHITECTURE.md#3-keep-the-same-document-set-after-freezing)
for the distinction between source structure, discovery and access.

## Quick reference

| Module | Role |
|--------|------|
| `catalog/content_ir.py` | Patitas AST → Content IR |
| `catalog/check.py` | Corpus validation for `fura check` |
| `catalog/models.py` | `ContentIR`, `DocNode.content_ir` |
| `catalog/render.py` | Parse + render pipeline |
| `catalog/graph.py` | Link extraction (IR + HTML) |
| [Retrieval architecture](RETRIEVAL_ARCHITECTURE.md) | Document selection, ranking, citations and evaluation |
| [Developer walkthrough](AGENT_WORKFLOWS.md#verify-a-retrieval-change) | Reproduce live and frozen evidence |
| `VIEWS.md` | View kinds, surfaces, Kida composition rules |

## Check a source link

Run the catalog checks from a configured checkout.

```bash
fura check   # includes broken-link scan
```

Add a page with `[broken](/docs/does-not-exist/)` — check fails with source path and line number from Content IR.

For a link that resolves correctly but never appears in search, [check document selection](RETRIEVAL_ARCHITECTURE.md#2-separate-catalog-membership-from-search-eligibility).
