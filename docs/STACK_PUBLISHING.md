# Publish the active stack with Furatena

**Review snapshot.** The [project directory](../content/furatena/docs/get-started/stack.md)
helps readers choose a tool. The [site manifest](../config/pilots/active-stack/sites.json)
pins the proposed source revisions for reviewers. A snapshot records the exact
inputs to one review. Publishing continues to follow each project's default branch.

## What changes when an author edits a page?

1. An author edits a Markdown file in the project's `site/content`. The project
   owns installation instructions, examples, release notes and code references.
   Developer notes in `docs/` stay outside this mount.
2. The project's `site/docs.yaml` and `site/mounts.yaml` select presentation and
   public source. Furatena parses the source, indexes it and exports each
   project's own HTML, Markdown, search index, catalog and sitemap.
3. The repository's `site/verify_pages.py` stages a separate Pages artifact.
   It rejects missing catalog pages and unexpected URL prefixes and checks key
   canonical URLs. Sites with prior sitemaps also forward retired routes.
4. Each repository can promote or roll back its own artifact. Keeping the current
   Pages origins preserves project URLs and isolates search. The tradeoff is
   separate indexes and a publisher pin to update in every workflow.

The [versioned corpus pilot](B_STACK_PILOT.md) remains a separate experiment.
The new manifest has no production mount or deploy hook. It excludes Bengal SSG
and Purr. Chirp UI is included for existing users. Plume starts with an
unversioned guide. These snapshots describe branch docs, with no guarantee
that a tagged release has identical APIs.

## Reproduce a review build

Use an empty scratch directory for checkouts. Run this from the Furatena
repository root with Git, jq, uv and Python 3.14t available.
Choose a site key from the manifest. Inspect the pinned source before running
a project's verifier.

```sh
manifest=config/pilots/active-stack/sites.json
project=kida
revision=$(jq -er --arg key "$project" '.sites[$key].source' "$manifest")
publisher=$(jq -er .publisher "$manifest")
prefix=$(jq -er --arg key "$project" '.sites[$key].base_path' "$manifest")
origin=$(jq -er .origin "$manifest")
work=$(mktemp -d)
git clone --no-checkout https://github.com/lbliii/furatena.git "$work/provider"
git -C "$work/provider" checkout --detach "$publisher"
git clone --no-checkout "https://github.com/lbliii/$project.git" "$work/source"
git -C "$work/source" checkout --detach "$revision"
uv sync --project "$work/provider" --python 3.14t --locked --no-dev
bin="$work/provider/.venv/bin"
export PYTHON_GIL=0 FURA_OUTPUT_ROOT="$work/build"
cd "$work/source"
"$bin/fura" --app-root site check --content-only --warnings-as-errors
"$bin/fura" --app-root site export --fresh --base-path "$prefix" --base-url "$origin$prefix"
"$bin/python" site/verify_pages.py
```

Inspect `$FURA_OUTPUT_ROOT/pages`. The project workflow is authoritative for
extra build steps such as the Chirp UI manifest. A draft review never requires
a live deployment.

## Before promotion

Start with Kida, then Chirp. Compare the manifest's guide path with its Markdown
copy, search result and catalog record. Follow an old incoming link including
its heading anchor, check a code sample, and verify that unpublished material
and machine-local paths are absent. A successful path redirect alone cannot
prove the destination still has the same heading. Exercise keyboard navigation
and compare release-specific examples against the matching installed version.

Keep the previous artifact and workflow available. Stop on a wrong canonical
URL, a missing example, a visibility regression or an incorrect release label.
If a promoted site regresses, restore the previous artifact for that project
and revert its workflow switch. Leave the other projects running independently.
