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


def verify(root: Path) -> None:
    source = root / "app/lagoon"
    shutil.copytree(SOURCE, source, ignore=shutil.ignore_patterns("__pycache__"))
    render(source)
    render(source, "--check")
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
    partial = source / "pages/partials/retrieval_example.plume"
    partial.rename(partial.with_suffix(".removed"))
    render(source, error="without Plume sources")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        verify(Path(tmp))
