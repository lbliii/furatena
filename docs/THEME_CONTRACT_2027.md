# The Furatena theme contract

**2027 design and acceptance criteria**

The [current implementation](THEMING.md#start-from-the-docs-reader) includes the shared Docs reader, v1 variant files, the first component hooks, a same-release site review and the [pinned consumer checks](CI.md#migrated-readers). The Linux Firefox lane compares each active library with its pinned release. Multi-release compatibility and rollback rehearsals remain design goals. Use the linked implementation guide for supported configuration.

A team can recolor the reader in five minutes, publish an original design without forking Docs, and see exactly what an upgrade will change before shipping it. The same installed package must make all three possible.

**Make the installed Docs reader the reference.** Extract the reader from furatena.dev once. Give it a neutral Vanilla palette. Run furatena.dev as a consumer of that reader, with its own identity and artwork. If an article needs a fix on the official site, every Docs site gets the same fix by upgrading the publisher.

## The decision in one screen

| What the author wants | Smallest supported change | What stays fixed |
| --- | --- | --- |
| The official reader in black and white | Docs with Vanilla | All reading behavior and default dimensions |
| The same reader in product colors | Brand Kit or a named color variant | Type metrics, wrapping, controls, grid and behavior |
| A more compact reference manual | A skin with explicit typography or dimension choices | Content, landmarks, features, accessibility and navigation |
| An original masthead or product landing page | A declared slot or sparse override | The surrounding reader and unaffected views |
| A different information layout | A complete layout pack | Document identity, visibility, URLs, search and portable outputs |

No library-specific selectors in core. No implicit theme selection from a project name, URL or logo. No new script permission to change colors or sizes.

## Why this is necessary

In the original comparison at 1440 CSS pixels, the article measured about 690px on furatena.dev and 860px on Kida. Both used Docs. The official site supplied additional grid and header rules. Under system dark appearance the Actions surface could stay light while its text changed. A matching Markdown title could also appear below the header.

The [reader extraction draft](https://github.com/lbliii/furatena/pull/812) addresses those symptoms. This proposal defines how future changes will be judged. The starting numbers below are candidate acceptance targets, pending review of that draft.

The existing [pack contract](PRESENTATION_PACKS.md) already versions the manifest, pack, runtime range and render context. [Compatibility policy](COMPATIBILITY.md) protects documented fields. Two gaps matter most.

1. The [reference fixture builder](../src/furatena/catalog/presentation_tooling.py) starts skin and override previews on the standalone Vanilla layout. That can exercise a different reader from the one the site ships. The [layout audit](../scripts/ci_layout.py) checks official pages and expects official branding. Neither proves the installed Docs experience across adopters.
2. [Template resolution](../src/furatena/catalog/presentation_pack.py) selects a winner by name. [Stylesheet assembly](../src/furatena/catalog/theme.py) emits multiple assets. A later stylesheet, an unlayered selector or a locally redefined property can win in the browser. An asset list alone cannot explain the rendered result.

## 1. Give authors one clear starting point

Keep this existing configuration as the default for new sites.

```yaml
presentation:
  layout: docs
  skin: vanilla
```

The editor labels the separate `layout: vanilla` option **Minimal reader** and the `skin: vanilla` option **Vanilla palette**. Preserve both identifiers, their independent meanings and existing explicit selections. Docs without a skin must pass the same geometry and behavior checks. No migration silently adds a stylesheet to a branded site.

**Reader ownership.** Docs owns the responsive grid, breadcrumbs, title and description, metadata row, page actions, article type scale, tree, outline, focus mode, backlinks, previous and next links, search, code and copy controls, tables, cards, callouts, tabs, notices, empty and error views, and print defaults. A shared element follows the same rules on a guide, API page and collection. The site owns copy, destinations, logos, artwork and marketing layouts. Branded navigation fills a measured region. A wrapping header updates the sticky offset without an adopter-specific breakpoint.

**One source per decision.** Edit shared markup in [Plume sources](../app/site_templates/README.md). Regenerate and compare both template trees with `make plume-check`. Put reader CSS in the packaged bundle and behavior in the shared runtime. Keep the official site stylesheet limited to identity, approved extension points and site-only views. Test the installed wheel without access to the repository app. A clean build must never require Plume on an adopter's machine.

## 2. Make a color variant data

A **variant** is a named color set for one skin. A **mode** selects light, dark or OLED within that set. System is a preference that follows the OS. A variant is selected at build time. Switching appearance does not change the variant, the DOM or the layout.

This is the v1 input for the Docs reader. Each variant lives in a skin's declared data. To add an identity to Vanilla without copying it, the project can supply a variant file under its own presentation directory.

```yaml
presentation:
  layout: docs
  skin: vanilla
  variant: orchard
```

Save the file at `presentation/variants/orchard.json`

```json
{
  "schema_version": 1,
  "skin": "vanilla",
  "colors": {
    "light": { "canvas": "#ffffff", "ink": "#181818", "accent": "#385500" },
    "dark":  { "canvas": "#161616", "ink": "#f5f5f5", "accent": "#ccff38" }
  }
}
```

The filename is the ID. Reuse pack ID and path validation. IDs are unique within the selected skin. Reject duplicates, unknown fields, missing pairs, unsupported selections and arbitrary CSS. Accept opaque six-digit sRGB hex only. No imports, URLs, selectors, scripts, fonts or measurements. Missing selection preserves the existing site. Failure names the file, field and correction before export.

Vanilla uses white, near-black ink and black accents in light appearance. Dark uses #161616, #f5f5f5 and white. Underline prose links in every color set. Preserve semantic syntax, warnings and diffs with text or icons as additional cues. OLED starts with the dark pair and a black canvas. Validate it independently. Explicit modes override OS preferences before first paint and survive navigation.

### Resolve once and explain the result

Use one typed registry and resolver for the CLI, Brand Kit preview, installed HTML, static output and the light snapshot used by social cards. Map the existing [Brand Kit](BRAND_AND_STANDARDS.md) fields into the same roles. No second palette editor or project-specific theme parser.

1. Load layout defaults, selected skin, selected variant and an approved non-inheriting Brand Kit, in that order. The last explicit value wins. An inheriting kit leaves colors alone. Conflicts with a governed lock fail with both sources named.
2. Derive unspecified roles from the final values. Resolve on the shared shell so menus, dialogs and toast containers outside the article inherit the same colors. Keep the actual popover surface opaque.
3. Emit only the active site's values, an origin per role and a digest of the inputs and contract. Include that digest in fresh and incremental asset invalidation. Do not persist user appearance in a shared cache key.
4. Compare expected values with browser-computed styles. Legacy CSS can bypass the resolver. Report the winning rule and file when obtainable, or explicitly report an unknown source. Do not guess provenance.

| Role group | Public input or output | Contract |
| --- | --- | --- |
| Identity | `--bg`, `--ink`, `--accent` | Canvas, text, links and focus. Keep documented `--fura-*` aliases working in one direction. |
| Surfaces | `--paper`, `--card`, `--selection` | Menus, panels and interactive fills. Default paper to canvas, card to 3% ink over canvas and selection to 12% accent over canvas in sRGB. |
| Supporting text and edges | `--quiet`, `--hair` | Start at 76% and 22% ink over canvas. Use a stronger dedicated edge for essential control boundaries. |
| Type | `--interface`, `--book`, `--head`, `--mono`, `--heading-weight` | Skin-owned choices. Fallback fonts and long translations must reflow. |
| Structure | `--reader-width`, `--reader-gap`, `--reader-sidebar`, `--reader-outline` | Skin-owned dimensions with responsive defaults. The color editor cannot write them. |

Publish the registry with name, type, owner, scope, default, accepted modes, aliases, introduction, deprecation, replacement and required contrast pairs. Generate the schema, examples, CSS defaults, completion hints and token reference from it. Fail a cyclic alias or an unowned public role. Preserve the old CSS path for existing packs. Never reverse the cascade to make a test pass.

For generated controls use the higher-contrast of black and white on an accent fill. Validate supplied foregrounds as authored. Require 4.5 to 1 for reader text, including muted text and links, and 3 to 1 for essential boundaries and focus. Report the failing pair and nearest passing suggestion, with no automatic color changes. Decorative separators carry no information on their own.

## 3. Let teams own a design without owning the reader

Keep the existing layout, skin and ordered override pack types. Make **color**, **structure** and **custom layout** distinct conformance profiles. A color change has zero geometry budget. A structural change can establish its own reviewed geometry. A layout can replace the grid entirely. All profiles must preserve the platform's content, visibility and navigation obligations.

A site selects one layout and skin globally. It can mix a custom homepage with standard Docs articles through a sparse override. Assign the profile per view and region. A masthead exception can change its height, never suppress testing of the article below it. Compare article placement relative to the masthead edge. A font change is structural because it can alter wrapping.

**Public component boundary.** Publish a small list of named parts, slots, states and behaviors. Keep documented legacy hooks. Never require a theme author to target a nested class chain or depend on a sibling's position.

| Part | What a skin can change | Invariant |
| --- | --- | --- |
| Article header | Type, spacing, eyebrow and trailing metadata | One matching title above the summary. Keep the original fragment and distinct later headings. |
| Actions | Surface, border, row spacing and icon treatment | Reachable by keyboard, visible focus, bounded open menu, Escape returns focus, no clipping on short screens. |
| Backlinks | Link treatment and list spacing | Same link role as prose, visible focus, meaningful destinations and native links. |
| Catalog and outline | Column dimensions, indicators and typography | Active page, usable drawer, heading targets, history, restoration and focus mode. |
| Code and directives | Token colors, spacing and radius | Copy remains operable, first line visible, local scrolling and readable print. |

For each part record the stable hook, allowed inputs, Kida value types, escaping, fallback, state transitions, optional events and behavior after a fragment swap. The `data-fura-part="page-actions"` hook identifies the component. It confers no permission to replace runtime behavior. Start with header, actions and backlinks. Add another part only with a consumer and an executable fixture.

### What an author can depend on

The proposed public snapshot ships in the wheel as `reader-contract.json`. The inspector can print the same data offline. This example shows one entry in its `parts` map.

```json
{
  "page-actions": {
    "status": "stable",
    "profile": "docs",
    "hook": "data-fura-part",
    "children": ["page-actions-trigger", "page-actions-menu"],
    "roles": { "surface": "--paper", "label": "--ink", "focus": "--accent" },
    "states": ["closed", "open"],
    "fixture": "guide/actions"
  }
}
```

The map key is the hook value. A Docs skin can address `[data-fura-part="page-actions-menu"]` directly, even if a later version moves the popover. The trigger is a named button with an explicit target. Enter and Space open the menu. Escape closes it and restores focus. A page swap closes it, removes stale listeners and focuses the new main region. An article without actions omits both controls. The optional part accepts no raw markup or script callbacks from a palette.

Every entry is **experimental**, **stable** or **deprecated**. Experimental entries require explicit opt-in and never appear in the default starter. Promotion requires a reference example, a second consumer and a passing fixture across supported engines. A deprecated entry names its replacement and earliest removal. Carry existing documented hooks forward as stable. Everything else, including wrapper depth, generated filenames and internal utility classes, is private.

Retain project template precedence and first-match ordered override lookup. For new structured values resolve conflicts before emitting CSS. Keep existing stylesheets in their current order. New core styles use low-specificity layers with a documented order. An authored stylesheet can opt into a structural profile. Unrestricted CSS cannot claim to be a data-only color variant.

## 4. Make the review show what broke

Extend the existing `fura theme inspect`, `check`, `preview` and `conformance` commands. Proposed site-aware runs take the resolved site as input. Preserve existing pack-only invocations, outputs and exit semantics. For a standalone skin show the actual Docs reader by default in the new workflow. Keep Minimal as a separate control.

The review opens on the first broken component. Show **released**, **candidate** and **difference** with synchronized scroll, viewport, appearance, keyboard focus and open controls. Clicking a difference reveals the resolved role, winning declaration, measured effect and the smallest supported fix. Export a self-contained review with public fixtures and a machine-readable report. Give a clean run a short list of intentional changes.

Example failure, using the original symptom

```text
BLOCK   Actions / system dark / 390 × 740 / static subpath
Expected paper #161616. Computed #fffdf8.
The menu uses a fixed light surface while its labels follow dark mode.
Use the resolved paper role and check both appearance preferences.
```

Every finding carries the fixture, view, part, state, viewport, mode, host, expected and observed values, attribution, reproduction command and evidence paths. Store a content hash for the wheel, fixture, pack graph, registry, fonts, browser and baseline. Missing evidence is a distinct incomplete result. Never include private page contents or local absolute paths in public artifacts.

## 5. Prove upgrades, including failures

Compare **the same content** with the released and candidate wheels, then compare the candidate's Vanilla and branded readers with the same fonts. Do not use a changing production URL as a golden image. Separately compare the official reader with the packaged reader on an identical fixture, substituting only the branded region. Fixed geometry targets catch a defect shared by both builds. Paired fixtures catch a site-only fix missing from core.

| Lane | Scope | Stop condition |
| --- | --- | --- |
| Every change | Schema and compatibility diff, Plume regeneration, token graph, installed-wheel fixtures, light and system-dark article and API smoke | Stale generated output, unexplained value, missing hook, duplicate title or layout shift |
| Presentation changes | All component states, default and independent skins, no skin, custom layout, real subpath, full and fragment responses, live and frozen export | Broken interaction, contrast, overflow, lost anchor, visual change outside the declared region |
| Release candidate | Previous supported packs, official site and pinned library sources with autodoc, redirects, search, PDFs and agent outputs | Any missing adopter, unresolved regression, content or visibility difference, or failed rollback rehearsal |

**Geometry.** At default scale the initial Docs targets are 351px of article at 390px, 661px at 1024px, 640px at 1280px and 690px at 1440px. Allow one CSS pixel for rounding. Check both sides of each grid transition, 320px, short landscape and ultrawide. Under color changes compare article, rail, controls, line boxes and headings on identical inputs. Reject changed wrapping, horizontal document scroll or hidden controls. Exercise 200% text, long translations, RTL, missing fonts and reduced motion without requiring identical heights.

**Appearance and behavior.** Pin browser, fonts, scale and fixtures, wait for fonts and stable layout, disable incidental motion and capture computed styles plus component crops. Exercise light, dark, system following both OS states, forced opposite preference and OLED. Test hover, keyboard focus, open, selected, disabled, errors and empty states. Run Chromium, WebKit and Firefox against separate baselines. Flag unexplained image diffs for review. Never waive a failed semantic or accessibility check by accepting pixels.

**Mutation tests.** Reintroduce the old 860px column, a light menu in system dark, a hard-coded backlink, a dropped heading fragment and a site-only header rule one at a time. Each must fail with the correct part and state. A recolor, a declared wider skin and a custom landing page must pass. A skipped browser or missing source tree cannot count as coverage.

**Delivery invariants.** A palette change requires zero additional requests, scripts or fonts. A complete theme still preserves canonical URLs, visibility, search membership, heading targets, downloadable content and meaningful PDF structure. Compare normalized outputs and exercise restricted-content canaries. Perturb one token and prove a warm rebuild matches a clean build. Swap a page while the reader is in dark mode and confirm the next menu inherits the same values.

## 6. Ship one compatible change at a time

Keep manifest v1 closed. The proposed variant file has its own schema. The new site selector is optional. If pack metadata needs new fields, introduce a separately validated manifest revision with a v1 adapter. Do not overload the Kida component version or the render-context API. Publish a versioned snapshot of the reader registry with every wheel. Review its diff against the last supported public snapshot.

Honor the [existing support window](COMPATIBILITY.md#deprecation-and-communication). Keep deprecated aliases for at least two consecutive minor releases and 90 days. Removals require an eligible minor boundary before 1.0 and a major boundary afterwards. Removing a role, narrowing a type, changing a slot's meaning or silently changing a documented dimension requires an explicit compatibility decision. A defect correction back to the approved baseline carries a release note and before/after evidence.

| Order | Deliverable | Exit evidence |
| --- | --- | --- |
| 1 · Baseline | Extract the official reader, certify Vanilla and separate site artwork. | The installed reader and official fixture agree. Each original bug fails when deliberately restored. |
| 2 · Contract | Ship the typed registry, color variants, Brand Kit integration, named parts and origin trace. | A maintainer recolors a guide without CSS, diagnoses a broken menu from one report and changes width independently. |
| 3 · Adoption | Add the site-aware preview, cross-browser checks and a pinned consumer matrix. | A fresh build of each migrated guide passes without source-specific patches. A missing consumer blocks promotion. |
| 4 · Stability | Rehearse a compatible upgrade, a deprecation and rollback over two consecutive releases. | Prior supported packs work unchanged. An independent author ships a variant and a custom layout using the published contract alone. |

The release matrix starts with Chirp, Kida, Milo, Patitas, Pounce, Rosettes and Zoomies. Pin the repository revision, source tree, publisher lock, base path, build flags, profile and representative URLs for each. Report unavailable repositories explicitly. Use the same candidate wheel before publication. Keep CI independent of live network changes with reviewed public fixtures. Refresh real sources separately and record drift.

After approval, update publisher pins through reviewable dependency changes. Start with Kida and one Vanilla consumer, verify the deployed digest and exercise deep links, Actions and search before expanding. Roll back by restoring the previous pin and known-good static artifact together. No automated edit to library CSS, no automatic baseline acceptance and no production deployment from a design or preview.

**First implementation ticket.** Render one identically authored guide through the installed Docs reader and the official reader. Open Actions in system dark at 390px and 1440px. Compare title location, column bounds, link role, surface and focus return. Demonstrate failure by restoring the original light background. Make that check required before expanding the matrix.
