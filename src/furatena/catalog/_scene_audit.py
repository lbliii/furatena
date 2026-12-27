"""Exercise declarative product demonstrations in the exported page's own browser."""

from __future__ import annotations

import random
from io import BytesIO
from typing import TYPE_CHECKING

from PIL import Image

from furatena.catalog._scene_contracts import (
    SCENES,
    changed_pixels,
    check_budget,
    check_paint,
    check_trajectory,
)

if TYPE_CHECKING:
    from playwright.sync_api import Locator, Page


def _pixels(data: bytes) -> Image.Image:
    return Image.open(BytesIO(data)).convert("RGB")


def _wait_for_plate(scene: Locator) -> None:
    """Only the selected engraving loads when the radio choice changes."""
    from playwright.sync_api import expect

    image = scene.locator('[data-plume-track="print"] img:visible')
    expect(image).to_have_js_property("complete", True, timeout=10000)
    if not image.evaluate("img => img.decode().then(() => true, () => false)"):
        raise ValueError("Cannot decode the selected fura-press engraving.")


def _exercise(scene: Locator, seed: int, *, expected: str | None) -> None:
    name = scene.get_attribute("data-plume-timeline") or ""
    # A third-party cover may use a recipe with its own controls and content.
    product = name == expected
    page = scene.page
    cues = scene.locator("[data-fura-cue]")
    rng = random.Random(seed)
    count = cues.count()
    if not count or not scene.evaluate("el => !!window.PlumeMotion?.getTimeline(el)"):
        raise ValueError(f"Missing controls or clock for {name}. Check the scene registration.")
    index = 1 if count > 1 else 0
    control = cues.nth(index)
    scene.scroll_into_view_if_needed()
    page.evaluate("document.fonts.ready")
    # Exercise a keyboard activation with reduced motion first.
    headline = scene.locator('[data-plume-track="line"]')
    before_title = headline.all_text_contents() if product and name == "fura-edition" else []
    if product and name in SCENES:
        # An intermediate reset can reach a live region without ever painting.
        monitor = scene.evaluate_handle("""el => {
            const clock = PlumeMotion.getTimeline(el);
            const seen = [];
            const unsubscribe = clock.subscribe(p => seen.push(p));
            seen.length = 0; // Ignore the initial snapshot at subscription.
            return () => {
                unsubscribe();
                return seen.length === 1 && seen[0] === clock.destination;
            };
        }""")
        try:
            control.press("Space")
        finally:
            atomic = monitor.evaluate("stop => stop()")
            monitor.dispose()
        if not atomic:
            raise ValueError(f"Expected one reduced-motion update for {name}. Check replay.")
    else:
        control.press("Space")
    if before_title and headline.all_text_contents() == before_title:
        raise ValueError("The edition control replayed without changing its headline.")
    if not scene.evaluate("""el => {
        const c = PlumeMotion.getTimeline(el);
        return !c.playing && c.progress === c.destination && el.contains(document.activeElement);
    }"""):
        raise ValueError(f"Check reduced motion and keyboard focus on {name}.")

    # A replay button can work even when the individual inspection stops break.
    for stop in scene.locator("[data-fura-stop]").all():
        stop.press("Enter")
        if not stop.evaluate("""button => {
            const root = button.closest('[data-plume-timeline]');
            const selected = button.dataset.furaStop;
            const notes = root.querySelectorAll('[data-fura-note]:not([hidden])');
            return document.activeElement === button &&
                root.querySelectorAll('[data-fura-stop][aria-pressed=true]').length === 1 &&
                button.getAttribute('aria-pressed') === 'true' &&
                PlumeMotion.getTimeline(root).progress === Number(selected) &&
                notes.length === 1 && notes[0].dataset.furaNote === selected;
        }"""):
            raise ValueError(f"Check keyboard selection and captions for {name}.")

    def frame(at: float) -> Image.Image:
        scene.evaluate("(el,p) => PlumeMotion.getTimeline(el).seek(p)", at)
        return _pixels(scene.screenshot())

    # Seek without disabling animations. Playwright's fast-forward would
    # otherwise finish the very WAAPI animations whose paint we want to test.
    page.emulate_media(reduced_motion="no-preference")
    if product and name == "fura-press":
        _wait_for_plate(scene)
    first, middle, last = frame(0), frame(0.5), frame(1)
    for before, after in ((first, middle), (middle, last)):
        if before.size != after.size:
            raise ValueError(f"{name} changed layout during playback. Reserve its scene bounds.")
        if changed_pixels(before, after) < 16:
            raise ValueError(f"No painted change on {name}. Check its track targets and frames.")

    check_paint(scene, name, last)
    if product:
        check_trajectory(scene, name, random.Random(seed).uniform(0.1, 0.9))

    # A clock can render every frame correctly even with a disconnected trigger.
    # Activate a different option and verify playback begins in the same task.
    started = scene.evaluate("""el => {
        const clock = PlumeMotion.getTimeline(el);
        const cue = el.querySelector('[data-fura-cue]');
        cue.click();
        return clock.playing;
    }""")
    if not started:
        raise ValueError(f"The control did not start {name}. Check the cue listener.")

    # Sample performance separately from screenshot latency. Give the renderer
    # a warm frame. Keep the initial play and the interrupted run separate.
    report = scene.evaluate("""async el => {
        const clock = PlumeMotion.getTimeline(el);
        const tick = () => new Promise(resolve => requestAnimationFrame(resolve));
        const start = await tick();
        let previous = start;
        const gaps = [];
        clock.seek(0);
        clock.play();
        while (clock.playing && gaps.length < 600) {
            const now = await tick();
            gaps.push(now - previous);
            previous = now;
        }
        gaps.sort((a,b) => a-b);
        return {frames:gaps.length, p95:Math.round(gaps[Math.ceil(.95*gaps.length)-1] || 0),
            duration:Math.round(previous-start), slow:gaps.filter(ms => ms > 50).length,
            max:Math.round(gaps.at(-1) || 0), finished:!clock.playing && clock.progress===1};
    }""")
    print(f"Scene {name} seed={seed} {report}", flush=True)
    check_budget(name, report)

    # Interrupt via the real controls and change the preference mid-flight.
    actions = [[rng.randrange(count), rng.randrange(1, 4)] for _ in range(8)]
    # Count retained playhead effects separately from short-lived CSS transitions.
    effect_count = """el => el.getAnimations({subtree:true}).filter(a =>
        a.playState==='paused' && a.effect.target?.hasAttribute('data-plume-track')).length"""
    baseline = scene.evaluate(effect_count)
    scene.evaluate(
        """async (el, actions) => {
        const cues = el.querySelectorAll('[data-fura-cue]');
        for (const [i,frames] of actions) {
            cues[i].click();
            for (let n=0; n<frames; n++) await new Promise(resolve => requestAnimationFrame(resolve));
        }
    }""",
        actions,
    )
    page.emulate_media(reduced_motion="reduce")
    page.wait_for_function(
        """el => {
        const c = PlumeMotion.getTimeline(el);
        return !c.playing && !c.paused && c.progress===c.destination;
    }""",
        arg=scene.element_handle(),
    )
    # Even the global reduced-motion reset needs a paint to settle color transitions.
    page.evaluate("new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")
    if not scene.evaluate(
        """(el,i) => {
        const controls = el.querySelectorAll('[data-fura-cue]');
        const target = controls[i];
        if (target.type==='radio' && !target.checked) return false;
        if (target.hasAttribute('aria-pressed') && target.getAttribute('aria-pressed')!=='true') return false;
        if (target.type==='checkbox' && Number(target.checked)!==PlumeMotion.getTimeline(el).progress) return false;
        return document.documentElement.scrollWidth <= innerWidth+1 &&
          !el.getAnimations({subtree:true}).some(a => a.playState==='running' && a.effect.getTiming().iterations!==Infinity);
    }""",
        actions[-1][0],
    ):
        raise ValueError(
            f"Check final selection, motion cleanup and overflow on {name}, seed {seed}."
        )
    if scene.evaluate(effect_count) != baseline:
        raise ValueError(f"Track effects changed after interruptions on {name}. Check cleanup.")
    if product:
        if name == "fura-press":
            _wait_for_plate(scene)
        check_trajectory(scene, name, rng.uniform(0.1, 0.9))


