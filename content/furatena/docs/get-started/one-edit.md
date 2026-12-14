---
title: Publish one edit for readers and agents
description: Verify the same guide in a browser, Markdown, search and the catalog.
weight: 2
---

Use free-threaded Python 3.14 in a fresh virtual environment. This example uses the published
package. Keep the publisher separate from the libraries you document so their
dependency ranges can evolve independently.

```sh
pip install furatena==0.5.0
fura init manual --name "Release guide"
cd manual
printf '\nRun the example in a clean environment.\n' >> content/docs/get-started.md
fura check --content-only
fura export --fresh --base-path "" --base-url https://example.org
grep -l 'Run the example in a clean environment' public/docs/get-started/index.html public/docs/get-started.md public/search.json public/catalog.json
```

All four paths appear. One edit reached the HTML page, its Markdown copy, search
and the catalog. Change the sentence, export again and check that the old wording
is gone. Run `fura serve` to browse the guide locally.

Replace the example URL before publishing. For a site under `/manual`, pass
both `--base-path /manual` and `--base-url https://example.org/manual`.
Keep the previous export for rollback.

[Explore the stack](/docs/get-started/stack/) or
[prepare a Pages deployment](/docs/get-started/first-github-pages-deploy/).
