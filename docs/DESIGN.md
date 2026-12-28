# Furatena Design Principles

This file records Furatena's visual, navigation, and interaction standards for humans and coding agents. Grounded in `app/docs.yaml`, `docs/THEMING.md`, `docs/THEME_CONTRACT_2027.md`, `docs/BRAND_AND_STANDARDS.md`, and `docs/MOTION.md`.

## Review each UI change

Before each change, including follow-up fixes, check the user's requirements against the
[product priorities](PRODUCT.md), the relevant design rules and the affected workflow.
Record the following in the working notes or test case for the next reviewer.

1. Name the user's immediate action. What happens automatically, what happens on activation,
   and what still requires confirmation?
2. Identify a matching control or flow in the product and the design rule it demonstrates.
   Compare its wording, placement, sizing tokens and narrow-screen behavior. If the reference
   conflicts with an explicit requirement, follow the requirement and flag the mismatch.
3. Turn the rule into an observable assertion. For a regression, demonstrate that the check
   catches the old behavior. Extend the relevant browser smoke test for recurring failures.

Before handoff, exercise the changed path and a neighboring path in the live UI on desktop
and a narrow phone. Check visible and accessible labels, target size, overflow, focus and
what actually changed. Give the independent reviewer the rule and reference alongside the
screenshots. A matching baseline can reproduce the same mistake. Resolve a violated rule
before calling the change ready.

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
- Use `--reader-title` for page titles (34 px on desktop, 29 px on narrow screens) and 23 px for article section headings. Keep the text measure independent of control sizing.
- On phones, align reference pages with regular articles using `--reader-compact-width`. Keep the wider reference layout for screens with persistent navigation.
- Use `--reader-row` for navigation and fields (32 px), `--reader-target` for actions (30 px) and `--reader-code-target` for code tools (24 px). On narrow screens and coarse pointers these all follow `--reader-touch` (40 px). Let text rows grow with their labels.
- For compact icon buttons, paint the highlight inside `--reader-face` (32 px). Apply `--reader-hit-border`, `--reader-hit-radius` and `background-clip: padding-box` on touch layouts. The edge stays clickable without overlapping adjacent actions. Preserve the focus ring on keyboard input. Keep hover, press, copy and retry feedback within the same footprint.
- The reader shell, quick search and expanded viewer share their dimensions in `docs-reader.css`. Use `--reader-icon` and `--reader-code-icon` for glyphs. Match inline and expanded labels with `--reader-code-label` and align source text to `--reader-code-inset`. Use the active code palette for API and Python examples, including their expanded states.
- Give the official header one search entry. Transfer it to the open drawer on phones. Preserve the rail entry when a theme supplies no header search. Keep the keyboard shortcut available in either layout.
- In quick search, use `>` for actions available in the current view and `#` for headings in the current document or draft. Keep review separate from publishing. Leave the link shortcut with the editor while writing.
- On the search page, show section choices once. Keep the active filters when the query changes or the layout switches between rail and dropdown.
- Keep explicit branch choices and Focus mode within a tab. Hide Focus mode and suspend its effects while navigation uses a drawer. Reveal the current page even when a previous visit collapsed its group. Keep the reading position on Back and give explicit fragment links priority.
- In quick search, the eye or Alt+P previews one passage at a time. Enter follows the result. Show recent destinations only when current navigation still includes them. Use the tab’s history for ordering and the live links for labels.
- Use the bookmark icon beside a heading in **On this page** to save or remove a section. On desktop the icon appears on hover or keyboard focus and remains visible while saved. On touch screens open the outline directly. Type `> bookmark` in quick search to toggle the current section.
- Open quick search with an empty field to see saved sections, a place to continue in this tab and a next step. A link in the active section takes priority over the next page in navigation. Keep each destination once. Other pages show their current navigation label and open at the most recently saved section. On the page itself all saved sections are available.
- Save only matching keys for the path, language, edition and heading. Bookmarks stay in local browser storage. The last read sections of up to twelve pages stay in the tab. Never store titles or query text, fetch history targets in the background or trust a stored URL. Resolve section keys against the destination outline. If the section disappears, leave the page at its usual position. If storage is unavailable, bookmarks work within the loaded document.
- Include visible card titles, descriptions, callout titles, code-tab labels and example bodies in search. Exclude disabled tabs and directive metadata. Use existing section anchors on live and static sites.
- For a supported question, show one passage above the results with a linked page, heading and edition. Keep the share control on the unanswered state only. Confirm the visible question, including any text that overflowed the search field. Never send a question on Enter in search.
- Put code language and actions in one row where space permits. Keep errors beside the example. Across guide tabs and the API playground, remember the language choice without saving example edits in that preference.
- Keep focus, copy and the page menu together. The menu holds page details and secondary actions. A reference browser that replaces the section tree also keeps section switching in this menu. The desktop outline is for headings only.
- Keep short, recognizable actions near their content. Use accessible names and hover hints on icon buttons. Keep navigation destinations readable as text and preserve visible keyboard focus.
- Use the icon’s title or accessible name for one hint on keyboard focus or sustained hover. Constrain it to the viewport and dismiss it on Escape, activation or scrolling. Keep the native title where enhancement is unavailable. Announce copy success and failure without moving focus.
- Measure the starting position of the introduction, visible destinations, horizontal overflow and task completion on Quickstart. Check desktop, phone, zoom, keyboard and no-script navigation. Test switching pages in a long rail, pressing Enter immediately after typing a search, and opening and closing the outline.

