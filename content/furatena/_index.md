---
title: The docs platform your agent runs end to end.
description: Your agent can draft, publish, test, measure, and fix your docs, with proof each step worked.
layout: home
weight: 100
type: page
draft: false
lang: en
keywords: [furatena, Markdown, documentation testing, documentation search, technical documentation, agent documentation, knowledge graph]
category: home
---

[Get started](/docs/get-started/) or [Connect your agent](/docs/operations/consume-agent-outputs/).

## What your agent can do with your docs

- [Draft](/docs/authoring/lifecycle-workflow/) — Your agent creates a private draft from text it writes. Readers won't see the draft.
- [Publish](/platform/) — Your agent previews the public page and publishes it after confirmation. One build produces the website, Markdown copies and search.
- [Test](/product/testing/) — Your agent checks links and content, and checks which pages your questions lead to.
- [Measure](/docs/operations/docs-quality/) — Your agent finds gaps in your docs and compares checks before and after a change.
- [Fix](/docs/authoring/lifecycle-workflow/) — Your agent finds stale content, shows you the edit and validates the page after the fix.
- [Studio](/product/studio/) — Edit a page yourself in the browser and share the draft for review.

## Reader questions

Eight libraries. Eight questions.

The intended guide ranked first in 1 of 8 searches before the fix and 8 of 8 afterward.

Each question has an expected destination. Our browser tests fail if the first result points anywhere else.

### How do I pass data to a slot?

