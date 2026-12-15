"""Exercise the Plume build in a clean tree without touching the checkout."""

import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

SOURCE = Path(__file__).resolve().parent


def render(source: Path, *args: str, error: str | None = None) -> None:
    result = subprocess.run(
        ["sh", str(source / "render.sh"), *args], capture_output=True, text=True, check=False
    )
    output = result.stdout + result.stderr
    if error is None:
        if result.returncode:
            raise RuntimeError(output)
    elif result.returncode == 0 or error not in output:
        raise RuntimeError(f"Expected Plume to reject {error!r}. Received {output!r}")


def verify_toolbar(source: Path) -> None:
    """A block edit reaches both renders. A surrounding edit stays outside the block."""
    toolbar = source / "toolbar.plume"
    original = toolbar.read_text(encoding="utf-8")
    marker = "{% block modes %}"
    toolbar.write_text(
        original.replace(marker, f"outside-probe{marker}inside-probe", 1), encoding="utf-8"
    )
    render(source)
    render(source, "--check")
    specimens = source / "specimens"
    header = (specimens / "docs_header.html").read_text(encoding="utf-8")
    modes = (specimens / "docs_modes.html").read_text(encoding="utf-8")
    if "outside-probe" not in header or "inside-probe" not in header:
        raise RuntimeError("Toolbar edits did not reach the full header")
    if "outside-probe" in modes or "inside-probe" not in modes:
        raise RuntimeError("The standalone modes block lost its boundary")
    toolbar.write_text(original, encoding="utf-8")
    render(source)


def verify_host_boundary(source: Path) -> None:
    """Even a valid Plume local binding cannot take over a hosted view."""
    page = source / "pages/views/portal.plume"
    original = page.read_text(encoding="utf-8")
    page.write_text(
        """@plume 1
title = "Portal"
@data
[details]
type = "bool"
value = false
state = true
@layout
<button id="details" data-plume-pressed="details">Details</button>
@interactions
[flip]
on = "click"
element = "details"
do = "toggle"
state = "details"
""",
        encoding="utf-8",
    )
    render(source, error="routes and interactive behavior belong to the Chirp host")
    page.write_text(original, encoding="utf-8")
    render(source, "--check")


def verify(root: Path) -> None:
    source = root / "app/site_templates"
    shutil.copytree(SOURCE, source, ignore=shutil.ignore_patterns("__pycache__"))
    render(source)
    render(source, "--check")
    verify_toolbar(source)
    verify_host_boundary(source)
    view = Path("views/portal.html")
    site = root / "app/theme" / view
    package = root / "src/furatena/themes/docs" / view
    if site.read_bytes() != package.read_bytes():
        raise RuntimeError("Packaged and project portal disagree")
    package.write_text("drift", encoding="utf-8")
    render(source, "--check", error="portal.html differs")
    if package.read_text(encoding="utf-8") != "drift":
        raise RuntimeError("--check modified the packaged portal")
    page = source / "pages/views/portal.plume"
    original = page.read_text(encoding="utf-8")
    page.write_text(original.replace("mount.label", "mount.lable"), encoding="utf-8")
    render(source, error="lable")
    if package.read_text(encoding="utf-8") != "drift":
        raise RuntimeError("Invalid source partially updated the output")
    page.write_text(
        original.replace("{{ mount.label }}", "{% block host_unknown %}{% end %}", 1),
        encoding="utf-8",
    )
    render(source, error="unknown host block")
    page.write_text(original, encoding="utf-8")
    # A bound partial fails during host import validation, before the
    # generated-template sweep can detect an orphaned output.
    bound = source / "pages/partials/product_home.plume"
    removed = bound.rename(bound.with_suffix(".removed"))
    render(source, error="imports without a Plume source: ['partials/product_home']")
    removed.rename(bound)
    partial = source / "pages/partials/gilded_icons.plume"
    partial.rename(partial.with_suffix(".removed"))
    render(source, error="without Plume sources")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        verify(Path(tmp))