def _reader_trigger(page: Page, name: str) -> Locator:
    """Reach a reader tool by keyboard in the guide, drawer or page menu."""
    target = f'button[popovertarget="reader-{name}"]:not([popovertargetaction])'
    guide = page.locator("[data-reader-guide]")
    if guide.locator(target).is_visible():
        return guide.locator(target)
    switcher = page.locator("#docs-sidebar").locator(target)
    if name == "sections" and switcher.count():
        if not switcher.is_visible():
            page.locator(".docs-sidebar-toggle").press("Enter")
        return switcher
    menu = page.locator('[data-fura-part="page-actions-menu"]')
    if not menu.evaluate("el => el.matches(':popover-open')"):
        page.locator('[data-fura-part="page-actions-trigger"]').press("Enter")
    return menu.locator(target)


def _reader_motion(page: Page) -> None:
    """Check real reader surfaces without depending on a specific refresh rate."""
    page.emulate_media(reduced_motion="no-preference")
    page.evaluate("""() => {
        window.readerArrivals = [];
        document.addEventListener('animationstart', e => {
            if (e.animationName === 'fura-arrive') window.readerArrivals.push(e.target);
        });
    }""")
    for opener, target in (
        ("Control+k", "#search-modal .search-modal__container"),
        ("Enter", "#reader-sections"),
    ):
        if opener == "Enter":
            _reader_trigger(page, "sections").focus()
        page.keyboard.press(opener)
        page.wait_for_function(
            "selector => readerArrivals.includes(document.querySelector(selector))", arg=target
        )
        page.keyboard.press("Escape")
        page.locator(target).wait_for(state="hidden")
        if opener == "Enter" and page.locator("#docs-sidebar[data-open], :popover-open").count():
            page.keyboard.press("Escape")
    page.emulate_media(reduced_motion="reduce")
    page.keyboard.press("Control+k")
    if page.locator("#search-modal .search-modal__container").evaluate(
        "el => getComputedStyle(el).animationName === 'fura-arrive'"
    ):
        raise ValueError("Search moved in reduced motion. Check the media query.")
    page.keyboard.press("Escape")


def _scenes(page: Page, seed: int, *, expected: str | None = None) -> None:
    scenes = page.locator("[data-plume-timeline]:has([data-fura-cue])")
    if expected:
        names = scenes.evaluate_all("els => els.map(el => el.dataset.plumeTimeline)")
        if names.count(expected) != 1:
            raise ValueError(
                f"Expected one {expected} scene on the cover, found {names}. Check the timeline and cue markers."
            )
    if not scenes.count():
        raise ValueError("No interactive timeline mounted. Check the cover and its runtime.")
    for scene in scenes.all():
        try:
            _exercise(scene, seed, expected=expected)
        except Exception as error:
            error.add_note(f"Replay scene audit with seed {seed} at {page.viewport_size}.")
            raise
