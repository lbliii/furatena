---
title: Make it yours
description: Replace the tutorial with your own guide and keep the release check working.
weight: 80
---

# Make it yours

Work in a local copy and commit your work to Git first. Keep this page open
or copy the instructions before you remove the lessons.

## Write your first page

Create `content/docs/guides/reports.md` with this example, or use your own guide.

```markdown
---
title: Reports
description: Find your exported reports.
weight: 10
---

# Reports

## Find an export

Open the Reports folder and look for a file with today’s date.
```

Link to it from `content/docs/guides/_index.md` with
`[Reports](/docs/guides/reports/)`. Open the page and copy the heading link.

## Protect the new bookmark

Replace the contents of `questions.json` with the following example.
For your own guide, change the question, source file and destination.
Use the site path without a hostname or hosting prefix.

```json
{
  "version": 1,
  "cases": [{
    "id": "find-export",
    "question": "Where is my exported report?",
    "edition": "latest",
    "targets": ["/docs/guides/reports/#find-an-export"],
    "source": "content/docs/guides/reports.md",
    "required": ["link"],
    "optional": ["search", "agent"]
  }]
}
```

This page has no runnable example, so both the `example` file and its entry
in `optional` are gone. Build and confirm **link: passed** before removing anything.

```sh
@@BUILD@@
@@SITE_EVALS@@
```

## Replace the demo

1. Set `site.name` in `docs.yaml`. Keep the presentation settings. Under
   `site.home`, point the primary action to your guide and the secondary one to the docs index.
2. Change the title, description and heading in `content/_index.md`. Keep `layout: home`.
3. Replace the text and links in `content/docs/_index.md` and `content/docs/guides/_index.md`.
   Keep a link to your new guide in each.
4. After saving the examples you want, remove the sample files `get-started.md`,
   `guides/write-a-guide.md`, `guides/check-a-guide.md`, `guides/make-it-yours.md`
   and the sample pages under `reference/` from `content/docs/`. Keep your own pages.
   Update the README.

For the Reports example, replace just the `site` section in `docs.yaml` with this block.

```yaml
site:
  name: Field reports
  home:
    cta_primary:
      label: Find a report
      href: /docs/guides/reports/
    cta_secondary:
      label: Browse docs
      href: /docs/
```

Rebuild and check the result. Open the homepage, follow both actions and
search for your new heading. Confirm the previous lessons are gone from
search and from the Markdown files in `public/`.

```sh
@@BUILD@@
@@CHECK@@
@@SITE_EVALS@@
```

## Publish when ready

For GitHub Pages, select **GitHub Actions** under **Settings → Pages** in
your repository. Push the project to the default branch when you want it public.
The included workflow checks your bookmark and publishes the site at the
repository URL. Look in **Actions → docs** for the address.

To rehearse a project site under `/manual/` locally, run these commands.
Open `http://127.0.0.1:8002/manual/` and check the links. Stop the preview
with Ctrl+C. This separate build leaves `public/` untouched.

```sh
@@BUILD@@ .docs-cache/preview/manual --base-path /manual --base-url http://127.0.0.1:8002/manual
@@PREVIEW_EVALS@@
uv run python -m http.server 8002 --bind 127.0.0.1 --directory .docs-cache/preview
```
