"""Exercise the advertised Git starter on a clean checkout of a public revision."""

from __future__ import annotations

import functools
import hashlib
import http.server
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

GIT = "git+https://github.com/lbliii/furatena.git"
GUIDE = "docs/guides/write-a-guide"
EVALS = ["evals", "--questions", "questions.json", "--public-dir", "public"]


def run(root: Path, *args: str, expected: int = 0) -> str:
    env = os.environ.copy()
    for name in ("PYTHONPATH", "VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT", "UV_PROJECT"):
        env.pop(name, None)
    result = subprocess.run(
        args, cwd=root, env=env, capture_output=True, text=True, encoding="utf-8", timeout=240
    )
    if result.returncode != expected:
        raise RuntimeError(
            f"{args} exited {result.returncode}, expected {expected}.\n"
            f"{result.stdout[-1500:]}\n{result.stderr[-1500:]}"
        )
    return result.stdout + result.stderr


def snapshot(root: Path) -> dict[Path, bytes]:
    return {
        file.relative_to(root): hashlib.sha256(file.read_bytes()).digest()
        for file in root.rglob("*")
        if file.is_file()
    }


class Server(http.server.ThreadingHTTPServer):
    request_queue_size = 128


def check_search(base: str, *, edited: bool) -> None:
    """The starter lesson and its bookmarked heading work on phone and desktop."""
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for width in (320, 1280):
            page = browser.new_page(viewport={"width": width, "height": 780})
            page.set_default_timeout(7000)
            page.goto(base)
            page.get_by_role("link", name="Edit a guide", exact=True).click()
            page.locator('h1:text-is("Get started")').wait_for()
            page.keyboard.press("Control+k")
            question = "Add a checkpoint" if edited else "Count the steps"
            page.locator('#search-modal input[type="search"]').fill(question)
            page.locator("#search-modal .search-modal__result-link").first.click()
            anchor = "add-a-checkpoint" if edited else "count-the-steps"
            page.locator(f"h2#{anchor}").wait_for()
            assert page.url == f"{base}/{GUIDE}/#{anchor}", page.url
            assert page.locator("h2#add-a-checkpoint").count() == int(edited)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.close()
        browser.close()


def read_site(public: Path, *, edited: bool) -> None:
    """Serve only the deployed tree."""
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(public))
    with Server(("127.0.0.1", 0), handler) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            check_search(f"http://127.0.0.1:{server.server_port}", edited=edited)
        finally:
            server.shutdown()
            worker.join()


def preview(site: Path) -> None:
    """Launch the generated project's installed CLI directly so we own its process."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    cli = site / ".venv" / ("Scripts/fura.exe" if os.name == "nt" else "bin/fura")
    with subprocess.Popen([str(cli), "serve", "--port", str(port)], cwd=site) as proc:
        try:
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    raise RuntimeError(f"Preview exited with status {proc.returncode}")
                try:
                    with urllib.request.urlopen(base + "/readyz", timeout=2) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(0.25)
            else:
                raise RuntimeError("The live preview never became ready")
            check_search(base, edited=True)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()


def rehearse(work: Path, revision: str) -> None:
    start = time.monotonic()
    run(work, "uvx", "--python", "3.14t", "--from", f"{GIT}@{revision}", "fura", "init", "my-docs")
    site = work / "my-docs"
    assert f"{GIT}@{revision}" in (site / "pyproject.toml").read_text(encoding="utf-8")

    def fura(*args: str, expected: int = 0) -> str:
        return run(site, "uv", "run", "fura", *args, expected=expected)

    report = json.loads(
        run(site, "uv", "run", "--quiet", "python", "-m", "furatena.project.starter_info")
    )
    assert report["official_revision"] == revision and not report["gil_enabled"], report
    print(json.dumps(report))

    public = site / "public"
    guide = site / f"content/{GUIDE}.md"
    marker = "starter-draft-7a66b8e2"
    (site / "content/docs/internal.md").write_text(
        f"---\ntitle: Unpublished\ndraft: true\n---\n\n{marker}\n", encoding="utf-8"
    )
    source = guide.read_text(encoding="utf-8")
    lesson = (site / "content/docs/get-started.md").read_text(encoding="utf-8")
    edit = lesson.split("```markdown\n", 1)[1].split("```", 1)[0]
    assert "## Add a checkpoint" in edit and "## Add a checkpoint" not in source
    fura("build")
    assert "link: passed" in fura(*EVALS)
    deployed = work / "deployed"
    previous = work / "previous"
    shutil.copytree(public, deployed)
    original = snapshot(deployed)
    guide.write_text(source + "\n" + edit, encoding="utf-8")
    fura("build")
    assert edit.strip() in (public / f"{GUIDE}.md").read_text(encoding="utf-8")
    preview(site)

    guide.write_text(source.replace("## Count the steps", "## Count each step"), encoding="utf-8")
    fura("build")
    failure = fura(*EVALS, expected=2)
    assert "link: failed" in failure and "#count-the-steps" in failure
    print(f"Scripted time to first finding: {time.monotonic() - start:.1f}s")
    guide.write_text(source + "\n" + edit, encoding="utf-8")
    fura("build")
    assert "link: passed" in fura(*EVALS)
    good = snapshot(public)

    config = site / "docs.yaml"
    settings = config.read_bytes()
    config.write_text("site: [\n", encoding="utf-8")
    diagnostic = fura("build", expected=3)
    assert "docs.yaml" in diagnostic and "Traceback" not in diagnostic, diagnostic
    assert snapshot(public) == good
    config.write_bytes(settings)
    broken = site / "content/docs/broken.md"
    broken.write_text("---\ntitle: [broken\n---\n# Broken\n", encoding="utf-8")
    assert "broken.md" in fura("build", "--full", expected=2)
    assert snapshot(public) == good
    broken.unlink()
    fura("build", "--full")
    fura("check", "--content-only", "--warnings-as-errors")
    assert "link: passed" in fura(*EVALS)

    # Rehearse a static host switch in a sandbox. Do not publish or rebuild the old release.
    for file in public.rglob("*"):
        if file.is_file():
            assert marker.encode() not in file.read_bytes(), file.relative_to(public)
    deployed.rename(previous)
    shutil.copytree(public, deployed)
    read_site(deployed, edited=True)
    deployed.rename(work / "withdrawn")
    previous.rename(deployed)
    assert snapshot(deployed) == original
    read_site(deployed, edited=False)


if __name__ == "__main__":
    revision = (
        os.environ.get("STARTER_REVISION")
        or subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    )
    if not re.fullmatch("[0-9a-f]{40}", revision):
        raise SystemExit("Set STARTER_REVISION to a published Git commit.")
    with tempfile.TemporaryDirectory(prefix="fura rehearsal ") as directory:
        rehearse(Path(directory), revision)
