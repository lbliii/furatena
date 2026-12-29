#!/usr/bin/env python3
"""Validate built distributions without importing from the source checkout."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import zipfile
from pathlib import Path

RUNTIME_SUFFIXES = {".css", ".html", ".js", ".json", ".mjs", ".py", ".svg", ".wasm", ".woff2"}
CACHE_DIRECTORIES = {"__pycache__", ".docs-cache", ".docs-cache-test"}


def _runtime_paths(source_root: Path) -> set[str]:
    package_root = source_root / "src" / "furatena"
    paths: set[str] = set()
    for directory, subdirs, files in package_root.walk():
        subdirs[:] = [name for name in subdirs if name not in CACHE_DIRECTORIES]
        for name in files:
            path = directory / name
            if (path.suffix in RUNTIME_SUFFIXES or name == "py.typed") and path.is_file():
                paths.add(path.relative_to(source_root / "src").as_posix())
    if not paths:
        raise RuntimeError(f"no runtime package files found below {package_root}")
    return paths


def _wheel_paths(path: Path) -> set[str]:
    with zipfile.ZipFile(path) as archive:
        return {
            name
            for name in archive.namelist()
            if name.startswith("furatena/") and not name.endswith("/")
        }


def _sdist_paths(path: Path) -> set[str]:
    marker = "/src/furatena/"
    with tarfile.open(path, mode="r:gz") as archive:
        paths = set()
        for member in archive.getmembers():
            if not member.isfile() or marker not in member.name:
                continue
            relative = member.name.split(marker, maxsplit=1)[1]
            paths.add(f"furatena/{relative}")
        return paths


def _assert_archive_complete(path: Path, expected: set[str]) -> None:
    actual = _wheel_paths(path) if path.suffix == ".whl" else _sdist_paths(path)
    stale = sorted(
        name
        for name in actual - expected
        if Path(name).suffix in RUNTIME_SUFFIXES or Path(name).name == "py.typed"
    )
    if stale:
        formatted = "\n  ".join(stale)
        raise RuntimeError(
            f"{path.name} contains stale runtime files. Rebuild from a clean sdist:\n  {formatted}"
        )
    missing = sorted(expected - actual)
    if missing:
        formatted = "\n  ".join(missing)
        raise RuntimeError(f"{path.name} is missing runtime package files:\n  {formatted}")


def _environment_python(environment: Path) -> Path:
    return environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _environment_script(environment: Path, name: str) -> Path:
    suffix = ".exe" if os.name == "nt" else ""
    return environment / ("Scripts" if os.name == "nt" else "bin") / f"{name}{suffix}"


def _run(
    command: list[str], *, cwd: Path, env: dict[str, str], capture: bool = False
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=cwd,
        env=env,
        check=True,
        text=True,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.STDOUT if capture else None,
    )


def _project_version(source_root: Path) -> str:
    with (source_root / "pyproject.toml").open("rb") as handle:
        return str(tomllib.load(handle)["project"]["version"])


def _smoke_code(expected: set[str], expected_version: str) -> str:
    expected_json = json.dumps(sorted(expected))
    return f"""
import importlib.metadata
import importlib.resources
import importlib.util
import json
import os
import pathlib
import sys

repo = pathlib.Path(os.environ["FURA_REPO_ROOT"]).resolve()
contaminated = []
for entry in sys.path:
    if not entry:
        continue
    resolved = pathlib.Path(entry).resolve()
    if resolved == repo or repo in resolved.parents:
        contaminated.append(str(resolved))
assert not contaminated, f"repository paths leaked into sys.path: {{contaminated}}"
assert importlib.util.find_spec("chirp_ui") is None, "base installation pulled in legacy Chirp UI"
for decoder in ("brotli", "brotlicffi"):
    assert importlib.util.find_spec(decoder) is None, f"base install pulled in optional {{decoder}}"
assert hasattr(sys, "_is_gil_enabled"), "distribution smoke requires CPython 3.14t"
assert not sys._is_gil_enabled(), "distribution smoke unexpectedly enabled the GIL"

import furatena
from furatena.catalog.config import DocsConfig, ThemeConfig
from furatena.catalog.directives.icons import render_icon_html
from furatena.catalog.presentation_pack import discover_presentation_packs
from furatena.catalog.view_kinds import VIEW_KINDS
from furatena.cli.main import main

package_file = pathlib.Path(furatena.__file__).resolve()
assert repo not in package_file.parents, f"furatena imported from checkout: {{package_file}}"
assert callable(main)
assert "icon-book" in render_icon_html("book"), "installed directive icons are missing"
assert importlib.metadata.version("furatena") == {expected_version!r}

