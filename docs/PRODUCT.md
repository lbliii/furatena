# Furatena Product Principles

This file defines what "good" means for Furatena so contributors and coding agents share the same bar without guessing.

## What Furatena is

Furatena is a documentation platform built on Python 3.14t (free-threaded, `PYTHON_GIL=0`) and the Bengal/Chirp/Kida/Patitas stack, aimed equally at human readers, documentation authors, operators, and AI agent consumers (`/llms.txt`, per-page `.md`, JSON manifests, retrieval endpoints, and MCP).

## Core priorities (in order)

1. **Correctness first, then performance.** Never trade away broken links, wrong locale fallbacks, truncated labels, stale sidebars, or visibility leaks for speed.
2. **Live preview must feel instant.** Local `fura serve` edit-to-render responsiveness is a first-class product requirement. See `docs/design/author-preview-latency.md`.
3. **Furatena will not win on full-build speed.** Static export speed matters, but competing with Go-based static site generators on cold full-build time is not the product's primary wedge. Correctness, instant local preview, and agent-ready outputs come first.
4. **Cross-surface parity.** Visibility (`public`, `draft`, `private`, `protected`, `archived`) and content truth are contracts across browser HTML, static export, CLI, Markdown/llms.txt, search, and MCP — never a template preference.

## Explicit non-goals and retired architectures

- **No hybrid serve mode.** Hybrid serve mode was removed in PR #847. Do not reintroduce or propose bringing it back.
- **No silent regressions behind cosmetic labels.** Before merging anything that changes how pages render or behave, run an independent visual QA pass using `.cursor/skills/verify-furatena/SKILL.md`.

## Merge bar

- **BLOCKER (holds merge):** broken or missing page, dead internal link, broken or unusable navigation/sidebar/drawer, uncaught JS/console error, content loss or truncated/mangled labels, visibility leak, or a clear regression vs `origin/main`.
- **COSMETIC (follow-up PR):** minor spacing, sub-pixel rendering differences, or pre-existing visual issues already present on `origin/main`.

## Open product questions

- `TODO(lawrence):` Confirm whether `fura check --export` should be promoted to a public CLI contract (see design doc 04).
- `TODO(lawrence):` Confirm whether cross-locale links should be flagged as warnings or errors by default (see design doc 01).
- `TODO(lawrence):` Confirm target p50/p90 edit-to-render latency numbers for the official multi-locale corpus (e.g. 5-locale Kubernetes docs).
