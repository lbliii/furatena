---
title: Dual IR
description: Content IR from Patitas and Presentation IR from Kida views
draft: false
weight: 20
lang: en
type: doc
tags: [content-ir, patitas, kida]
category: concepts
---

In the [first guide](/docs/get-started/one-edit/), **Add a checkpoint**
becomes a heading on the page and a link target in the catalog.
Changing the site header leaves that link intact. Changing the Markdown
heading can change the link.

Furatena keeps two descriptions of the page. Each is an *intermediate
representation* (IR), a structure a program can read before it produces HTML.

- **Content IR** records the headings, links and directives Patitas finds in Markdown.
  Search and the table of contents can use those headings directly.
- **Presentation IR** records the blocks in a Kida template and the data they expect.
  Furatena can check that the template supplies the regions the reader needs.

The [catalog graph](/docs/concepts/catalog-graph/) connects the document to its view.

```mermaid
flowchart LR
  MD[Markdown]
  P[Patitas]
  CIR[Content IR]
  BH[body_html]
  KV[Kida views]
  PIR[Presentation IR]
  PR["#page-root HTML"]

  MD --> P --> CIR --> BH
  KV --> PIR --> PR
  CIR -.->|"TOC, search, lint"| PR
```

Backlinks, lint checks, live reload and agent queries also use the catalog.

See the design doc [Dual IR](https://github.com/lbliii/furatena/blob/main/docs/DUAL_IR.md) in the repository.
