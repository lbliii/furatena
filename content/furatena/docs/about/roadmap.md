---
title: Roadmap
description: Current work on Furatena’s themes, browser runtime and publishing reliability
draft: false
weight: 30
lang: en
type: doc
tags: [roadmap]
category: about
---

Furatena uses one catalog for the live documentation site, author tooling and static exports. The current work focuses on keeping those surfaces consistent as the UI changes.

## In development

- **Native Kida templates.** The marketing pilot moves the home and marketing pages to ordinary HTML and CSS composed in Kida. A clean installation should render the same pages as the repository application, including with the Lagoon skin. The shared shell and content directives follow in separate changes. [Marketing pilot](https://github.com/lbliii/furatena/pull/622) · [Shared shell](https://github.com/lbliii/furatena/issues/627) · [Directives](https://github.com/lbliii/furatena/issues/628)
- **Stable htmx 4.** The default currently serves the vendored 2.x runtime. The stable 4.0.2 candidate needs browser proof for navigation, Back, the page title and live author updates while someone is editing. It also needs a tested 2.x rollback. [Candidate checks](https://github.com/lbliii/furatena/issues/626) · [Rollback baseline](https://github.com/lbliii/furatena/issues/625)
- **Publishing reliability.** A failed static export should restore the process settings it changed, so the next export can publish under its own URL and base path. Browser print and PDF remain supported presentation targets as the UI evolves. [Export recovery](https://github.com/lbliii/furatena/issues/629) · [Print and PDF work](https://github.com/lbliii/furatena/issues/429)

Furatena is public and MIT-licensed. The distribution decision establishes PyPI for the Python package and Railway as a hosted option. [Distribution decision](https://github.com/lbliii/furatena/blob/main/docs/OSS_DISTRIBUTION_DECISION.md)

The [maintainer roadmap](https://github.com/lbliii/furatena/blob/main/docs/ROADMAP.md) links the current work and its acceptance checks. Earlier waves delivered content and presentation IR, search, inventories, freeze and static export. [Delivery history](https://github.com/lbliii/furatena/blob/main/docs/ROADMAP_HISTORY.md)
