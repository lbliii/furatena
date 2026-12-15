# Running the Furatena contributor factory

Pick a journey someone can repeat, such as following a search result into a documentation page. A reader should reach the same document through a direct URL, an enhanced link in the live site, or a link in the static export. Each claim needs an observation at its own entry point. Install the locked development environment with `uv sync --locked --group dev` and run checks with `PYTHON_GIL=0` on free-threaded CPython 3.14. [Contributor setup](../CONTRIBUTING.md) · [CI lanes](CI.md)

## Start a change

Keep the primary checkout on `main`. Start each new change in a fresh linked worktree. From any checkout, choose a unique lowercase task name and run the following commands.

```sh
checkout=$(sh .stewards/start-worktree.sh fix-search-links) &&
cd "$checkout" &&
git status --short --branch
```

The helper fetches GitHub’s `main`, pins the fetched commit and creates a `codex/` branch under `$CODEX_HOME/worktrees` (default `~/.codex/worktrees`). If fetching fails or a name is taken, resolve the error before editing. The helper leaves the calling checkout and its edits alone. In Codex, attach the returned path to the chat and run subsequent commands there.

If the client already created a new worktree for this task, confirm it with `git worktree list`. Run `git fetch origin main` and verify that `git status --porcelain` is empty and `git rev-parse HEAD origin/main` prints two identical revisions. Otherwise use the helper. Continue a task in its assigned checkout, including after a review.

Push the task branch to its own name and target `main`. After merging, fetch again and fast-forward the primary checkout only when it is clean and on `main`. Leave other branches and unfinished edits intact. Retire a finished worktree once its work is accounted for and it is clean.

> Read the root map and the nearest map for my change. Record the revision, user action and expected outcome. For backlog work, inspect the live issue, native parent and blockers, and overlapping open PRs. Honor contributor reservations. Name the owning files, two cases that should behave differently, and the smallest check that distinguishes them. Identify any decision the maintainer must make.

The planner writes the brief and places one implementer in charge of each changed path. For an ambiguous handoff, give a fresh reader the brief and ask what they would change and how they would test it. Resolve material disagreement before implementation. The implementer returns the diff, revision and evidence. An independent reviewer exercises the claimed entry point and its nearby control on that revision.

## Choose proof the reader can repeat

| Surface | Paired observation | Starting point |
| --- | --- | --- |
| HTTP | Request a document directly and with the htmx headers used by the client. Check status, relevant headers and the full document or requested fragment. | [Response conformance matrix](../tests/test_chirp_docs_response_conformance.py) |
| Browser | Click a search result, check the destination URL and visible document, then return to search. For an author refresh, also check the active input, selection and number of event streams. Record the actual browser runtime. | [Search, navigation and author journeys](../tests/test_author_sse_browser.py) |
| Package and export | Render a site using the packaged layout without local overrides, then one using an override. Export the same public page and check its links and assets under the deployment base path. Include a forbidden visibility fixture when the change reaches publication. | [Layout and package conformance](../tests/test_builtin_layouts.py) · [Static export tests](../tests/test_chirp_docs_static_export.py) |

For a UI change, prefer semantic HTML and scoped CSS in the owning Kida template. Introduce a typed component when callers share a contract. If the site theme changes, check the packaged copy and its override behavior. These focused checks exercise component calls and the packaged layout before the wider lanes.

```sh
PYTHON_GIL=0 uv run pytest tests/test_kida_component_seams.py tests/test_builtin_layouts.py -q
```

Read the assertions in a passing test. The historical htmx 4 beta tests explicitly expect a stale title and lost focus. A promotion test needs the reader's intended title, content and focus after the swap. A headless HTTP assertion can establish the response shape. A browser run establishes what happened to the DOM. [Preview evaluation](HTMX4_PREVIEW.md)

## Review a dependency boundary

Use a source graph from the revision under review to find candidate callers. Inspect the import, the owning package's public API and the actual call path. A graph can infer edges from names and miss runtime dispatch. For startup questions follow imports executed by package initializers and class bodies, then replay the public import in a fresh interpreter. For a cross-package private read, identify the user-visible operation before proposing its replacement. Furatena's route inventory and static exporter have a shared upstream tracking issue. [Lifecycle and inspection work](https://github.com/lbliii/furatena/issues/623)

For an optional Graphify index, start at the Furatena repository root. This command scans committed Python and JavaScript, including tests, and excludes third-party browser bundles. Graphify runs on standard Python 3.13 independently of Furatena’s free-threaded runtime. The first run can download the pinned tool and its interpreter.

```sh
revision=$(git rev-parse HEAD)
work=$(mktemp -d)
mkdir "$work/source"
git archive "$revision" -- ':(glob)**/*.py' ':(glob)**/*.js' \
  ':(exclude)src/furatena/catalog/vendor/**' | tar -x -C "$work/source"
uv tool run --python 3.13 --from graphifyy==0.9.112 graphify extract \
  "$work/source" --code-only --max-workers 2 --out "$work/index"
printf '%s\n' "$revision" > "$work/index/revision.txt"
uv tool run --python 3.13 --from graphifyy==0.9.112 graphify explain \
  src_furatena_catalog_static_export_export_static_site --graph "$work/index/graphify-out/graph.json"
```

For example, the public static-export entry point leads to the renderer setup and its cleanup. A failure injected during setup tells a reviewer whether process settings are restored. For model imports, compare the modules present in fresh Python processes before and after the change. [Export regression](https://github.com/lbliii/furatena/issues/629) · [Catalog import regression](https://github.com/lbliii/furatena/issues/630)

The maintained Chirp checkout can compare production reads with its Furatena ledger. Run the command below from that Chirp checkout, providing an absolute path to the Furatena revision named in the ledger. A newer consumer revision needs a fresh comparison before its evidence can justify changing an allowance.

```sh
uv run python scripts/private_api_ratchet.py --pinned --repo furatena=/absolute/path/to/furatena
```

When adopting a debt check, baseline the verified existing sites by caller and dependency symbol. Fail on additional sites, remove allowances when callers migrate, and test the check with one allowed case and one new violation. Record an upstream owner and exit condition for each temporary exception.

## Close the review

Record the revision, paired outcomes, exact commands and assertions, and any skipped browser, optional dependency or deployment check. Include the independent review result and any repair it caused. When comparing direct Kida with an earlier pattern, use two comparable changes with the same complexity and proof. Count distinct revisions needed after review and record setup and verification time separately. Use the result to decide which factory instruction to keep.
