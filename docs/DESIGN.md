# Furatena Design Principles

This file records Furatena's visual, navigation, and interaction standards for humans and coding agents. Grounded in `app/docs.yaml`, `docs/THEMING.md`, `docs/THEME_CONTRACT_2027.md`, `docs/BRAND_AND_STANDARDS.md`, and `docs/MOTION.md`.

## Visual craft and theme contract

- **Typography & measure:** Inter for body (`--sans`), Outfit for display (`--display`); comfortable reading measure (`76ch` reading, `80ch` prose/docs, `90rem` container).
- **Flat, crisp surfaces:** Flat code blocks and cards with subtle hero wash (`effects: {code: flat, cards: flat, hero: wash}`). Light and dark modes must maintain high contrast, including code syntax tokens and table hover rows.
- **No-Figma workflow:** Design iteration happens directly in templates, CSS tokens, and real browser screenshots — not external mockups.

## Navigation and information architecture (approved rules)

- **Adaptive sidebar delivery:**
  - Sections with **40 links or fewer** embed their sidebar inline in HTML (full fidelity with JavaScript off).
  - Sections with **more than 40 links** load a shared fragment (`/_nav/{locale}/{section}/sidebar.html`) via `data-fura-nav-src`, with a plain flat-list no-JS fallback.
- **Python API sidebar labels:** Show concise short module names (e.g. `access`) rather than full dotted paths (`furatena.catalog.access`) so labels do not clip.
- **Backlinks ("Linked from"):** Same-locale only; show top 5 by relatedness plus "+N more" (inline `<details>` expansion up to 50, lazy-loaded full list above 50).
- **Landing page default state:** On `/docs/`, top-level nav groups start collapsed consistently on desktop.

## Interaction and accessibility

- **Works without JS where feasible:** Progressive enhancement for small-section sidebars, skip links, and semantic landmarks.
- **Reduced motion:** Respect `prefers-reduced-motion: reduce` (see `docs/MOTION.md`).
- **Mobile parity:** Narrow viewports (`390x844`) must keep the docs drawer toggle (`button.docs-sidebar-toggle`) reachable and legible without horizontal overflow.

### Studio interaction targets

Count intentional actions after the starting page loads. Exclude typing and selecting text.
Keep these paths covered in `tests/test_author_sse_browser.py`.

| Task | Expected path |
| --- | --- |
| Correct prose from the reader | Click or tap one paragraph to place the caret. |
| Format selected text | Choose one tool beside the selection. |
| Resume a matching private draft in Studio | Reload in the same tab. No restore prompt or manual scroll. |
| Start a page from Pages | Open New page, type the title and press Enter. |
| Reorder siblings in the reader | Drag once or use Alt + Arrow per position. Offer Undo. |
| Submit edits or publish a local draft | Open Review and explicitly confirm the intended action. |

For desktop and narrow touch sessions, record completion, elapsed time to the visible outcome,
extra actions, mistakes and successful recovery per task. Include a stale file and an interrupted
edit. Keep participant observations separate from automated browser timings and omit draft content.

## Verification requirement

Any change affecting templates, CSS, navigation, directives, or importers must pass `make verify-visual BASE=origin/main` and a critical screenshot review by a separate visual QA agent (never summarized as "looks right").

## Open design questions

- `TODO(lawrence):` Define the generic top-nav schema for non-docs Hugo menu imports (deferred QA-11).
- `TODO(lawrence):` Confirm visual taste rules for showcase/marketing hero animations and OLED dark mode contrast targets.