root = importlib.resources.files("furatena")
missing = []
for relative in json.loads({expected_json!r}):
    candidate = root.joinpath(*pathlib.PurePosixPath(relative).parts[1:])
    if not candidate.is_file():
        missing.append(relative)
assert not missing, f"installed distribution is missing package data: {{missing}}"

scripts = {{entry.name: entry.value for entry in importlib.metadata.entry_points(group="console_scripts")}}
themes = {{entry.name: entry.value for entry in importlib.metadata.entry_points(group="furatena.themes")}}
assert scripts.get("fura") == "furatena.cli.entry:main"
assert themes == {{"vanilla": "furatena.catalog.theme_pack:VANILLA"}}
assert not (package_file.parent / "themes/lagoon").exists()

from furatena.catalog.directives.manifest import validate_directive_manifest
from furatena.catalog.paths import BROWSER_ASSETS

assert validate_directive_manifest() == ([], [])
for name in ("docs-enhance.js", "catalog-explorer.js", "fura-static-search.js"):
    assert (BROWSER_ASSETS / "js" / name).is_file(), name
    assert not (package_file.parent / "themes/vanilla/skin/js" / name).exists(), name
    assert not (package_file.parent / "themes/furatena/assets/js" / name).exists(), name
for name in ("syntax.css", "docs-directives.css", "reader-directives.css", "reader-shell.css", "reader-tools.css"):
    assert (BROWSER_ASSETS / "css" / name).is_file(), name

pack_registry = {{
    pack.id: pack
    for pack in discover_presentation_packs(
        DocsConfig(root=pathlib.Path.cwd() / "pack-discovery-site", theme=ThemeConfig(use=None))
    )
}}
expected_views = {{spec.kind for spec in VIEW_KINDS}}
for identity in ("docs", "vanilla"):
    assert identity in pack_registry, f"expected bundled presentation pack is missing: {{identity}}"
for identity, pack in pack_registry.items():
    if pack.source != "packaged":
        continue
    assert pack.root.is_relative_to(package_file.parent), (identity, pack.root, package_file)
    assert repo not in pack.root.parents, (identity, pack.root, repo)
    assert pack.requires_trust == frozenset()
    if pack.kind == "layout":
        assert {{name for name, _path in pack.templates}} == expected_views
"""


def _smoke_vendor_files() -> tuple[str, ...]:
    return ("htmx-4.0.2.min.js", "hx-sse-4.0.2.min.js", "hx-preload-4.0.2.min.js")


def _live_smoke_code() -> str:
    assets = repr(_smoke_vendor_files())
    return (
        f"VENDOR_FILES = {assets}\n"
        + """
import asyncio
import os
import pathlib
from importlib.resources import files

from furatena.catalog.docs_app import DocsApp
from furatena.catalog.runtime import ServeConfig, ServeMode

app_root = pathlib.Path(os.environ["FURA_SMOKE_APP"])
docs = DocsApp.from_paths(
    app_root / "docs.yaml",
    repo_root=app_root,
    autodoc=False,
    serve=ServeConfig(ServeMode.AUTHOR, None, False, False),
)
assert docs.catalog.get_path("/docs/get-started/") is not None
app = docs.create_app()

async def fetch(path):
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": b"",
        "root_path": "",
        "headers": [],
        "server": ("testserver", 80),
        "client": ("127.0.0.1", 0),
    }
    body_sent = False
    status = 500
    body = []

    async def receive():
        nonlocal body_sent
        if not body_sent:
            body_sent = True
            return {"type": "http.request", "body": b"", "more_body": False}
        return {"type": "http.disconnect"}

    async def send(message):
        nonlocal status
        if message["type"] == "http.response.start":
            status = message["status"]
        elif message["type"] == "http.response.body":
            body.append(message.get("body", b""))

    await app(scope, receive, send)
    assert status == 200, path
    return b"".join(body)

async def check():
    document = (await fetch("/docs/get-started/")).decode("utf-8")
    assert "Get started" in document
    vendor = files("furatena.catalog") / "vendor"
    for name in VENDOR_FILES:
        route = "/docs-vendor/" + name
        assert document.count('src="' + route + '"') == (0 if name == "mermaid.min.js" else 1), route
        assert await fetch(route) == (vendor / name).read_bytes(), route

