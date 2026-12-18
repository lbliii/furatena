# Author Preview Latency Design

**Status:** Prototype (branch `author-preview-fast`, off `hugo-import`)  
**Target:** Furatena `fura serve` author mode (not hybrid mode — hybrid serve mode was removed in PR #847).

## 1. Problem & Baseline Profile

On a 5-locale Kubernetes docs corpus (~4,135 pages in `k8s-5loc-furatena`), local author-mode live preview currently feels blocked rather than instant:

| Metric | Baseline Furatena (median) | Hugo `server` (median) | Primary Bottleneck |
|---|---:|---:|---|
| Cold start | 82.2s | 17.9s | `compose_serve_preflight` (66.4s), of which `ValidationSnapshotService.snapshot()` is 65.5s |
| Warm page fetch | 0.061s | 0.0006s | Acceptable |
| English body edit | 79.4s | 0.59s | Synchronous `check_catalog_content` (62.4s) inside `_author_page_chrome` |
| zh-cn body edit | 81.9s | 2.28s | Synchronous `check_catalog_content` (62.4s) + `_scan_sources` (1.53s) |
| Title/nav edit | 81.0s | 0.17s | Synchronous `check_catalog_content` (62.4s) |
| New page reload | 113.1s | 0.81s | `SourceWatcher` 30-tick rescan delay (~19.2s) + synchronous validation (62.4s) |

Breakdown of `check_catalog_content` (62.42s):
- Link checks: 46.8s (`check_body_link_boost` 19.47s, `check_cross_edition_links` 13.70s, `check_broken_internal_links` 13.61s)
- `check_content_lint`: 5.94s
- `check_ast_roundtrip`: 5.76s
- `check_dcp_schema`: 2.57s
- `check_lifecycle_sources`: 1.17s
- `check_unresolved_references`: 0.21s

Source change application (`apply_source_changes` -> `_refresh_sources` -> `_scan_sources`): 1.53s per save because it rescans all files even though `SourceWatcher` already knows the changed path(s).

## 2. Design & Ranked Fixes

### Fix 1 — Offload validation from the author page render path
- **Approach:**
  - Add non-blocking snapshot retrieval (`ValidationSnapshotService.snapshot_nonblocking()`) backed by a single-flight coalesced daemon worker thread.
  - On HTML page renders in author mode (`DocsApp._page_context` -> `_author_page_chrome(..., allow_stale_validation=True)`), return immediately with the most recent `ValidationSnapshot` (or a `pending` empty status if no snapshot has completed yet) and schedule a background recompute if `catalog.generation` or `configuration_fingerprint` changed.
  - Keep synchronous `snapshot(force=...)` for explicit callers (`fura check`, `?validate=1`, `/docs/_author/page.json`, MCP `validation_report()`).
  - Push completion over the existing `/docs/_author/events` SSE channel by waking listeners when the validation revision advances and emitting an `author-validation` event so `fura-author-runtime.js` refreshes `#fura-author-chrome` without reloading the page body.
- **How staleness is shown to authors:**
  - `_author_validation_status` includes `stale: bool` and `pending: bool`.
  - `_author_page_chrome` adds `"validating"` to `states` (and `validation_stale: True`) while a background check is in flight or out of date; `author_chrome.html` renders a visible `validating` state pill so authors never confuse stale diagnostics with current ones.
- **Invariants:**
  - Author HTML renders never block on `check_catalog_content`.
  - At most one background validation runs at a time; edits during a run coalesce into one follow-up pass for the newest generation.
  - Explicit validation endpoints always return diagnostics for the current `catalog.generation`.
- **Failure modes:**
  - Background worker exceptions are logged, recorded on the service, and never crash the dev server or deadlock the worker loop.

### Fix 2 — Incremental validation rechecks with full-sweep fallback
- **Approach:**
  - Maintain a per-node validation cache in `ValidationSnapshotService` keyed by `(mount, slug)` with a lightweight node content/metadata fingerprint, per-node errors/warnings, and outgoing internal link targets.
  - Maintain a reverse link index (`target_url -> set[node_key]`) and a set of nodes with currently broken links (`broken_link_nodes`).
  - On a new `catalog.generation`, diff current nodes against the cached table:
    - Fall back to a full `check_catalog_content` sweep if no baseline exists, >25% of nodes changed, or rewrite table / profiles / mounts changed.
    - Otherwise recompute per-node checks (`check_broken_internal_links`, `check_cross_edition_links`, `check_body_link_boost`, `check_content_lint`, `check_front_matter`, `check_lifecycle_sources`, `check_unresolved_references`, `check_ast_roundtrip`, `check_rendering_head_contracts`) only for `affected_keys`:
      1. Added or modified nodes.
      2. If a node was removed or changed `url`/`edition`: all nodes in `reverse_links[old_url]` and `reverse_links[new_url]`.
      3. If a node was added or changed `url`: all nodes in `broken_link_nodes` (previously broken links may now resolve).
    - Cache `check_dcp_schema` result keyed by the catalog's structural graph signature so prose-only body edits skip re-validating unchanged graph edges while structural edits re-run it.
- **Invariants:**
  - For every single-file or multi-file edit, incremental validation produces the exact same sorted `(errors, warnings)` as a full `check_catalog_content` run.

### Fix 3 — Defer startup validation preflight until after the server is listening
- **Approach:**
  - Stop registering synchronous `self.validation.snapshot()` inside `app.register_contract_check(...)` during `DocsApp.create_app()`. Chirp's own fast (~0.9s) hypermedia surface contract check continues to run in `compose_serve_preflight`, preserving fail-fast template/route checks and `test_serve_startup.py` contracts.
  - Trigger `self.validation.schedule_refresh()` asynchronously when author mode starts serving (`run_docs_dev_server`), so the server binds and serves requests immediately while the initial validation baseline warms in the background.
- **Failure modes:**
  - If a page is requested before the initial warmup completes, Fix 1 returns `pending`/`validating` immediately and pushes the completed status over SSE once ready.

### Fix 4 — Rescan only the changed file(s)
- **Approach:**
  - Add `FilesystemScanner.scan_file(content_root, path, *, url_prefix="", include_private=False)` to parse a single source file (supporting both primary content and `_locale/{lang}/` overlays).
  - Pass the dirty `changed_paths` from `CatalogRegistry.apply_source_changes(paths)` into `DocCatalog.with_refreshed_sources(changed_paths=...)` -> `_refresh_sources(changed_paths=...)`.
  - When `changed_paths` is small and backed by the local filesystem provider, update `_raw_pages`, `_stubs`, `_slug_to_url`, and `_source_mtimes` only for the changed paths (handling edits, additions, and deletions), then pass `dirty_paths` to the existing incremental `_reindex_paths()`.
  - Fall back to full `_scan_sources()` if `changed_paths is None`, exceeds `full_reload_threshold`, or uses a non-filesystem provider.

### Fix 5 — Eliminate the ~19s new-page detection delay in `SourceWatcher`
- **Root cause:** `SourceWatcher._loop()` polls known files every `interval` (1.0s) via `_poll_tracked()`, but only runs `_rescan()` when `tick % 30 == 0` (every 30 seconds). Newly created files are absent from `_tracked` until the next 30-second rescan (0–30s wait; ~19.2s median in baseline).
- **Approach:**
  - Track directory mtimes (`_dir_mtimes: dict[Path, float]`) for all non-skipped directories under `self.roots`.
  - On each 1.0s `_poll_tracked()` sweep, stat tracked directories. If any directory's mtime changed (file or subdirectory created/deleted/renamed), immediately scan that changed directory (and any new subdirectories) to discover new/removed tracked files and mark them dirty on the same tick.
  - Keep the periodic 30-tick full `_rescan()` as a reconciliation safety net.

## 3. Verification Plan

1. **Unit tests:**
   - Non-blocking render returns stale/pending immediately, triggers single-flight background validation, and notifies SSE listeners on completion.
   - Incremental validation matches full `check_catalog_content` output byte-for-byte across body edits, broken/fixed links, title/nav edits, new pages, and deleted pages.
   - Startup preflight does not block on full content validation; background warmup populates the snapshot.
   - Single-file rescan handles edit, add, delete, and `_locale/{lang}/` overlay edits identically to full `_scan_sources`.
   - `SourceWatcher` detects newly created files on the next sweep (~1s) rather than waiting for the 30-tick rescan.
   - Existing test suites pass with no regressions.
2. **End-to-end live-preview benchmark:**
   - Run `livebench/bench.py` (3 repetitions, same 4 edit scenarios) on `k8s-5loc-furatena` against `furatena-author-preview-fast`, recording load averages per run.
   - Verify edited content appears in served HTML and background validation eventually matches a full `fura check`.

