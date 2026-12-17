# Presentation packs

Presentation packs are Furatena's versioned extension boundary for HTML presentation. They do
not change Content IR, graph identity, routes, visibility, search documents, PDF semantics, or
agent corpora. One site resolves exactly one complete layout, zero or one skin, and an ordered
list of sparse overrides.

## Site configuration

Use the site-global `presentation` block in `docs.yaml`:

```yaml
presentation:
  layout: product-layout
  skin: product-brand
  overrides:
    - accessibility-overrides
    - launch-campaign-overrides
  trusted_capabilities:
    - scripts
```

For Docs, the optional [presentation.variant](THEMING.md#select-a-color-variant) selects a color set for the active skin. The pack manifest stays at v1.

Override order is first-match-wins. Project `templates/` remains the highest-precedence sparse
compatibility override during the v1 migration window. A selected complete layout follows the
ordered override packs; framework templates remain the final fallback.

Presentation is site-global. A `delivery.mounts.<id>.theme` value that differs from the global
selection fails validation with a migration diagnostic. Publish mounts that require distinct
presentation as separate sites.

## Built-in complete layouts

Furatena ships two immutable complete layouts in the installed package:

- `docs` is the default. It is the full documentation experience used by the Furatena catalog,
  including rich navigation, search, API-reference, collection, portal, error, and empty states.
  New projects select the Vanilla palette. Older retired settings emit a warning and resolve to Vanilla without rewriting the project.
- `vanilla` is a restrained, neutral layout with the same eight semantic view kinds. It uses
  native links and GET search forms, one layout stylesheet, responsive system typography, visible
  focus states, reduced-motion handling, and print rules. Select it with
  `presentation: {layout: vanilla}`; no skin is implied by `theme.use` once a layout is explicit.

Both layouts render live, frozen, static, fragment, and PDF inputs without a project `theme/` or
`templates/` fixture. Their presentation choice does not change Content IR, visibility filtering,
search documents, catalog JSON, or agent text. Vanilla is the only bundled skin. Its CSS
requires no scripts, fonts or extra trust. An independent layout can omit the skin.

To customize a built-in, shadow only the files you own in project `templates/` or publish a sparse
override pack. Installed layout files are never copied into or rewritten inside the project, so a
Furatena upgrade cannot overwrite adopter-owned templates.

### Portable homepage presets

The [homepage guide](../content/furatena/docs/theming/homepages.md) covers
`site.home.layout`, collection membership and fallbacks. The built-in layouts
and newly scaffolded layouts share `partials/landing.html`. This partial reads
the resolved `landing` context on a home view. Override the partial to restyle
a family of sites or keep the include inside your own home template. Existing
complete packs retain ownership of their views. No new trust grant is required.

### Shared documentation shell

The packaged `docs` layout and the repository app use the same Kida shell and
primary navigation. A project can override just `templates/partials/docs_shell_nav.html`
to change the navigation while retaining the surrounding document. A project
that replaces the full shell can extend `layouts/fura_shell.html` and implement
its existing `head`, `scripts`, `shell`, and `content` blocks.

| Installed-site hook | Behavior |
| --- | --- |
| `#main`, `#page-root`, `route_link_attrs(href)` | Native anchors have real destinations. Boosted document links replace `#main`’s content with the next `#page-root`, update the document title and active navigation, and focus the persistent `#main`. `data-chirp-scroll` supports `auto`, `top`, `preserve`, and `anchor`. |
| `data-theme`, `data-style` | The appearance menu keeps the `fura-theme` and `fura-style` storage keys. The bare layout supports system, light, dark, and OLED. A script-capable skin can supply its own picker through `FuraDocsTheme`. |
| `#fura-toasts` | The persistent polite live region accepts out-of-band notifications. It retains five active `.fura-toast` elements and supports keyboard dismissal through `.fura-toast__close`. Themes and presentation packs share the same native toast behavior. |
| Theme CSS | The primary nav retains `.chirp-theme-shell__nav`, `.fura-navbar__brand`, and `.fura-navbar__links` for custom skins. The core stylesheet uses `--fura-text`, `--fura-bg`, and `--fura-accent` for text, background, and focus. |

## Repository-local packs

Repository-local packs live anywhere below `presentation/` and require no Python package:

```text
presentation/product-layout/
├── presentation-pack.json
├── shell.html
├── layouts/
└── views/
```

The selector is the manifest `id`, not a filesystem path. Discovery is deterministic across
repository-local manifests, Furatena's packaged manifests, `furatena.presentation_packs` entry
points, and legacy `furatena.themes` entry points. A duplicate `id` is an error even when the
duplicate pack is not selected.

Managed deployments require local packs and every declared file to remain within the active
site generation. Absolute paths, parent traversal, symlinks, undeclared files, and cross-root
selection fail before serving.

## Developer workflow

Create a repository-local pack beneath the active site's `presentation/` directory. The default
remains a skin for compatibility; use an explicit type when starting a complete layout or sparse
override:

```bash
fura theme init presentation/product-brand --id product-brand
fura theme init presentation/product-layout --type layout --id product-layout
fura theme init presentation/product-overrides --type override --id product-overrides
```

Every scaffold includes a valid v1 manifest, a repository-local README, and only the files its
pack type owns. Existing files are preserved unless `--force` is supplied. Layout scaffolds own
all eight view kinds plus the supporting error, search, author, develop, and marketing templates
needed by live and static routes. Skin scaffolds retain the legacy `tokens.css`, `styles.css`,
`directives.css`, `effects.css`, and `skin/*` seams while adding a manifest. Override scaffolds start with a stylesheet and inherit the active layout's views.
Add the override to the existing `presentation.overrides` list. Keep the site's
layout, skin and trusted capabilities. To take ownership of a view, first use
`fura theme inspect views/doc.html` to find the template for that layout.

If an older generated override reports that `layouts/base.html` is missing, check
whether you edited its `templates/views/doc.html`. For an untouched starter,
remove the `doc` mapping from the manifest and move that template outside
`templates/`. Keep any custom work and port it to the active layout's blocks.
Re-run `fura build --full` and open a guide to verify the change.

Run the developer loop from the app root:

```bash
fura theme check presentation/product-layout
fura theme preview presentation/product-layout
fura theme preview presentation/product-layout --check
fura theme conformance presentation/product-layout
fura theme conformance presentation/product-layout --check
```

`theme check` validates manifest compatibility, unsafe paths and symlinks, declared assets,
script trust, template reachability, named page seams, CSS-token ownership, and the layout print
contract. Diagnostics name the incompatible surface and a recovery action; `--json` uses the
standard command envelope and validation failures exit with status 2.

| Diagnostic | Affected contract | Recovery |
|---|---|---|
| `fura.presentation.site` | Selected site packs, brand or variant | Correct the named file or selection in `docs.yaml` and rerun `fura theme check`. |
| `fura.presentation.manifest` | Manifest schema, compatibility, assets, scripts, or trust | Correct `presentation-pack.json` using manifest v1. |
| `fura.presentation.unsafe_path` | Repository-local path safety | Replace symlinks or traversal with regular pack-owned files. |
| `fura.presentation.template_reachability` | Declared view template loading | Extend a reachable pack template and preserve `page_root`. |
| `fura.presentation.unsafe_html` | Template escaping | Escape output or use `safe(reason="...")` for a reviewed trusted producer. |
| `fura.presentation.token_ownership` | CSS token definition ownership | Define each pack-owned token once in the declared token file. |
| `fura.presentation.unused_tokens` | Declared token consumption | Consume the declared token from pack styles or remove it. |
| `fura.presentation.print` | Layout print/PDF behavior | Add a print media contract to a declared stylesheet. |
| `fura.presentation.reference_preview` | Fixture rendering | Run `theme check`, repair the reported surface, and rerun preview. |
| `fura.presentation.conformance` | Cross-surface checks | Inspect failed checks, repair the named surface, and rerun conformance. |
| `fura.presentation.generated_drift` | Generated preview/report bytes | Regenerate without `--check`, review, and commit the intended output. |

`theme preview` writes `.fura-preview/` under the pack by default. It renders full and fragment
HTML for every view kind, every available shipped content adapter, deep-navigation and empty-state
routes, plus search and error states from synthetic, public-safe fixtures. Markdown, HTML, MDX,
and MyST are dependency-free; install `furatena[formats]` to add the optional RST adapter. The
manifest reports both rendered and unavailable formats with the RST installation recovery. The
preview index frames the same server output at mobile, tablet, and desktop widths. Fixture content
covers long titles, deep navigation, empty states, code, directives, API reference, localization,
and distinct draft/private/protected/archived canaries without copying adopter content. Per-request
CSP nonces are replaced only in these offline reference artifacts so repeated generation is byte
stable; runtime responses retain real nonces.

`theme conformance` writes `.fura-conformance/conformance.json`. It exercises full/fragment HTML,
accessibility landmarks, search and navigation hooks, responsive and print contracts, public
static export, PDF generation, and normalized agent output equivalence against the packaged
vanilla layout. The static-export visibility audit must prove that every synthetic non-public
canary is absent. Generated outputs are updated without `--check`; CI should use `--check` to fail
on missing, changed, or unexpected files instead of maintaining snapshots by hand.

Repository-local packs need no Python installation. For organization-wide preinstallation, expose
the same pack root through `furatena.presentation_packs`; identity, version, compatibility, and
trust rules do not change. Upgrade the manifest runtime range deliberately, rerun all three
commands, and review generated drift before publishing a new pack version.

## Upgrading to Furatena 0.7

The bundled Docs, Vanilla and showcase packs support Furatena 0.7 and declare
a runtime upper bound of `<0.8.0`. A custom pack with a runtime upper bound of
`<0.7.0` will be rejected. Keep your existing site pinned while testing a copy.
In the copy, set the pack's upper bound to `<0.8.0`, retain the minimum version
you support, and run the checks above. Test a fresh build at the deployment base
path before updating the live site. The render-context API stays at version 1.

## Upgrading to Furatena 0.6

New sites use the Docs layout and Vanilla, the only bundled skin. A retired
skin selection emits a warning and falls back to Vanilla. Update that selection
to `vanilla` or omit the skin under `presentation` to use your own design with
Docs. Keep script permissions only for reviewed packs that require them.

A custom pack with a runtime upper bound of `<0.6.0` will be rejected. Keep
your existing site pinned while testing a copy. In the copy, set the pack's
upper bound to `<0.7.0`, retain the minimum version you support, and run the
checks above. Test a fresh export at the deployment base path before updating
the live site. The render-context API stays at version 1.

## Manifest v1

`presentation-pack.json` is validated by the shipped
`presentation-pack-v1.schema.json` schema. Schema version, pack semantic version, render-context
API version, and compatible Furatena runtime range are independent fields.

```json
{
  "schema_version": 1,
  "id": "product-layout",
  "version": "1.2.3",
  "type": "layout",
  "render_context_api_version": "1",
  "runtime": ">=0.1.0,<0.8.0",
  "templates": {
    "doc": "views/doc.html",
    "doc_list": "views/doc_list.html",
    "collection": "views/collection.html",
    "changelog": "views/changelog.html",
    "api_reference": "views/api_reference.html",
    "page": "views/page.html",
    "home": "views/home.html",
    "portal": "views/portal.html"
  },
  "assets": [],
  "capabilities": ["templates"],
  "requires_trust": [],
  "contract": {
    "render_modes": ["full", "fragment"],
    "slots": ["head", "scripts", "shell", "content"],
    "semantic_hooks": ["main", "page-root"],
    "component_api": "kida-templates@0.11"
  }
}
```

A `layout` must own every built-in `VIEW_KINDS` identity. Existing view lint then checks the
declared templates against the same typed contexts and required `page_root` block used by the
built-in layout. A `skin` cannot own views. An `override` is sparse and may declare any subset.

Skin assets use one declaration per role: `tokens`, `styles`, `directives`, `scripts`, `fonts`,
or `branding`. Scripts must declare both the `scripts` capability and `requires_trust: [scripts]`;
the site must separately grant `presentation.trusted_capabilities: [scripts]` after review.
Route and asset hooks follow the same explicit-trust rule.

### Mix features within one site

Furatena selects one layout for the site. Each page selects a view, and the view
chooses which controls to display. For example, Furatena’s own product pages and
guides share a header and search dialog. Guides also show reading tools. A blog
post can use the same search dialog without the guide controls.

Any layout can include the following framework templates. The templates and
scripts ship with Furatena. They work without a skin, the Docs template tree
or additional script trust.

| Feature | Include |
| --- | --- |
| Search dialog | `partials/search_modal.html` and `runtime/search.html`, with a button marked `data-fura-search` |
| Reader controls | `partials/reader_tools.html` alongside an article marked `data-reader-article` |
| Reader behavior | `runtime/reader.html` includes search, navigation, appearance, code copying, diagrams, tabs and print support |
| Shell behavior | `runtime/shell.html` handles mobile menus, version selection, copy actions and author updates |
| Tabs only | `partials/directive_tabs_runtime.html` |

For example, a Vanilla site can add reading tools to guides by placing this in
`templates/views/doc.html`. The home and page views keep their existing behavior.

```jinja
{% extends "layouts/base.html" %}
{% block outline %}{% include "partials/toc.html" %}{% end %}
{% block content %}
<div data-reader-article>{% include "partials/article.html" %}</div>
{% include "partials/reader_tools.html" %}
{% end %}
{% block body_after %}{% include "runtime/reader.html" %}{% end %}
```

Place runtimes once near the end of the body. For boosted navigation, include
the combined runtime in the persistent shell and let each view provide its own
markup inside `#page-root`. On full page loads, each view can select its own
runtime. Include the search runtime separately only when the reader runtime is
absent. The unmodified Vanilla layout still uses ordinary forms and links.

For custom search scopes, supply `partials/search_scopes.html`. Set
`data-search-all-scope` and `data-search-catalog-scope` on the `.search-scopes`
container to match the `data-search-scope` values of the two buttons. They default
to `All` and `Docs`. Additional scopes match the summary text of navigation groups
inside an element marked `data-search-groups`.

Use `data-reader-nav` and `data-reader-toc` to mark navigation that focus mode
can hide. Use `data-reader-time` for a reading time estimate. Custom layouts can
load the shared directive styles from `/docs-assets/components/reader-directives.css`
and `/docs-assets/components/docs-directives.css`. The default bundle includes both.

Skins can replace individual scripts at `/docs-theme/local/js/`. The live server
and static exporter use the same selection. Site overrides keep precedence.
Keep palette and typography changes in the skin.

### Animate a product demonstration

Include `runtime/motion.html` once in the view that owns the scene, before its
deferred setup script. Docs serves the packaged Plume 0.3 CSS and JavaScript
locally, including layouts and timelines. Static exports rewrite the base path
and fingerprint both files. The reader does not request the scene bundle by
default. Successful copies get a brief checkmark animation through reader CSS.

```html
<div data-plume-timeline="sample">
  <span data-plume-track="result">Ready</span>
  <button type="button" hidden>Replay</button>
</div>
{% include "runtime/motion.html" %}
<script src="/docs-presentation/demo/scripts/sample.js" defer nonce="{{ csp_nonce() }}"></script>
```

In the trusted override pack's `scripts/sample.js`, register once per document.
The timeline owns its roots, including new ones after fragment replacement.
Use the supplied signal to retire event listeners when a root leaves.

```js
if (window.PlumeMotion?.choreograph && !window.demoRegistered) {
  PlumeMotion.choreograph("sample", {
    duration: 240,
    tracks: [{target: "result", frames: [{opacity: .4}, {opacity: 1}]}],
    setup({root, signal, clock}) {
      const button = root.querySelector("button");
      clock.seek(1);
      button.addEventListener("click", () => { clock.seek(0); clock.play(); }, {signal});
      button.hidden = false;
    }
  });
  window.demoRegistered = true;
}
```

Keep controls disabled or hidden until setup and render a useful still frame in
HTML. Reduced motion skips playback. Direct seeking still works. Leave route
transitions to the host. See [Plume Motion](https://lbliii.github.io/plume/motion.html)
for more examples.

### Keep the Docs reader when changing skins

The `docs` layout provides the section tree, search, focus mode, page formats
and outline. On desktop the current section and the other sections share a
single scrolling sidebar. Small screens use a drawer with labeled sections.
These controls work with Vanilla, with a local skin, and with no skin selected.

To try your own palette, run `fura theme init presentation/product-brand --type skin`
from your site root. Set `presentation.skin` to `product-brand` and review the
generated scripts before adding `presentation.trusted_capabilities: [scripts]`.
Edit `--pack-accent` in `tokens.css`. Use `fura theme inspect` to see the selection
and `fura build` to preview it. To revert, select `skin: vanilla` and remove
unused trust grants. Keep scripts required by other reviewed packs.

### Use a custom site header with Docs

Select `layout: docs` and list your override in `presentation.overrides`. A template
override pack that provides `partials/docs_shell_nav.html` in its template root
also supplies the header on guide and search pages. Docs adds the section drawer,
focus mode, page formats, backlinks, compact outline and catalog explorer. Style
the header through `[data-reader-bar]`. Use `class="nav-search-trigger"` on the
search button and `data-fura-theme-switch` on a button with `role="switch"` and
`aria-checked="false"` for appearance. The shared controls require no pack scripts
or script trust. Keep script trust only for packs that declare their own scripts.

Omit `presentation.skin` and `theme.use` for an independent override. The exported
page then has no presentation skin or legacy theme-use attribute. The selected
layout and override still appear in the export manifest.

## Precedence and compatibility

Template resolution is first-match-wins:

1. Project `templates/` compatibility overrides.
2. `presentation.overrides` in configured order.
3. The selected skin's compatibility templates, when present.
4. Existing project `theme/` templates.
5. The complete `presentation.layout`.
6. A managed platform `theme/`, when separate from the site root.
7. Furatena templates and components.

`theme.use` remains a deprecated skin selector and public `furatena.themes` entry points are
adapted to presentation records during the compatibility window. `theme.id: furatena` and
`theme.id: chirp` remain compatibility aliases for the docs-core/default-layout bundle. Existing
project `theme/` and `templates/` directories continue to work. Migrate reusable packs to a v1
manifest and select them through `presentation.layout` / `presentation.skin`.

## Provenance and caching

Resolution produces one immutable, path-free record containing each layer's identity, version,
source kind, compatibility versions, capabilities, trust grants, and content digest. The digest
uses file contents and relative names, never mtimes or absolute paths. It participates in renderer
fingerprints and is copied into freeze and static deployment manifests plus HTML presentation meta
tags. It is intentionally absent from Content IR and agent-facing corpus payloads.

## Artwork

The optional `artwork` object in a v1 presentation manifest describes up
to 16 named images. Existing manifests need no changes. Older readers
with a strict v1 schema reject this field. Update the publisher before
adopting it. A pack named `studio` can include the following field.

```json
{
  "artwork": {
    "cover": {
      "purpose": "Opening illustration",
      "width": 1200,
      "height": 600,
      "crop": "Keep the subject centered and the left third clear for text.",
      "kind": "optional",
      "decorative": false,
      "fallback": "Show the heading on a solid background."
    }
  }
}
```

Use a lowercase hyphenated name. Supply both recommended dimensions
in pixels, from 1 to 4096. Choose `bundled` for fixed art such as an
animated SVG, `optional` for an image with a layout fallback, or
`required` for an image that must exist before publishing. Preparation
guidance is visible in `fura theme inspect --json` under `data.artwork`.
The manifest contains no upload paths or remote image sources.

Enable [Brand Kit](BRAND_AND_STANDARDS.md#images-and-button-colors)
to manage replacements. A site supplies the image under its qualified
name in the kit. The pack name prevents collisions between layers.

```yaml
artwork:
  studio.cover:
    src: assets/cover.webp
    alt: "A cross section of a leaf showing the veins."
```

Render the approved URL in the pack template. Keep the heading outside
the conditional so missing art still leaves a usable page.

```html
{% if fura_brand() and fura_brand().images.get("studio.cover") %}
  {% let cover = fura_brand().images["studio.cover"] %}
  <img src="{{ cover.src }}" alt="{{ cover.alt }}">
{% end %}
```

Use empty alt text for decorative uploads. Templates own placement, crops
and fallback rendering. Approval binds the slot descriptions and uploaded
bytes. Changes require a fresh review. The frozen kit copies the approved
images and replaces local filenames with content-addressed names.

## Edge-to-edge covers and reader controls

When a cover paints its own header, background and footer, add
`data-fura-full-bleed` to its wrapper directly inside the app layout’s
`#page-root`. The wrapper can follow a skip link or a navigation header.

```html
{% extends "layouts/docs_app.html" %}
{% block page_root_inner %}
<a class="skip-link" href="#page-content">Skip to main content</a>
<div data-fura-full-bleed>
  <header>Example</header>
  <div id="page-content">
    <h1>{{ node.title }}</h1>
    <section class="docs-content">{{ node | doc_body | boost_doc_links }}</section>
  </div>
</div>
{% end %}
```

The default application header already opts in. Swapping the page root removes
the inset override when the next view uses normal spacing. Keep interior spacing
on the cover. A marker inside an article has no effect on the shell.

Search opens outside the page root. Put the pack’s paired surface and text
colors on the body so the dialog can inherit them. Set `--bg`, `--card`,
`--ink`, `--quiet`, `--accent`, `--selection` and `--hair` together.
Check keyboard focus, selected results and links on both light and dark surfaces.

Use `.docs-content` around the rendered Markdown on product pages and covers.
Keep custom demos outside it. Docs supplies the language label, copy button,
horizontal scrolling and syntax colors even when the cover owns its navigation.
Use `--reader-code-bg` and `--reader-code-text` for a custom code palette.
Keep both in sync with the selected appearance. Put decorative borders on the
outer example and scope demo-specific `pre` and button rules to the demo.

### Check an exported theme

Install Playwright and Chromium in the site verification environment. After
staging the export, run the following from that environment.

```sh
python -m playwright install chromium
python -m furatena.catalog.theme_audit site/pages --base-path /example
```

For a separately hosted cover, add `--start docs/get-started/`. The check expects
a flush top edge, a reader guide at that path, and a searchable index with
multiple matches for `get`. App covers also fill the bottom edge. The catalog
reader can keep space below the article.

The checker serves the staged files offline at the supplied prefix, compares
screenshots before and after removing shell padding, and checks search, keyboard
selection, solid color pairs, focus mode and reader panels on mobile, tablet and
desktop. On the starting page and getting-started guide, it checks visible
code for clipped lines, toolbar overlap and low contrast. Review photography
and gradients separately.

See [Motion on reader and product pages](MOTION.md) for timing, scene recipes and verification.
