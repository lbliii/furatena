"""Prepare a public, offline CPython runtime from an unpacked Pyodide and explicit wheels."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import tempfile
import zipfile
from email.parser import BytesParser
from pathlib import Path, PurePosixPath

_RUNTIME = (
    "pyodide.mjs",
    "pyodide.asm.mjs",
    "pyodide.asm.wasm",
    "python_stdlib.zip",
    "pyodide-lock.json",
)
BUNDLE = (*_RUNTIME, "project.zip")
MANIFEST = "runtime.json"


def _digest(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def validate_bundle(root: Path) -> None:
    """Only the files prepared for publication can be exposed as static assets."""
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Use a real directory for example-python, without symlinks.")
    files = {path.name for path in root.iterdir() if path.is_file() and not path.is_symlink()}
    if files != {*BUNDLE, MANIFEST} or len(list(root.iterdir())) != len(files):
        raise ValueError("Publish only the files in the generated example-python bundle.")
    manifest = json.loads((root / MANIFEST).read_text())
    if manifest.get("files") != {name: _digest(root / name) for name in BUNDLE}:
        raise ValueError("Rebuild the example-python bundle after changing its assets.")


def _add_wheel(wheel: Path, target: zipfile.ZipFile, names: set[str]) -> str:
    if not wheel.name.endswith("-none-any.whl"):
        raise ValueError(f"Expected a pure Python wheel, got {wheel.name}.")
    with zipfile.ZipFile(wheel) as library:
        metadata = [n for n in library.namelist() if n.endswith(".dist-info/METADATA")]
        if len(metadata) != 1:
            raise ValueError(f"Missing or ambiguous metadata in {wheel.name}.")
        info = BytesParser().parsebytes(library.read(metadata[0]), headersonly=True)
        for member in library.infolist():
            if member.is_dir():
                continue
            name = member.filename
            path = PurePosixPath(name)
            if (
                path.is_absolute()
                or ".." in path.parts
                or str(path) != name
                or "\\" in name
                or name in names
                or member.external_attr >> 28 == 10
                or path.parts[0].endswith(".data")
                or path.suffix in {".so", ".pyd", ".dll", ".pth"}
            ):
                raise ValueError(f"Unsupported or overlapping wheel file {name!r}.")
            names.add(name)
            target.writestr(zipfile.ZipInfo(name), library.read(member), zipfile.ZIP_DEFLATED)
    return f"{info['Name']} {info['Version']}"


def prepare(runtime: Path, wheels: list[Path], output: Path, *, setup: Path | None = None) -> None:
    """Stage without executing project code or resolving dependencies on the network."""
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a new output directory to avoid replacing a published bundle.")
    lock = json.loads((runtime / "pyodide-lock.json").read_text())
    version = lock["info"]["python"]
    if not version.startswith("3.14."):
        raise ValueError("Supply a Pyodide distribution that includes CPython 3.14.")
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        folder = Path(tmp) / "bundle"
        folder.mkdir()
        for name in _RUNTIME:
            shutil.copyfile(runtime / name, folder / name)
        bootstrap = "_furatena_setup.py"
        names = {bootstrap}
        with zipfile.ZipFile(folder / "project.zip", "w", zipfile.ZIP_DEFLATED) as project:
            if setup:
                project.writestr(
                    zipfile.ZipInfo(bootstrap), setup.read_bytes(), zipfile.ZIP_DEFLATED
                )
            packages = [_add_wheel(wheel, project, names) for wheel in sorted(wheels)]
        data = {
            "python": version,
            "packages": packages,
            "files": {name: _digest(folder / name) for name in BUNDLE},
        }
        (folder / MANIFEST).write_text(json.dumps(data, indent=2) + "\n")
        folder.rename(output)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("example-python"))
    parser.add_argument("--setup", type=Path, help="Public Python setup for >>> transcripts")
    parser.add_argument("wheels", nargs="+", type=Path)
    args = parser.parse_args()
    prepare(args.runtime, args.wheels, args.output, setup=args.setup)


if __name__ == "__main__":
    main()
