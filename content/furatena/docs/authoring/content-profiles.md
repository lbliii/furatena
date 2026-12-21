---
title: Set section conventions with content profiles
description: Generate Markdown outlines, check a team's section conventions, and find a section by its purpose.
weight: 42
lang: en
type: doc
category: authoring
profile: how-to
---

# Set section conventions with content profiles

A tutorial can call its first section *Before you begin* and another can use
*Requirements*. A content profile tells Furatena that both sections describe
prerequisites. Authors keep ordinary Markdown headings and readers can search
using either vocabulary.

## Prerequisites

Use a local Furatena site with a Markdown content root. Run the examples from
the project root. For a different app directory, pass `--app-root PATH` before
the command. Back up edits before starting a new Studio outline.

## Choose a starting point

List the profiles available in this project.

```bash
fura author profiles
```

Find the `how-to` row. With the built-in settings, `Procedure*` and
`Verify your work*` are required. The stars appear in the command output
only. Leave them out of your Markdown headings.

To use those checks on a guide, add `profile: how-to` to its front matter.
The `layout`, `type`, tags and URL do not select a profile.

| Starter | Required sections |
| --- | --- |
| `tutorial` | What you'll build, Prerequisites, Procedure, Verify your work |
| `how-to` | Procedure, Verify your work |
| `explanation` | How it works |
| `reference` | Syntax |
| `troubleshooting` | Symptoms, Cause, Resolution, Verify your work |
| `migration` | What changed, Procedure, Verify your work |

## Adapt the outline

Add a top-level `profiles` mapping in `docs.yaml`. This example gives the
team's labs their own names for two sections.

```yaml
profiles:
  lab:
    extends: tutorial
    severity: warning
    sections:
      - role: prerequisites
        title: Before you begin
        aliases: [Prerequisites, Requirements]
      - role: verification
        title: Prove it
        aliases: [Check the result]
```

An extension starts from a built-in profile. Existing roles keep their position
and unspecified settings. A supplied alias list replaces the inherited list.
New roles go at the end. To reorder or remove sections, define an ordered
`sections` list without `extends`. Reusing a starter name replaces that
starter. Set a name to `false` to disable it. Existing pages naming a disabled
profile report an error.

A section requires a unique `role`. Give it a plain-text `title` and optionally
`aliases`, `required: true` or `repeatable: true`. One repeatable role may
omit its title. It receives all otherwise unmatched second-level headings.
This lets a procedure use task-specific headings such as *Create the project*
and *Run the server*. Without that role, extra headings are allowed and ignored.

## Create a draft

```bash
fura author new docs/first-lab --profile lab --dry-run
```

Review the diff, then replace `--dry-run` with `--yes` to create a draft.
In the docs layout, the new page form in Author Studio offers the same
profiles. **Start fresh** replaces the editor contents. Save a draft to
refresh the section checklist. A save preserves unfinished work even when
the checklist has findings.

You can also add `profile: lab` to an existing page. This example satisfies
the required roles.

```markdown
---
title: Send a first request
profile: lab
---

## What you'll build

A client that requests the home page.

## Requirements

Install the example client.

## Send a request

Run the client against the local site.

## Prove it

Check that the server returned a successful response.
```

## Verify your work

Run `fura check --content-only`. Furatena checks top-level Markdown H2 headings
in order, ignoring case, repeated spaces, nested headings and code examples.
It reports missing and empty required sections, unexpected repetitions and
out-of-order sections. It checks structure only. A human still needs to judge
whether the instructions are correct.

Start with warnings. Use `--warnings-as-errors` to enforce all warnings in CI
or set `severity: error` for one profile. Strict findings on a public page
block a fresh freeze. Local checks include unfinished drafts. An unknown
profile is always an error.

Run `fura author profiles --json` locally for the resolved profiles, source
paths, matches, line numbers, findings and coverage. Compare `data.profiled`
with `data.total` for adoption and `data.conforming` with `data.profiled` for
consistency. The report includes private sources and belongs in the author
workspace. Use the check command for a failing CI exit code.

## Next steps

Restart the server after changing configuration and refresh the export with
`fura build --full`. Search for the page topic plus *prerequisites*.
The result can link to *Requirements* using its existing fragment. Names,
roles and aliases on indexed sections are public search vocabulary. Keep
private instructions out of them.

See [[docs/authoring/lifecycle-workflow|Review and publish an author change]]
for the separate publication workflow.
