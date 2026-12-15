# Vanilla layout

Select `presentation: {layout: vanilla}` for a neutral reader with system typography,
light and dark colors, and one layout stylesheet. No skin is required.

On wide screens, the documentation tree and page outline flank the article. On small
screens, follow **Browse documentation** or **On this page** to open the corresponding
links. **Back to content** returns focus to the article.

Navigation and live GET search work without JavaScript. Static sites with search enabled
use the exporter's search script to query the local index. Vanilla loads no htmx bundle.
It shares the catalog, heading anchors, visibility rules and search data with Docs.

Individual views can opt into Furatena’s reading tools. Mark the article with
`data-reader-article`, include `partials/reader_tools.html` beside it, and include
`runtime/reader.html` once in `body_after`. Other views retain their native links
and forms. No Docs template or skin is required.
