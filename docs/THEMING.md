# Furatena theming

Start with the [Docs reader](#start-from-the-docs-reader), [select a variant](#select-a-color-variant) and [review your site](#review-a-site-before-upgrading). The [2027 design](THEME_CONTRACT_2027.md) also describes longer-term release goals.

For visual controls, YAML kits, fonts and team locks, see [Brand kit and documentation standards](BRAND_AND_STANDARDS.md).

Furatena separates **data** (catalog graph), **views** (how nodes render), and **theme** (look-and-feel). There is no build step for production — in dev, edits reload automatically (see below).

For the built-in docs layout and the product site, edit the
[Plume sources](../app/site_templates/README.md) and run `sh app/site_templates/render.sh`.
Commit the regenerated templates alongside their sources. Run `make plume-check`
to check the project and packaged copies. Existing project overrides remain Kida
templates and need no compiler.

Reusable presentation extensions use the strict, versioned layout/skin/override contract in
[PRESENTATION_PACKS.md](PRESENTATION_PACKS.md). The `theme.id`, `theme.use`, `theme/`, and
`templates/` behaviors below remain the documented compatibility path.

**Views architecture:** see [VIEWS.md](VIEWS.md) for view kinds, resolution order,
folder layout, Kida composition rules, and how views differ from shell, partials,
and directives.

## Content directives

Furatena renders cards, callouts, tables, glossaries and tab sets with its own Kida
templates. Existing `chirp-theme-directive-*` classes remain available to skins.
A tab set shows all labeled panels in print and when JavaScript is disabled.
Interactive tabs support the arrow keys, Home and End. Groups with the same
`sync` option remember the selected position. Shell overrides that supply
their own runtime can include `partials/directive_tabs_runtime.html` to enable
these interactions.

## Dev reload

When you run `./app/run` or `fura serve`, the app watches your work and refreshes without a static export loop:

- **CSS** (vanilla skin + docs-core bundle) — browser hot-swap via Chirp dev reload (no full page flash).
- **HTML / Kida templates** — full browser refresh (template env is rebuilt on reload).
- **Markdown** — handled by the docs author pipeline (htmx partial swaps on the open page, not a full reload). See [Quick start](../README.md#quick-start).

Edit CSS or templates and save — you should see changes within a second or two without running `fura build`.

## Four tiers of customization

| Tier | What you change | Where | Effort |
|------|-----------------|-------|--------|
| **1. Tokens** | CSS variables (`--fura-accent`, fonts) | vanilla pack `tokens.css` (or override) | ~5 min |
| **2. Skin** | Layout spacing, hero, TOC, search chrome | Site overrides in `styles.css` | ~1 hour |
| **3. Templates** | Markup for views, partials, directives | See loader stack below | ~1 day |
| **4. Theme package** | Ship a reusable theme others can `use:` | `furatena.themes` entry point + optional overrides | days |

Tier 1–2 should cover most rebrands. If tier 3 is required for a visual change, the default theme may need improvement — not a fork of the whole app.

## Template loader stack

Kida resolves templates **first match wins**:

```
1. templates/              ← project overrides (sparse — only files you shadow)
2. theme/templates/        ← theme overrides of framework partials/directives
3. theme/                  ← shell, views (presentation surfaces)
4. catalog/_templates/     ← framework defaults (directives, partials, search)
```

Furatena supplies its own templates and CSS. Remove the old UI extra and move
custom component imports to your project's `templates/components/`. Theme
overrides now target `.fura-*` and `--fura-*`. Update saved theme preferences
and out-of-band notification targets to `fura-theme` and `#fura-toasts`.
Installing an unrelated package cannot change the shell or the export.

Configure paths in `docs.yaml`:

```yaml
theme:
  use: vanilla
  id: furatena
  templates: theme/templates   # optional shadow dir
  overrides:                   # optional per-path wins over pack
    tokens: theme/tokens.css
```

Registered packs: `fura theme list` — **docs-core** via `theme.id` (built-in: `furatena`), **skin** via `theme.use` (built-in: `vanilla`).

### Scaffold and verify presentation packs

```bash
fura theme init                         # writes APP_ROOT/theme-skin/
fura --app-root site theme init         # writes site/theme-skin/
fura theme init my-brand/               # relative to the selected app root
fura theme init /absolute/path/to/brand # absolute targets remain absolute
fura theme init presentation/layout --type layout --id product-layout
fura theme init presentation/patches --type override --id product-overrides
```

The default remains a skin and retains `tokens.css`, `styles.css`, `skin/*`, and the branding
README. Every scaffold now includes a valid `presentation-pack.json`; existing files are preserved
unless `--force` is supplied. Select the repository-local pack through `presentation.layout`,
`presentation.skin`, or `presentation.overrides` as shown in its generated README.

Validate and render the synthetic reference matrix before serving adopter content:

```bash
fura theme check presentation/layout
fura theme preview presentation/layout
fura theme conformance presentation/layout
```

Add `--check` to preview or conformance in CI to detect generated drift without writing. See
[PRESENTATION_PACKS.md](PRESENTATION_PACKS.md#developer-workflow) for the fixture coverage,
diagnostic contract, repository-local distribution, optional entry points, and upgrade workflow.

### Develop export previews

Machine-readable exports (`/catalog.json`, `/llms.txt`, …) stay canonical for agents. Human-readable previews live under **`/develop/`** and **`/develop/{id}/`** with truncated samples and download links to the raw URLs.

### What lives where

| Location | Role | Examples |
|----------|------|----------|
| `templates/` | Project overrides | `partials/head_meta.html`, `views/doc.html` |
| `theme/templates/` | Theme overrides of framework | `directives/child_cards.html`, `partials/docs_sidebar.html` |
| `theme/` | App shell, views, branding | `shell.html`, `views/doc.html`, `assets/branding/` |
| `src/furatena/themes/vanilla/skin/` | Vanilla palette | `tokens.css`, `styles.css`, `directives.css` |
| `src/furatena/catalog/browser_assets/` | Shared Furatena runtime | `js/`, `css/` |
| `src/furatena/themes/furatena/` | Base presentation | `assets/css/style.css`, icons |
| `theme/views/` | Registered view templates | `doc.html`, `home.html`, `collection.html` |
| `templates/views/` | Project view overrides | `views/doc.html` (sparse) |
| `catalog/_templates/` | Framework plumbing (do not edit in apps) | `directives/*`, `partials/*`, `search.html` |

**Override one file without forking:** drop `templates/partials/docs_sidebar.html` in your project, or `theme/templates/partials/docs_sidebar.html` in your theme pack.

## Error pages

HTML errors share one framework template (`catalog/_templates/error.html`) rendered through the app shell. Handlers cover **404**, **403**, **405**, **413**, and **500** with status-specific copy, recovery links, and hypermedia recovery on missing pages.

| Status | Search panel | Extra context |
|--------|--------------|---------------|
| **404** | Yes — path-derived query + live `/errors/suggest` fragment | Keyword “Did you mean?” + semantic “Related pages” |
| **403** | No | Access denied message |
| **405** | No | Allowed HTTP methods from the `Allow` header |
| **413** | No | Payload limit message |
| **500** | No | Generic server error |

### Hypermedia recovery (404)

On a missing page the template:

1. Derives a search query from the URL path (e.g. `/docs/reference/routing/` → “reference routing”).
2. Prefills an htmx search input that swaps `#error-suggest-panel` via **`GET /errors/suggest?q=`**.
3. Splits hybrid results into **keyword** and **semantic-only** groups (TF-IDF chunk retrieval).
4. On boosted navigation, swaps `#page-root` and OOB-updates head meta via `partials/error_meta_oob.html`.

### Override the error page

Shadow the template like any other framework partial:

```
theme/templates/error.html          ← wins over catalog/_templates/error.html
theme/templates/partials/error_suggest_panel.html
templates/error.html                ← project-level override (highest priority)
```

The default template exposes an **`{% block error_content %}`** hook. Copy `error.html` into your shadow dir and edit that block, or replace the whole file — keep `layouts/docs_app.html` if you want the site nav and boost contract.

Registered in `fura check` via `Template("error.html")`; shadow files are picked up automatically when `theme.templates` is configured in `docs.yaml`.

## Views vs shell

See [VIEWS.md](VIEWS.md) for the full guide. Summary:

| Concept | File | Purpose |
|---------|------|---------|
| **Document frame** | `catalog/_templates/layouts/fura_shell.html` | Native HTML shell — doctype, htmx, `#main` blocks |
| **Shell** | `theme/shell.html` | Fura app shell — effects bootstrap, theme CSS, search modal |
| **View** | `theme/views/*.html` | Full `#page-root` page for a catalog node |
| **View kind** | front matter `layout:` / `kind:` | Author label that selects a view via `docs.yaml` |

View resolution (`ViewRegistry`):

1. Front matter `view:` or legacy `template:`
2. Home URL → `views/home.html`
3. `docs.yaml` `overrides:` per slug
4. View kind (`node.layout`) → `views.*` map (e.g. `collection`, `doc_list`)
5. Section-root heuristic (`doc` + children → `doc_list`)

## CSS stack

Linked stylesheets (in order):

1. `/docs-assets/theme.{hash}.css` — bundled docs-core (`theme.id: chirp`)
2. `/docs-theme/generated/theme-preset.css` — measure + font stacks from `docs.yaml`
3. `/docs-theme/tokens/tokens.css` — skin pack brand variables (vanilla)
4. `/docs-theme/local/styles.css` — skin overrides (`@layer docs.overrides`)
5. `/docs-theme/local/directives.css` — directive skin for Furatena markup (`@layer docs.directives`)

Author mode bundles CSS on first serve (cached in `.docs-cache/`). Freeze copies hashed assets to `frozen/assets/` and writes `renderer.fingerprint` beside the catalog export.

## Default motion

The Vanilla starter uses [shared motion](MOTION.md#default-theme) for its
home introduction, navigation, reading surfaces and interactive components.
No configuration or Plume script is required. To adjust the rhythm in a
site stylesheet, override the properties on the root.

```css
@media screen and (prefers-reduced-motion: no-preference) {
  body.fura-root {
    --fura-motion-intro: 240ms;
    --fura-motion-step: 32ms;
  }
}
```

The introduction lasts 280 ms per element by default, with a 40 ms gap
between starts. Use `--fura-motion-respond` for feedback and dismissal,
`--fura-motion-surface` for a panel opening, `--fura-motion-read` for
an article change and `--fura-motion-settle` for the easing curve.
Keep focus and selected states legible with all durations set to zero.

## Effect presets

Visual effects from the legacy Bengal bundle (glow, elevation, neumorphic shadows) are **opt-in**
via `docs.yaml` — not stripped by default overrides anymore.

```yaml
theme:
  use: vanilla              # furatena.themes entry point (built-in vanilla skin)
  id: furatena                 # packaged docs-core bundle selector
  templates: theme/templates
  overrides:                # optional — paths relative to app root
    tokens: theme/tokens.css
  effects:
    code: flat      # flat | subtle | glow
    cards: flat     # flat | elevated
    hero: wash      # wash | minimal
  measure:
    prose: 80ch
    reading: 76ch
    docs: 80ch
    container: 90rem
  fonts:
    sans: Inter
    display: Inter
```

These set `data-fura-effects-*` on `<html>` at boot and emit `/docs-theme/generated/theme-preset.css`
for reading width + font stacks. Brand colors stay in `theme/tokens.css`.

| Preset | What it does |
|--------|----------------|
| `code: flat` | Current flat docs code blocks (default) |
| `code: subtle` | `--elevation-card` on code wrappers |
| `code: glow` | Bengal `code-border-glow` animation on `pre` |
| `cards: elevated` | Card/tab/dropdown elevation + hover lift |
| `hero: wash` | Hero gradient + accent rail (default) |
| `hero: minimal` | No wash or rail — metadata pill only |

To try glow locally, set `theme.effects.code: glow` in `app/docs.yaml` and hard-refresh.

Packaged bundle module status: [`BUNDLE_INVENTORY.md`](../src/furatena/themes/furatena/assets/css/BUNDLE_INVENTORY.md).

## Token map (Tier 1)

| Concern | Variables |
|---------|-----------|
| Brand | `--fura-accent`, `--fura-accent-secondary`, `--fura-on-accent` |
| Surfaces | `--fura-bg`, `--fura-surface`, `--fura-border` |
| Hero wash | `--color-primary`, `--color-primary-light` (structure in `styles.css`) |
| Code | `--color-bg-code`, `--fura-code-bg` |
| Measure | `--fura-prose-max-width`, `--fura-docs-reading-measure`, `--fura-container-max` |
| Effects | `--fura-effect-code-*`, `--fura-effect-card-*` (set by presets) |

Edit `theme/tokens.css` only — never `:root` without a theme selector (breaks dark mode).

## Directive skin contract

Furatena ships shared scripts and component styles in `catalog/browser_assets/`.
[Choose features per view](PRESENTATION_PACKS.md#mix-features-within-one-site) to use
the reader, search or tabs with any layout. Vanilla uses the same static search script
when local search is enabled on an export. Its live pages use ordinary links and forms.

Skin scripts and `theme.overrides.js` can replace individual files at
`/docs-theme/local/js/`. A directory containing just `fura-nav.js` replaces navigation
and inherits the other files. Prefer the enhancement registry for additional behavior
so future fixes to the built-in module still apply. Docs provides the compact outline. The official site owns its navigation script.

```
Patitas handler → Furatena Kida template → Furatena component styles → skin overrides
```

| Layer | Owns |
|-------|------|
| Handlers | Parse directive options, pick template |
| Kida templates | Escaped labels, trusted child content and `chirp-theme-directive-*` hooks |
| `browser_assets/css/docs-directives.css` | Shared directive layout, controls and spacing |
| Skin `directives.css` | Optional visual changes such as callout colors |
| Packaged theme | Tokens, typography, code.css, TOC chrome |

Code fences and code-tabs panels are wrapped server-side via `directives/code_block.html` (copy button markup is in HTML; JS only handles clicks).

## Docs reader

The Furatena site uses a centered reading column, a section tree and a page outline.
On smaller screens, **Browse** opens the tree and **On this page** opens the outline.
When the catalog has multiple sections, select the sidebar card or **Sections** to
open **All sections**. The card names the current section above its tree. The landing
page appears as **Overview** unless it already has a named link in the tree. On standalone pages the card shows the site name.
Type to filter sections and pages in the current tree, including collapsed branches.
Use the arrow keys to move between matches, Enter to follow a link and Escape to
close the panel. Use catalog search to find pages across spaces.

With a persistent sidebar, **Focus mode** hides navigation until you choose
**Show navigation**. A narrow window temporarily restores navigation and hides
the Focus control. **Page formats**
loads Markdown on demand and offers browser printing. **Backlinks** uses the
catalog's incoming links and the links already visible in the article. **Agent view**
opens the page in Markdown or the documentation index. Studio appears only when
the page supplies author controls.

The grid icon opens **Your spaces**. When the browser supplies the referring
documentation page from this site, **Continue reading** returns to its path.
The reader stores no browsing history. The moon and sun switch changes the
color mode. Furatena follows the system preference until a reader chooses
light or dark. The site uses Gilded artwork. Site authors can choose
[Engraved artwork for a page](../app/site_templates/README.md#gilded-and-engraved)
or preview their own colors and fonts in [Brand Kit](BRAND_AND_STANDARDS.md).

Open **Catalog explorer** from **Your spaces** to follow links between sections.
Select a section to explore its pages, or search by page title or path. **Backlinks**
opens the explorer at the current page. **Connections** shows incoming and outgoing
links. **Node** shows the hierarchy and source details. **JSON** shows the page
record from `catalog.json`. **Agent view → AI passages** loads the exact indexed
text for that node from `semantic.json`. The explorer requests each file only
when needed and discards the session when closed.

## Runtime enhancements

Page chrome inside `#page-root` is ephemeral — it swaps on boosted navigation.

**Single lifecycle:**

```
htmx:afterSettle → refreshReader() → FuraDocs.enhance.refresh(#page-root)
```

Cold load: `docs-enhance.js` bootstraps the same `refresh()` after defer scripts load.

Furatena registers these modules in `catalog/browser_assets/js/docs-enhance.js`.

| Module | Role | Scope |
|--------|------|-------|
| `body-surface` | Mirror `#page-root` surface → body classes | document |
| `code-copy` | Clipboard clicks on `[data-fura-copy-code]` | document (once) |
| `page-actions` | Copy URL / LLM text and AI share actions (`page actions`) |
| `reader` | Section filter, focus mode, page connections and Markdown preview | `#page-root` |
| `toc` | Scroll-spy + active section (`fura-toc.js`) | `#page-root` |
| `docs-nav` | Sidebar disclosure (`fura-nav.js`) | `#page-root` |

Add a module with `FuraDocs.enhance.register(name, { enhance, cleanup })`.

The Docs compatibility template `partials/docs_runtime_scripts.html` composes
`runtime/reader.html` and `runtime/shell.html`. The reader includes `runtime/search.html`.
Each runtime refreshes its controls after a page swap.

## Directive coverage

All registered Patitas directives follow the directive skin contract:

| Directive(s) | Template | Theme hook |
|--------------|----------|------------|
| note, tip, warning, … | `callout.html` | `chirp-theme-directive-admonition--*` |
| cards / card | `card_grid.html`, `card_link.html` | `chirp-theme-directive-cards`, `chirp-theme-directive-card` |
| child-cards | `child_cards.html` | `chirp-theme-directive-cards--children` |
| tab-set / code-tabs | `tabs.html` | `chirp-theme-directive-tabs` (+ Alpine sync via `furaDocsTabSet`) |
| dropdown | `accordion.html` | `chirp-theme-directive-dropdown` |
| steps / step | `steps.html`, `step.html` | `chirp-theme-directive-steps` |
| since / deprecated / changed | `version_callout.html` | `version-directive`, `chirp-theme-directive-version` |
| related | `related.html` | `chirp-theme-directive-related` |
| list-table | `table.html` | `chirp-theme-directive-table` |
| glossary | `glossary.html` | `chirp-theme-directive-glossary` |
| youtube / gist | `youtube.html`, `gist.html` | `chirp-theme-directive-embed--*` |
| figure | `figure.html` | `chirp-theme-directive-figure` |
| literalinclude | `literalinclude.html` | `chirp-theme-directive-figure--code` |
| Fenced code | `code_block.html` | `code-block-wrapper`, `[data-fura-copy-code]` |

## Directive manifest

`catalog/directives/manifest.py` is the machine-readable registry (`DIRECTIVE_MANIFEST`). It drives:

- `fura check` validation (template files, theme hooks, registry alignment)
- THEMING.md coverage table (keep in sync when adding directives)

When adding a directive: register the handler in `registry.py`, add a manifest entry, Kida template, and directive CSS hook in `src/furatena/catalog/browser_assets/css/docs-directives.css`.

Inline glossary terms use the `{gterm}`\`Term\` role (see `catalog/roles/glossary_term.py`).

## Compose views

Multi-node surfaces (Chirp term: **collection**):

```yaml
# front matter — view kind (alias: kind)
layout: collection
collection: get-started
```

```yaml
# data/collections.yaml
get-started:
  nodes: [docs/get-started, docs/get-started/installation, ...]
```

The collection view stitches member pages inline from the live catalog.

## Commands

```bash
./app/run                    # author mode: live index
FURA_MODE=preview ./app/run  # built catalog only (prod-like)
fura serve                   # live index
fura serve --preview         # built catalog only
fura build                   # static site + catalog + assets + renderer.fingerprint
fura check                       # shell contract + theme HTML contract (CI)
```

## Serve modes

| Mode | When | Startup | Edits |
|------|------|---------|-------|
| **Author** | Default | ~4–6s on this site | Full live index + watcher |
| **Preview** | `FURA_MODE=preview` or `--preview` | ~2–3s on this site | None (prod-like; `debug=False`) |

The mode never depends on what is on disk. Preview serves exactly what the last
`fura build` wrote.

Local `./run` sets `CHIRP_SKIP_CONTRACT_CHECKS=1` so first request is fast; contract checks run in CI via `fura check`.

## Browser caches and releases

The live server and static exporter build the same inventory from the theme’s
public asset mounts. A local reference such as `styles.css?v=5da1ce8c1efa`
changes when its file or a dependency changes. This includes CSS imports and
`url()` references, literal local module imports and `new URL()` paths,
manifest icons, and mounted HTML assets including responsive image candidates.
For example, replacing a font changes its URL and those of the stylesheets
that load it. Unrelated assets keep their URLs. Pinned vendor files and
content-named CSS already have stable version keys. Use explicit versions for
external assets and URLs assembled at runtime by custom code.

Live responses allow a year of immutable caching for matching versions and
revalidate unversioned or mismatched files. HTML defaults to private
revalidation, with existing route policies and brief private preloads
preserved. Authenticated review previews retain private, no-store responses.

The release identifier covers presentation inputs, templates, the browser
runtime and mounted assets. It is independent of routine article updates.
The shared shell embeds it in `<meta name="furatena:release">`. Live HTML
also sends `X-Furatena-Release`. Both publishing modes expose the current ID
at `/docs-assets/release.json` under the site base path.

- Local exports refresh their cached freeze when the presentation changes,
  even during an incremental export. Explicit `--frozen` and `FURA_FROZEN_DIR`
  inputs stay pinned. Rebuild those snapshots before publishing changes.
- Publish HTML, assets and the marker together. Include the query string in
  CDN cache keys. On static hosts where you control headers, revalidate HTML,
  use `Cache-Control: no-store` for the marker and revalidate mutable names.
  Static hosts control their own HTTP caching policies.
- Open tabs with the shared shell runtime check on return, history restoration,
  reconnection and every five minutes while visible. Static pages also check
  on load. A partial page navigation across releases opens a fresh document.
  Automatic refresh is limited to once per minute per tab during rollout.
- Editors and busy pages get a prompt. Save your draft before refreshing.
  Custom editors can set `data-fura-dirty="true"` on a mounted element until
  their changes are saved. The updater never submits a form or saves a draft.
- Reload tabs opened before this upgrade once to start checking. JavaScript-free
  layouts and custom shells without the shared runtime get versioned asset
  references on the next page load.

## Start from the Docs reader

The default reader uses the same article grid, title, breadcrumbs, actions,
outline, navigation and back links as furatena.dev. The Vanilla skin supplies
a grayscale palette. The official site adds its own colors, artwork, site
navigation and marketing pages.

```yaml
presentation:
  layout: docs
  skin: vanilla
```

Use this combination for the full reader. The separate `layout: vanilla`
is the minimal, script-free layout for sites that opt out of the Docs shell.

### Select a color variant

Keep geometry and fonts in the skin. A named variant only supplies colors.
Save the following as `presentation/variants/orchard.json` relative to `docs.yaml`.

```json
{
  "schema_version": 1,
  "skin": "vanilla",
  "colors": {
    "light": { "canvas": "#ffffff", "ink": "#181818", "accent": "#385500" },
    "dark": { "canvas": "#161616", "ink": "#f5f5f5", "accent": "#ccff38" }
  }
}
```

Select it in `docs.yaml`.

```yaml
presentation:
  layout: docs
  skin: vanilla
  variant: orchard
```

The filename without the extension is the ID. Start with a lowercase letter and
use lowercase letters, digits and single hyphens between words, up to 96 characters.
A skin may provide `variants/<id>.json` under its own pack root. A duplicate
between those locations fails validation. Match the selected skin exactly.
The [closed schema](../src/furatena/catalog/schemas/reader-variant-v1.schema.json)
accepts opaque six-digit sRGB hex pairs. Text and accent need 4.5 to 1 contrast
against their background. The OLED variant uses dark ink and accent on black.
The existing preset carries the colors without another browser request.

The variant supplies the Docs palette after skin defaults. An approved Brand Kit
with `inherit_theme: false` owns the final palette, including its dark background
in OLED. A locked accent must agree with the variant. An inheriting kit keeps the
variant. Local CSS can still override individual components. Verify the actual
result with the site comparison below.

### Review a site before upgrading

Run these from a directory containing `docs.yaml`. Use `--app-root` before
`theme` to select another root. A directory with `presentation-pack.json` keeps
the existing pack-only behavior.

```sh
fura theme check
fura theme inspect --json
fura theme preview
fura theme conformance
fura theme conformance --check
```

The first two commands resolve the presentation without a browser. Inspection
includes the [reader contract](../src/furatena/catalog/schemas/reader-contract.json)
and the selected variant's effective colors and source. Install Playwright and
its Chromium runtime in the publisher environment for site previews and conformance.

Open `.fura-preview/index.html` for a side-by-side comparison. The conformance
command writes the same review and `conformance.json` under `.fura-conformance`.
Each report compares a synthetic guide in packaged Docs and the selected site
on the same installed release. It captures the Actions menu at phone, tablet and
desktop widths in system light, system dark and explicit OLED. It uses the site's
templates, CSS and Brand Kit with site scripts and external requests disabled.
Review screenshots for branded assets before sharing. The fixture omits the
site's article corpus. Keep reports outside the pack directories.

Unexpected geometry in Docs with Vanilla or no skin fails the review.
An independent skin can change the grid and type scale. Both profiles check
the title and its fragment, keyboard dismissal, horizontal overflow, menu
bounds, surface and backlink colors. A missing browser or missing component
is an error. Run `--check` with the same browser, platform and fonts to compare
with an existing report without rewriting it. Every measurement and CSS digest must match.
To account for antialiasing along rounded focus outlines, at most 64 pixels
per screenshot can differ by up to 48 levels per channel. Modifying the saved
evidence itself invalidates its digest.

### Customize the reader structure

Use the stable `data-fura-part` values `article-header`, `article-title`,
`page-actions`, `page-actions-trigger`, `page-actions-menu` and `backlinks`.
Target each hook directly. Wrapper depth and the order of siblings are internal.

A custom skin can also set `--bg`, `--ink` and `--accent` on
`body.fura-root[data-fura-presentation]`. Use `light-dark()` for each pair.
The reader derives its borders, muted text and menu surface from that palette.
Set `--paper` to change the Actions surface independently.

For a different reading measure, set any of these CSS properties on the same
element. A skin can change the grid without replacing the templates.

| Property | Default |
| --- | --- |
| `--reader-width` | The smaller of 1160px and 86% of the page, or 90% at 1100px and below |
| `--reader-gap` | 3vw bounded by 22px and 52px, or 18px below 64rem |
| `--reader-sidebar` | 208px from 80rem, 230px from 64rem to 80rem, then a drawer |
| `--reader-outline` | 176px from 80rem, then inline tools |

The Docs catalog layout moves a matching leading Markdown heading into the
article header and keeps its original fragment ID. When overriding the
article body, use `{{ (catalog_body ?? (node | doc_body)) | boost_doc_links }}`
to avoid repeating that heading. An override of the header itself can use
`catalog_title_anchor` when present. Distinct headings stay in the body.

## Carry a brand into the reader

The [theme showcase](https://lbliii.github.io/furatena/themes/) links to four working
examples. The Docs layout displays reading tools on articles and API
pages automatically. [Add the same controls to an individual view](../content/furatena/docs/theming/views-overrides.md#add-reading-tools-to-guides)
in Vanilla or a custom layout. The site name and favicon do not select the reader.

A project without navigation gets its own name, search and an appearance switch.
Set `site.name` and `site.mark` in `docs.yaml` to control the identity. A missing
name falls back to Documentation and an absent mark uses the first letter. Define
`site.navigation` for a custom menu. The stock destinations are the portal and search.
The previous starter links and sample metrics require explicit configuration.

For a bespoke design, share `partials/docs_shell_nav.html` across views and use
`partials/site_footer.html` for optional links. The official site's product menu,
home and search suggestions live in its own `app/templates/`. Other sites can provide
`partials/search_shortcuts.html` for relevant destinations. Keep the catalog layout
and place type and color tokens in the pack stylesheet. The shared reader uses
`--bg`, `--ink`, `--accent`, `--head` and `--heading-weight`. Test a deep link, a
search result, a narrow screen and a subpath export before publishing.

Set palette values on `body.fura-root[data-fura-presentation]` so the search
dialog, which sits outside the page root, receives the same colors. The reader
uses `--card` for overlays, `--selection` for inline code and row hover,
and `--gold` for active indicators. Brand Kit supplies those roles from
the approved colors.

### Syntax highlighting

Label each fenced code block with its language, such as `yaml` or `python`.
Furatena uses Rosettes to highlight supported languages. Plain text stays
uncolored. The Docs and Vanilla layouts automatically adapt token colors to
the active foreground and accent, including when readers switch modes.
YAML keys, strings and numbers have separate colors.

A theme can override individual roles on the reader or a single block.
Unspecified roles keep their automatic colors. Use `--reader-literal` to set
strings and numbers together, or set each separately as below.

```css
body.fura-root[data-fura-presentation] {
  --reader-code-bg: var(--bg);
  --reader-code-text: var(--ink);
  --reader-keyword: var(--accent);
  --reader-attribute: light-dark(#154fa0, #a4caff);
  --reader-string: light-dark(#923343, #ffb0af);
  --reader-number: light-dark(#663572, #e6bcef);
  --reader-comment: var(--quiet);
}
```

Check contrast against the code background in both modes and with the
system preference selected. The flat code effect disables the animated
shadow on product pages as well as articles.

The default shell uses local assets and system fonts. It no longer preconnects
to Google Fonts or adds Google font origins to the site's content security
policy. If your mark needs an uncommon glyph, bundle the font in your pack and
declare it with `@font-face`. Sites that use a remote font service must provide
their own stylesheet and allow the required origins in their host policy.

## Missing pages on a static host

Keep the exported `404.html` at the root of your deployment directory. Configure
your host to serve it for a missing URL with HTTP status 404, preserving the URL.
GitHub Pages uses this filename automatically. Avoid redirecting to the home page.

Furatena renders the active error template and prefixes the assets and recovery
links for the configured base path. With search enabled, the built-in layouts
search from the last meaningful segment of the missing URL. A fragment
that matches an indexed heading can take readers directly to that section.
Query parameters are ignored. Search runs in the browser against the public
index. Readers can edit the terms, read excerpts, show more matches or follow
ordinary recovery links without JavaScript.

**Connected pages** shows links to and from the top result and its parent or
child pages. The export embeds compact connections between eligible public
pages in the 404 document. A page must also appear in the public search index
to display. The browser never needs to fetch the full catalog for recovery.
If there are no connections, the results use the whole page.

[Brand kit system pages](BRAND_AND_STANDARDS.md#brand-system-pages) can add
other host files beside `404.html`. These pages carry a noindex directive
and stay out of the sitemap. Map each file at the host while retaining the
appropriate response status and headers. Exporting these files leaves sign-in,
access checks, archival policy and offline caching unchanged. The offline
page and its assets require an existing delivery mechanism to work offline.

Check a missing nested URL in light and dark mode. Follow the Home link with
JavaScript off and confirm it returns to the project root.


## Studio visual editor

The Plume source for `views/author_studio.html` supplies the editing area, toolbar and `#studio-insert` dialog. The visual editor loads on demand in author mode. The editor uses the active theme’s prose, display and monospace families. Its buttons, selected state, dialog and callouts use Studio control sizes, surface, accent, selection and border tokens. Native dialog focus, disabled controls, validation alerts, loading feedback and the Markdown fallback are part of this interface.

The browser module `fura-components.js` receives the callout names from the directive manifest, published image choices, selected text and an optional existing block. It returns an edited block only on explicit confirmation. The authoring guide describes the supported fields and defaults. Unsupported variants keep their source. Extend the parser, component reader and Markdown writer together and cover opening, editing, saving and rendering through the reader.

The ProseMirror runtime ships in the Python package. Ordinary sites need no JavaScript build. To refresh the vendored engine, use `npm ci --ignore-scripts` followed by `npm run bundle` in `scripts/studio-vendor`. Review the lockfile and generated `fura-prosemirror.js`, including the license notices. The editor loads only from the site.