- **Before** Guide ranked 12th. The first result was [TokenType.DATA](https://lbliii.github.io/kida/api/kida/tokens/#kidatokenstokentypedata).
- **After** Guide ranked 1st. The first result was [Scoped Slots](https://lbliii.github.io/kida/docs/advanced/scoped-slots/#scoped-slots).

The guide was there all along. Repeated names in the API reference pushed it down the list.

[Try it on Kida](https://lbliii.github.io/kida/search/?q=How+do+I+pass+data+to+a+slot%3F)

### How do I update search results without reloading the page?

- **Before** Guide ranked 8th. The first result was [LayoutChain.domain_layers](https://lbliii.github.io/chirp/api/chirp/pages/types/#chirppagestypeslayoutchaindomain_layers).
- **After** Guide ranked 1st. The first result was [Build live search](https://lbliii.github.io/chirp/docs/get-started/search/).

The guide shows how to update just the results while the cursor stays in the search field.

[Try it on Chirp](https://lbliii.github.io/chirp/search/?q=How+do+I+update+search+results+without+reloading+the+page%3F)

### How do I build a table of contents from Markdown headings?

- **Before** Guide ranked 10th. The first result was [Markdown.profile](https://lbliii.github.io/patitas/api/patitas/#patitasmarkdownprofile).
- **After** Guide ranked 1st. The first result was [Quickstart](https://lbliii.github.io/patitas/docs/get-started/quickstart/).

The guide calls it a menu. Search now connects that wording with “table of contents.”

[Try it on Patitas](https://lbliii.github.io/patitas/search/?q=How+do+I+build+a+table+of+contents+from+Markdown+headings%3F)

### How do I preview my first page locally?

- **Before** Guide ranked 6th. The first result was [Look up a page rule](https://lbliii.github.io/plume/docs/pages/#look-up-a-page-rule).
- **After** Guide ranked 1st. The first result was [Check and render the entry](https://lbliii.github.io/plume/docs/get-started/#check-and-render-the-entry).

The guide uses the word “render.” A search for “preview” now finds the command.

[Try it on Plume](https://lbliii.github.io/plume/search/?q=How+do+I+preview+my+first+page+locally%3F)

### How do I start a QUIC handshake?

- **Before** Guide ranked 5th. The first result was [Start Here](https://lbliii.github.io/zoomies/docs/#start-here).
- **After** Guide ranked 1st. The first result was [Client connect](https://lbliii.github.io/zoomies/docs/concepts/connection-lifecycle/#client-connect).

The first link now opens at the call that starts the handshake.

[Try it on Zoomies](https://lbliii.github.io/zoomies/search/?q=How+do+I+start+a+QUIC+handshake%3F)

### How do I expose my CLI commands as MCP tools?

- **Before** Guide ranked 3rd. The first result was [CLI.asgi_app](https://lbliii.github.io/milo-cli/api/milo/commands/#milocommandscliasgi_app).
- **After** Guide ranked 1st. The first result was [How discovery works](https://lbliii.github.io/milo-cli/docs/build-clis/mcp/#how-discovery-works).

The first link explains how Milo makes commands available to an AI agent.

[Try it on Milo](https://lbliii.github.io/milo-cli/search/?q=How+do+I+expose+my+CLI+commands+as+MCP+tools%3F)

### How do I highlight specific lines of code?

- **Before** Guide ranked 3rd. The first result was [HighlightTiming](https://lbliii.github.io/rosettes/api/rosettes/profiling/#rosettesprofilinghighlighttiming).
- **After** Guide ranked 1st. The first result was [Highlight specific lines](https://lbliii.github.io/rosettes/docs/highlighting/line-highlighting/#highlight-specific-lines).

The example shows how to mark a line of code. The old result measured how long highlighting took.

[Try it on Rosettes](https://lbliii.github.io/rosettes/search/?q=How+do+I+highlight+specific+lines+of+code%3F)

### How many workers should I run?

- **Before** Guide ranked 1st. The first result was [How many database connections can the workers open?](https://lbliii.github.io/pounce/docs/deployment/workers/#how-many-database-connections-can-the-workers-open).
- **After** Guide ranked 1st. The first result was [How many Uvicorn or Pounce workers do I need?](https://lbliii.github.io/pounce/docs/deployment/workers/).

The right guide came first both times. The old link skipped the advice to start with one worker and jumped to database limits.

[Try it on Pounce](https://lbliii.github.io/pounce/search/?q=How+many+workers+should+I+run%3F)

### How we tested site search

We recorded the first result and the rank of the intended guide on each site. We repeated the searches on phone and desktop screens after upgrading from Furatena 0.8.2 to 0.8.3. Live results can change as the docs evolve.

[See the test cases](https://github.com/lbliii/furatena/blob/v0.8.3/tests/fixtures/reader-questions.json) · [Run the checks](https://github.com/lbliii/furatena/blob/v0.8.3/tests/README.md#reader-questions-across-libraries)

## One Markdown file, for people and agents

Add a section to a guide. Furatena builds the web page and adds the section to search and to the catalog your agent reads.

## Add a checkpoint

In `write-a-guide.md`, give readers a way to check their work.

```markdown
## Add a checkpoint

Show readers how to tell a command worked.
After `mkdir reports`, ask them to run `ls` and look for `reports`.
```

The published page reads like this.

> Show readers how to tell a command worked. After `mkdir reports`, ask them to run `ls` and look for `reports`.

Search for "Add a checkpoint" to find the guide. An agent can use the catalog to link straight to this heading. [See what an agent found →](/proof/#read-the-sample-report)

## A docs system your agent works inside

Most docs tools add AI to a docs site. Furatena is a docs system your agent works inside. In Furatena, your agent works on the docs themselves through MCP or the `fura` CLI. Furatena previews authoring changes by default and requires confirmation before writing.

Bring existing docs from MDX or import a Hugo site. [See how migration works](/migration/).

## Inspect a search result

Compare recorded local searches before and after a search fix. These checks measure retrieval. They don’t grade a model’s answer. [Inspect the evidence →](/proof/)

The **Search report / Furatena docs** report uses a local MCP server and the latest docs.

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

## Ways to use Furatena

- [Release checks](/use-cases/release-checks/)
- [Developer onboarding](/use-cases/developer-onboarding/)
- [API changes](/use-cases/api-changes/)
- [Technical support](/use-cases/technical-support/)
- [Migration](/migration/)

## One guide. Two teams. Different releases.

Check that each team finds the instructions for its own release.

[Explore the enterprise pilot](/enterprise/)
