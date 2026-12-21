---
title: "Write and organize Furatena guides"
description: "Start with a Markdown page, give it a place in the sidebar and review the change before publishing."
draft: false
weight: 30
lang: en
type: doc
category: authoring
icon: pencil

cascade:
  type: doc
nav_title: "Authoring"
---

To add a guide to a starter site, save a Markdown file in `content/docs/guides/`.
The filename sets the address. The title at the top sets the name readers see in navigation.

## Topics

| Page | Covers |
|------|--------|
| [[docs/authoring/markdown|Markdown and front matter]] | Titles, layout, cascade, metadata |
| [[docs/authoring/directives|Directives]] | Cards, tabs, admonitions, code blocks |
| [[docs/authoring/navigation|Navigation]] | Weight, sections, sidebar scoping |
| [[docs/authoring/collections|Collections]] | Multi-node pillar pages |
| [[docs/authoring/content-profiles|Content profiles]] | Reusable outlines, heading conventions, review and search |
| [[docs/authoring/lifecycle-workflow|Review and publish an author change]] | Studio, validation, lifecycle, public-output inspection |

## Quick example

```markdown
---
title: Installation
description: Install Furatena and run your first site
layout: doc
weight: 10
tags: [getting-started]
---

Follow the [first guide](/docs/guides/write-a-guide/) before adding a second page.

:::{note}
Front matter `layout: doc` selects the standard documentation view.
:::
```

Save this as `content/docs/guides/install.md` and open `/docs/guides/install/`.
The note uses a [directive](/docs/authoring/directives/).