## Interaction and accessibility

- **Works without JS where feasible:** Progressive enhancement for small-section sidebars, skip links, and semantic landmarks.
- **Reduced motion:** Respect `prefers-reduced-motion: reduce` (see `docs/MOTION.md`).
- **Mobile parity:** Narrow viewports (`390x844`) must keep the docs drawer toggle (`button.docs-sidebar-toggle`) reachable and legible without horizontal overflow.

### Studio interaction targets

Use the reader’s sizing tokens for Pages, the writing toolbar, insertion, recovery and review.
Desktop icon targets are 30px and rows are 32px. Both expand to 40px for touch and narrow
screens. Keep the same title, section heading, body size and line height when entering the
visual editor. Replace reader actions with writing actions in place. At narrow widths, move
Preview into Page options before shrinking a target. Keep errors visible and publishing explicit.

Use the [Studio writing flow](AUTHORING.md#write-in-studio) for both new and existing pages.
The existing page's **Review** menu is the reference for a new draft.

- Studio saves private drafts automatically while the author writes. Show **Private draft
  saved** as status. Keep **Save** out of the toolbar when autosave is active. Offer
  **Retry autosave** only after a failure.
- **Review** opens file actions. Keep the visible text, accessible name and tooltip consistent.
  Keep toolbar action labels on one line and preserve touch target sizes. Move secondary
  actions into **Page options** as space runs out. Status and recovery messages can wrap.
- **Create file** and **Update file** require confirmation inside Review. Opening or closing
  Review leaves the source and publication state unchanged.
- **Preview** gives the narrow reading column to the article. Keep the title in the content,
  outline setup in Write and **Live preview** in Page options. Keep errors visible.

Count intentional actions after the starting page loads. Exclude typing and selecting text.
Keep these paths covered in `tests/test_author_sse_browser.py`.

| Task | Expected path |
| --- | --- |
| Keep a private draft | Type and pause. Verify the saved status and recover the edit after reload without changing the source file. |
| Create a draft file | Open Review, check the destination and choose Create file. Verify draft visibility. |
| Correct prose from the reader | Click or tap one paragraph to place the caret. |
| Format selected text | Choose one tool beside the selection. |
| Resume a matching private draft in Studio | Reload in the same tab. No restore prompt or manual scroll. |
| Start a page from Pages | Open New page, type the title and press Enter. |
| Move a selection into Studio | Select a unique phrase in one paragraph and open Edit page. Carry the selection back to the same revision with View page. |
| Discuss a passage | Select text, open Comments and share a snapshot. Show the cited words alongside the discussion. Keep the owner’s changes private until explicitly applied. |
| Check a long draft | Preview near the same relative depth. Return to the previous selection and scroll position in Write. |
| Reorder siblings in the reader | Drag once or use Alt + Arrow per position. Offer Undo and accept Cmd/Ctrl + Z while the moved link or Undo has focus. |
| Submit edits or publish a local draft | Open Review and explicitly confirm the intended action. |

For desktop and narrow touch sessions, record completion, elapsed time to the visible outcome,
extra actions, mistakes and successful recovery per task. Include a stale file and an interrupted
edit. Keep participant observations separate from automated browser timings and omit draft content.

## Verification requirement

Any change affecting templates, CSS, navigation, directives, or importers must pass `make verify-visual BASE=origin/main` and a critical screenshot review by a separate visual QA agent (never summarized as "looks right").

## Open design questions

- `TODO(lawrence):` Define the generic top-nav schema for non-docs Hugo menu imports (deferred QA-11).
- `TODO(lawrence):` Confirm visual taste rules for showcase/marketing hero animations and OLED dark mode contrast targets.
