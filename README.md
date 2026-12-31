# [![Furatena](https://raw.githubusercontent.com/lbliii/furatena/main/app/brand/assets/readme.webp)](https://furatena.dev/)

**Furatena is the docs platform your agent runs end to end: draft, publish, test, measure, and fix, with proof each step worked.** With your permission, your agent can do each of these steps through [MCP or the `fura` CLI](docs/AGENT_WORKFLOWS.md). Furatena previews changes before writing them and reports the results. One build produces a searchable website, Markdown copies of each page, `llms.txt`, and a catalog.

## What your agent can do

- **Draft.** Create a private draft with `fura author new` or the `author_create_draft` MCP tool. The agent writes the text.
- **Publish.** Preview what readers will see, mark the page public with `fura author publish`, and build the site with `fura build`. You can host the static files or run a live site.
- **Test.** Check content and links with `fura check`. Use `fura evals --questions questions.json --public-dir public` to check that your built site contains the pages and headings your questions expect.
- **Measure search and coverage.** Compare your site's check results before and after a change with `fura evals --baseline`, and find undocumented features, stale pages and orphan pages with `fura docs-quality`.
- **Fix.** Find stale content with `fura impact`, preview an edit, and apply it with `fura author edit` after confirmation. Then validate the page again.

## Quickstart

