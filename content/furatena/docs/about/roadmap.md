---
title: "Furatena roadmap for publishing and search"
description: Product priorities for reviewed publishing, cited answers and versioned API documentation
draft: false
weight: 30
lang: en
type: doc
tags: [roadmap]
category: about
nav_title: "Roadmap"
---

Furatena’s first product priority is to let a writer submit a Studio edit, share a protected preview with a reviewer, and publish the approved revision. The catalog already powers the reader, source editor and exports. The proposed milestones connect those pieces into workflows a team can use each week.

## Product priorities

1. **Review and publish.** A writer and a reviewer can follow the same change from a browser edit to a protected preview, the published site and a working rollback.
2. **Answer and improve.** Readers can get a cited answer for their edition. A docs owner can see an unanswered question, publish a correction and verify that the reader can now resolve it.
3. **Make the first API call.** A developer can try an authenticated sandbox request and run a matching example with the team’s existing SDK. For an API-first pilot, this comes immediately after reviewed publishing.

Migration is a one-time step in an adopter pilot. Teams can use AI-assisted conversion and verify URLs, examples and visibility before directing readers to the new site. The [feature inventory](https://github.com/lbliii/furatena/tree/main/docs/feature-inventory) distinguishes working capabilities, pilots and gaps. The [maintainer roadmap](https://github.com/lbliii/furatena/blob/main/docs/ROADMAP.md) gives the acceptance checks for each proposed milestone.

## Runtime and distribution

The reader and its component library use Kida templates. The stable htmx 4 profile is opt-in, and static and PDF remain supported outputs. [Component reference](/docs/reference/components/) · [Browser profile](https://github.com/lbliii/furatena/blob/main/docs/HTMX4_CANDIDATE.md) · [Print and PDF](https://github.com/lbliii/furatena/blob/main/docs/PDF_PROOF.md)

Furatena is public and MIT-licensed. The distribution decision establishes PyPI for the Python package and Railway as a hosted option. [Distribution decision](https://github.com/lbliii/furatena/blob/main/docs/OSS_DISTRIBUTION_DECISION.md)

Earlier waves delivered content and presentation IR, search, inventories, freeze and static export. [Delivery history](https://github.com/lbliii/furatena/blob/main/docs/ROADMAP_HISTORY.md)
