# Cross-head PDF proof

`make pdf-proof` builds the hosted stress page, prints it with Chromium across Letter,
A4, background-on/off, and grayscale profiles, generates native page, collection, and
site PDFs from the same catalog (including Letter and A4 page profiles), rasterizes every
sheet, and writes
`pdf-proof/artifacts/report.json` plus a short `summary.md`.

The local workflow also prints five fixtures from an author server and from the freshly
frozen static export. The operations reference contains ten tables. The publication stress
page contains long code, figures and directives. The authoring guide, shared marketing
page and CLI reference cover documentation, custom cards and the published API tables.
Each pair runs on dark-source Letter, OLED-source A4 with backgrounds disabled and
light-source Letter with simulated grayscale printer colors. The report records the
checkout revision, browser version, authored text digest, page size and annotation URLs.
The PDF workflow artifact name contains the checked-out Git revision.
The `page-letter` report entry points to `native/page-letter/page-*.pdf`.
The `page-a4-grayscale` entry retains `native/page-*.pdf`. Each profile has a separate raster directory.

The report records:

- PDF metadata, physical page counts, outlines, link annotations, and extracted text;
- tagged-PDF and structure-tree diagnostics;
- the source URL, page title, and canonical URL observed by the browser;
- public and protected content sentinels;
- exact sentinel counts, tracking-free annotation destinations, and browser print-state cleanup;
- per-page raster dimensions, visible-ink ratios, dark-pixel ratios, and edge contact;
- regressions for mixed themes, dark print backgrounds, low-ink text-bearing pages,
  clipped edges, and a mostly blank final page.

The dedicated `Cross-head PDF proof` workflow runs when app, content, source
adapter, renderer, template, theme, PDF command, dependency, or proof-harness
inputs change and uploads every PDF, PNG, and report. Unrelated catalog modules
do not start this cross-head job. After a successful Pages deployment, the main
deployment workflow prints and verifies the live `/proof/pdf-stress/` page
again.

## Print hooks for theme authors

The docs layout includes `partials/print_publication.html` once in the shell. Its
CSP-nonced script falls back from `article.prose` to `#page-content`, `#page-root`
and the main element. It temporarily chooses the light theme, cleans tracking parameters
from visible HTTP links and appends a footer with the current document title, canonical
URL and unique external destinations. An external URL already printed as a link label
does not need another listing. Printing, canceling, a full navigation and replacement
of the article restore the original link attributes, labels and theme. The paper rules
still work with JavaScript disabled. Native links and authored labels remain readable.

Keep exceptional print styles in `themes/furatena/assets/css/base/print.css`. Use
`data-print-hidden` for an optional control. The docs rails, TOC, shell navigation,
author and debug controls disappear in print. Ordinary article headers, footers and
navigation remain visible. Documentation tab panels all print, including their labels.
Nested hidden or inert controls and closed disclosure bodies stay hidden, and open
disclosures retain their contents. Give diagrams, custom cards and long tables natural
block heights so the printer can paginate them. The layout supplies table header repetition,
wrapped code identifiers, readable gutter colors and bounded figures.

Sites with a complete shell override should include the print partial once or inherit the
packaged runtime partial. Remove older per-anchor URL annotations and competing print-event
handlers when migrating. The browser proof uses the locked dev group, Playwright Chromium
and Poppler. Run `uv sync --frozen --group dev`, `uv run playwright install chromium` and
`make pdf-proof` from the checkout. The generated matrix and full reports live under
`pdf-proof/artifacts/`.

## Native conformance policy

`config/pdf-proof-baseline.json` contains no native exemptions. Native output must include
marked-content tags and a structure tree, catalog and authored-heading outlines, real link
annotations, truthful physical-page counts, and the required `H1`, `H2`, `P`, `L`, `Table`,
and `Code` structure types. The policy is intentionally narrower than a PDF/UA claim: CI
verifies Furatena's semantic-marked-content-v1 contract, but does not represent the output
as independently certified PDF/UA.

The browser head has no baseline exemptions: it must be tagged and outlined, retain link
annotations and the public sentinel, exclude the protected sentinel, and pass every raster
check.

The native full-site generation leg has a 30-second budget. Generation and verification
durations are retained per artifact in `report.json`, keeping performance drift distinct
from the physical-page and source-node counts.
