# Motion on reader and product pages

Movement follows an action. Keep navigation, controls and text usable throughout.
The reader owns its surfaces. Product views opt into the Plume timeline runtime
by including `runtime/motion.html` once. The standalone Plume gallery uses its
own runtime. Never install another router or intercept history for a transition.

## Default theme

A fresh `fura init` site gets motion in the bundled stylesheet. On the
homepage the site mark leads, the heading follows, the first paragraph
and description settle together, and the links arrive last. The sequence
takes 400 ms with the default settings. Text starts visible, links work
immediately and the surrounding navigation stays put. A custom cover
keeps its own entrance unless it uses `data-fura-part="home-intro"`.

The desktop navigation responds to pointer and keyboard focus. Click to
pin a menu, press Escape to dismiss it or Tab out to move on. Closing
removes links from keyboard navigation immediately. On small screens
the drawer follows the reading direction and returns focus to its opener.
Browsers without discrete display transitions can close a panel instantly.

Linked cards and primary actions lift on hover or keyboard focus and
compress on press. Static cards stay still. The selected tab and expanded
disclosure reveal their contents in place. The article keeps its own
short fade so a long page never slides under the pointer.

The entrance and interaction rules run on screen with
`prefers-reduced-motion: no-preference`. The reduced-motion path preserves
selection, focus and visibility. Printing uses the settled content.
The starter requires no timeline script. See [theme overrides](THEMING.md#default-motion)
for the timing variables.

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
| Zoomies (historical fixture) | Follow a datagram through the event loop, protocol and outgoing queue | fura-relay |
| Milo | Tune the selected signal before the teletype prints the ticket | milo-console |
| Pounce | Scrub the response, compare buffered delivery with streaming | pounce-trace |
| Plume | Follow an edit from changed copy to source to affected routes | plume-review |

Zoomies now exercises the stock search landing page. Keep relay coverage in the historical fixture.

For a new cover, put `data-plume-timeline` on the smallest stable scene root.
Mark descendants with `data-plume-track`. The fold, press and edition recipes
replay on a change to a marked input or click on a marked button
(`data-fura-cue`). Fit follows a checkbox, including restored form state.
Relay enables its replay button only after setup. A custom scene can instead
register its own named definition with `PlumeMotion.choreograph`. Keep all
listeners scoped to the setup signal.

### Scene lifecycle

Each recipe registers independently. A broken stack must leave a valid fold
usable. The publisher ships Plume Motion 0.5.0. The reader scale maps feedback
and scroll tokens to Plume's custom properties. The compiler copies the
licensed assets without rewriting CSS. Its `clock.replay()` settles
directly at the destination under reduced motion. The keyboard audit observes
the playhead to catch transient resets and duplicate announcements even when
the final screenshot looks correct. Cached 0.3.0 runtimes use a static seek
and need a root replacement to bind new tracks.

In 0.3.1 the same root keeps its playhead
when a track changes. Unrelated track groups keep their effects. The host can
call `PlumeMotion.refreshTimeline(root)` for same-task measurements and
`PlumeMotion.disposeTimeline(root)` for deliberate teardown. Prefer delegated
controls for swappable content. Replace the root for a new setup and new
application references. Independent instances of the same recipe use isolated
mounts when the runtime supports them.

The publisher generates its browser assets from the compiler wheel. For a
release, publish Plume first, update the compiler pin in
`app/site_templates/build.py`, regenerate with `sh app/site_templates/render.sh`
and run the same command with `--check`. Then release Furatena and update
the site publisher locks. No project needs a second copy of the runtime.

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

Chromium is the default. Install the matching browser with Playwright and
pass `--engine webkit` or `--engine firefox` for another engine. The browser
visits 375, 820 and 1440 pixels in light and dark modes. The default seed is
twice the viewport width plus one in dark mode. Pass `--seed 751` to repeat
that input sequence at every width and in both themes. For each scene it
checks keyboard activation with reduced motion, including the selected stop
and its caption where present. It seeks to the start, midpoint
and end, and compares painted pixels and bounds. It then times an uninterrupted
playback, reports the 95th percentile frame gap and the longest gap, interrupts
the controls in a seeded sequence and switches to reduced motion during that
sequence. The checker rejects stale selections, leaked track effects and
finite animations that keep running after settlement.

## What has to move

A working clock and a changing screenshot can miss a missing subject. When
the packet was hidden in a Zoomies fault-injection test, the changing
indicators were enough to pass the original whole-scene comparison. The
audit now takes a second settled screenshot with the subject suppressed.
At least 16 pixels must differ by 12 or more levels in one color channel.
A hidden or completely covered subject fails even if its siblings move.

When `--expect-scene` selects one of the eight named covers, the audit also
checks its product-specific controls and content. Other users of the recipes
keep the shared paint and timing checks. Named covers seek to quarter points
and a seeded intermediate
position in both directions, then repeat the checks after interruption.
The same position must produce the same transform, opacity, clipping and
stroke offset. The assertions run against the rendered controls and artwork.

| Site | Isolated subject | Behavior checked | Duration |
| --- | --- | --- | --- |
| Kida | Lid | Insert precedes the lid, guides disappear | 740 ms |
| Patitas | Leaf | Sheet opens before its imprint, selected representation is visible | 460 ms |
| Rosettes | Print | Ink reveals before the matching image and caption settle | 530 ms |
| Chirp | Headline | Lines arrive in order and agree with the spoken headline | 410 ms |
| Zoomies (historical fixture) | Packet | Packet follows the SVG path and stops match the caption | 1440 ms |
| Milo | Ticket | Signal tunes before printing the selected channel | 760 ms |
| Pounce | Sweep | Cursor, time, line and buffered or streaming delivery agree | 1000 ms |
| Plume | Route marks | Edit precedes source and routes, changed count matches links | 720 ms |

## Performance budgets

Measure an uninterrupted run at normal speed, separately from screenshots.
Fail if playback does not finish, produces fewer than two frames, exceeds
80 ms at the 95th percentile or has a gap over 350 ms. Allow two slow frames
or 15% of frames over 50 ms, whichever is greater. Named demonstrations
must take at least 80% of the expected duration and at most 130% plus
100 ms. The allowance accommodates scheduling noise on shared runners.
These thresholds catch severe regressions. They do not guarantee smooth
playback on a particular device.

Record the scene, seed, viewport, color scheme, browser and frame report.
Re-run the staged audit with the same assets. To check sensitivity, hide
only the named subject, freeze its transform or change its selection while
leaving the other tracks alive. A good run must fail for the intended reason.
Compare first playback with repeat playback. An early WebKit stall on the
Plume homepage came from loading offscreen preview frames, so the gallery
loads those apps as their thumbnails approach the viewport.
