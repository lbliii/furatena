# Motion on reader and product pages

Movement follows an action. Keep navigation, controls and text usable throughout.
The reader owns its surfaces. Product views opt into the Plume timeline runtime
by including `runtime/motion.html` once. The standalone Plume gallery uses its
own runtime. Never install another router or intercept history for a transition.

## Timing and ownership

| Event | Visual response | Owner |
| --- | --- | --- |
| Focus, pointer, selected result | Paint the selection immediately, ease the color in 100 ms | Reader CSS |
| Search or reader sheet | Lift the new surface into place over 180 ms, release it on dismissal | Reader CSS |
| Open a document or replace its article | Fade in the new article in place over 200 ms, leave the surrounding navigation still | Reader CSS |
| Change an example | Animate only the changed parts, in reading order | Plume Motion |
| Pause, scrub or change direction | Start at the current position of the same clock | Scene |
| Reduce motion, hide tab or leave page | Stop playback and show the requested state | Plume Motion |

Keep the useful final state in the markup. Native checkboxes and radios own
their values, buttons own activation, and the timeline owns visual interpolation.
A selection made during playback supersedes the earlier one. Never delay focus,
URL changes, dialog dismissal or an accessible announcement for animation.
Use CSS for reader feedback so a normal article does not download the scene bundle.

## Product scenes

| Site | Trigger and meaning | Timeline |
| --- | --- | --- |
| Kida | Assemble the component in depth order, then explode it in reverse | fura-fit |
| Patitas | Turn the sheet from Markdown to its tree or rendered HTML | fura-fold |
| Rosettes | Pull the new ink across the printing plate and reveal its name | fura-press |
| Chirp | Reprint only the changed lines of the front-page headline | fura-edition |
| Zoomies | Follow a datagram through the event loop, protocol and outgoing queue | fura-relay |
| Milo | Tune the selected signal before the teletype prints the ticket | milo-console |
| Pounce | Scrub the response, compare buffered delivery with streaming | pounce-trace |
| Plume | Follow an edit from changed copy to source to affected routes | plume-review |

For a new cover, put `data-plume-timeline` on the smallest stable scene root.
Mark descendants with `data-plume-track`. The fold, press and edition recipes
replay on a change to a marked input or click on a marked button
(`data-fura-cue`). Fit follows a checkbox, including restored form state.
Relay enables its replay button only after setup. A custom scene can instead
register its own named definition with `PlumeMotion.choreograph`. Keep all
listeners scoped to the setup signal. Moving a track out of a mounted root
requires replacing the root so the timeline can bind its new elements.

## Authoring a cover

Each recipe accepts named descendants. Names are local to the nearest timeline.
Attach each track to the visual layer it owns, keeping controls outside moving
layers so keyboard focus stays still.

| Recipe | Required tracks | Controls |
| --- | --- | --- |
| `fura-fit` | `drawing`, `lid`, `insert`, `guide` | Mark a checkbox. Define `--fit-lid` and `--fit-insert` on the drawing root to match the checked CSS geometry. |
| `fura-fold` | `leaf`, `imprint` | Mark representation choices. Keep the original text available without a script. |
| `fura-press` | `print`, `caption`, up to four `registration` marks | Mark palette radios. The plate owns the reveal while the native selection owns which image is visible. |
| `fura-edition` | `flash`, up to three `line` elements | Mark the update button. Change the existing text nodes in the click handler. |
| `fura-relay` | `packet`, three `hop` elements | Use a 440-unit horizontal path. Mark a hidden replay button with `data-fura-cue data-fura-replay`. Optional buttons in `[data-fura-steps]` seek to `data-fura-stop` values of 0, 0.5 or 1. Match these with `data-fura-note` captions. |

For example, let a reader replay a printed impression. The complete text is
visible without JavaScript.

```html
<figure data-plume-timeline="fura-press">
  <div data-plume-track="print">Hello, world</div>
  <span data-plume-track="registration" aria-hidden="true">+</span>
  <button type="button" hidden data-fura-cue data-fura-replay>Print again</button>
  <figcaption data-plume-track="caption">First impression</figcaption>
</figure>
{% include "runtime/motion.html" %}
```

The reader uses `--fura-motion-respond`, `--fura-motion-surface`,
`--fura-motion-read` and `--fura-motion-settle`. The separate
`--fura-surface` token is a color. Set timing overrides on the nearest surface
and preserve the reduced-motion media query.

## Verification

Use the candidate Furatena wheel when exporting each site under its deployment
prefix. Assemble Plume's gallery alongside the guide before testing it. Follow
[the staged theme checks](PRESENTATION_PACKS.md#check-an-exported-theme).
Exercise real controls and rapid input, compare painted frames at deterministic
positions, and check settled states with and without motion. Review a failure
at its recorded width, color scheme and seed. Track frame delays separately
from screenshot time. Inspect new artwork and confirm the motion explains
the state change at phone and desktop sizes before publishing.

### Run the same checks as Pages

From an isolated publisher environment with Playwright and Chromium installed,
point the command at the finished artifact. For a locally built candidate use
the candidate wheel in the publisher environment before exporting. For a
published rollout, pin the release that contains these recipes in each site's
publisher input and regenerate the matching lock. The first release with these recipes and
the required-scene check is 0.6.5.

```sh
python -m furatena.catalog.theme_audit "$PAGES" --base-path /kida --expect-scene fura-fit
python -m furatena.catalog.theme_audit "$GALLERY" --base-path /plume --start docs/get-started/ --expect-scene plume-review
```

A literal `data-fura-cue` on the exported homepage opts the site into the
scene checks. Mark the controls that change or replay the scene. A custom
clock must expose those controls inside its timeline root and leave its
initial state settled. Pass `--expect-scene NAME` on every deployment with a signature scene.
This fails if the timeline or its cue markers disappear or a duplicate mounts.
Without the option or marker the checker runs only the reader checks.
Keep site-specific tests for domain behavior such as chunk arrival times and
printed output.

The browser visits 375, 820 and 1440 pixels in light and dark modes. The
seed is twice the viewport width plus one in dark mode. For each scene it
checks keyboard activation with reduced motion, including the selected stop
and its caption where present. It seeks to the start, midpoint
and end, and compares painted pixels and bounds. It then times an uninterrupted
playback, reports the 95th percentile frame gap and the longest gap, interrupts
the controls in a seeded sequence and switches to reduced motion during that
sequence. A run fails on stalled playback, a frame gap over 500 ms, a stale
selection or a running finite animation after settling. These are smoke checks.
A consistent frame rate on constrained hardware needs device profiling.
