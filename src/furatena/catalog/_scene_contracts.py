"""Behavior and paint contracts for the eight library demonstrations."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING

from PIL import Image, ImageChops

if TYPE_CHECKING:
    from playwright.sync_api import Locator

_PROBE = Path(__file__).with_name("_scene_probe.js").read_text(encoding="utf-8")

# Subject to isolate in the finished frame and expected normal-speed duration (ms).
# Generic third-party timelines still get the shared visual and timing checks.
SCENES = {
    "fura-fit": ("lid", 740),
    "fura-fold": ("leaf", 460),
    "fura-press": ("print", 530),
    "fura-edition": ("line", 410),
    "fura-relay": ("packet", 1440),
    "milo-console": ("ticket", 760),
    "pounce-trace": ("sweep", 1000),
    "plume-review": ("route", 720),
}


def changed_pixels(before: Image.Image, after: Image.Image) -> int:
    if before.size != after.size:
        raise ValueError("The scene changed size. Reserve its bounds during playback.")
    diff = ImageChops.difference(before, after)
    return max(sum(channel.histogram()[12:]) for channel in diff.split())


def check_paint(scene: Locator, name: str, last: Image.Image) -> None:
    """Subtract a still frame with only the subject hidden. Siblings cannot stand in for it."""
    if name not in SCENES:
        return

    subject, _ = SCENES[name]
    masked = scene.screenshot(
        style=f'[data-plume-timeline="{name}"] [data-plume-track="{subject}"] '
        "{opacity:0!important;transition:none!important}"
    )
    if changed_pixels(last, Image.open(BytesIO(masked)).convert("RGB")) < 16:
        raise ValueError(f"No painted change for {name}/{subject}. Check visibility and occlusion.")


def check_trajectory(scene: Locator, name: str, sample: float) -> None:
    """Inspect real rendered geometry, selection and timing without advancing wall time."""
    if name not in SCENES:
        return
    failure = scene.evaluate(_PROBE, sample)
    if failure:
        raise ValueError(f"Invalid state in {name}. Check the trajectory and controls ({failure}).")


def check_budget(name: str, report: dict[str, float]) -> None:
    """Allow occasional scheduling noise but reject sustained frame loss and long stalls."""
    expected = SCENES[name][1] if name in SCENES else None
    if (
        not report["finished"]
        or report["frames"] < 2
        or report["p95"] > 80
        or report["max"] > 350
        or report["slow"] > max(2, report["frames"] * 0.15)
        or (expected and not 0.8 * expected <= report["duration"] <= 1.3 * expected + 100)
    ):
        raise ValueError(
            f"Playback exceeded its budget on {name}. Inspect the recorded gaps and duration."
        )
