---
title: "Control sidebar order and search scope in Furatena"
description: "Set page weights and section roots, then include a sibling directory when its pages are missing from documentation search."
draft: false
weight: 30
lang: en
type: doc
tags: [navigation, sidebar, weight]
category: authoring
nav_title: "Navigation"
---

Furatena builds navigation from the **catalog graph** — folder structure, front matter
`weight`, and section roots. No separate nav config file is required for standard docs trees.

## Organize pages in Studio

Open **Pages** in author mode and choose **…** on an editable Markdown page under
`/docs/` in the default filesystem mount.

- **Navigation** shows the page’s siblings or the pages pinned to its catalog group.
  Drag a row or select it and use the arrows, then choose **Save order**. Studio
  writes `order` (which takes precedence over `weight`) or `journey_order` for a
  pinned group. The outer groups stay in the order configured in `docs.yaml`.
- **Move** changes an individual page’s folder or slug and keeps the old address.
  Section indexes and pages with children stay in place. Check relative links
  and images after moving between folders.
- **Redirects** lists old paths for this page. Add, edit or remove a path and
  save. Each address points directly to the page, even after another move.

Studio saves to the author server. Include all affected files in your review.
The `redirect_from` list in front matter holds exact paths such as
`["/docs/old-start/"]`. The server checks reader access before redirecting.
Static builds write a redirect page for each exported destination.
A real page takes precedence over a redirect at the same address.

## Include a sibling section in search

When a site has a `docs/` directory, placing a page in a sibling directory
such as `tracks/` makes it routable but does not automatically include it in
documentation search. Put `type: doc` in the front matter of each lesson and
its index. Link the lessons from the index so readers can follow them in order.
A shared layout or an index's metadata alone does not opt in the children.
Standalone marketing pages can keep their existing layout.

Compare the public catalog and search index with
[the migration checks](/docs/operations/deploy/#check-navigation-during-a-migration).

## Section hierarchy

Folders under `docs/` become nested sections:

```
docs/
├── get-started/     → section "get-started"
├── concepts/        → section "concepts"
└── reference/       → section "reference"
```

Each `_index.md` is the section landing page. Sibling pages sort by **`weight`** (ascending),
then title.

## Section indexes (`doc_list`)

When a page is a **section root with children**, Furatena infers the `doc_list` view even
if front matter says `layout: doc`:

- Renders a card/list index of child pages
- Uses `views/doc_list.html` unless overridden

Set explicitly when you want control:

```yaml
---
title: Concepts
layout: doc_list
weight: 20
---
```

## Sidebar scoping

On catalog-surface pages (`layout: doc`, `doc_list`, `collection`), the left rail shows
**only the current docs section** — not the entire site tree.

Example: on `/docs/concepts/catalog-graph/`, the rail lists Concepts pages, not Get Started
or Reference siblings at the top level.

## Prev / next

Linear **`nav_next`** and **`nav_prev`** edges connect pages within a section by weight.
Doc pages show sequential reading links in the footer when neighbors exist.

## App-surface navigation

Home, search, and portal pages use the **site top bar** configured in `app/docs.yaml`
under `site.navigation`. Catalog doc pages hide the top bar and use rail-only chrome.

Customize product name, mark, and mega-menu links via `site:` — see
[[docs/get-started/project-layout|Project layout]].

## Portal and federated mounts

With multiple mounts, `/portal/` lists corpora. Prefixed mounts (like `/shared/`) keep their
own section sidebars scoped to that mount's docs tree.

See [[docs/concepts/federation|Federation]].

## Next

→ [[docs/authoring/collections|Collections]] — stitch multiple nodes into one reading surface.
