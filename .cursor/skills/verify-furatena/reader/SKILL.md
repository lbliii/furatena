---
name: verify-furatena-reader
description: Verify Furatena from the Reader persona (anonymous static export). Runs the deterministic visual-diff matrix against origin/main and applies the Reader advisory critique rubric.
---

# Verify Furatena — Reader Persona

Verifies the anonymous static export produced by `fura --app-root app build`.

## Deterministic check (pass/fail gate)

```sh
PYTHON_GIL=0 make verify-visual BASE=origin/main HEAD=HEAD VERIFY_OUT=.verify-artifacts/visual-diff/$(date +%Y%m%d-%H%M%S)
```

- Covers 16 page types x 5 modes (80 cells) + 5 interactive flows = 85 pairs defined in `scripts/verify/visual_matrix.json`.
- Uses `ThreadingHTTPServer` (never single-threaded `http.server`), disables CSS animations, and waits for `#docs-sidebar[data-fura-nav-src]` hydration (`aside.dataset.furaNavLoaded === src`).
- **Pass bar:** exit code `0` (0 unexpected diff pixels and 0 console/page errors), OR every non-zero diff is inspected in `pairs/*.png` and classified as expected/cosmetic per the merge bar in `../SKILL.md`.
- **Evidence:** `REPORT.md`, `report.json`, and `pairs/*.png` under `.verify-artifacts/visual-diff/<run-id>/`.

## Advisory critique rubric (report only, not a gate)

When reviewing screenshots and `REPORT.md`, report any findings for:
- **Clarity & hierarchy:** truncated sidebar labels (e.g. full module paths instead of short names), cramped tables, low-contrast code blocks in dark mode.
- **Navigation predictability:** unexpected expanded/collapsed sections on `/docs/`, missing mobile drawer trigger, broken or flat no-JS fallback on small sections (<=40 links).
- **Perceived speed:** layout shift while `/_nav/` fragments hydrate, missing focus indicators.

See feature map: [`../features/reader.md`](../features/reader.md).
