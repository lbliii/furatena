---
title: Publish one edit for readers and agents
description: Verify the same guide in a browser, Markdown, search and the catalog.
weight: 2
---

This example uses the published package. The first command downloads free-threaded
Python 3.14 and Furatena. Keep the publisher separate from the libraries you document so their
dependency ranges can evolve independently.

```sh
uvx --python 3.14t --from furatena fura init manual --name "Release guide"
cd manual
printf '\nRun the example in a clean environment.\n' >> content/docs/get-started.md
uv run fura check --content-only
uv run fura build --full --base-path "" --base-url https://example.org
grep -l 'Run the example in a clean environment' public/docs/get-started/index.html public/docs/get-started.md public/search.json public/catalog.json
```

All four paths appear. One edit reached the HTML page, its Markdown copy, search
and the catalog. Change the sentence, export again and check that the old wording
is gone. Run `uv run fura serve` to browse the guide locally.

Replace the example URL before publishing. For a site under `/manual`, pass
both `--base-path /manual` and `--base-url https://example.org/manual`.
Keep the previous export for rollback.

[Explore the stack](/docs/get-started/stack/) or
[prepare a Pages deployment](/docs/get-started/first-github-pages-deploy/).
