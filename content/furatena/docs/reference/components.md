---
title: Kida component reference
owner: platform-docs
reviewed_at: "2026-12-05"
description: Live button links, cards, callouts, and tabs with source examples for theme authors.
draft: false
weight: 35
lang: en
type: doc
layout: doc
tags: [kida, directives, cards, tabs]
category: reference
---

## Cards

Give readers a choice between destinations. Each card links to its guide.

:::{cards}
:columns: 2
:gap: medium

:::{card} Adjust colors and type
:link: /docs/theming/tokens-and-skin/
Change the reading measure, type scale, and color palette.
:::{/card}

:::{card} Set your site branding
:link: /docs/theming/branding/
Choose a wordmark and icons for the site header.
:::{/card}

:::{/cards}

## Callouts

:::{note}
Preview a new accent color in both light and dark mode.
:::

:::{warning}
A color-only status can disappear in print. Give each status a text label.
:::

## Tabs

Focus a tab and press the Left or Right arrow to switch. Home and End select the first and last tabs.

::::{tabs}
:::{tab} Live preview
Run `fura serve --author` to inspect edits as you make them.
:::{/tab}
:::{tab} Static export
Run `fura freeze`, then `fura export` to see what readers receive.
:::{/tab}
::::{/tabs}

## Source examples

### Button links in a Kida template

Import the docs layout’s button and cluster, then pass each link its label and destination.

```kida
{% from "components/marketing.html" import marketing_button, marketing_cluster %}
{% call marketing_cluster(gap="sm") %}
{{ marketing_button("Read the directives guide", "/docs/authoring/directives/") }}
{{ marketing_button("Customize a view", "/docs/theming/views-overrides/", variant="secondary") }}
{% end %}
```

### Cards in Markdown

```markdown
:::{cards}
:columns: 2
:gap: medium

:::{card} Adjust colors and type
:link: /docs/theming/tokens-and-skin/
Change the reading measure, type scale, and color palette.
:::{/card}

:::{card} Set your site branding
:link: /docs/theming/branding/
Choose a wordmark and icons for the site header.
:::{/card}

:::{/cards}
```

### Callouts in Markdown

```markdown
:::{note}
Preview a new accent color in both light and dark mode.
:::

:::{warning}
A color-only status can disappear in print. Give each status a text label.
:::
```

### Tabs in Markdown

```markdown
::::{tabs}
:::{tab} Live preview
Run `fura serve --author` to inspect edits as you make them.
:::{/tab}
:::{tab} Static export
Run `fura freeze`, then `fura export` to see what readers receive.
:::{/tab}
::::{/tabs}
```

With JavaScript disabled, both labeled panels remain readable. Print also includes both panels.
