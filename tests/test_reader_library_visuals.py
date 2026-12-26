"""The live source can advance without replacing reviewed library screenshots."""

import json
from pathlib import Path

import pytest
from PIL import Image

from tests.reader_visuals import REFERENCES, ROOT, SCREENS, compare_site


def test_reviewed_library_views_cover_the_manifest() -> None:
    pins = json.loads((ROOT / "config/reader-baselines.json").read_bytes())["current"]
    assert {path.name for path in REFERENCES.iterdir() if path.is_dir()} == set(pins)
    for name in pins:
        files = {p.stem for p in (REFERENCES / name).glob("*.png")}
        assert files == set(SCREENS), name


def test_library_comparison_requires_matching_inputs_and_flags_a_shift(tmp_path: Path) -> None:
    report = tmp_path / "example"
    references = tmp_path / "reviewed"
    report.mkdir()
    references.mkdir()
    info = report / "chromium.json"
    data = dict(library="example", passed=True, snapshot="current", engine="chromium", revision="a")
    info.write_text(json.dumps(data))
    original = Image.new("RGB", (390, 740), "white")
    for screen, filename in SCREENS.items():
        original.save(references / f"{screen}.png")
        original.save(report / filename)
    assert compare_site(report, references, "a") == []
    with pytest.raises(ValueError, match="example@b"):
        compare_site(report, references, "b")
    info.write_text(json.dumps({**data, "passed": False}))
    with pytest.raises(ValueError, match="passing Chromium"):
        compare_site(report, references, "a")
    info.write_text(json.dumps(data))
    original.paste("navy", (20, 50, 220, 54))
    original.save(report / SCREENS["actions-390-dark"])
    (references / "home-1440-light.png").unlink()
    (report / SCREENS["recovery-320-dark"]).unlink()
    changes = compare_site(report, references, "a")
    assert len(changes) == 3
    assert (report / "diff/actions-390-dark.png").is_file()
    assert not (references / "home-1440-light.png").exists()


def test_visual_matrix_counts_opaque_color_and_alpha_changes(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.syspath_prepend(str(ROOT))
    from scripts.verify.visual_diff import compare_images

    base, head = tmp_path / "base.png", tmp_path / "head.png"
    image = Image.new("RGBA", (3, 1), "white")
    image.save(base)
    image.putpixel((0, 0), (255, 255, 254, 255))
    image.save(head)
    assert compare_images(base, head, None) == (1, 3, False)
    image.putpixel((1, 0), (255, 255, 255, 0))
    image.save(head)
    assert compare_images(base, head, None) == (2, 3, False)
