---
title: Tokens and skin
description: Choose the Vanilla palette, customize Docs or build your own layout
draft: false
weight: 10
lang: en
type: doc
tags: [theming, tokens, vanilla]
category: theming
---

The **Docs layout** owns search, the section tree, reading tools, syntax
highlighting and mobile navigation. **Vanilla** is the one bundled skin. It
adds colors, type and focus styles. The two settings are independent.

## Start with Vanilla

Run `fura init manual`, then `cd manual`. The generated `docs.yaml` includes
these settings. Keep the rest of the file when trying any example below.

```yaml
presentation:
  layout: docs
  skin: vanilla
```

Use Brand Kit for colors, typography and logos. To add CSS without copying
templates, run `fura theme init presentation/local --type override`. Add
`overrides: [local]` under `presentation` and edit `presentation/local/styles.css`.
For example, give reader links a custom accent in light and dark mode.

```css
body.fura-root[data-fura-presentation] {
  --accent: light-dark(#135b45, #83e4bc);
}
```

## Give Docs a different design

Keep `layout: docs`. Remove `skin` and use a local override for your own
stylesheet and selected templates. To replace just the header, declare a
template root and the templates capability in that pack, then supply
`partials/docs_shell_nav.html`. Keep the reader hooks on the article.
See [[docs/theming/views-overrides|Views and overrides]].

For a reusable skin, run `fura theme init presentation/ink --type skin`.
Select `skin: ink` instead of Vanilla. Review the generated script before
granting `trusted_capabilities: [scripts]` under `presentation`. The Docs
reader itself needs no pack script permission.

## Build an independent layout

Run `fura theme init presentation/own --type layout`. Set `layout: own` and
remove the skin and any overrides that assume Docs markup. The generated
pack owns its views. Opt into shared reader features per view using
`runtime/reader.html`, `partials/reader_tools.html` and `data-reader-article`.
The separate `layout: vanilla` option selects a minimal semantic layout.
Choose `layout: docs` with `skin: vanilla` for the full default reader.

## Check a change or upgrade

Run `fura theme list` to list installed skins and `fura theme inspect` to see
the active layers. Run `fura check --content-only --warnings-as-errors` and
`fura export --fresh`. Check a deep link, search, light and dark mode, keyboard
focus and the mobile drawer under the deployment base path.

A retired skin setting emits a warning and resolves to Vanilla. Update the
setting named in the warning. Keep your own template and branding files.
Remove unused script grants after reviewing the remaining packs.

## Related

- [[docs/theming/views-overrides|Views and overrides]]
- [[docs/reference/docs-yaml|docs.yaml reference]]
