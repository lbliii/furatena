# Furatena

**Publish one documentation change for readers and AI tools.**

Keep Markdown in your repository. Furatena builds a browsable site, a searchable
catalog and a clean Markdown copy from the same source. Serve the site live or
publish a static export.

[Try a guide](content/furatena/docs/get-started/one-edit.md) · [Choose a stack project](content/furatena/docs/get-started/stack.md) · [Architecture](docs/DUAL_IR.md) · [Stack publishing guide](docs/STACK_PUBLISHING.md) · [Support](docs/COMPATIBILITY.md)

## Check a published edit

Use free-threaded Python 3.14 in a fresh virtual environment. This example uses the published
package. Keep the publisher separate from the libraries you document so their
dependency ranges can evolve independently.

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

All four paths appear. One edit reached the HTML page, its Markdown copy, search
and the catalog. Change the sentence, export again and check that the old wording
is gone. Run `fura serve` to browse the guide locally.

Replace the example URL before publishing. For a site under `/manual`, pass
both `--base-path /manual` and `--base-url https://example.org/manual`.
Keep the previous export for rollback.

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

## Auto-upgrade bot (upstream stack)

A scheduled workflow (.github/workflows/auto-upgrade.yml, engine scripts/auto_upgrade.py, config .github/auto-upgrade.toml) polls PyPI for new releases of kida-templates, bengal-chirp, bengal-pounce and milo-cli and keeps ONE rolling draft PR (branch auto-upgrade/upstream-stack, label needs-approval). It never merges, tags or publishes. Design notes live in the studio box under code-factory/auto-upgrade/SPEC.md.

**Kill switch (fail-closed, three levels):**
1. **Global:** set "enabled": false in auto-upgrade/enabled.json in the public repo lbliii/lbliii (unreadable or missing also means stop). "live": false keeps dry runs only.
2. **Per repo:** repo variable AUTO_UPGRADE_ENABLED must be exactly true to run at all, and AUTO_UPGRADE_LIVE must be exactly true for any write (push, PR, issue). Unset means off. Stop with: gh variable set AUTO_UPGRADE_ENABLED --body false -R lbliii/<repo>
3. **Hard:** gh workflow disable auto-upgrade.yml -R lbliii/<repo>, or suspend the GitHub App (kills all writes).

Rehearse any time with: gh workflow run auto-upgrade.yml -R lbliii/<repo> -f dry_run=true
