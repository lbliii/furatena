# [![Furatena — documentation publishing](https://raw.githubusercontent.com/lbliii/furatena/main/app/brand/assets/readme.webp)](https://lbliii.github.io/furatena/)

**Edit a guide once. Publish a website, Markdown for tools and a searchable catalog.**

Furatena is a Python documentation publisher. Keep writing Markdown in Git.
One build turns each guide into a page readers can browse, a clean Markdown
file a tool can read and entries in search and the catalog. Run it live with
[Chirp](https://github.com/lbliii/chirp) or export static files to a host
such as GitHub Pages.

See it in use on the [Kida](https://lbliii.github.io/kida/),
[Rosettes](https://lbliii.github.io/rosettes/) and
[Milo](https://lbliii.github.io/milo-cli/) sites. Each project owns its
design, content and release schedule. They share the same
[publishing workflow](docs/STACK_PUBLISHING.md).

[Get started](https://lbliii.github.io/furatena/docs/get-started/) · [Deploy to GitHub Pages](content/furatena/docs/get-started/first-github-pages-deploy.md) · [Choose a stack project](content/furatena/docs/get-started/stack.md) · [Compatibility](docs/COMPATIBILITY.md)

## When to choose Furatena

If you use MkDocs or Sphinx, look at what happens after the site builds.
Do you run a separate job to extract Markdown, index it for search or feed
a support tool? Furatena builds those outputs from the same catalog, so
you can check them together before publishing.

| You need to | Start with |
| --- | --- |
| Give developers a browsable guide and tools a clean copy of each page | [Static publishing](content/furatena/docs/get-started/one-edit.md) |
| Let a support tool find and retrieve relevant sections | [Catalog retrieval](docs/RETRIEVAL_ARCHITECTURE.md) and [MCP workflows](docs/AGENT_WORKFLOWS.md) |
| Publish different guides to different teams | [Editions](docs/EDITIONS.md) and [protected snapshots](docs/RBAC.md) |

## Follow one edit through a build

Use free-threaded Python 3.14. Install the publisher in its own environment
so you can upgrade it independently of the project you document.

```sh
export PYTHON_GIL=0
uv venv --python 3.14t
source .venv/bin/activate
uv pip install furatena
fura init manual --name "Release guide"
cd manual
printf '\nRun the example in a clean environment.\n' >> content/docs/get-started.md
fura check --content-only
fura export --fresh --base-path "" --base-url https://example.org
grep -l 'Run the example in a clean environment' public/docs/get-started/index.html public/docs/get-started.md public/search.json public/catalog.json
```

The last command prints four paths. Open `public/docs/get-started/index.html`
to see the rendered page. The `.md` file contains the text a tool can read,
`search.json` makes the edit discoverable and `catalog.json` records the
updated guide. Run `fura serve` to browse locally.

Replace the example URL before publishing. For a site under `/manual`, pass
both `--base-path /manual` and `--base-url https://example.org/manual`.
Keep the previous export for rollback.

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
`furatena[woff2]==0.6.2`. See [Brand Kit](docs/BRAND_AND_STANDARDS.md) for details.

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

```bash
uv run fura serve              # hybrid when app/frozen/ exists
uv run fura init ./docs-site   # scaffold a standalone docs app
uv run fura serve --author     # force live index
uv run fura freeze             # catalog IR + HTML + assets → app/frozen/
uv run fura export             # static HTML → app/public/
uv run fura pmd ./guide-pmd --page /docs/get-started/  # experimental
uv run fura check              # Chirp contracts + corpus lint
uv run fura query --directive tabs
uv run fura migrate --dry-run  # preview MDX → Patitas markdown lowering
uv run fura recipes --json     # stable agent workflow recipes
uv run fura mcp --describe --json
uv run fura author status docs/get-started --json
```

Contributor and CI validation use the same risk-based Make targets. See
[CI lanes](docs/CI.md) for dependencies, scope, and expected runtimes.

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