Install [uv](https://docs.astral.sh/uv/) and Git. The preview includes the
guided starter and bookmark check. The new project pins the Git revision
you get so a later build uses the same Furatena.

<!-- fura:commands preview-install -->
```sh
uvx --python 3.14t --from git+https://github.com/lbliii/furatena.git@main fura init my-docs
```
<!-- /fura:commands -->

```sh
cd my-docs
```

Append this section to `content/docs/guides/write-a-guide.md`.

```markdown
## Add a checkpoint

Show readers how to tell a command worked.
After `mkdir reports`, ask them to run `ls` and look for `reports`.
```

```sh
uv run fura serve
```

Open [Write a guide](http://127.0.0.1:8001/docs/guides/write-a-guide/).
Look for **Add a checkpoint**. Search for `Add a checkpoint` to find the page
again. Stop the server with Ctrl+C and build the static site.

```sh
uv run fura build
```

The page is in `public/docs/guides/write-a-guide/index.html`. Next to the
guide directory, `write-a-guide.md` contains the text without the site menus.
[Follow the edit into the catalog](https://furatena.dev/docs/get-started/one-edit/#find-the-same-edit)
to get a direct link to the new section.

[Get started](https://furatena.dev/docs/get-started/) · [Test what agents find](https://furatena.dev/agents/) · [Deploy to GitHub Pages](content/furatena/docs/get-started/first-github-pages-deploy.md) · [Documentation](https://furatena.dev/docs/) · [Choose a stack project](content/furatena/docs/get-started/stack.md) · [Compatibility](docs/COMPATIBILITY.md)

[Report a starter problem](https://github.com/lbliii/furatena/issues/new?template=starter.yml).
Include only the public details from `uv run --quiet python -m furatena.project.starter_info`.

To see a check fail and then repair it, [try a broken guide](content/furatena/docs/operations/check-and-lint.md#try-a-broken-guide) in a disposable preview.
Already have a site? [Check a guide on your current host](content/furatena/docs/operations/check-and-lint.md#test-a-guide-you-already-have).

## Published package

For basic publishing without the preview, start in a separate directory.
PyPI 0.9.1 omits the guided bookmark check and its `questions.json` file.

<!-- fura:commands install -->
```sh
uvx --python 3.14t --from furatena fura init my-docs
```
<!-- /fura:commands -->

Moving from Mintlify or Docusaurus? [Try a reversible MDX conversion](https://furatena.dev/docs/operations/migrate-from-js-docs/#try-one-mdx-page).
If an agent cites the wrong page, [compare two retrieval results](https://furatena.dev/agents/#why-an-agent-cites-the-wrong-page)
or [trace the published content back to its source](https://lbliii.github.io/lbliii/python-docs-troubleshooting/).

[Check an llms.txt index](https://lbliii.github.io/lbliii/llms-txt-checker/) · [Download the Python example](https://lbliii.github.io/lbliii/assets/labs/furatena.zip)

## When to choose Furatena

Fern and Mintlify are docs sites with AI added. Furatena is a docs system your
agent works inside, from the first draft to later fixes. If you maintain
separate jobs to publish a site, extract Markdown and index guides for search,
Furatena builds all three together. Host the static files on GitHub Pages or run a
live site with [Chirp](https://github.com/lbliii/chirp).

To bring in existing docs, preview an MDX conversion with `fura migrate --dry-run`
or import a Hugo site with `fura migrate --hugo`.
See the [migration guide](https://furatena.dev/migration/).

See how [Kida](https://lbliii.github.io/kida/),
[Rosettes](https://lbliii.github.io/rosettes/) and
[Milo](https://lbliii.github.io/milo-cli/) use the same
[publishing workflow](docs/STACK_PUBLISHING.md) with their own designs
and release schedules.

| You need to | Start with |
| --- | --- |
| Give developers a browsable guide and tools a clean copy of each page | [Static publishing](content/furatena/docs/get-started/one-edit.md) |
| Let a support tool find and retrieve relevant sections | [Catalog retrieval](docs/RETRIEVAL_ARCHITECTURE.md) and [MCP workflows](docs/AGENT_WORKFLOWS.md) |
| Publish different guides to different teams | [Editions](docs/EDITIONS.md) and [protected snapshots](docs/RBAC.md) |

## Publish private guides

For private guides, build a [protected reader snapshot](docs/RBAC.md#build-a-protected-reader-snapshot)
and [serve it with native authentication](docs/RBAC.md#serve-a-protected-reader-snapshot).
[Individual reader accounts](docs/RBAC.md#manage-individual-reader-accounts) let you
withdraw one person’s access without interrupting others. Use
[team editions](docs/RBAC.md#serve-team-editions) to restrict pages by membership.
[Audit access decisions](docs/RBAC.md#audit-protected-reader-access) with an optional private log
and [retain recent decisions](docs/RBAC.md#retain-reader-decisions-across-restarts) across restarts.
Keep private files off public hosts.

## Match custom fonts in previews and PDFs

Browsers display WOFF2 fonts with the standard install. If your site uses custom
WOFF2 files and you want the same typefaces in social preview images or embedded
in PDFs, install `uv pip install 'furatena[woff2]'` in your publishing environment.
For a pinned project, keep the version and add the extra, for example
`furatena[woff2]==0.8.0`. See [Brand Kit](docs/BRAND_AND_STANDARDS.md) for details.

## Keep an existing site up to date

New sites use Docs with Vanilla. You can change the colors, supply your own
skin or use the Docs layout without a skin. See the [theme guide](docs/PRESENTATION_PACKS.md)
for examples and instructions for upgrading custom packs.

Sites keep their exact Furatena pin until the owner chooses to update.
The [upgrade guide](content/furatena/docs/get-started/upgrades.md)
covers one-time upgrades, scheduled pull requests with previews and managed rollouts.

## Develop from a checkout

```sh
uv sync --python 3.14t --locked --group dev
uv run fura serve
```

Use the checkout's lockfile for development. The PyPI release has its own dependency bounds.

## Commands

These examples run from the Furatena checkout. New sites use `public/` in the project root.

```bash
uv run fura init ./docs-site   # scaffold a standalone docs app
uv run fura serve              # live site from source; edits reload in place
uv run fura build              # deployable site → app/public/
uv run fura serve --preview    # serve what fura build wrote, prod-like
uv run fura pmd ./guide-pmd --page /docs/get-started/  # experimental
uv run fura contracts content  # inspect examples without running them
uv run fura check              # Chirp contracts + corpus lint
uv run fura query --directive tabs
uv run fura migrate --dry-run  # preview MDX → Patitas markdown lowering
uv run fura recipes --json     # stable agent workflow recipes
uv run fura mcp --describe --json
uv run fura author status docs/get-started --json
```

Contributor and CI validation use the same risk-based Make targets. See
[CI lanes](docs/CI.md) for dependencies, scope, and expected runtimes.

[Furatena Verify](plugins/furatena-verify/) adds opt-in content and agent contract
checks to Claude Code and Codex without changing the Python package.

## Layout

```
app/           Default deployment (docs.yaml, theme, mounts)
content/       Markdown corpora (content/furatena = default; content/chirp = test fixture)
data/          Collections, glossary, rewrites
config/        Autodoc and shared config
src/furatena/  Library (catalog graph, directives, CLI)
docs/          Furatena design notes (Dual IR, views, roadmap)
tests/         Catalog and runtime tests
```

## Naming

- **Furatena** — the product (from the Muzo legend of Fura and Tena)
- **Fura** — CLI and shorthand
- **Itoco** — internal name for the catalog graph (optional vocabulary)

## Docs

- [Dual IR](docs/DUAL_IR.md)
- [Editions and immutable release shards](docs/EDITIONS.md)
- [Views](docs/VIEWS.md)
- [Authoring lifecycle](docs/AUTHORING.md)
- [Author mutation threat model](docs/AUTHOR_MUTATION_THREAT_MODEL.md)
- [Retrieval architecture](docs/RETRIEVAL_ARCHITECTURE.md)
- [Agent workflows](docs/AGENT_WORKFLOWS.md) · [Verify a retrieval change](docs/AGENT_WORKFLOWS.md#verify-a-retrieval-change)
- [Agent-readiness score operations](docs/AGENT_SCORE.md)
- [CLI contract](docs/CLI_CONTRACT.md)
- [HTTP QUERY prototype](docs/HTTP_QUERY.md)
- [htmx 4 preview report](docs/HTMX4_PREVIEW.md)
- [Pull-request preview contract](docs/PR_PREVIEW_CONTRACT.md)
- [Hosted preview broker architecture](docs/PREVIEW_BROKER_ARCHITECTURE.md)
- [Hosted preview broker threat model](docs/PREVIEW_BROKER_THREAT_MODEL.md)
- [Railway proprietary template architecture](docs/RAILWAY_TEMPLATE_ARCHITECTURE.md)
- [Live SLOs and no-SSH operations](docs/LIVE_OPERATIONS.md)
- [Compatibility and support policy](docs/COMPATIBILITY.md)
- [Open-source distribution decision](docs/OSS_DISTRIBUTION_DECISION.md)
- [PyPI publishing](docs/PYPI.md)
- [Release and incident runbook](docs/RELEASING.md)
- [CI lanes](docs/CI.md)
- [Roadmap](docs/ROADMAP.md)

<details>
<summary>Maintainers · Upstream dependency updates</summary>

A scheduled workflow (.github/workflows/auto-upgrade.yml, engine `scripts/auto_upgrade.py`, config `.github/auto-upgrade.toml`) polls PyPI for releases of kida-templates, bengal-chirp, bengal-pounce and milo-cli and keeps one rolling draft PR (branch auto-upgrade/upstream-stack, label needs-approval). It never merges, tags or publishes. Design notes live in the studio box under code-factory/auto-upgrade/SPEC.md.

**Kill switch (fail-closed, three levels):**
1. **Global:** set "enabled": false in auto-upgrade/enabled.json in the public repo lbliii/lbliii (unreadable or missing also means stop). "live": false keeps dry runs only.
2. **Per repo:** repo variable AUTO_UPGRADE_ENABLED must be exactly true to run at all, and AUTO_UPGRADE_LIVE must be exactly true for any write (push, PR, issue). Unset means off. Run `gh variable set AUTO_UPGRADE_ENABLED --body false -R lbliii/<repo>` to stop updates.
3. **Hard:** gh workflow disable auto-upgrade.yml -R lbliii/<repo>, or suspend the GitHub App (kills all writes).

Run a rehearsal with `gh workflow run auto-upgrade.yml -R lbliii/<repo> -f dry_run=true`.

</details>
