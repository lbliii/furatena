---
title: "Set the site name, icons and sharing images in Furatena"
description: Set your Brand Kit, site name, icons, search metadata and social preview images.
draft: false
weight: 30
lang: en
type: doc
tags: [branding, site, favicon, seo, sharing]
category: theming
nav_title: "Branding"
---

A Brand Kit supplies the approved site name, colors, fonts and logo. Without
a kit, use **`site:`** in `docs.yaml` and files in **`theme/assets/branding/`**.

## Site config

```yaml
site:
  name: Furatena
  tagline: Live documentation from markdown
  description: >
    Short string for meta description fallback and Open Graph.
  mark: "F"
  home:
    cta_primary:
      label: Get started
      href: /docs/get-started/
    hero_points:
      - Updates as you edit
      - Built-in search and navigation
  navigation:
    documentation:
      menu_label: Documentation
      links:
        - href: /docs/get-started/
          label: Get started
          blurb: Install and run your first site.
          icon: book-open
```

The starter uses the first letter of the site name. A Brand Kit logo replaces
the text mark.

Templates read **`site_name`**, **`site_home`**, **`site_nav`**, etc. — see
[[docs/reference/docs-yaml|docs.yaml reference]].

## Static assets

| File | Served at |
|------|-----------|
| `theme/assets/branding/favicon.svg` | `/docs-theme/branding/favicon.svg` |
| `theme/assets/branding/favicon-32x32.png` | `/docs-theme/branding/favicon-32x32.png` |
| `theme/assets/branding/site.webmanifest` | `/docs-theme/branding/site.webmanifest` |

`GET /favicon.ico` serves the branding icon for default browser requests.

Update **`site.webmanifest`** `"name"` to match `site.name`.

## Home view

`views/home.html` renders hero CTAs, metrics, and product visual from **`site.home`**.
Markdown body on `_index.md` still drives the prose section below the hero.

## Search and link previews

Set `FURA_BASE_URL` to the public HTTPS address, including any path prefix.
For a static site at `https://docs.example.org/manual`, export with
`--base-url https://docs.example.org/manual --base-path /manual`.
Publish the entire export, including the `og/` directory. The project path
and the document path are separate. For example, when a site is hosted at
`/docs`, its `/docs/` section is published at `/docs/docs/`.

Both built-in layouts put the canonical URL, description, language alternates
when available, and structured data in the initial HTML. The home page uses
`WebSite` and documentation articles use `TechArticle`. Give each page a clear
`title` and a short `description` in front matter. When the description is
empty, the home page uses `site.description` and other pages use the title.

| Sharing destination | Metadata to check | Generated image |
| --- | --- | --- |
| LinkedIn and Facebook | Open Graph title, description, URL, site name, type and image details | 1200 × 630 PNG |
| X (Twitter) | `twitter:card` set to `summary_large_image`, title, description, image and alt text | 1200 × 600 JPEG |
| Slack, Discord, WhatsApp and Messages | Open Graph metadata, with X tags also available | Same public images |

### Choose a background

New sites use **Minimal**, a solid background. To change it, enable the Brand
Kit with `brand: true` in `docs.yaml` and restart the author server. As an
administrator, open **Site settings → Brand kit → Link previews**. Choose
**Minimal**, **Contours**, **Grid**, **Dots** or **Gradient**. Select
**Keep existing site identity, fonts and colors** to use the theme with
your new pattern. Furatena’s own site selects Contours in its starter kit.

Use **Preview link** to check a sample page in both formats. Submit the kit
for review, then restart and rebuild after approval. To edit a kit directly,
set `social_pattern` to `minimal`, `contours`, `grid`, `dots` or `gradient`
at the top level of `brand/brand.yaml`.

### Match the selected theme

Generated images show the site name and page title. When a Brand Kit is active,
the card uses the kit’s light palette, approved name, uploaded heading and body
fonts, and primary logo (SVG, PNG or WebP). Without a primary logo, the card
uses the site’s initial. System fonts use bundled equivalents. Frozen previews
keep the published kit even after a new draft is saved.

When the kit sets `inherit_theme: true` or there is no kit, the card uses the
selected theme and local overrides. The same card is served to everyone,
regardless of browser color preferences. Set
`--fura-bg`, `--fura-text` and `--fura-accent` on `:root` or
`[data-theme="light"]` in your tokens stylesheet. Vanilla uses
`--vanilla-bg`, `--vanilla-text` and `--vanilla-link`.
Use solid hex, RGB or HSL colors. Low-contrast text gets a readable fallback.

For themes without a kit, the title uses the display font and the site name uses the sans font.
Set `theme.fonts.display` and `theme.fonts.sans` or override `--font-display`
and `--font-family-sans`. Declare local files with `@font-face` in the theme.
The renderer prefers weight 700, uses the nearest available normal face,
and falls back to bundled Vera when a font is unavailable. It never
downloads remote assets.

For a logo, place a still `logo.png` in `theme/assets/branding/`. The renderer
also recognizes `mark.png`, `apple-touch-icon.png` and `favicon-32x32.png`,
in that order. Keep the logo within 4096 pixels per side and 5 MB. A short
custom `site.mark` serves as a text alternative if no PNG is available.
For SVG logos, use a Brand Kit or provide a PNG companion.

### Override the artwork

Choose **Custom** to upload a finished 1200 × 630 PNG up to 1 MB. It replaces
the entire card, including the title and logo. The kit stores the image as
`social_image` (for example, `assets/share.png`) and includes it in frozen
builds. Selecting a preset clears this upload from the draft.

The first matching artwork wins. Theme paths are relative to the app
directory and exclude the deployment prefix.

| Scope | File |
| --- | --- |
| Just `/guides/start/` | `theme/social/guides/start/card.png` |
| Just the home page | `theme/social/card.png` |
| Brand Kit default | `social_image` in the approved kit |
| Theme fallback | `theme/social/default.png` |

Remove any fallback artwork to see the selected pattern. For theme files,
supply a still 1200 × 630 PNG of at most 5 MB. Include any branding in the
artwork. Keep key details centered for thumbnail crops. The JPEG drops the
top and bottom 15 pixels. Finished artwork also works for scripts outside
your font's coverage. Restart the server or rebuild after changing theme
assets. The image URLs change when the design changes.

Only pages that anonymous visitors can read and export get generated images.
Keep theme artwork with your theme when deploying a frozen server.
A custom layout can include `partials/head_meta.html` inside its head to
reuse these fields.

### Verify link previews

Every `fura build` checks public documents before replacing the previous
export, including pages reused by an incremental build. No setup is required.
Furatena checks sitemap coverage, canonical URLs and the Open Graph and X tags
in the initial HTML. It decodes both images for each page and checks their
format, dimensions, file size and distinct URLs. If a check fails, correct
the reported page or template and run `fura build --full` again.

If your deployment changes files after export, check the final directory
before uploading it. Keep `catalog.json`, the homepage, the sitemap index
and its shards in that directory. Include the project path in the public URL.

```sh
python -m furatena.catalog.preview_audit ./pages --site-url https://docs.example.org/manual
```

For an additional landing page outside the catalog, add its URL to a sitemap
shard and pass `--extra-page gallery.html`. Repeat the flag for each such page.

These checks use local files. After deployment, open a public page and both
image URLs without signing in. Check an actual share when validating a new
domain because clients can crop or cache images or disable previews.

## Related

- [[docs/get-started/project-layout|Project layout]]
- [[docs/theming/tokens-and-skin|Tokens and skin]]
