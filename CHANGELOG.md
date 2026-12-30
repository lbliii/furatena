# Changelog

All notable changes to Furatena are documented here. The project follows
[Semantic Versioning](https://semver.org/) and assembles release notes from
reviewed files in `changelog.d/`.

<!-- towncrier release notes start -->

## [0.10.2] — 2026-12-30

### Added

- Theme authors can preview public homepage and reader changes locally and review phone and desktop differences in both color schemes before merging. ([#378](https://github.com/lbliii/furatena/issues/378))

### Fixed

- The docs reader offers Run for standalone examples, keeps app fragments editable, and includes working Python examples in the Markdown and return value guides. ([#928](https://github.com/lbliii/furatena/issues/928))
- Search now prioritizes dedicated guides for queries such as “install” and “quick start” and distinguishes short terms like “pip” from incidental matches in “pipeline”.

  Search results give the title its own line and group the section, parent path and excerpt below it. Quick suggestions show up to two lines of context and keep the preview icon in a separate tap target.

  Quick search and full search put the native section menu beside the query. Choosing a section searches that section as you type and keeps the selection when you open all results. ([#1005](https://github.com/lbliii/furatena/issues/1005))
- Studio now shows keyboard focus when opening Releases, and reader and Studio styles use shared theme defaults consistently. ([#1006](https://github.com/lbliii/furatena/issues/1006))


## [0.10.1] — 2026-12-30

### Fixed

- Quick search now shows one section picker with match counts, keeping more results visible above the phone keyboard across Docs themes. Mobile search keeps the query editable when filters appear. Reader menus, topic filters, recovery links and API request controls are easier to tap. ([#1002](https://github.com/lbliii/furatena/issues/1002))


## [0.10.0] — 2026-12-29

### Added

- Studio Releases can share a password-protected full-site preview on a separate host. The link follows the reviewed commit and expires when the head changes or the review closes. ([#380](https://github.com/lbliii/furatena/issues/380))
- Maintainers can check guide destinations, browser search, public citations and reviewed Python examples on their own site before publishing with `fura evals --questions`. ([#987](https://github.com/lbliii/furatena/issues/987))
- The default starter now teaches guide editing, search, bookmark checks and publishing with copyable Markdown examples. ([#990](https://github.com/lbliii/furatena/issues/990))

### Changed

- The roadmap now prioritizes checking existing guides and comparing reader outcomes before asking teams to migrate. ([#123](https://github.com/lbliii/furatena/issues/123))
- Publishers can deploy an approved GitHub review from Studio to a configured managed reader, check the live answer and restore the previous site.
  Studio autosaves private drafts and keeps Review on one line for both new and existing pages.
  Studio writers can open web links from Preview and Split in a new tab and follow heading links within the preview without losing their place in the draft.
  Studio Preview gives the guide the full reading column on phones and moves Live preview into Page options.
  Contributors can check Studio toolbar labels and sizing on each file save. Local preflight now verifies layout and private autosave in Chromium. ([#380](https://github.com/lbliii/furatena/issues/380))
- Offline reader checks now compare the seven live Furatena 0.9.1 sites with their previous 0.9.0 deployments. ([#980](https://github.com/lbliii/furatena/issues/980))
- New starters check a sample guide before uploading to GitHub Pages. Update `questions.json` when replacing the guide. ([#990](https://github.com/lbliii/furatena/issues/990))

### Fixed

- Studio shows new page paths, finds private drafts by title or path, opens Split with live preview and separates file updates from publication confirmation. On phones, Studio shows “Private draft saved” after autosave succeeds and a Retry autosave button if it fails. ([#380](https://github.com/lbliii/furatena/issues/380))
- Managed Railway readers now keep serving requests during content publication and rollback, and retain the previous site if the replacement reader fails to start. ([#452](https://github.com/lbliii/furatena/issues/452))
- Public pages using the built-in Furatena theme load a smaller stylesheet while Studio retains its dashboard and editing controls. ([#627](https://github.com/lbliii/furatena/issues/627))
- Guide checks reject duplicate heading IDs and hidden destinations, and explain when the static output directory is missing. ([#988](https://github.com/lbliii/furatena/issues/988))
- The guided preview pins its Git revision and includes a local version report for starter feedback. Static builds now work on Windows. Studio keeps private edits recoverable after interrupted saves and fits the formatting controls on narrow phones. ([#990](https://github.com/lbliii/furatena/issues/990))


## [0.9.1] — 2026-12-27

### Changed

- Public readers can opt into HTTP MCP tools that cite a passage from the requested edition and recheck the page before returning its Markdown.
  Editors can see opt-in search totals, claim frequently shared questions and check the answer in the original edition before resolving them. ([#361](https://github.com/lbliii/furatena/issues/361))
- Studio publishers can submit related pages to one private GitHub review and check that every approved page reached the live site. After verification, each title opens its published page. Studio distinguishes local edits, review requests and live changes. ([#380](https://github.com/lbliii/furatena/issues/380))
- Offline reader checks now compare the seven deployed Furatena 0.9.0 sites with their previous 0.8.6 releases. ([#974](https://github.com/lbliii/furatena/issues/974))
- The On this page outline now follows nested headings with one continuous line and marks your current section with a diamond, including in the compact menu. ([#977](https://github.com/lbliii/furatena/issues/977))

### Fixed

- Code examples now keep the reader’s colors and syntax highlighting when expanded, with aligned controls and full-width editing on phones. Focus mode now appears only in layouts with a persistent sidebar. Touch controls keep a compact highlight and a larger tap area. Search, the API explorer, collection headings and reference examples now follow the reader’s spacing and active colors. ([#978](https://github.com/lbliii/furatena/issues/978))


## [0.9.0] — 2026-12-27

### Added

- Studio lets writers edit a single Markdown section and recover interrupted work privately, with a comparison when the file has changed.
  Writers can reorder navigation, move Markdown pages and manage old addresses from the Pages list in Studio.
  Compact icon controls keep the editor on one row and let writers expand a section to the full page in one step.
  Publishers can compare page content, search snippets and AI exports in Studio before making a saved page public or returning it to draft.
  Studio now fits the editor, preview and page list to the available panel, including narrow desktop panes and landscape phones.
  Studio autosaves private drafts and resumes a matching draft when you return. Applying changes to a file, submitting for review and publishing remain explicit.
  Writers can edit prose in place, format a selection, start a page from its title, reorder sidebar links with undo, move addresses with redirects and review pending changes in one panel.
  Quick search can run page and Studio actions with `>` and jump to headings in a document or draft with `#`.
  Preview search results in place, jump to a matching section and revisit pages from this tab directly in quick search.
  Search shows cited passages and lets readers share unanswered questions with authors. Studio supports comments and suggested edits on shared drafts. Interactive examples remember the reader’s language and offer a quicker path through the API sandbox.
  Readers can bookmark sections, resume reading from quick search and find examples by tab label. Studio supports visual tables, block reordering and explicit public image import. Publishers can preview a group of pages together, review link and freshness warnings, apply the release to source and restore the previous files. ([#380](https://github.com/lbliii/furatena/issues/380))
- Added persona-organized verification skills (`.cursor/skills/verify-furatena/` with Codex symlink), a deterministic `make verify-visual` static export diff harness, `docs/PRODUCT.md`, `docs/DESIGN.md`, an expanded `SECURITY.md` threat model, and a 60-day CI/flakiness baseline in `docs/maintenance/BASELINE.md`. ([#937](https://github.com/lbliii/furatena/issues/937))
- Studio shows which GitHub reviews apply to the saved revision and can verify its published reader page and Markdown after approval and merge. ([#953](https://github.com/lbliii/furatena/issues/953))
- Studio now opens formatted prose from Pages and the reader, with visual controls for callouts, code tabs, images, lists, links and code blocks. ([#956](https://github.com/lbliii/furatena/issues/956))

### Changed

- Repeated public catalog, graph, search, structure and full-text requests reuse responses until the local catalog changes.
  Navigation waits for pointer intent before preloading links. Readiness checks spend less time scanning large documentation trees.
  Search uses indexed text for snippets and reuses semantic scoring calculations so new queries return faster. ([#335](https://github.com/lbliii/furatena/issues/335))
- Previews backed entirely by remote shards now serve versioned guides and catalog entries using the verified publication’s lifecycle and report readiness without a local freeze once their remote indexes are loaded. ([#361](https://github.com/lbliii/furatena/issues/361))
- Authors can open Studio from a page, find and create Markdown drafts in Pages, and preview unsaved edits before saving or submitting for review.

  The reader sidebar uses compact rows, keeps short navigation titles in static builds and remembers the scroll position when you open a neighboring page.
  Readers can press Enter immediately to open the first search match, jump to a heading with `# `, and dismiss compact search without losing their place.
  Readers can copy the page link directly and open one page actions menu beside the outline on narrow screens.
  Guides, reference pages and search use compact controls and smaller headings. The page menu gathers formats, backlinks, agent tools and reading details.
  Studio shares the reader’s typography, compact navigation and touch targets. Editing a paragraph replaces the reading controls with a single writing toolbar.
  Search keeps filters as you type. The workflow tray, site settings and health checks share the reader’s compact controls.
  The reader keeps expanded groups, Focus mode and reading position within a tab. Studio carries a paragraph selection through editing and preview, and reopens a matching draft in the last editing mode.
  Icon hints follow hover and keyboard focus. Copy failures offer a retry, and Cmd/Ctrl+Z can undo a focused sidebar move. ([#380](https://github.com/lbliii/furatena/issues/380))
- Release checks now catch low-contrast or obscured code examples on library homepages and documentation pages before publication. ([#936](https://github.com/lbliii/furatena/issues/936))
- The stack guide points readers from the archived Chirp UI to Plume, and the b-stack pilot no longer mounts chirp-ui. ([#939](https://github.com/lbliii/furatena/issues/939))
- Corrected the Admin/operator and Agent consumer verify-persona instructions and added scripts/verify/persona_checks.py to rerun their deterministic checks. ([#941](https://github.com/lbliii/furatena/issues/941))
- Release checks now recognize the Pounce and Zoomies documentation built with Furatena 0.8.6 and compare it with the last successful 0.8.4 deployments. ([#946](https://github.com/lbliii/furatena/issues/946))
- Offline library checks now compare the deployed Furatena 0.8.6 documentation with each library’s last successful release. ([#948](https://github.com/lbliii/furatena/issues/948))

### Fixed

- Library rollout checks now use the deployed publisher’s heading sizes and wait for the selected Rosettes engraving to load before checking its animation. ([#966](https://github.com/lbliii/furatena/issues/966))
- Desktop outlines stay aligned with the header when bookmarks appear, including on wide screens.
- Scoped remote search results now include a publication fingerprint that HTTP and MCP clients can pass back to retrieve the cited edition or get a missing result if it has changed or become unavailable. ([#361](https://github.com/lbliii/furatena/issues/361))
- Content checks now recognize links to generated Python packages and modules while still reporting nonexistent, private and excluded targets. ([#786](https://github.com/lbliii/furatena/issues/786))
- Capped the "Linked from" list to five same-locale pages with a "+N more" disclosure (inline and grouped up to 50 pages, loaded on demand above that), showed the current page in breadcrumbs with a localized Home link, kept table identifiers from breaking mid-word, moved desktop top-nav links that do not fit into the Documentation menu instead of truncating or hiding them, shortened Python module labels in the sidebar without JavaScript, and translated the remaining reader labels. ([#867](https://github.com/lbliii/furatena/issues/867))
- docs.yaml errors now name the file, key, and line, and unknown top-level keys fail with a suggestion instead of being ignored. ([#942](https://github.com/lbliii/furatena/issues/942))
- Library release checks can recover from temporary GitHub download failures by reading the same publisher file at its deployed commit through the Contents API. ([#949](https://github.com/lbliii/furatena/issues/949))
- Railway previews now wait for the initial build to finish and reuse the deployment started by the settings change, avoiding duplicate builds and late cancellation reports. ([#950](https://github.com/lbliii/furatena/issues/950))
- The final PR check now rejects results from an outdated draft state, target branch or commit, even when every planned job passed. ([#951](https://github.com/lbliii/furatena/issues/951))
- Desktop CLI screenshot checks now wait for the page title to settle so temporary layout shifts do not trigger false failures. ([#954](https://github.com/lbliii/furatena/issues/954))

### Security

- Author previews now hide restricted page titles and links from readers outside the permitted team in navigation, search menus, error pages and backlink lists. ([#867](https://github.com/lbliii/furatena/issues/867))


## [0.8.6] — 2026-12-24

### Added

- Maintainers can now review desktop and phone visual regressions across the seven library sites with `make ci-library-visuals` and the Reader upgrades workflow. ([#936](https://github.com/lbliii/furatena/issues/936))

### Fixed

- Vanilla code samples now use the active theme’s text color for readable examples in light and dark modes. ([#936](https://github.com/lbliii/furatena/issues/936))


## [0.8.5] — 2026-12-20

### Added

- New public GitHub Pages projects automatically check agent readiness after deployment. The index links to explicit Markdown downloads for dotted page names and pages named `index`. ([#916](https://github.com/lbliii/furatena/issues/916))
- Learn how to test documentation search, compare results from eight libraries and run a browser check before each release. ([#922](https://github.com/lbliii/furatena/issues/922))
- Use `fura contracts` to check imports and verify the results of reviewed Python examples in Markdown guides before you publish them. ([#924](https://github.com/lbliii/furatena/issues/924))

### Changed

- Large documentation sites index pages faster by batching common Markdown tags during HTML filtering and accelerating wrapped descriptions and simple tag lists in YAML front matter. ([#919](https://github.com/lbliii/furatena/issues/919))
- Documentation maintainers can catch broken links and missing search metadata before the Pages export goes live. ([#923](https://github.com/lbliii/furatena/issues/923))
- Patitas 0.7.2 speeds up Markdown parsing and AST serialization. Catalog checks also skip a second decode when a saved syntax tree round-trips unchanged. ([#925](https://github.com/lbliii/furatena/issues/925))
- Markdown catalogs build faster by sharing text extraction between page search and section excerpts and reusing code block wrappers.
  Large Markdown catalogs use less memory by keeping one parsed document per page and generating AST JSON on demand during export. ([#926](https://github.com/lbliii/furatena/issues/926))
- The GitHub Pages guide now shows how to check that a published heading appears in the search index for the correct version. ([#927](https://github.com/lbliii/furatena/issues/927))
- Explore documentation with faster section switching, searchable Python and CLI references, runnable code examples, and a compact API client with highlighted JSON, request drafts and optional gateway-managed OAuth. ([#928](https://github.com/lbliii/furatena/issues/928))
- Full builds prepare size-limited batches of AST sidecars while parsing Markdown, reducing the work left for frozen catalog writers.
  Large catalogs validate faster against the bundled DCP v3 schema and still receive the standard JSON Schema diagnostics for invalid records. ([#929](https://github.com/lbliii/furatena/issues/929))
- Documentation titles and summaries now distinguish project setup, live preview, static builds and deployment. Sidebars and search homepage shortcuts now use `nav_title` when provided, while search results keep the full page title. ([#930](https://github.com/lbliii/furatena/issues/930))
- Large documentation builds parse Markdown faster with Patitas 0.7.3 and reuse shared pages, links and JSON encoding when freezing a single mount.
  Section indexes now show one leading heading when the authored title differs from the navigation label, preserving the original heading link. ([#931](https://github.com/lbliii/furatena/issues/931))
- The static export API links to a deployment walkthrough, and the content profiles guide shows how to identify required sections from the CLI. ([#932](https://github.com/lbliii/furatena/issues/932))
- The deployment guide shows how a renamed chapter reaches a generated llms.txt index and how to verify the exported file. ([#933](https://github.com/lbliii/furatena/issues/933))
- Existing GitHub Pages documentation links now open the matching page on furatena.dev, while the full static site remains under test in CI. ([#934](https://github.com/lbliii/furatena/issues/934))

### Fixed

- The homepage Markdown now pairs each before and after search ranking with the same label and result readers see on the site. ([#920](https://github.com/lbliii/furatena/issues/920))
- Library upgrade PRs now refresh the publisher lock when a Furatena release raises a dependency minimum. Extra pin changes still require review. ([#921](https://github.com/lbliii/furatena/issues/921))


## [0.8.4] — 2026-12-20

### Added

- Homepage browser checks now report split words, stranded punctuation, clipped titles and shrinking columns on wide screens before publication. ([#908](https://github.com/lbliii/furatena/issues/908))
- Public documentation sites can check agent readiness after deployment. Daily reports flag regressions across Plume and the seven library sites. ([#913](https://github.com/lbliii/furatena/issues/913))

### Changed

- The MDX migration guide shows how to preview a conversion and identify custom components that need manual review. ([#912](https://github.com/lbliii/furatena/issues/912))
- Sites with Related blocks now parse Markdown once during indexing. Patitas 0.7.1 reuses unchanged blocks during isolated prose edits, and editing an unrelated page no longer rescans every header when a section shadows a page. ([#914](https://github.com/lbliii/furatena/issues/914))
- Explore eight recorded searches on the Furatena homepage, compare the first results and try the same questions on the live library sites. ([#915](https://github.com/lbliii/furatena/issues/915))
- The deployment guide now shows how to follow an llms.txt mount link to a published guide with a runnable example. ([#917](https://github.com/lbliii/furatena/issues/917))

### Fixed

- Live search suggestions now open a matching page title at the introduction, show its description, and omit duplicate section labels. Explicit section links keep their destinations. ([#910](https://github.com/lbliii/furatena/issues/910))


## [0.8.3] — 2026-12-20

### Changed

- Follow one Markdown edit from a starter guide to the published page, search results, downloadable Markdown and a direct section link. ([#894](https://github.com/lbliii/furatena/issues/894))
- Release checks now compare each library guide built with Furatena 0.8.2 against its last successful deployment on the previous publisher. ([#900](https://github.com/lbliii/furatena/issues/900))
- The agent guide shows how to distinguish a missed source from a correct empty result in a retrieval report. ([#909](https://github.com/lbliii/furatena/issues/909))

### Fixed

- Live library checks now verify “Linked from” on an entry page with incoming links in the deployed catalog, including sites whose docs index has none. ([#901](https://github.com/lbliii/furatena/issues/901))
- The documentation index uses the same short task names as the section menu so the labels fit on narrow phones. ([#902](https://github.com/lbliii/furatena/issues/902))
- The full browser suite now has 20 minutes to finish before a documentation deployment times out. ([#903](https://github.com/lbliii/furatena/issues/903))
- Static search now favors guides that answer a reader’s question, and readers can no longer open stale results while a new search loads. ([#904](https://github.com/lbliii/furatena/issues/904))
- Agents can read the complete homepage in Markdown, reach guide content sooner and discover every public page on the static mirror. ([#905](https://github.com/lbliii/furatena/issues/905))
- Search favors titles beginning with the word you typed. On phones, long API names wrap at separators and matching section labels appear only once. ([#906](https://github.com/lbliii/furatena/issues/906))
- The live readiness check now measures sitemap coverage on furatena.dev and verifies that both sites use the same sample pages. ([#907](https://github.com/lbliii/furatena/issues/907))


## [0.8.2] — 2026-12-20

### Fixed

- Command option tables now wrap on narrow screens in ordinary documentation pages as well as API references. ([#898](https://github.com/lbliii/furatena/issues/898))
- The theme audit opens the mobile reader menu before testing Page formats, links and Agent view. It checks that Escape returns focus to the menu button. ([#899](https://github.com/lbliii/furatena/issues/899))


## [0.8.1] — 2026-12-20

### Added

- Large frozen catalogs compress native AST sidecars and defer building their document trees until needed while retaining support for plain JSON. ([#882](https://github.com/lbliii/furatena/issues/882))

### Changed

- Furatena now requires Kida 0.16.1, Chirp 0.15.3, Pounce 0.11.2 and Patitas 0.7.0 or later within the supported ranges. Development installs use Plume 0.4 from PyPI.

- Hugo imports now repair verified section links across translations and report each change in dry runs. Single-heading pages retain explicit IDs. ([#882](https://github.com/lbliii/furatena/issues/882))
- Unchanged local exports verify published bytes in place and reuse verified social previews, while changed pages and images still undergo validation before publication. ([#883](https://github.com/lbliii/furatena/issues/883))
- Incremental builds share document fingerprints across formats, reuse intact social images and prepare changed responses once. On macOS, staging uses isolated filesystem clones where supported. ([#885](https://github.com/lbliii/furatena/issues/885))
- Hugo imports now honor common file exclusions and page cascades, preserve product documentation shortcodes and images, and resolve Markdown reference links. Imported search pages no longer collide with built-in search. Markdown downloads retain working reference links under a base path. Optionally pass saved source sitemaps with `--hugo-sitemap` to keep links to separately generated pages on the original host. Generated section and search labels display spaces in place of underscores. Static export refuses incomplete or failed catalog loads and preserves the last successful publication. The search homepage prioritizes top-level topics over equally weighted subsections and retains a specific documentation title. ([#886](https://github.com/lbliii/furatena/issues/886))
- Incremental publication reuses the verified local search index across languages. Large sites verify output files in parallel and sanitize page content during loading, while pinned builds still project search for the selected destination. ([#888](https://github.com/lbliii/furatena/issues/888))
- Frozen previews resolve links from the published catalog without rescanning live sources. Incremental builds verify large collections of assets and cached files in bounded parallel batches. ([#889](https://github.com/lbliii/furatena/issues/889))
- Multilingual builds reuse the initial translation scan and write large catalog arrays one record at a time to reduce peak memory. ([#890](https://github.com/lbliii/furatena/issues/890))
- Local incremental builds now reuse verified page and search records when only one Markdown body changes, with full rebuilds for structural edits.
  Successive local paragraph edits can reuse one verified staging directory in .docs-cache, and static builds skip unused semantic scoring vectors. ([#891](https://github.com/lbliii/furatena/issues/891))
- Local documentation builds reuse unchanged catalog pages and verified asset requirements after paragraph edits. Publication rechecks the source and frozen content before replacing a working site. ([#893](https://github.com/lbliii/furatena/issues/893))
- Local paragraph edits now reuse verified images and page assets and publish large catalogs without decoding the entire document. On supported Mac filesystems, builds clone the staging directory in one operation. ([#895](https://github.com/lbliii/furatena/issues/895))
- The agent guide now shows how to repeat a retrieval check. Equivalent GitHub Pages articles identify furatena.dev as their preferred search URL. ([#896](https://github.com/lbliii/furatena/issues/896))

### Fixed

- Library and starter upgrades now install the dependencies required by configuration migrations before preparing a rollout.

- New sites include working guides, labeled mobile controls, portable sharing and search suggestions from the current catalog. Pages load a smaller shared stylesheet and fetch specialized styles as needed. Large navigation menus keep usable links and offer Retry if the full menu fails to load. Static builds flag local-only publishing URLs.

  Static search ranks results in a dedicated worker when available. Large directories, backlinks and reference tables have filters and readable phone layouts. Hugo imports resolve localized examples, translations, redirects and Kubernetes feature gates. Dry runs identify unresolved links from the current source and distinguish links that still depend on the original host.

  Large static catalogs now load compressed titles first and retrieve headings and excerpts on demand. Full search and the public search.json API remain available. Hugo imports carry over referenced diagrams, glossary links, localized homepages and reader controls. The migration report identifies static widget replacements and accepts a prior Hugo build to verify source-hosted routes.

  Hugo migration now resolves relative links, protects code examples, removes hidden translator notes and accepts a reviewed replacement map for missing destinations. Localized catalogs report their own structure. Incremental exports refresh translated search data and fallback pages when the source changes. Bulk JSON uses compact UTF-8, frozen mount aliases share storage where supported, and preview limits retained response bytes while detecting same-size replacements. ([#785](https://github.com/lbliii/furatena/issues/785))
- The first incremental build after a full export now reuses unchanged pages, repairs damaged HTML and Markdown, and reports the total published page count separately from the number rendered. ([#882](https://github.com/lbliii/furatena/issues/882))
- Hugo imports report unresolved sections before building, verify moved sections across translations, and preserve links and figures in translated HTML. The Kubernetes example includes reviewed destinations for renamed and retired sections. ([#884](https://github.com/lbliii/furatena/issues/884))
- Parallel builds prevent multiple pages from writing the same frozen file. An explicit section index takes precedence over its sibling article with a warning. Ambiguous sources and unavailable mounts fail before incremental builds can mark an old catalog as fresh. ([#889](https://github.com/lbliii/furatena/issues/889))
- Malformed or nested tabs no longer interrupt an entire catalog build or move content under the wrong label. Disabled panels stay hidden when a group falls back to plain content. Markdown rendering errors identify the source file even when processing pages in parallel. ([#890](https://github.com/lbliii/furatena/issues/890))
- Markdown downloads preserve literal links and reference definitions in examples containing shorter code fences. ([#891](https://github.com/lbliii/furatena/issues/891))
- Code examples retain literal double brackets, including shell tests. Incremental exports also refresh downloads when the renderer changes. ([#892](https://github.com/lbliii/furatena/issues/892))
- Incremental builds refresh shared navigation when a page changes title or leaves the public site, preventing stale links to newly hidden pages. ([#893](https://github.com/lbliii/furatena/issues/893))
- Static search and missing-page suggestions now count repeated body mentions once per term, so boilerplate across API methods no longer buries a matching heading. ([#895](https://github.com/lbliii/furatena/issues/895))


## [0.8.0] — 2026-12-19

### Added

- Added Hugo documentation site importer (`fura migrate --hugo`) with reusable Markdown/JSON migration dry-run reports and fixed five i18n export gaps (`_locale` double-indexing, symlinked `content_root`, dropped static fallback routes, per-locale `catalog.json`/`search.json`/`llms.txt` sidecars, and BCP-47 RTL subtag detection). ([#867](https://github.com/lbliii/furatena/issues/867))
- Add versioned configuration migrations to `fura migrate --config`, starting with moving `mounts.yaml` inline into `docs.yaml`, and have library rollout upgrades and library-site checks apply them to each library automatically. ([#870](https://github.com/lbliii/furatena/issues/870))
- Added an opt-in Furatena Verify plugin for Codex and Claude Code to check documentation content and optional agent contracts. ([#874](https://github.com/lbliii/furatena/issues/874))

### Changed

- Derive header and sidebar navigation from the content tree with optional `catalog.sections` overrides (rename, reorder, hide, external links), and accept `mounts:` inline in `docs.yaml` with a default `content/` mount. ([#854](https://github.com/lbliii/furatena/issues/854))
- Group `fura --help` subcommands by category, make generated OG images, `/develop/` catalog pages, and PDF export opt-in extras in `docs.yaml` (off by default in the `minimal` starter), and remove misleading fix instructions from informational `fura check` findings. ([#855](https://github.com/lbliii/furatena/issues/855))
- Added a declarative per-page optional asset registry and deterministic ``docs-assets/page-manifest.json`` manifest. Optional runtime scripts and vendor assets (including ``fura-mermaid.js``, ``mermaid.min.js``, ``reference-cli.js``, and ``reference-python.js``) are now included only on pages that use them and exported only when at least one page requires them. ([#857](https://github.com/lbliii/furatena/issues/857))
- Replaced the hidden ``CatalogRegistry.read_snapshot()`` context manager and ``_CatalogReadSnapshotMiddleware`` with an explicit, immutable ``CatalogSnapshot`` built by ``build_catalog_snapshot()``. Live reload atomically swaps published snapshots so in-flight requests and parallel builds finish on their starting generation without locks. Removed 9 import-cycle edges from the acyclic contract ignore list (#843). ([#858](https://github.com/lbliii/furatena/issues/858))
- Replaced the manual multi-step release instructions with one automated release train (`make release VERSION=x.y.z` and `make release-publish`), derived `furatena.__version__` from `pyproject.toml`, and added post-publish PyPI install verification on Python 3.14t. ([#859](https://github.com/lbliii/furatena/issues/859))
- Consolidated CI workflows into `pages.yml` using a shared `.github/actions/setup-python-uv` composite action, enforced PR-scoped concurrency cancellation across all pull-request workflows, and added a dry-run-by-default stale branch pruning script. ([#860](https://github.com/lbliii/furatena/issues/860))
- Move author-mode content validation off the live-preview render path, recheck only edited pages and their backlinks, defer startup validation until the server listens, rescan only changed files, and detect new files on the next watcher sweep so edits appear in under a second. ([#867](https://github.com/lbliii/furatena/issues/867))
- Widen presentation pack runtime bounds automatically: the release step moves the bounds of every bundled pack to include the version being released, and a new configuration migration lets each library upgrade widen its own pack bounds, so releases no longer need manual bound edits. The release preparation check now reads the package version in a fresh interpreter, so it no longer stops on a stale version. ([#872](https://github.com/lbliii/furatena/issues/872))

### Removed

- Remove separate `mounts.yaml` files and `mounts: <path>` indirection in favor of inline `mounts:` in `docs.yaml`, and remove hand-written `site.navigation` blocks from starter configs. ([#854](https://github.com/lbliii/furatena/issues/854))

### Fixed

- Let the static artifact audit accept pages without preview-image tags, so the documented GitHub Pages verification passes for the default starter, which leaves generated OG images off. ([#855](https://github.com/lbliii/furatena/issues/855))
- Skipped older library snapshots in the Firefox reader checks only when their presentation-pack runtime bounds exclude the Furatena version under test, and recorded each skip in the job log, job summary and reader reports. ([#860](https://github.com/lbliii/furatena/issues/860))
- Stop `fura serve --no-autodoc` from leaving `FURA_AUTODOC=0` in the process environment, which disabled Python autodoc for docs apps built later in the same process. ([#869](https://github.com/lbliii/furatena/issues/869))
- Release preparation now updates and validates the published support-policy release line alongside the package version. ([#876](https://github.com/lbliii/furatena/issues/876))
- Run private-image managed-content conformance against the same migrated starter refs as pull-request image checks. ([#877](https://github.com/lbliii/furatena/issues/877))
- Release preflight now checks every shipped presentation pack, and a read-only CI rehearsal exercises the next minor release before an actual release is prepared. ([#878](https://github.com/lbliii/furatena/issues/878))
- Keep build-tool metadata out of qualified Python distribution bundles so verification records exactly the tested wheel and source archive. ([#880](https://github.com/lbliii/furatena/issues/880))
- Wait for the authored API example before comparing live and exported PDFs, so release validation does not fail while the example is still loading. ([#881](https://github.com/lbliii/furatena/issues/881))


## [0.7.0] — 2026-12-17

### Breaking changes

`fura freeze`, `fura export`, `fura serve --hybrid`, `fura serve --author`,
`fura serve --frozen`, and `fura mcp --hybrid`/`--author` are removed. Run
`fura build` to produce a deployable site, and use `fura serve` for live source
or `fura serve --preview` for the last build. `FURA_MODE=hybrid` now fails at
startup. Replace these commands in scripts, workflows and container images.

The htmx 2.0.10 rollback, the 4.0.0-beta5 preview, the htmx 2 compatibility
extension and the `FURA_HTMX_PREVIEW` switch are removed. Furatena ships only
htmx 4.0.2. Move pages that relied on htmx 2 events or extensions to native
htmx 4 behavior.

`furatena.catalog` no longer re-exports `DocsApp`, `DocCatalog` or the registry
types. Import them from `furatena.catalog.docs_app`, `furatena.catalog.loader`
and `furatena.catalog.registry`.

The bundled Docs, Vanilla and showcase presentation packs now declare a runtime
range below 0.8.0. A custom pack whose runtime upper bound excludes 0.7.0 is
rejected. Keep your site pinned while testing a copy, widen the upper bound to
`<0.8.0`, and rerun the pack checks before upgrading. See the
[pack upgrade guide](https://github.com/lbliii/furatena/blob/v0.7.0/docs/PRESENTATION_PACKS.md#upgrading-to-furatena-07).

### Changed

- The starter GitHub workflow now deploys to GitHub Pages, the README and starter share one quickstart generated from a single project model, new sites install with one uvx command that brings free-threaded Python 3.14, and fura stops with a clear message when free-threading is missing. ([#841](https://github.com/lbliii/furatena/issues/841))
- Import-linter contracts now keep Furatena's packages layered: the CLI sits on top, nothing imports it, and modules may not import each other in a cycle. Packaged themes are plain data, and the Vanilla palette is registered as `furatena.catalog.theme_pack:VANILLA`.

  The content core no longer reaches back into the web app: visibility rules live in `furatena.catalog.access`, page text helpers in `furatena.catalog.node_text` and `furatena.catalog.text`, link resolution in `furatena.catalog.rewrites` and `furatena.catalog.graph`, and homepage landing in `furatena.catalog.home_landing`. `furatena.catalog` no longer re-exports `DocsApp`, `DocCatalog` or the registry types; import them from their own modules.

  The command block registry moved into furatena.project.blocks, and the GitHub Pages workflow block into furatena.project.targets, so the project modules no longer import each other in a cycle. ([#843](https://github.com/lbliii/furatena/issues/843))
- Point the cross-repository export check at the merged Patitas commit that builds stack sites with `fura build`. ([#853](https://github.com/lbliii/furatena/issues/853))

### Removed

- Furatena now ships only htmx 4.0.2, without the htmx 2.0.10 rollback, the 4.0.0-beta5 preview, the htmx 2 compatibility extension, or the FURA_HTMX_PREVIEW switch, and exports each vendor asset, including mermaid, only once. ([#842](https://github.com/lbliii/furatena/issues/842))
- `fura freeze`, `fura export`, `fura serve --hybrid`, `fura serve --author`, `fura serve --frozen`, and `fura mcp --hybrid`/`--author` are gone. Use `fura build` to produce a deployable site (add `--full` to rebuild everything, or `--catalog-only` for images that run `fura serve --preview`). `fura serve` always serves live source; `fura serve --preview` serves exactly what the last build wrote. `FURA_MODE=hybrid` now fails at startup. ([#844](https://github.com/lbliii/furatena/issues/844))

### Fixed

- Live and candidate browser checks wait for search result colors to finish changing before testing contrast. Persistent low contrast still fails the release check. ([#839](https://github.com/lbliii/furatena/issues/839))
- Scheduled library rollout checks no longer fail the test suite, because rollout code now receives its GitHub event settings instead of reading the environment. ([#840](https://github.com/lbliii/furatena/issues/840))
- Editing a page after building no longer returns a 500 from `fura serve`. If a live rebuild fails, the server keeps the last good version of that mount, reports the error in source health, and still answers missing pages with 404. ([#844](https://github.com/lbliii/furatena/issues/844))
- `fura check` and `fura serve` show only findings the site author can act on, so a fresh site no longer reports warnings about Furatena's packaged templates; `fura check --all-owners` shows them. ([#845](https://github.com/lbliii/furatena/issues/845))


## [0.6.11] — 2026-12-16

### Changed

- Releases now check the Vanilla Zoomies homepage and 404 search before publication and after deployment, with browser screenshots and failure details. ([#836](https://github.com/lbliii/furatena/issues/836))

### Fixed

- Missing-page search now keeps results readable, wraps long section names and preserves the first click on small screens across custom themes and Vanilla. Plume checks each active library before publication and again after deployment. ([#838](https://github.com/lbliii/furatena/issues/838))


## [0.6.10] — 2026-12-16

### Changed

- Live rollout checks now verify the packaged Vanilla homepage and appearance control on Zoomies. ([#834](https://github.com/lbliii/furatena/issues/834))

### Fixed

- Vanilla separates paths, titles and headings in missing-page search results and keeps links steady on narrow screens. Search homepages bring the first example into view. Both pages keep their text legible in dark mode. ([#835](https://github.com/lbliii/furatena/issues/835))


## [0.6.9] — 2026-12-16

### Added

- Stable releases can now prepare publisher upgrades across the active Docs libraries and verify deployed pages and reader behavior. ([#824](https://github.com/lbliii/furatena/issues/824))

### Changed

- The README shows how one guide reaches the website, Markdown, search and the catalog, with examples from sites using Furatena. ([#346](https://github.com/lbliii/furatena/issues/346))

### Fixed

- The default Docs header sits flush with the page and shows its appearance icon, static search separates Reset from the result count, and the exports and workspace pages use clearer labels. ([#824](https://github.com/lbliii/furatena/issues/824))
- Reader upgrades and live checks use authenticated Pages history to avoid interruptions from GitHub’s shared anonymous API limit. ([#829](https://github.com/lbliii/furatena/issues/829))


## [0.6.8] — 2026-12-15

### Added

- Readers can open the searchable section list from the sidebar card and switch sections with the keyboard. ([#827](https://github.com/lbliii/furatena/issues/827))

### Changed

- Operators can retain reader decisions in a private SQLite database, expire records by age and count, mirror committed decisions to stdout and review or export them locally. ([#191](https://github.com/lbliii/furatena/issues/191))
- New documentation sites introduce the homepage in reading order and give menus, linked cards, buttons and tabs consistent feedback that respects reduced motion. ([#828](https://github.com/lbliii/furatena/issues/828))

### Fixed

- Short table labels stay readable on phones, and API pages show the operation summary once while preserving longer descriptions. ([#827](https://github.com/lbliii/furatena/issues/827))
- Desktop and mobile menus keep working after restoring a cached documentation page, including when a menu was open before navigation. ([#828](https://github.com/lbliii/furatena/issues/828))


## [0.6.7] — 2026-12-15

### Changed

- Migrated reader regression tests now follow each library’s latest two distinct deployed Furatena versions automatically. ([#812](https://github.com/lbliii/furatena/issues/812))

### Fixed

- Product covers isolate broken motion recipes, respect reduced motion during replay and check the intended subject, state changes and frame timing before publication. ([#821](https://github.com/lbliii/furatena/issues/821))


## [0.6.6] — 2026-12-15

### Added

- Operators can audit protected reader sign-ins, access decisions, session invalidation and account changes without logging credentials, raw document paths or request content. ([#191](https://github.com/lbliii/furatena/issues/191))

### Changed

- Protected hosts can select an exact team edition for each signed-in reader, revoke changed memberships on reload and keep agent downloads on the no-team edition. ([#151](https://github.com/lbliii/furatena/issues/151))
- API references show example responses and nested fields alongside the request editor. CLI pages keep the command preview in reach, Python pages expand linked options beside usage examples, and embedded searches show the first match with a copyable ID. ([#815](https://github.com/lbliii/furatena/issues/815))

### Fixed

- Docs keeps copy controls clear of code on custom homepages and product pages, and the theme audit now flags clipped or low-contrast examples. ([#728](https://github.com/lbliii/furatena/issues/728))
- The CLI builder keeps serving modes mutually exclusive, and opening a guide example in the API explorer preserves the edited search query and focuses the request without sending it. ([#815](https://github.com/lbliii/furatena/issues/815))


## [0.6.5] — 2026-12-15

### Added

- Reader panels and search now share motion cues, and product covers can use interactive Plume timelines with offline visual checks. ([#821](https://github.com/lbliii/furatena/issues/821))


## [0.6.4] — 2026-12-15

### Added

- Operators can issue, rotate, expire and revoke individual reader keys while preserving access for other readers of the same protected snapshot. ([#151](https://github.com/lbliii/furatena/issues/151))

### Changed

- Docs sites can select validated color variants, inspect the reader contract and compare the shared guide against their presentation before upgrading. Upgrade checks compare migrated sites with their pinned publisher in Firefox. Older API links to hidden special members now lead to the public module or class. ([#812](https://github.com/lbliii/furatena/issues/812))

### Fixed

- Docs now shares the article layout, headings, navigation and page actions used on furatena.dev, with neutral Vanilla colors and consistent links and menus in light and dark modes. ([#804](https://github.com/lbliii/furatena/issues/804))

### Security

- Operators can serve a protected export with native reader sign-in, expiring and revocable browser sessions, and a separate read-only agent key. ([#151](https://github.com/lbliii/furatena/issues/151))


## [0.6.3] — 2026-12-15

### Added

- Use `fura export --audience reader` to build a separate snapshot for authenticated hosting with consistent access checks across HTML, Markdown, search, catalog and agent files. Conflicting visibility declarations now use the most restrictive role on all surfaces. ([#151](https://github.com/lbliii/furatena/issues/151))

### Changed

- Reference sections now have dedicated API, CLI and Python layouts, and guides can embed a request editor for a public OpenAPI operation. ([#43](https://github.com/lbliii/furatena/issues/43))

### Fixed

- Editing a request clears the previous result and prevents a late response from replacing the current preview. ([#49](https://github.com/lbliii/furatena/issues/49))
- Covers can fill the viewport without exposing the shell background. Quick search follows the site palette, reports empty results once, and keeps keyboard focus visible. Site publishers can check screenshots, contrast, search and reader controls before deployment. ([#816](https://github.com/lbliii/furatena/issues/816))


## [0.6.2] — 2026-12-15

### Added

- Browse the HTTP, CLI, and Python references together, download generated JSON for agents, and try approved public GET requests through a read-only playground gateway. HTMX navigation between reference pages now keeps the original document’s style policy intact. OpenAPI provenance now uses repository-relative paths or the filename for external specs. ([#43](https://github.com/lbliii/furatena/issues/43))
- OpenAPI readers can preview requests, try changes in isolated, expiring sandboxes and send approved live requests through an optional Pounce service on hosted or static sites. ([#49](https://github.com/lbliii/furatena/issues/49))
- Themes can opt into Plume Motion with local assets and reduced-motion support. The sample retrieval report animates its comparison, while regular guides load no scene scripts. ([#813](https://github.com/lbliii/furatena/issues/813))


## [0.6.1] — 2026-12-15

### Fixed

- The Product and Use Cases directories now stay centered at desktop widths, and CI checks every exported page for common layout problems before publication. ([#809](https://github.com/lbliii/furatena/issues/809))
- The default install no longer builds Brotli from source. Install `furatena[woff2]` to render custom WOFF2 fonts in social previews and embed them in PDFs. ([#810](https://github.com/lbliii/furatena/issues/810))


## [0.6.0] — 2026-12-15

### Breaking changes

Vanilla is the only bundled skin. Existing settings that select the retired
skin warn and fall back to Vanilla. Use the Docs layout for built-in navigation,
search and reading controls. Keep your own design in a local pack.

Packs that declare a runtime below 0.6 will refuse to load on 0.6.0. Test a
copy with an upper bound of `<0.7.0` before upgrading your site. See the
[pack upgrade guide](https://github.com/lbliii/furatena/blob/v0.6.0/docs/PRESENTATION_PACKS.md#upgrading-to-furatena-06).
Keep your previous package pin and site configuration together for rollback.

Furatena now requires Patitas 0.6.0 or later. The experimental `fura pmd`
command works with the published dependency in a standard installation.

### Changed

- CI workload comparisons now report individual job durations at the 50th and 95th percentiles alongside the total time per revision. ([#590](https://github.com/lbliii/furatena/issues/590))
- Studio and MCP now load the shared catalog authoring operations without initializing the CLI command registry. The existing CLI authoring imports remain available. ([#630](https://github.com/lbliii/furatena/issues/630))
- Layouts can use Furatena’s search and reading tools independently on different pages without installing the Docs layout or a skin. ([#803](https://github.com/lbliii/furatena/issues/803))
- Furatena contributors can start each task in an isolated worktree from the latest GitHub main while preserving edits in the primary checkout. ([#807](https://github.com/lbliii/furatena/issues/807))

### Fixed

- Generated setup commands and workflows select free-threaded Python 3.14 explicitly, including when both Python builds are installed.
- Documentation portals now lay out collection links in a responsive grid. Long breadcrumbs wrap, and dismissible notifications stay visible without moving the page. ([#673](https://github.com/lbliii/furatena/issues/673))
- New sites use the Docs layout with Vanilla, the only bundled skin. Retired skin settings warn and resolve to Vanilla. The reader keeps its sidebar, search and controls across skin changes, and generated override packs inherit the active document view. Reader tooltips stay clear of the scrolling outline. Code copy buttons report success or failure without moving the code and keep keyboard focus for retry. Full-page navigation keeps Studio responsive when switching content profiles. Theme checks and previews work on a standard installation without developer test packages. Rechecking a theme ignores its generated preview and conformance reports while still detecting source edits. ([#804](https://github.com/lbliii/furatena/issues/804))
- The Furatena homepage artwork now reaches both edges of the viewport, with the sample report centered below it. ([#807](https://github.com/lbliii/furatena/issues/807))


## [0.5.1] — 2026-12-14

### Added

- Live and exported sites now advertise the current and eligible versioned documentation sitemaps in robots.txt without listing release aliases, previews or end-of-life editions. ([#305](https://github.com/lbliii/furatena/issues/305))

### Fixed

- Vanilla now uses a neutral light and dark reader with complete section navigation, a single page title and search form, and tables that fit narrow screens. Docs keeps copy controls clear of code, and Lagoon keeps the page outline readable with custom navigation.

  Docs now supplies shared navigation, search, code controls, and directive styles even when Lagoon is unavailable. Custom skins inherit missing scripts, and individual overrides work consistently on live and exported pages.

  Docs now includes the reading tools and search header for packs that override site navigation. Independent packs no longer report Lagoon in their default delivery metadata. ([#480](https://github.com/lbliii/furatena/issues/480))
- Search includes card titles, descriptions and body text in reading order for both compact and explicit cards. ([#718](https://github.com/lbliii/furatena/issues/718))


## [0.5.0] — 2026-12-14

**Update an existing site** — From the site repository, run the new CLI independently of the version your site uses.

```bash
uvx --isolated --refresh --python 3.14t --from furatena==0.5.0 fura upgrade --enable
```

Commit and push the generated files. Allow GitHub Actions to create pull requests. Updates include light and dark previews and require review unless you configure a merge token for compatible patches. Enabling updates leaves your current version in place. To install this release locally, replace `--enable` with `--apply --to 0.5.0`, then redeploy. Check custom presentation packs for compatibility with 0.5.0.

See the [upgrade guide](https://github.com/lbliii/furatena/blob/v0.5.0/content/furatena/docs/get-started/upgrades.md) for automatic patches, local scheduling and managed rollbacks.

### Added

- Export public Markdown pages as editable Portable Markdown files with the experimental `fura pmd` command and a PMD-capable Patitas build. ([#37](https://github.com/lbliii/furatena/issues/37))
- Existing sites can opt into Furatena update pull requests with light and dark previews, rebuild locally, or verify managed updates with rollback. ([#142](https://github.com/lbliii/furatena/issues/142))
- Shared links now include Open Graph and X preview images that use the selected theme’s colors, local fonts and branding. Brand Kit administrators can preview five backgrounds or upload a custom card. New sites use a solid background by default. Page artwork takes priority. The static audit flags broken previews. ([#749](https://github.com/lbliii/furatena/issues/749))
- Choose search, library, product or platform homepages in the docs and vanilla layouts and discover the available components with `fura theme list --json`. ([#758](https://github.com/lbliii/furatena/issues/758))
- Studio can now open and update a draft pull request for a saved Markdown page, protect previews by revision, and verify the merged source on GitHub. ([#764](https://github.com/lbliii/furatena/issues/764))
- Brand kits can customize error pages, empty searches and archive notices with copy, links and illustrations. Missing pages show search results and connected public pages. Static sites can also recover links to indexed headings. ([#773](https://github.com/lbliii/furatena/issues/773))
- Presentation packs can describe bundled, optional and required artwork. Inspect preparation guidance in the CLI and preview replacement images in Brand Kit before approval. ([#775](https://github.com/lbliii/furatena/issues/775))
- Brand Kit now lets you choose a solid button fill per color mode while keeping links legible. The editor previews the automatic label color and button outline. ([#776](https://github.com/lbliii/furatena/issues/776))

### Changed

- Local author previews wake waiting browsers sooner after edits to open pages while retaining regular checks for the rest of the catalog. ([#364](https://github.com/lbliii/furatena/issues/364))
- Static exports now stop before replacing the previous site when public documents have broken link previews. Sites that modify an export can run the same checks on the final directory before upload. New sites created with the official GitHub install retain its exact revision in CI. Generated layouts include preview metadata, and a section that shares the hosting path keeps its own URL. ([#749](https://github.com/lbliii/furatena/issues/749))
- Lagoon now brings site navigation and reading tools to downstream documentation and API pages, and the theme showcase explains how four projects customize them.
  New projects start with a neutral book icon and no publisher tagline or sample selling points. A partial homepage panel displays only the details supplied by the site.
  The stock shell uses local fonts and stops requesting Google Fonts or adding its origins to the site policy. ([#771](https://github.com/lbliii/furatena/issues/771))
- The deployment guides explain how to publish on GitHub Pages, operate protected Railway previews and distinguish self-managed sites from planned managed hosting. ([#779](https://github.com/lbliii/furatena/issues/779))
- Code examples now distinguish YAML keys from values and adapt syntax colors to the active theme in light and dark modes. ([#783](https://github.com/lbliii/furatena/issues/783))

### Fixed

- Documentation pages now keep the AI agent notice out of view and its links out of the tab order even when browsers block inline styles. ([#305](https://github.com/lbliii/furatena/issues/305))
- Live previews now follow repeated edits across tabs, preserve editor focus and refresh nested includes and backlinks, while frozen catalogs retain configured languages and alternate links. ([#364](https://github.com/lbliii/furatena/issues/364))
- Static search now loads its index and displays matching pages when exporting the vanilla layout without a skin. ([#763](https://github.com/lbliii/furatena/issues/763))
- The preview check now flags missing Railway environments for repository owners and manual configuration requests, and verifies cleanup before reporting removal. ([#770](https://github.com/lbliii/furatena/issues/770))
- Lagoon keeps search centered as it opens, removes the breadcrumb shadow and responds to the first light or dark mode click after navigation. Furatena keeps design previews and brand downloads out of public navigation. ([#771](https://github.com/lbliii/furatena/issues/771))
- Static exports now include a branded 404.html with a noindex directive and recovery links rooted at the site prefix. ([#773](https://github.com/lbliii/furatena/issues/773))
- Brand Kit now carries the approved site identity, fonts and colors into Lagoon and frozen navigation. The editor shows image sizes, fallbacks and separate button contrast. ([#774](https://github.com/lbliii/furatena/issues/774))
- The Lagoon reader sidebar uses the configured site tagline when available and omits the label when it is blank. ([#778](https://github.com/lbliii/furatena/issues/778))
- The preview check distinguishes a missing Railway PR environment from application failures. The review comment identifies the expected environment and how to verify GitHub access.\n ([#779](https://github.com/lbliii/furatena/issues/779))
- Static pages now show native lazy images when a reader reveals them, even without a script. ([#782](https://github.com/lbliii/furatena/issues/782))
- Flat code blocks now stay flat across layouts. Lagoon preserves distinct syntax colors and lets theme packs customize code colors. The Vanilla error page uses its native search button without requiring a separate theme. ([#783](https://github.com/lbliii/furatena/issues/783))
- Search dialogs, inline code and table hover states now follow the active Lagoon palette. ([#784](https://github.com/lbliii/furatena/issues/784))
- Desktop readers can open sibling sections from the sidebar and browse generated API modules. Reading tools stay icon-only and show tooltips on hover and keyboard focus.
  Mobile navigation uses the site mark and wraps long section names without covering adjacent links. ([#785](https://github.com/lbliii/furatena/issues/785))
- Mermaid flowcharts on live sites now show distinct nodes and arrows when the browser blocks inline styles. ([#794](https://github.com/lbliii/furatena/issues/794))

### Security

- Railway pull-request previews now refuse to serve documentation until the trusted workflow supplies the review identity and authentication token. Newly generated `governed-preview` starters enforce the same protection from the first boot. ([#779](https://github.com/lbliii/furatena/issues/779))


## [0.4.0] — 2026-12-13

**Upgrading a static site** — Rebuild with `fura export --fresh` to capture
publication dates. Remove any staging step that adds `datePublished` to article
metadata. To let Furatena publish the feed, add `--release-feed` and retire
manual RSS generation and discovery links. Check your project prefix and
existing subscriber IDs before deploying.

### Added

- A twice-daily GitHub Actions scan flags stalled, empty runs and removes confirmed orphans after two weeks. ([#491](https://github.com/lbliii/furatena/issues/491))
- Administrators can review visual or YAML brand kits, lock team styling, and share approved writing guides and article templates with authors and authorized local MCP clients. ([#747](https://github.com/lbliii/furatena/issues/747))
- Authors can use content profiles to generate Markdown outlines, check heading conventions in Studio and CI, and find sections by purpose in search. ([#748](https://github.com/lbliii/furatena/issues/748))
- Dated documentation pages retain publication dates after freezing. Static sites can publish an RSS feed of public releases with `fura export --release-feed`. ([#752](https://github.com/lbliii/furatena/issues/752))
- PDF exports now embed selected Brand Kit fonts, and authorized remote MCP clients can read approved guides and templates within their enterprise scope. ([#753](https://github.com/lbliii/furatena/issues/753))
- The static artifact audit can report sections with published pages missing from documentation search using `--search-coverage`. ([#754](https://github.com/lbliii/furatena/issues/754))
- The optional `--check-boost` artifact check flags boosted links to standalone HTML that lacks the requested page fragment. ([#755](https://github.com/lbliii/furatena/issues/755))

### Changed

- Lagoon uses Plume 0.2.0rc2 at build time and verifies that the toolbar controls render independently after splitting and editing. Sites need no Plume runtime dependency. ([#746](https://github.com/lbliii/furatena/issues/746), [#761](https://github.com/lbliii/furatena/issues/761))

### Fixed

- Public exports distinguish private page routes from ordinary words in generated prose, author status selectors, interface properties and public links to earlier editions of the same page. ([#234](https://github.com/lbliii/furatena/issues/234))
- Freezing a historical edition preserves highlighted examples and language labels without embedding interactive copy buttons. ([#427](https://github.com/lbliii/furatena/issues/427))
- Railway Git deployments now verify the deployed commit and the downloaded catalog against a build receipt. Private-image installations retain separate image and managed-content checks. ([#491](https://github.com/lbliii/furatena/issues/491))
- Search now includes callout titles, even when a note or tip appears late in a section. ([#698](https://github.com/lbliii/furatena/issues/698))
- Python API documentation preserves literal angle brackets in inline and indented code examples in HTML and downloadable Markdown. ([#744](https://github.com/lbliii/furatena/issues/744))


## [0.3.0] — 2026-12-13

### Changed

- Documentation teams can verify a published edit in HTML, Markdown, search and the catalog and find individual projects in the stack guide. ([#346](https://github.com/lbliii/furatena/issues/346))
- Furatena now uses Chirp 0.14, Kida 0.15 and Pounce 0.11, and builds Lagoon layouts with the published Plume 0.1.0 package. ([#667](https://github.com/lbliii/furatena/issues/667))
- Live and static sites now version local browser assets together with their dependencies. Open readers pick up new releases automatically, while editors get a prompt that protects unsaved changes. ([#740](https://github.com/lbliii/furatena/issues/740))


## [0.2.1] — 2026-12-13

**Custom theme migration required.** If you use `furatena[legacy-ui]`, switch to
`furatena` and move custom component imports to your project's
`templates/components/`. Update theme overrides to use `.fura-*` selectors and
`--fura-*` properties. See the [theming guide](https://github.com/lbliii/furatena/blob/v0.2.1/docs/THEMING.md)
for details. Sites using only the built-in reader can upgrade and rebuild.

### Added

- Fresh local static exports now record build input fingerprints so consumers can detect stale builds and use SOURCE_DATE_EPOCH to reproduce generated files across checkouts. ([#722](https://github.com/lbliii/furatena/issues/722))
- Furatena pull requests now check portable Markdown exports against the reviewed documentation stack before release. ([#725](https://github.com/lbliii/furatena/issues/725))

### Changed

- Unregistered checklist warnings explain the lack of progress tracking and how to preserve the title and task list. ([#689](https://github.com/lbliii/furatena/issues/689))

### Removed

- Furatena now owns its reader styles and no longer discovers Chirp UI or installs a legacy UI extra. Move custom macros into project templates and update theme overrides to the Furatena selectors. ([#734](https://github.com/lbliii/furatena/issues/734))

### Fixed

- Static exports now use one public URL for canonical links, Markdown alternates, social previews, robots and sitemaps. New starters infer their GitHub Pages address instead of defaulting to Chirp. The artifact audit checks HTML fragments and can verify links between projects sharing a host against local sibling exports. Absolute documentation links now load the destination project’s full page so its metadata and scripts travel with its content. ([#687](https://github.com/lbliii/furatena/issues/687))
- Starter homepages now display the Markdown readers can already download. ([#688](https://github.com/lbliii/furatena/issues/688))
- Section wikilinks ending in _index or _index.md now resolve to the published section and preserve query strings and fragments. Tables of contents and search now link to the rendered heading IDs, including repeated headings and API names with underscores. ([#690](https://github.com/lbliii/furatena/issues/690))
- Python autodoc keeps typed examples and signatures literal in rendered pages and Markdown downloads. ([#691](https://github.com/lbliii/furatena/issues/691))
- Static exports now retain browser assets across incremental builds, list them in the deployment manifest and omit packaged theme source files and templates. ([#692](https://github.com/lbliii/furatena/issues/692))
- Local exports now refresh stale API pages after source edits and produce portable Python source paths, consistent link ordering and stable build fingerprints across checkouts. ([#693](https://github.com/lbliii/furatena/issues/693))
- Content checks now flag legacy note and tip openers in Markdown and suggest the braced syntax at the affected line. ([#698](https://github.com/lbliii/furatena/issues/698))
- Documentation pages and downloads now show matching leading titles once while keeping the original heading links. ([#699](https://github.com/lbliii/furatena/issues/699))
- Wide Mermaid diagrams keep readable labels and scroll locally by touch or keyboard, with the complete diagram fitted for print. ([#700](https://github.com/lbliii/furatena/issues/700))
- MyST imports preserve literal role examples in code and escaped text while converting references in prose. ([#701](https://github.com/lbliii/furatena/issues/701))
- Card grids now honor 1-2 and 1-2-3 column sequences and single-column child lists, and report unsupported settings with a source location. ([#702](https://github.com/lbliii/furatena/issues/702))
- Child cards respect page, section and field selections in the reader and Markdown downloads. ([#710](https://github.com/lbliii/furatena/issues/710))
- Related lists now include relative card links, ignore literal examples and stay hidden when empty. ([#711](https://github.com/lbliii/furatena/issues/711))
- An authored API index now keeps its introduction and can list generated Python packages. ([#712](https://github.com/lbliii/furatena/issues/712))
- Python API indexes and pages now honor private and special module settings throughout nested packages. ([#713](https://github.com/lbliii/furatena/issues/713))
- The theming and views guides now link to the current checkout instructions and packaged theme inventory. ([#715](https://github.com/lbliii/furatena/issues/715))
- Mobile browsers now request current Gilded styles directly and keep navigation icons compact and the design gallery separate if those styles fail to load. ([#717](https://github.com/lbliii/furatena/issues/717))
- Markdown headings and wiki links now preserve the anchors readers see in rendered pages, and static exports report the final size of the channel manifest. ([#719](https://github.com/lbliii/furatena/issues/719))
- Static exports record SHA-256 fingerprints for generated files and theme assets. Incremental exports restore altered sidecars and preserve mounted assets. ([#720](https://github.com/lbliii/furatena/issues/720))
- Release checks now ignore generated documentation caches while still reporting missing JSON resources in wheels and source distributions. ([#723](https://github.com/lbliii/furatena/issues/723))
- Cards and tabs now find their bundled icons in installed themes. ([#727](https://github.com/lbliii/furatena/issues/727))
- Narrow Lagoon code blocks now keep language and copy controls above the first line so commands remain readable and scrollable. ([#728](https://github.com/lbliii/furatena/issues/728))
- Static audits distinguish missing semantic fragments from absent pages, including pages with dots in their names. Exported and live search results for headingless text now open the page itself. ([#729](https://github.com/lbliii/furatena/issues/729))
- On phones without a dedicated navigation bar, Browse now has its own space before the article and keeps keyboard focus within the open drawer. ([#732](https://github.com/lbliii/furatena/issues/732))
- Packaged cards now align titles beside icons and distinguish badges and descriptions without optional stylesheets. ([#734](https://github.com/lbliii/furatena/issues/734))
- Using Back and Forward between the documentation and product pages now preserves reader colors and opaque navigation panels. ([#736](https://github.com/lbliii/furatena/issues/736))
- Standalone Lagoon examples now render outside the active template roots, keeping unused sample markup out of application checks. ([#738](https://github.com/lbliii/furatena/issues/738))


## [0.2.0] — 2026-12-13

### Added

- Studio can submit a saved page for review before publication approval, keep later edits on the same local review, and share a protected preview of the current revision. ([#123](https://github.com/lbliii/furatena/issues/123))
- The component reference shows theme authors how links, cards, callouts, and tabs render on a real documentation page. ([#321](https://github.com/lbliii/furatena/issues/321))
- Teams can preview release retention and shared dependencies locally and check whether MCP returns citable evidence for Furatena’s public evaluation questions. ([#352](https://github.com/lbliii/furatena/issues/352))
- Added a self-hosted htmx 4.0.2 candidate for matched Chirp builds, with verified navigation, authoring, and installed-site behavior. The default remains htmx 2.0.10. ([#626](https://github.com/lbliii/furatena/issues/626))
- Operators can enable an isolated workspace API for open signup, scoped team roles, revision history, and durable review on one persistent host. ([#658](https://github.com/lbliii/furatena/issues/658))
- Added an inert-until-enabled upstream auto-upgrade workflow (scripts/auto_upgrade.py, .github/workflows/auto-upgrade.yml) that keeps one rolling draft PR consuming released kida-templates, bengal-chirp, bengal-pounce and milo-cli versions, with a fail-closed kill switch documented in the README. ([#663](https://github.com/lbliii/furatena/issues/663))
- The Lagoon site and documentation now use the Ridge mark, Gilded mountain artwork, gold selection indicators and a shared sun and moon position in light and dark modes. The product site adds recorded retrieval comparisons, interactive guides for publishing and review, and use cases for onboarding, API changes, support and migration. ([#677](https://github.com/lbliii/furatena/issues/677))
- Lagoon readers can focus on one article, explore connected pages and formats, and return to their documentation spaces. ([#679](https://github.com/lbliii/furatena/issues/679))
- Readers and MCP clients can search named product families and collections across independently selected editions and see when public sources are unavailable. ([#705](https://github.com/lbliii/furatena/issues/705))
- Build the Bengal pilot from independently pinned library revisions and verify that the frozen reader, search API and local MCP agree on the pages and citations before promotion. The contributor guide distinguishes public GitHub proposals from proposed team sign-in and private review. ([#707](https://github.com/lbliii/furatena/issues/707))
- Enable opt-in GitHub and enterprise OpenID Connect sign-in for private drafts. Connected profiles keep work permissions separate from personal contributions. ([#709](https://github.com/lbliii/furatena/issues/709))
- Readers can explore the catalog map, follow page connections, inspect source and hierarchy, and read indexed AI passages alongside the original JSON. ([#714](https://github.com/lbliii/furatena/issues/714))
- Furatena now requires Patitas 0.5.0 or later so authors can use linked cards and heading-based steps and tabs while keeping card subtitles and body text distinct in search. ([#718](https://github.com/lbliii/furatena/issues/718))

### Changed

- The Gilded website and reader now share compact menus, scoped search, three landscape finishes and a grouped footer across desktop and mobile.
  Published Markdown aliases open directly and resolve to their source pages during link checks. ([#708](https://github.com/lbliii/furatena/issues/708))
- The bundled docs and vanilla layouts support Furatena 0.2. Test any custom packs that exclude 0.2 before updating their runtime ranges.
- The roadmap now ranks reviewed publishing, cited reader answers and API trials against an inventory of 56 capabilities with maturity ratings and supporting evidence. ([#123](https://github.com/lbliii/furatena/issues/123))
- The maintainer roadmap now links active Kida and htmx migration work to its GitHub issues and records earlier delivery waves as project history.

  Studio's Submit for review control uses Furatena documentation CSS. Submitting a saved page updates the Studio workspace in place with the local review number and protected preview link.

  Studio's Page and Save source controls use the same Furatena documentation CSS. Saving a page on htmx 4.0.2 still updates the Studio workspace in place.

  The author dashboard JSON link, develop-export downloads, and error recovery links use Furatena documentation CSS.

  The documentation shell paints its navbar, hero, card, page fill, and list from Furatena CSS. The navbar dropdown trigger class stays so the site menu script can open it. ([#321](https://github.com/lbliii/furatena/issues/321))
- A missing Railway pull-request environment is a neutral preview check and does not fail the railway job. Railway creates that environment only for a GitHub account in the Railway workspace. ([#512](https://github.com/lbliii/furatena/issues/512))
- The public-safety CI lane now checks its test membership and documents its measured runner time, coverage ownership, and recovery procedure. ([#585](https://github.com/lbliii/furatena/issues/585))
- CI now reads its impact policy from a checked manifest, runs conservative proof for unknown paths, and checks both names when Git reports a copy or rename. ([#587](https://github.com/lbliii/furatena/issues/587))
- Furatena CI now verifies the jobs selected for pull requests, merge groups, and main pushes, with full nightly and manual validation. ([#588](https://github.com/lbliii/furatena/issues/588))
- CI now selects browser, coverage, package, agent, PDF, image and preview checks from their owned files. Ready pull requests can request preview validation explicitly with the `preview` label. ([#589](https://github.com/lbliii/furatena/issues/589))
- CI maintainers can reproduce runner-occupancy percentiles and compare matched GitHub Actions workloads. The fast gate checks representative CI fan-out budgets. The classification step records the event and exact revisions used to select PR and main-push proof. A successful Pages deployment runs the hosted PDF probe even when an earlier optional job was skipped. ([#590](https://github.com/lbliii/furatena/issues/590))
- PyPI Trusted Publishing keeps `PYTHON_GIL=0` on free-threaded gate/build
  jobs only; the shared header now documents the chirp/kida/pounce/milo-cli
  scoping rule. ([#601](https://github.com/lbliii/furatena/issues/601))
- Replaced the full inline author workflow panel on documentation pages with a compact read bar and a right slideout workflow tray, keeping the article visible and interactive while authoring. ([#602](https://github.com/lbliii/furatena/issues/602))
- Init scaffolds a friendly docs site with packaged presentation, starter
  navigation, and Lagoon by default instead of blank theme view stubs. ([#603](https://github.com/lbliii/furatena/issues/603))
- The packaged docs layout now ships typed Kida components for home and marketing pages. Sites use them without copying theme templates. The desktop home hero is wider and keeps words intact when its heading wraps. ([#604](https://github.com/lbliii/furatena/issues/604))
- Contributors can follow a Furatena-specific workflow for reviewing browser, HTTP and packaged-site changes. The theme checks now include typed Kida component contracts. ([#624](https://github.com/lbliii/furatena/issues/624))
- Furatena uses Chirp 0.11.1 or later in the 0.11 series for the self-hosted htmx 4.0.2 opt-in. Federated sites check the shared shell on the search page so remote catalogs load on demand. Local author sites keep their validation snapshot warm for the first document request. ([#626](https://github.com/lbliii/furatena/issues/626))
- The shared documentation shell now uses Furatena-owned Kida markup for navigation and notifications. Boosted document links update the browser title, and sites using the packaged docs layout without a skin can select and save their appearance. ([#627](https://github.com/lbliii/furatena/issues/627))
- Render content directives with Furatena-owned Kida templates. Tab sets support keyboard navigation, synchronized selection and readable panels in print and without JavaScript. Built-in documentation sites now render and export without Chirp UI. For a site that imports legacy macros, declare `furatena[legacy-ui]` or keep `chirp-ui` in the site dependencies. ([#628](https://github.com/lbliii/furatena/issues/628))
- Developers can run `make preflight` to check formatting, lint, the ty diagnostic ratchet, and private-import boundaries before the test suite. ([#662](https://github.com/lbliii/furatena/issues/662))
- The auto-upgrade workflow now exits successfully when an upstream release is held back by another released package, and reports it through its dedup issue instead. ([#664](https://github.com/lbliii/furatena/issues/664))
- Consume kida-templates 0.13.1 and milo-cli 0.4.4. ([#666](https://github.com/lbliii/furatena/issues/666))
- Furatena’s Lagoon theme now pairs compact documentation navigation with Valley artwork and one-click light and dark modes. ([#676](https://github.com/lbliii/furatena/issues/676))
- The Furatena homepage now compares the same Quickstart guide across the website, Markdown and the agent index, with examples for releases, multi-repository docs and migrations. ([#677](https://github.com/lbliii/furatena/issues/677))
- Furatena now builds the first-party docs layout and product site from Plume sources. Live and exported pages keep the same appearance, and existing Kida overrides continue to work. ([#679](https://github.com/lbliii/furatena/issues/679))
- Lagoon aligns breadcrumbs and mobile menus, keeps page links above code, and brings quick search and filtered results to both hosted documentation and GitHub Pages. ([#682](https://github.com/lbliii/furatena/issues/682))
- Page formats, Backlinks and Agent view now use muted icons with tooltips and highlight the open panel’s control. ([#704](https://github.com/lbliii/furatena/issues/704))
- Contributors can trace a search result from source to citation and replay the same public questions against live and frozen catalogs. ([#705](https://github.com/lbliii/furatena/issues/705))

### Fixed

- OpenAPI comparisons now detect newly required inputs, lost required response fields, and changed types behind local schema references. ([#94](https://github.com/lbliii/furatena/issues/94))
- Embedded application checks now resolve each site's modules independently and preserve the caller's Python search path. ([#212](https://github.com/lbliii/furatena/issues/212))
- Catalogs hosted in one process now use their own URL rewrite rules for rendering and link resolution. ([#214](https://github.com/lbliii/furatena/issues/214))
- Concurrent local author processes now reject stale edits and stage complete source files before replacing a page. ([#265](https://github.com/lbliii/furatena/issues/265))
- The documentation reader fits narrow screens and keeps the page title and author workflow controls easy to find. ([#321](https://github.com/lbliii/furatena/issues/321))
- Studio saves, MCP edits and multi-mount watcher batches now update live pages and cross-mount backlinks together. ([#364](https://github.com/lbliii/furatena/issues/364))
- Print documentation and marketing pages on light paper with readable tables, wrapping code, and canonical source notes shared by live and exported sites. ([#429](https://github.com/lbliii/furatena/issues/429))
- Pull requests that change the image or PDF inputs now start the matching proof when marked ready and cancel superseded work when converted to draft. ([#581](https://github.com/lbliii/furatena/issues/581))
- Public reference inventories now use the same page and mount access rules as catalog exports. Rebuilding a static site from an older freeze regenerates its local inventory. Author role lookup and configured Sphinx inventories remain available. Malformed mount and page access declarations now report the field that needs correction. ([#582](https://github.com/lbliii/furatena/issues/582))
- PyPI Trusted Publishing no longer inherits `PYTHON_GIL=0` into the
  `pypa/gh-action-pypi-publish` job, which is not a free-threaded build. ([#600](https://github.com/lbliii/furatena/issues/600))
- Public projection inspection now reports a page as added to (or removed from) the sitemap and llms.txt surfaces. Those surfaces are published as an index that points to per-mount detail files, and the inspector previously read only the index, so it under-reported publication impact as `unchanged`. ([#602](https://github.com/lbliii/furatena/issues/602))
- Static export now releases Chirp application resources when worker startup fails. ([#623](https://github.com/lbliii/furatena/issues/623))
- The self-hosted htmx 2 rollback now uses the declared 2.0.10 runtime and pinned SSE and preload extensions. A pending preload can no longer cancel a boosted click, and a Studio refresh preserves unsaved source and its original revision. ([#625](https://github.com/lbliii/furatena/issues/625))
- htmx 4.0.2, including the self-hosted preload extension, is now the default browser runtime. Set `FURA_HTMX_PREVIEW=2.0.10` to roll back for this release. Appearance choices made during a boosted page swap still take effect on that runtime and on the 2.0.10 rollback. ([#626](https://github.com/lbliii/furatena/issues/626))
- Restored previous and next page cards, search-result layout, and the slash search shortcut after the documentation shell stopped loading Chirp UI, and stopped boosted navigation from logging missing out-of-band targets. ([#627](https://github.com/lbliii/furatena/issues/627))
- A failed static export restores `FURA_BASE_URL`, `FURA_BASE_PATH`, and `FURA_STATIC`, including absent and empty values, so the next export in the same process keeps the original environment. ([#629](https://github.com/lbliii/furatena/issues/629))
- Importing catalog data models now leaves the web application and CLI unloaded while retaining the existing catalog exports. ([#630](https://github.com/lbliii/furatena/issues/630))
- Fixed GitHub Actions path classification on runners with standard CPython so pull requests can reach the free-threaded test lanes. ([#633](https://github.com/lbliii/furatena/issues/633))
- Publish complete approval records atomically so concurrent writers receive the correct idempotency conflict and interrupted writes can be retried. ([#644](https://github.com/lbliii/furatena/issues/644))
- In-process CLI exports restore the caller’s URL settings, author validation attributes link diagnostics to their source pages, and generated sites advertise only installed branding assets.
  Remote discovery keeps catalog data unloaded during Chirp startup checks. Python API documentation also builds when the checkout is inside a hidden directory.
  The packaged docs layout now displays responsive card grids and distinct admonition styles when the optional legacy UI package is absent. ([#652](https://github.com/lbliii/furatena/issues/652))
- Restored automatic pull request preview reporting and documented how maintainers can recover it when GitHub blocks the workflow before its first job. ([#656](https://github.com/lbliii/furatena/issues/656))
- Returning a Studio review to earlier text requires a fresh approval and a new preview token. ([#658](https://github.com/lbliii/furatena/issues/658))
- View validation now recognizes inherited layout blocks and checks context on views that forward to a parent. ([#675](https://github.com/lbliii/furatena/issues/675))
- Missing-page suggestions now show the matching pages under each heading when keyword and related results arrive separately. ([#679](https://github.com/lbliii/furatena/issues/679))
- Lagoon keeps code controls clear of commands, exposes article links on narrow screens, and restores the shared reference and glossary. Developer, search, portal, and authoring pages now use consistent type and spacing. Fonts and diagrams load under the GitHub Pages prefix. Frozen product pages retain their marketing layout. Preview servers now revalidate unversioned theme assets after deployment. ([#680](https://github.com/lbliii/furatena/issues/680))
- Lagoon adds a Copy button to plain code examples on static documentation pages, including GitHub Pages. ([#681](https://github.com/lbliii/furatena/issues/681))
- Studio protects unsaved edits during review submission and automatic page reloads, and keeps the rendered preview beside the source on desktop. ([#683](https://github.com/lbliii/furatena/issues/683))
- Studio keeps a successful review receipt visible when a delayed save refresh arrives for the same revision. ([#684](https://github.com/lbliii/furatena/issues/684))
- Lagoon keeps the article in view at tablet widths and shows the section tree and page outline only when there is room. ([#694](https://github.com/lbliii/furatena/issues/694))
- Search now includes explicitly marked documentation outside the docs directory, prioritizes named API symbols and guides, and filters weak matches for English how-to questions. ([#703](https://github.com/lbliii/furatena/issues/703))
- Unqualified wiki links now find public pages outside a library’s docs directory when the regular documentation lookup has no match. ([#705](https://github.com/lbliii/furatena/issues/705))
- Rendered documentation links now follow configured internal /docs/ mappings so readers reach the same library pages as the catalog. ([#709](https://github.com/lbliii/furatena/issues/709))


## [0.1.1] — 2026-08-05

### Added

- Furatena now defines and validates a versioned, gateway-safe MCP Apps metadata contract with explicit capability negotiation, access, redaction, browser security, and non-App fallback rules. ([#331](https://github.com/lbliii/furatena/issues/331))
- Furatena now ships a dependency-free public catalog-search MCP App with accessible ranking, filters, provenance, repair diagnostics, deterministic assets, deny-by-default browser permissions, and structured fallback for non-App hosts. ([#332](https://github.com/lbliii/furatena/issues/332))
- Added request-scoped edition routing with unprefixed latest pages, version-prefixed historical pages, canonical alias redirects, edition-filtered agent endpoints, and matching static exports. ([#351](https://github.com/lbliii/furatena/issues/351))
- Added canonical edition lifecycle metadata, lifecycle-aware retrieval filters and ranking, and non-current edition banners across live, static, PDF, DCP, MCP, search, and agent surfaces. ([#352](https://github.com/lbliii/furatena/issues/352))
- Added Mike-compatible per-mount edition arrays and a mount-keyed `versions.json` hub to live, frozen, static, and agent discovery surfaces. ([#354](https://github.com/lbliii/furatena/issues/354))
- Added lifecycle- and access-aware structural Content IR diffs across documentation editions through matching paginated HTTP and MCP contracts. ([#355](https://github.com/lbliii/furatena/issues/355))
- Added an isolated eight-mount b-stack pilot configuration with bounded public Git tag discovery and reproducible source-provenance evidence. ([#356](https://github.com/lbliii/furatena/issues/356))
- Operators can now produce a deterministic external smoke receipt for every mount and edition in the isolated B-stack pilot. ([#357](https://github.com/lbliii/furatena/issues/357))
- Added strict published-shard and federation-hub contracts with paired semantic and inert presentation objects, content-addressed inventories, bounded verification, compatibility policy, and golden conformance fixtures. ([#359](https://github.com/lbliii/furatena/issues/359))
- Added `fura publish-shard` for deterministic, resumable, manifest-last publication of paired semantic and inert presentation shard objects to S3-compatible storage. ([#360](https://github.com/lbliii/furatena/issues/360))
- Added verified compose-by-reference remote shard mounts with bounded same-origin fetching, atomic mount-local last-known-good generations, request-pinned read surfaces, warm-cache retention for unchanged mounts, lazy per-node presentation and semantic reads, rollback, and zero-local-source catalog serving. ([#361](https://github.com/lbliii/furatena/issues/361))
- Remote federation now routes immutable mount editions before loading them, promotes verified catalogs through cold, warm, and bounded hot tiers, and reports residency churn without retaining the whole composition in memory. ([#362](https://github.com/lbliii/furatena/issues/362))
- Federated remote-shard search now ships deterministic per-shard keyword and TF-IDF indexes, scopes lifecycle and edition before bounded fan-out, and rank-merges results without building a hub-wide corpus index. ([#363](https://github.com/lbliii/furatena/issues/363))
- Furatena now reconciles cross-shard links through a persistent measured delta index, reports broken cross-shard links per mount, and serves sitemap and LLM discovery through lazy-residency-safe per-mount artifacts. ([#364](https://github.com/lbliii/furatena/issues/364))
- Added explicit local-only, commit, and pull-request publication execution with durable provider results, truthful open-review state, and restart-safe reconciliation. ([#383](https://github.com/lbliii/furatena/issues/383))
- Added isolated Git commit and pull-request changesets with exact path validation, deterministic retries, and safe reconciliation of partial or externally changed provider effects. ([#391](https://github.com/lbliii/furatena/issues/391))
- Publication execution can now build verified, content-addressed freeze/export artifacts from clean exact-commit checkouts with provenance, projection privacy scans, and fail-closed readiness reporting. ([#392](https://github.com/lbliii/furatena/issues/392))
- Furatena can now promote one verified publication artifact through preview, staging, and production without rebuilding, with durable approval and policy evidence, serving verification, last-known-good recovery, authorized rollback, and read-only status commands. ([#393](https://github.com/lbliii/furatena/issues/393))
- Added an exact, read-only public projection inspector and one adversarial publishing outcome matrix shared by browser, CLI, MCP, and automation. ([#395](https://github.com/lbliii/furatena/issues/395))
- Added provider-neutral, exact-commit managed-content refresh operations with durable idempotency receipts, service-scoped authorization, verified atomic generations, truthful restart and readiness states, and fail-closed last-known-good rollback. ([#436](https://github.com/lbliii/furatena/issues/436))
- Added a privacy-safe, dependency-gated 90-day Railway template experiment policy with fixed hypotheses, support expectations, provider-aware collection cadence, and deterministic continue, change, stop, or single-variant decisions. ([#460](https://github.com/lbliii/furatena/issues/460))
- Added machine-readable private-image lifecycle records and a public update feed contract with source-bound, digest-pinned promotion, rollback, deprecation, and fail-closed revocation guidance. ([#465](https://github.com/lbliii/furatena/issues/465))
- The live deployment monitor now verifies health, freshness, representative HTML, both agent indexes, complete bulk artifacts, and exact image/content identity while emitting redacted, remediation-ready incident context. ([#466](https://github.com/lbliii/furatena/issues/466))
- Added verified managed-content generation manifests with complete artifact hashes, privacy and representative-surface promotion gates, corruption-aware startup and rollback, and sanitized lifecycle readiness. ([#468](https://github.com/lbliii/furatena/issues/468))
- Added strict, versioned presentation-pack manifests with deterministic layout, skin, and sparse-override resolution, explicit script trust, managed-root containment, and cross-surface provenance. ([#479](https://github.com/lbliii/furatena/issues/479))
- Furatena now ships immutable, complete `docs` and low-asset `vanilla` layouts that render every supported view without project template fixtures while preserving sparse adopter overrides. ([#480](https://github.com/lbliii/furatena/issues/480))
- Furatena now scaffolds manifest-valid presentation packs and provides deterministic check, preview, and cross-surface conformance commands for layout and skin developers. ([#481](https://github.com/lbliii/furatena/issues/481))
- Furatena now ships a provider-neutral preview authorization v1 contract with strict schemas, immutable typed records, canonical fixtures, PKCE and device flows, commit-bound grants, JWKS rollover rules, revocation signals, redaction requirements, and fail-closed compatibility diagnostics. ([#518](https://github.com/lbliii/furatena/issues/518))
- Public-safety proof map documents every delivery surface and its allowed/forbidden audience tests so operators can see where visibility is proven versus gapped. ([#583](https://github.com/lbliii/furatena/issues/583))
- CI now runs a focused public-safety lane that keeps visibility and public-projection audience proofs on the critical path without waiting for full export or release jobs. ([#584](https://github.com/lbliii/furatena/issues/584))

### Changed

- Versioned documentation now emits queryable availability and replacement edges, preserves source provenance while deduplicating semantic content identity, resolves direct pages and declared moves before safe ancestor or landing fallbacks, reports fallback metrics and notices, omits end-of-life targets, and preserves htmx navigation across live, frozen, and static delivery. ([#353](https://github.com/lbliii/furatena/issues/353))
- Furatena's required fast CI now exercises federation artifact publication, S3 storage, and CLI contracts. ([#360](https://github.com/lbliii/furatena/issues/360))
- Added Towncrier release fragments, contributor and security governance, and CI ratchets for silent exceptions and actionable error messages. ([#365](https://github.com/lbliii/furatena/issues/365))
- Author pages now present lifecycle, repository, artifact, and deployment truth independently, with exact identities, server-authorized actions, explicit confirmation, and accessible recovery for dry runs, conflicts, and long-running publication steps. ([#394](https://github.com/lbliii/furatena/issues/394))
- Added a durable, non-secret record of observed Railway PR-preview provisioning, SHA supersession, readiness, production isolation, and remaining conformance work. ([#424](https://github.com/lbliii/furatena/issues/424))
- Added repository-wide steward maps and validation so contributors can find the right invariants, checks, and ownership boundaries before making changes. ([#450](https://github.com/lbliii/furatena/issues/450))
- Private-image candidate checks now smoke the reader, search, catalog, and agent surfaces before an image can be promoted. ([#455](https://github.com/lbliii/furatena/issues/455))
- The Railway template now describes every composer variable, rejects unsafe metadata and networking drift, and documents canonical base-URL handling for Railway-provided and custom domains. ([#456](https://github.com/lbliii/furatena/issues/456))
- Rollback, replacement, and deprecation image targets now require exact stable-release ownership, with non-revocation, registry-availability, and provenance checks wherever the operation requires a deployable image. ([#465](https://github.com/lbliii/furatena/issues/465))
- CI now keeps fast and contract checks on every pull request while routing coverage, browser, packaging, PDF, image, and preview proof only to relevant changes or full-gate events, and production SLO evidence runs every six hours instead of every five minutes. ([#466](https://github.com/lbliii/furatena/issues/466))
- Furatena prepares open-source PyPI Trusted Publishing and treats Railway templates as the hosted live-platform path, so operators can install from the public index after the repository is public and the first GitHub Release succeeds. ([#471](https://github.com/lbliii/furatena/issues/471))
- Managed content now selects one receipt-bound, read-only site generation while resolving platform layouts from the immutable image and runtime state and output from explicit writable roots. ([#478](https://github.com/lbliii/furatena/issues/478))
- The Railway content starter now includes a realistic documentation corpus, true content-only composition through the packaged `docs` layout and Lagoon skin, stable site identity, adopter-owned branding, and guidance for edits, review, exact-commit refresh, rollback, migration, and independent runtime updates. ([#482](https://github.com/lbliii/furatena/issues/482))
- Home-theme conformance now anchors the current governed-documentation title, tagline, and multi-surface value proposition instead of the retired launch slogan. ([#483](https://github.com/lbliii/furatena/issues/483))
- Furatena now brands embedded Pounce startup output with the application name and version while preserving caller-provided Pounce display overrides. `fura serve` also composes one typed contract preflight on stderr, represents stale-freeze recovery without constructor output, leaves readiness logging to Pounce, and reports truthful preflight-only JSON on stdout. ([#486](https://github.com/lbliii/furatena/issues/486))
- Checkout startup now uses `uv run fura serve` consistently, with thin Make and app wrappers plus explicit optional guidance for installing a bare `fura` command. ([#487](https://github.com/lbliii/furatena/issues/487))
- The governed Railway preview guide now distinguishes today's shared-token support from the gated, not-yet-available hosted GitHub migration path. ([#519](https://github.com/lbliii/furatena/issues/519))

### Fixed

- Made private-repository releases use verified checksums and PyPI Trusted Publishing attestations without requiring unavailable GitHub-hosted provenance storage. ([#176](https://github.com/lbliii/furatena/issues/176))
- Edition-switcher conformance now verifies selector markup only on genuinely versioned catalogs while preserving explicit omission coverage for single-channel sites. ([#353](https://github.com/lbliii/furatena/issues/353))
- Railway preview control now fails safely when a PR environment lacks its service and prevents preview operations from changing the production source. ([#424](https://github.com/lbliii/furatena/issues/424))
- The live SLO monitor now parses build identity correctly and preserves routable, redacted receipts when identity checks or bulk-artifact verification fail, time out, cannot start, or return invalid output. ([#466](https://github.com/lbliii/furatena/issues/466))
- Managed-content status and readiness checks no longer remove a live refresh staging workspace; lease-owned reconciliation now preserves concurrent refreshes while reporting staging promptly, and startup, submission, promotion bookkeeping, and rollback share deterministic ownership so live or superseded receipts cannot block future work. ([#468](https://github.com/lbliii/furatena/issues/468))
- Managed-content startup now reports concise, sanitized Railway volume and configuration recovery diagnostics instead of raw Python tracebacks. ([#473](https://github.com/lbliii/furatena/issues/473))
- The Railway private image now runs exactly one Pounce serving process by default, preserving the single-volume content authority while leaving local serving pools automatically sized. ([#475](https://github.com/lbliii/furatena/issues/475))
- `fura --app-root OTHER theme init` now creates the default `theme-skin` scaffold beneath `OTHER` while preserving explicit relative and absolute output paths. ([#481](https://github.com/lbliii/furatena/issues/481))
- Content-only sites now receive the same version navigation and truthful author-status behavior as the built-in application layout. ([#483](https://github.com/lbliii/furatena/issues/483))
- Furatena's startup regression coverage now validates phase-aware preflight output separately from readiness output, preventing legacy test drift from blocking validation. ([#486](https://github.com/lbliii/furatena/issues/486))

### Security

- Railway PR environments now receive fresh sealed reviewer credentials and exact-SHA identity from a trusted, fork-safe default-branch controller before any preview is reported ready. ([#424](https://github.com/lbliii/furatena/issues/424))
- Clean-account Railway conformance now proves anonymous content refresh requests are rejected without changing the active generation. ([#457](https://github.com/lbliii/furatena/issues/457))
- Pull-request image conformance now runs without registry-write, OIDC, or attestation authority, keeping publication identity unavailable to pull-request code. ([#464](https://github.com/lbliii/furatena/issues/464))
- Stable image promotion now requires fresh, successful exact-run evidence for the candidate digest and every smoke and managed-content conformance gate. ([#465](https://github.com/lbliii/furatena/issues/465))
- Railway clean-account conformance now masks generated secrets, retains only whitelisted lifecycle evidence, and records bounded recoverable disposable-project cleanup without publishing raw control-plane identifiers. ([#469](https://github.com/lbliii/furatena/issues/469))
- The proprietary production image now removes the build-only uv executable so its bundled libraries do not expand the deployed vulnerability surface. ([#470](https://github.com/lbliii/furatena/issues/470))
- The Railway image now installs free-threaded Python under `/opt`, runs Furatena as UID/GID 65532, and limits root authority to a validated volume-ownership bootstrap. ([#474](https://github.com/lbliii/furatena/issues/474))
- Furatena now injects CSRF proof headers through both stable and htmx 4 preview request contexts, while normal author reload no longer lets generated cache files restart the Pounce listener. ([#486](https://github.com/lbliii/furatena/issues/486))
- Hosted pull-request previews can now establish commit-bound browser sessions and verify machine Bearer grants locally with strict JWKS freshness, replay protection, revocation, stable denials, and fail-closed outage behavior. ([#517](https://github.com/lbliii/furatena/issues/517))
- Documented the independently operated preview identity broker boundary, least-privilege GitHub policy, privacy retention contract, key recovery model, and general-availability security gates. ([#524](https://github.com/lbliii/furatena/issues/524))
- Preview conformance now rejects cross-origin manifest surfaces and redirects before forwarding a review credential. ([#526](https://github.com/lbliii/furatena/issues/526))
- Public previews remain stateless and return author-only route errors without requiring CSRF session state. ([#544](https://github.com/lbliii/furatena/issues/544))


## [0.1.0] — 2026-07-13

### Added

- Initial alpha packaging, catalog, authoring, agent, deployment, and publication contracts.
