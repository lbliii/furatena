---
title: "Migrate MDX from Docusaurus or Mintlify to Furatena"
nav_title: Migrate from JS docs
owner: devrel
reviewed_at: "2026-07-07"
description: Move MDX-heavy docs from Mintlify, Fern, Docusaurus, or custom React stacks into Furatena.
weight: 35
lang: en
type: doc
tags: [migration, mdx, mintlify, fern, docusaurus]
category: operations
---

# Migrate MDX from Docusaurus or Mintlify to Furatena

Take a copy of one guide that contains both prose and an interactive example.
Your first decision is which pieces can move unchanged and which need a
replacement. Keep your original site available until you can compare the two.

## First pass

For a Docusaurus project, start with a file that uses [React components in MDX](https://docusaurus.io/docs/markdown-features/react).
For Mintlify, try a page with a callout and an embedded demo.

### Try one MDX page

With [Furatena installed](/docs/get-started/installation/), save this small
example as `install.mdx` in an empty directory.

```mdx
---
title: Install
---

<Note>
Restart the server after upgrading.
</Note>
```

Preview the change. Check that the report lists `risk` as `safe` and
`manual_count` as `0` before running the second command.

```sh
fura migrate --apply-safe install.mdx --dry-run --json
fura migrate --apply-safe install.mdx --json
```

Open `install.md` next to the untouched `install.mdx`. The sentence now
sits inside a `:::note` directive. Run the second command again. The
status is `unchanged`.

Now copy the **original** to `demo.mdx` and add `<ExampleRunner />` on
a separate line at the end. Run the same preview on the new file.

```sh
fura migrate --apply-safe demo.mdx --dry-run --json
```

```text
install.mdx → Note alone            → safe to create install.md
demo.mdx    → Note + ExampleRunner  → manual review, no demo.md
```

The second report names `ExampleRunner`. Decide whether readers need a
working demo, a link to one or a static example. After publishing, try
asking “What do I restart after upgrading?” Check the returned source as
well as the answer. [Trace an incorrect citation](https://furatena.dev/agents/#why-an-agent-cites-the-wrong-page) if the
agent opens the wrong guide. If the published page itself is missing,
[check the deployment path and built files](https://furatena.dev/docs/get-started/first-github-pages-deploy/#troubleshooting)
before debugging search.

### Review the rest of the site

For a read-only migration readiness report across mounted sources:

```bash
fura migrate --report
fura migrate --report --json
```

The report groups check and compatibility findings by severity, source path,
construct, owner, and suggested action. Its remediation plan additionally groups
every item by ecosystem and risk (`safe`, `review`, `manual`, or `blocking`). It
includes broken internal or cross-mount links, unresolved reference roles,
directive compatibility gaps, and embedded MDX/RST/MyST constructs that need
mapping or manual cleanup.

## Safe automated remediation

Preview only deterministic, reversible MDX conversions:

```bash
fura migrate --apply-safe --dry-run --json
```

Apply the approved safe set:

```bash
fura migrate --apply-safe --json
```

Safe mode creates a canonical `.md` sibling only when the converted document is
parse-clean, contains no unmapped JSX component, and has no conflicting target.
It never deletes the `.mdx` source and never overwrites an existing `.md` file.
Deleting the generated sibling is therefore the complete rollback. Repeating the
command is idempotent; a matching sibling is reported as `unchanged`.

Anything ambiguous remains a manual blocker under
`fura.migration.remediation.manual`. The structured result names its source and
reason, while `fura migrate --report --json` supplies the owner, ecosystem, risk,
and recommended action for backlog routing.

By default, `.mdx` files become `.md` siblings and the source `.mdx` file is removed.
Use `--keep-mdx` while evaluating:

```bash
fura migrate --keep-mdx
```

## What gets converted

| MDX shape | Furatena output |
|-----------|-----------------|
| Capitalized JSX block | Lowercase Patitas directive block |
| JSX attributes | Directive options |
| Self-closing JSX component | Empty directive block |
| Markdown content | Preserved as markdown |

Unmapped JSX components are reported as warnings so you can choose whether to add a
directive handler, rewrite the content, or keep the page as HTML.

## Compatibility diagnostics

`fura check` reports format compatibility gaps before migration:

| Source construct | Behavior |
|------------------|----------|
| MDX JSX component matching a Furatena directive | Recorded as mapped compatibility metadata |
| MDX JSX component without a directive mapping | Warning with source line and migration action |
| RST admonition directive | Recorded as mapped Content IR directive metadata |
| RST directive without a Furatena directive contract | Warning with source line and adapter behavior |
| RST role such as `:py:class:` | Warning that the target is not resolved through Furatena inventories |
| MyST directive fence such as ```` ```{note}```` | Lowered to a Patitas directive when registered |
| MyST ref/doc roles | Lowered to markdown links and included in Content IR links |
| Unsupported MyST roles or directives | Warning with source line and adapter behavior |

Use these warnings as the first triage list for custom directive mappings or manual
cleanup. They are intentionally conservative: rendered HTML can still work while the
diagnostic tells you which constructs are not yet native Furatena contracts.

## Platform notes

| Source | Migration path |
|--------|----------------|
| Mintlify | Import the docs tree, convert MDX components, move navigation into `docs.yaml (inline mounts)` and front matter weights |
| Fern | Keep API/reference content as markdown or generated autodoc, then expose `/catalog.json` and `/tools.json` for agents |
| Docusaurus | Migrate docs/blog MDX first, then replace sidebars with Furatena catalog sections |

## Validate after migration

```bash
fura check --content-only --warnings-as-errors
fura query --directive cards
fura serve
```

The goal is not one-shot magic. The goal is to make the first conversion mechanical,
surface the small set of JSX components that still need decisions, and immediately get a
live docs app with static and agent exports from the same corpus.

## Mixed MDX, MyST, and RST workflow

Do not bulk-rewrite the entire corpus first. Mount the original extensions, produce
the read-only readiness report, and group findings by construct and owner:

```bash
fura migrate --report --json
fura check --content-only --json
```

Then handle each format deliberately:

1. **MDX:** run `fura migrate --apply-safe PATH --dry-run --json`, review mapped
   directive options and `fura.migrate.unmigrated_component` warnings, then rerun
   without `--dry-run` only for the safe files. Use the legacy bulk conversion
   only when a reviewed migration commit intentionally replaces its MDX sources.
2. **MyST:** keep registered directive fences and supported ref/doc roles; repair
   unsupported roles from the compatibility report before changing extensions.
3. **RST:** preserve supported admonitions and inventory-backed references; assign
   unresolved roles/directives to a manual mapping or source rewrite.
4. Rerun the report after each batch. A falling warning count is migration progress;
   hiding warnings with a renderer-only fallback is not.

Use source control for the rollback boundary. Keep generated `.md` siblings in a
reviewable commit separate from later navigation or visual changes.

## OpenAPI workflow

Keep OpenAPI as a generated source, not hand-copied prose. Add it to
`config/autodoc.yaml`:

```yaml
autodoc:
  python:
    enabled: false
  openapi:
    enabled: true
    output_prefix: api/rest
    display_name: REST API
    specs:
      - specs/openapi.yaml
```

Run:

```bash
fura check --content-only --warnings-as-errors
fura api-diff previous-openapi.yaml specs/openapi.yaml --json
fura build
```

The check blocks invalid specs, missing operation metadata, broken examples,
unresolved schema references, and unsafe try-it contracts. Verify generated
operations in `/catalog/api-operations.json`, `/tools.json`, search, and the MCP
`list_api_operations` tool. Keep authenticated live proxy tokens server-only;
static output must retain mock/static fallbacks and never publish credentials.

## Completion checklist

- No blocking migration or content diagnostics remain.
- Every unsupported construct has an owner and explicit manual/deferred decision.
- Every automated rewrite is parse-clean, source-preserving, conflict-free, and reversible.
- Internal and cross-mount links resolve after the final file moves.
- OpenAPI operations have stable ids, summaries, responses, and valid examples.
- Freeze/export and public agent outputs contain the migrated content once, at the
  intended visibility.