asyncio.run(check())
"""
    )


def _assert_workflow_outputs(app_root: Path, repo_root: Path) -> None:
    required = {
        "frozen/catalog.json",
        "frozen/search.json",
        "frozen/semantic.json",
        "frozen/structure.json",
        "frozen/tools.json",
        "frozen/channels.json",
        "public/index.html",
        "public/docs/get-started/index.html",
        "public/docs/guides/check-a-guide/index.html",
        "public/docs/guides/make-it-yours/index.html",
        "public/docs/reference/examples/index.html",
        "public/catalog.json",
        "public/search.json",
        "public/semantic.json",
        "public/tools.json",
        "public/llms.txt",
        "public/llms-full.txt",
        "public/channels.json",
        "public/docs-assets/manifest.json",
        "public/docs-theme/tokens/tokens.css",
        "public/docs-theme/local/styles.css",
        "public/docs-theme/local/directives.css",
        "public/docs-theme/local/js/docs-enhance.js",
        "public/docs-theme/local/js/fura-static-search.js",
        "public/docs-theme/local/js/catalog-explorer.js",
        "public/docs-vendor/htmx-4.0.2.min.js",
    }
    missing = sorted(relative for relative in required if not (app_root / relative).is_file())
    if missing:
        raise RuntimeError(f"packaged workflow did not generate required outputs: {missing}")
    if not list((app_root / "public" / "docs-assets").glob("theme.*.css")):
        raise RuntimeError("packaged workflow did not generate the hashed theme stylesheet")
    assets = app_root / "public/docs-theme"
    if any(assets.rglob("*.woff2")) or (assets / "local/skin").exists():
        raise RuntimeError("Vanilla exported unexpected site artwork or fonts")
    guide = (app_root / "public/docs/get-started/index.html").read_text()
    for marker in ('data-fura-theme-use="vanilla"', "data-reader-guide", "data-reader-tools"):
        if marker not in guide:
            raise RuntimeError(f"Missing {marker} on the exported starter guide")

    vendor = repo_root / "src" / "furatena" / "catalog" / "vendor"
    for name in _smoke_vendor_files():
        expected = (vendor / name).read_bytes()
        if (app_root / "public/docs-vendor" / name).read_bytes() != expected:
            raise RuntimeError(f"installed workflow changed public/docs-vendor/{name}")
    for folder in ("frozen/assets/vendor", "public/docs-assets/vendor"):
        if (app_root / folder).exists():
            raise RuntimeError(f"installed workflow exported a duplicate vendor folder: {folder}")

    home = (app_root / "public" / "index.html").read_text(encoding="utf-8")
    if 'class="fura-marketing-button fura-marketing-button--primary"' not in home:
        raise RuntimeError("packaged docs home did not render its Kida marketing CTA")

    page = (app_root / "public" / "docs" / "get-started" / "index.html").read_text(encoding="utf-8")
    if (
        "/static/chirpui" in home
        or "/static/chirpui" in page
        or (app_root / "public/static/chirpui.css").exists()
    ):
        raise RuntimeError("The native site export included legacy Chirp UI styles.")
    if "Get started" not in page:
        raise RuntimeError("packaged workflow generated an unexpected get-started page")
    for root in (app_root / "frozen", app_root / "public"):
        channels = json.loads((root / "channels.json").read_text(encoding="utf-8"))
        ids = {channel["id"] for channel in channels["channels"]}
        if not {"agent", "pdf"} <= ids:
            raise RuntimeError(f"{root / 'channels.json'} is missing agent output channels")


_PRIVATE_MARKER = "unpublished-launch-sample-7391"


def _check_starter_release(fura: str, root: Path, env: dict[str, str]) -> None:
    """Prove that the installed CLI catches a broken release and accepts its repair."""
    for path in (root / "public").rglob("*"):
        if path.is_file() and _PRIVATE_MARKER.encode() in path.read_bytes():
            raise RuntimeError(f"Draft content appeared in {path.relative_to(root)}")

    def evaluate(expected: str) -> None:
        result = subprocess.run(
            [fura, "evals", "--questions", "questions.json", "--public-dir", "public", "--json"],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        ok = expected == "passed"
        if result.returncode != (0 if ok else 2):
            raise RuntimeError(
                f"Expected a {expected} starter link, got exit {result.returncode}. "
                "Check the installed version and generated questions.json."
            )
        report = json.loads(result.stdout)
        (case,) = report["data"]["site_cases"]
        checks = case["checks"]
        if (
            report["ok"] is not ok
            or checks["link"]["status"] != expected
            or checks["link"]["required"] is not True
            or any(checks[key]["status"] != "skipped" for key in ("example", "search", "agent"))
        ):
            raise RuntimeError("Starter link coverage or opt-in checks changed unexpectedly.")

    guide = root / "public/docs/guides/write-a-guide/index.html"
    original = guide.read_bytes()
    heading = b'id="count-the-steps"'
    if original.count(heading) != 1:
        raise RuntimeError("Expected a unique Count the steps heading in the default guide.")
    evaluate("passed")
    try:
        for replacement in (b'id="renamed"', b"hidden " + heading):
            guide.write_bytes(original.replace(heading, replacement))
            evaluate("failed")
        guide.write_bytes(original + b'<div id="count-the-steps"></div>')
        evaluate("failed")
    finally:
        guide.write_bytes(original)
    evaluate("passed")


def _check_isolated_install(
    artifact: Path,
    *,
    expected: set[str],
    expected_version: str,
    repo_root: Path,
    uv: str,
) -> None:
    with tempfile.TemporaryDirectory(
        prefix=f"furatena-{artifact.suffix.removeprefix('.')}-"
    ) as raw:
        workspace = Path(raw)
        environment = workspace / "venv"
        child_env = os.environ.copy()
        child_env.pop("PYTHONPATH", None)
        child_env["PYTHON_GIL"] = "0"
        child_env["FURA_REPO_ROOT"] = str(repo_root)
        app_root = workspace / "standalone-app"
        child_env["FURA_SMOKE_APP"] = str(app_root)

        _run(
            [uv, "venv", "--no-project", "--python", sys.executable, str(environment)],
            cwd=workspace,
            env=child_env,
        )
        python = _environment_python(environment)
        _run(
            [
                uv,
                "pip",
                "install",
                "--python",
                str(python),
                "--strict",
                "--link-mode",
                "copy",
                "--no-config",
                # A fresh wheel install must not need a compiler, even with a warm cache.
                *(["--only-binary", ":all:"] if artifact.suffix == ".whl" else []),
                str(artifact),
            ],
            cwd=workspace,
            env=child_env,
        )
        _run(
            [str(python), "-I", "-c", _smoke_code(expected, expected_version)],
            cwd=workspace,
            env=child_env,
        )
        fura = str(_environment_script(environment, "fura"))
        help_result = _run(
            [fura, "--help"],
            cwd=workspace,
            env=child_env,
            capture=True,
        )
        if "usage:" not in (help_result.stdout or "").lower():
            raise RuntimeError(f"{artifact.name} CLI help did not contain a usage banner")
        _run(
            [fura, "init", str(app_root), "--name", "Packaged Smoke", "--json"],
            cwd=workspace,
            env=child_env,
        )
        _run(
            [
                fura,
                "--app-root",
                str(app_root),
                "check",
                "--content-only",
                "--warnings-as-errors",
                "--json",
            ],
            cwd=workspace,
            env=child_env,
        )
        _run(
            [str(python), "-I", "-c", _live_smoke_code()],
            cwd=workspace,
            env=child_env,
        )
        (app_root / "content/docs/unpublished.md").write_text(
            f"---\ntitle: Unpublished\ndraft: true\n---\n\n{_PRIVATE_MARKER}\n",
            encoding="utf-8",
        )
        _run(
            [fura, "--app-root", str(app_root), "build", "--catalog-only", "--json"],
            cwd=workspace,
            env=child_env,
        )
        _run(
            [
                fura,
                "--app-root",
                str(app_root),
                "build",
                "--base-path",
                "",
                "--json",
            ],
            cwd=workspace,
            env=child_env,
        )
        _assert_workflow_outputs(app_root, repo_root)
        _check_starter_release(fura, app_root, child_env)
        print(f"validated packaged standalone workflow: {artifact.name}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dist-dir", type=Path, default=Path("dist"))
    parser.add_argument("--source-root", type=Path, default=Path.cwd())
    args = parser.parse_args()

    source_root = args.source_root.resolve()
    dist_dir = args.dist_dir.resolve()
    wheels = sorted(dist_dir.glob("furatena-*.whl"))
    sdists = sorted(dist_dir.glob("furatena-*.tar.gz"))
    if len(wheels) != 1 or len(sdists) != 1:
        raise RuntimeError(
            f"expected exactly one furatena wheel and sdist in {dist_dir}; "
            f"found {len(wheels)} wheel(s) and {len(sdists)} sdist(s)"
        )

    expected = _runtime_paths(source_root)
    expected_version = _project_version(source_root)
    artifacts = [wheels[0], sdists[0]]
    normalized_version = expected_version.replace("-", "_")
    if any(
        not artifact.name.startswith(f"furatena-{normalized_version}") for artifact in artifacts
    ):
        raise RuntimeError(
            f"distribution filenames do not match project version {expected_version}: "
            f"{[artifact.name for artifact in artifacts]}"
        )
    for artifact in artifacts:
        _assert_archive_complete(artifact, expected)

    uv = shutil.which("uv")
    if uv is None:
        raise RuntimeError("uv is required to create isolated distribution environments")
    for artifact in artifacts:
        _check_isolated_install(
            artifact,
            expected=expected,
            expected_version=expected_version,
            repo_root=source_root,
            uv=uv,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
