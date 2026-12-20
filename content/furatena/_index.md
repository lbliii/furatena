---
title: Publish a guide from Markdown.
description: Furatena builds a searchable website from your guides. Readers can download each page as Markdown. Tools can look up any heading in the catalog.
layout: home
weight: 100
type: page
draft: false
lang: en
keywords: [furatena, Markdown, documentation publishing, technical documentation, agent documentation, knowledge graph]
category: home
---

[Publish your first guide](/docs/get-started/one-edit/) or [browse the docs](/docs/).

## Add a checkpoint

In `write-a-guide.md`, give readers a way to check their work.

```markdown
## Add a checkpoint

Show readers how to tell a command worked.
After `mkdir reports`, ask them to run `ls` and look for `reports`.
```

The published page reads like this.

> Show readers how to tell a command worked. After `mkdir reports`, ask them to run `ls` and look for `reports`.

Search for “checkpoint” to find the guide. A support tool can use the catalog to link straight to this heading. [See a search report →](/proof/#read-the-sample-report)

## What happens after you save?

- [Publishing](/platform/) — Compare a page on this site with its Markdown copy and catalog entry.
- [Agent readiness](/agents/) — Try a question your readers ask. Check which passage an agent finds.
- [Editions](/product/editions/) — Give readers a stable link to the instructions for their release.
- [Studio](/product/studio/) — Correct a page in the browser and share the draft for review.

## Agent readiness

Compare recorded local searches before and after a search fix. These checks measure retrieval. They don’t grade a model’s answer. [Inspect the evidence →](/proof/)

The **Agent readiness / Furatena docs** report uses a local MCP server and the latest docs.

### Where are the Furatena installation and environment setup steps?

The installation guide ranked second. The installation guide now ranks first. Its verification section includes the commands a developer can run.

```bash
uv run fura --help
uv run fura theme list
```

[Installation / Verify the install](/docs/get-started/installation/)

### Where is the Furatena release history?

The first three hits were API pages. The release index existed, but search skipped guides outside the docs directory. With explicitly marked guides included in search, the release index ranks first. The question and the source material stayed the same.

```text
Expected     /releases/
First hit    /api/furatena/catalog/operation_lease/
Recheck      /releases/
```

[Open the expected page](/releases/)

### How do I configure the built-in Furatena hosted control-plane billing console?

The question asks about a feature that doesn’t exist. Related words returned unrelated pages. An agent needs to say it lacks evidence. The revised search discarded weak matches. A model still needs to recognize that it lacks evidence.

```text
Expected     No matches
First hit    /docs/
Returned     No matches
```

**No match, as expected.** [How the check works](/agents/)

## How teams use Furatena

- [Developer onboarding](/use-cases/developer-onboarding/)
- [API changes](/use-cases/api-changes/)
- [Technical support](/use-cases/technical-support/)
- [Migration](/migration/)

## One guide. Two teams. Different releases.

See how one team can keep an older guide while another upgrades.

[Explore the enterprise pilot](/enterprise/)
