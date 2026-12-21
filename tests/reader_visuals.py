"""Shared pixel tolerance and explicit replay of the pinned library screens."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[1]
REFERENCES = ROOT / "tests/fixtures/reader/libraries/linux"
SCREENS = {
    "home-1440-light": "candidate-chromium-1440-light-home.png",
    "home-390-light": "candidate-chromium-390-light-home.png",
    "actions-1440-light": "chromium-1440-light-candidate.png",
    "actions-390-dark": "chromium-390-dark-candidate.png",
    "recovery-1440-light": "candidate-chromium-1440-light-recovery.png",
    "recovery-320-dark": "candidate-chromium-320-dark-recovery.png",
}


def difference(expected: Image.Image, actual: Image.Image) -> Image.Image | None:
    if expected.size != actual.size:
        raise ValueError(f"Viewport changed from {expected.size} to {actual.size}")
    r, g, b = ImageChops.difference(expected.convert("RGB"), actual.convert("RGB")).split()
    mask = ImageChops.lighter(r, ImageChops.lighter(g, b)).point(lambda v: 255 if v > 16 else 0)
    if mask.histogram()[255] <= actual.width * actual.height * 0.0005:
        return None
    return Image.composite(Image.new("RGB", actual.size, "magenta"), actual.convert("RGB"), mask)


def compare_site(report: Path, references: Path, revision: str) -> list[str]:
    """Only compare a complete, successful export of the reviewed content."""
    info = json.loads((report / "chromium.json").read_bytes())
    if (
        info["passed"] is not True
        or info["library"] != report.name
        or info["engine"] != "chromium"
        or info["snapshot"] != "current"
        or info["revision"] != revision
    ):
        raise ValueError(f"Expected a passing Chromium replay of {report.name}@{revision}")
    changes = []
    for screen, filename in SCREENS.items():
        reference = references / f"{screen}.png"
        capture = report / filename
        if not capture.is_file() or not reference.is_file():
            changes.append(f"Missing {capture if not capture.is_file() else reference}")
            continue
        with Image.open(reference) as expected, Image.open(capture) as actual:
            diff = difference(expected, actual)
        if diff is not None:
            overlay = report / "diff" / reference.name
            overlay.parent.mkdir(exist_ok=True)
            diff.save(overlay)
            changes.append(f"{capture} differs from {reference} (see {overlay})")
    return changes


def main(reports: Path) -> None:
    from scripts.reader_baselines import load

    changes = []
    for name, pin in load()["current"].items():
        changes.extend(compare_site(reports / name, REFERENCES / name, pin.revision))
    if changes:
        raise SystemExit("\n".join(changes))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
