# Representative migration pilots

Pilot snapshot: **2026-07-07**. Machine-readable evidence lives in
[`migration-pilots-v1.json`](migration-pilots-v1.json).

These read-only pilots exercised two public repositories at fixed revisions under
CPython 3.14t with `PYTHON_GIL=0`. The published evidence contains aggregate counts and
source-relative construct names only; it contains no copied source content, local paths,
host identity, or actor identity.

## Method

Each repository was shallow-cloned, mounted without modifying its sources, and scanned
with `fura migrate --report --json`. Activation is defined here as the wall-clock time
from invoking the readiness report on an initialized pilot app to receiving its complete
structured result. It is an automated tool-activation measurement, not a claim about a
human's clone-to-first-edit time.

```bash
PYTHON_GIL=0 fura --app-root PILOT_APP migrate --report --json
PYTHON_GIL=0 fura --app-root PILOT_APP migrate --apply-safe --dry-run --json
```

| Corpus | Revision | Sources | Report | Blocking sources | Clean-page rate |
| --- | --- | ---: | ---: | ---: | ---: |
| Public MDX vendor docs | `919e1793` | 953 | 13.53 s | 80 | 873/953 (91.6%) |
| Public Sphinx/MyST parser docs | `aa273e3f` | 28 | 1.27 s | 3 | 25/28 (89.3%) |
| Combined | — | 981 | — | 83 | 898/981 (91.5%) |

The combined first-pass result clears the 90% clean-page readiness target. “Clean” means
that a source has no blocking migration or content error; warnings still require review.
Every remaining finding is grouped by source and an owner field, which defaults to
`unassigned` when the upstream content has no Furatena owner metadata.

## MDX findings

The MDX corpus contained 931 `.mdx` files. Safe dry-run conversion classified 302 files
(32.4%) as reversible conversion candidates and 629 (67.6%) as manual. The largest
unsupported component families were `ResponseField`, `Note`, `Card`, `Update`, `Frame`,
`Badge`, `Tip`, `Steps`, and `CodeGroup`. Internal-link validation produced 244 blocking
findings across 80 sources.

Recommended migration order:

1. Add directive mappings for the repeated presentation primitives.
2. Apply and review the 302 source-preserving safe conversions.
3. Repair internal links before changing navigation.
4. Assign the remaining API-field and custom-component sources to content owners.

## Sphinx and MyST findings

The Sphinx/MyST corpus contained 28 tracked Markdown and RST sources. Its dominant manual
work is extension mapping: `myst-example`, Sphinx version directives, tabs, includes,
list tables, and project roles. Four blocking findings affected three sources: two nested
card-contract violations and two unresolved `{doc}` targets.

RST ingestion requires the optional format dependency:

```bash
pip install 'furatena[formats]'
```

The pilot validated that current docutils 0.23 parses, renders, and contributes headings
and links under Python 3.14t after the adapter compatibility repairs in this change.

## Product gaps converted to regression coverage

The pilots exposed three reproducible product defects, all covered by tests:

- Absolute mount roots were not canonicalized, so filesystem aliases such as macOS
  `/tmp` and `/private/tmp` could break source-relative path calculation.
- A migration report could claim zero findings when a catalog shard failed to load.
- RST parsing did not initialize current docutils settings and read reference attributes
  through an obsolete access pattern.

The remaining unsupported constructs are corpus-specific migration work, not silent
ingestion failures. They stay visible as structured remediation findings with source,
severity, construct, owner, and next action.

## Datadog product documentation

Use the [pinned documentation checkout](https://github.com/DataDog/documentation/tree/720930298b8022bef43133fbff542613a07ae4d8/hugo)
with its static images and Hugo configuration. Keep all output outside the checkout.
Run the all-language inventory first, then build a small English section or remove
`--section logs` for the entire English catalog.

```sh
fura migrate --hugo ./documentation/hugo --dry-run --report-dir ./datadog-review
fura migrate --hugo ./documentation/hugo --locales en --section logs \
  --output ./logs-import --build --report-dir ./logs-review
```

For a partial migration, optionally pass `--hugo-sitemap ./en/sitemap.xml` once
per saved, uncompressed XML urlset. Supply only trusted exports for the source
revision. Furatena never downloads sitemaps or follows sitemap indexes. It keeps
missing destinations on the original HTTPS site only for exact listed paths
under its base URL, after local and reviewed links. The report records these as
`sitemap_count` within `source_hosted_count`. This verifies inventory membership
only. Remote availability and section anchors still need review.

Compare reported pages, missing images and videos, unresolved links and unsupported shortcodes.
Hugo image and figure shortcodes pointing to MP4 or WebM files become inline
video players with native controls. The importer copies referenced local
videos into `theme/assets/imported-videos` and leaves remote URLs external.
Page counts exclude drafts, ignored source files and pages with `build.render: never`.
Simple page path cascades are supported. Review warnings for unsupported exclusions.
The importer reads checked-in Markdown and static files. External integration pages,
live SDK versions and dynamically generated tables need a separate source or review.
Region parameters become visible variables and image cards become text links.
An empty search shell uses built-in search. Authored guides at reserved addresses
move to a reported alternative path, with matching internal links updated.

## Reviewing links in a Hugo import

Start with a report in a separate directory. A previous Hugo build supplies a local
inventory of source-hosted destinations. The importer never copies that HTML.

```sh
fura migrate --hugo ./website --section docs --locales en,zh-cn,ja,ko,fa \
  --hugo-public ./website/public --dry-run --report-dir ./review
```

Check `broken_links.unresolved` before supplying replacements. Each key in
[the Kubernetes example](../examples/kubernetes-hugo-links.json) is an unresolved
root path. Values are root paths or explicitly approved HTTPS links. Some retired
Kubernetes APIs now point to migration guidance or historical material. Review
those choices against your source revision before using the example.

```sh
fura migrate --hugo ./website --section docs --locales en,zh-cn,ja,ko,fa \
  --hugo-public ./website/public --hugo-link-map examples/kubernetes-hugo-links.json \
  --output ./imported --build --report-dir ./review
```

The importer tries published paths, redirects, aliases and the source inventory
before consulting the map. A missing local replacement stays unresolved. A map
fragment replaces the original fragment, and the original query is preserved.
For moved sections, use a key such as `/docs/types/#old` and a local value
such as `/docs/types/#new`. Existing anchors always win. The importer checks
the replacement against the target article, then records accepted changes in
`fragment_rewrites` with their source and reason. Without a rule it uses a
unique heading match, an explicit symbol label, or an equivalent ID on the
reader's translation or default page. A unique case match takes precedence
over punctuation folding. If a translation still has a missing section, it
can inherit a reviewed move from the default page. The importer checks the
replacement on the default page and prefers the translated destination when
it contains the same ID. The `rule` field identifies an inherited map entry.

Dry runs group missing section links in `broken_links.unresolved_fragments`
by target with counts and referring articles. Check these before building
large sites. The final rendered audit covers generated anchors and fallback
copies as well. For local references to qualified API
symbols, it also checks sibling pages for a unique match on both the complete
ID and the symbol title. Review ambiguous IDs in the rendered audit.
Check `rewrites` for entries marked `reviewed` and `unused_link_map` for stale
or unresolved rules. The rendered article audit checks local paths, including
fallback pages. The separate `rendered_links.fragments` section checks IDs and named
anchors inside published articles, including links on the same page.
Its `toc_checked` count identifies how many of those checks came from the
generated table of contents. These can reveal truncated articles even when
no other page links to a missing heading. External
availability still needs a separate check.
