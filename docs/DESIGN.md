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

## Public reader controls

Use the article title and introduction as the main landmark. Keep the current branch in the rail. Put other sections in the section switcher so their links appear only once. Keep section artwork away from the navigation tree.

- Use the same short `nav_title` on live, frozen and exported navigation. Keep the full document title on the page. Wrap longer labels when no short title is available.
- Use `--reader-target` for compact controls and single-line rows. The default is 28 px for a fine pointer and 40 px for touch. Allow rows to grow with text. Use `--reader-radius` for the active row and control states.
- In the Furatena docs header, keep Search available when the rail is hidden. With the rail open on desktop, use its search entry. Keep the keyboard shortcut available in either layout.
- Keep short, recognizable actions near their content. Use accessible names and hover hints on icon buttons. Keep navigation destinations readable as text and preserve visible keyboard focus.
- Measure the starting position of the introduction, visible destinations, horizontal overflow and task completion on Quickstart. Check desktop, phone, zoom, keyboard and no-script navigation. Test switching pages in a long rail, pressing Enter immediately after typing a search, and opening and closing the outline.

## Interaction and accessibility

- **Works without JS where feasible:** Progressive enhancement for small-section sidebars, skip links, and semantic landmarks.
- **Reduced motion:** Respect `prefers-reduced-motion: reduce` (see `docs/MOTION.md`).
- **Mobile parity:** Narrow viewports (`390x844`) must keep the docs drawer toggle (`button.docs-sidebar-toggle`) reachable and legible without horizontal overflow.

## Verification requirement

Any change affecting templates, CSS, navigation, directives, or importers must pass `make verify-visual BASE=origin/main` and a critical screenshot review by a separate visual QA agent (never summarized as "looks right").

## Open design questions

- `TODO(lawrence):` Define the generic top-nav schema for non-docs Hugo menu imports (deferred QA-11).
- `TODO(lawrence):` Confirm visual taste rules for showcase/marketing hero animations and OLED dark mode contrast targets.
