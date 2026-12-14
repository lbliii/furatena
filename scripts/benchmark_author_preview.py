#!/usr/bin/env python3
"""Trace external Markdown saves through Furatena's local author preview in Chromium."""

from __future__ import annotations

import argparse
import asyncio
import json
import multiprocessing
import os
import socket
import sys
import tempfile
import threading
import time
from collections import deque
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager, redirect_stdout
from pathlib import Path
from statistics import median
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "src") not in sys.path:
    sys.path.insert(0, str(REPO / "src"))

from playwright.async_api import Page, async_playwright  # noqa: E402

from furatena.catalog.author_benchmarks import (  # noqa: E402
    _environment_metadata,
    _write_author_config,
    generate_author_corpus,
)
from furatena.catalog.benchmarks import assert_free_threading  # noqa: E402
from furatena.catalog.loader import DocCatalog  # noqa: E402
from furatena.catalog.registry import CatalogRegistry  # noqa: E402
from furatena.catalog.watch import SourceWatcher  # noqa: E402
from furatena.cli.main import main as cli_main  # noqa: E402

_ROUTE = "/docs/page-00001/"
_STAGES = {
    "publish": (CatalogRegistry, "apply_source_changes"),
    "refresh": (DocCatalog, "_refresh_sources"),
    "scan": (DocCatalog, "_scan_sources"),
    "graph": (CatalogRegistry, "_finalize_federated"),
}


def _serve(root: Path, port: int, baseline: bool) -> None:
    """Patch only the disposable server. Never record request or source data."""
    assert_free_threading()
    os.environ["FURA_APP_ROOT"] = str(root)
    events: deque[tuple[str, int, int, bool]] = deque(maxlen=2048)
    lock = threading.Lock()

    def instrument(label, operation):
        def run(instance, *args, **kwargs):
            if label == "publish" and not (args[0] if args else kwargs.get("paths")):
                return operation(instance, *args, **kwargs)
            start = time.monotonic_ns()
            success = False
            try:
                result = operation(instance, *args, **kwargs)
                success = result is not False
                return result
            finally:
                with lock:
                    events.append((label, start, time.monotonic_ns(), success))

        return run

    with ExitStack() as stack:
        if baseline:

            async def regular_wait(*_args):
                await asyncio.sleep(0.25)

            stack.enter_context(patch.object(SourceWatcher, "_wait_for_change", regular_wait))
            stack.enter_context(patch.object(SourceWatcher, "_prioritize", lambda *_: None))
        for label, (cls, name) in _STAGES.items():
            stack.enter_context(patch.object(cls, name, instrument(label, getattr(cls, name))))
        try:
            with redirect_stdout(sys.stderr):
                cli_main(
                    [
                        "serve",
                        "--author",
                        "--no-autodoc",
                        "--host",
                        "127.0.0.1",
                        "--port",
                        str(port),
                    ]
                )
        finally:
            with lock:
                (root / "trace.json").write_text(json.dumps(list(events)))


@contextmanager
def _server(root: Path, baseline: bool) -> Iterator[str]:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    process = multiprocessing.get_context("spawn").Process(
        target=_serve, args=(root, port, baseline)
    )
    process.start()
    try:
        deadline = time.monotonic() + 60
        while process.is_alive() and time.monotonic() < deadline:
            with socket.socket() as client:
                if client.connect_ex(("127.0.0.1", port)) == 0:
                    break
            time.sleep(0.05)
        else:
            raise RuntimeError("Author benchmark server failed to start. Check its stderr.")
        yield f"http://127.0.0.1:{port}{_ROUTE}"
    finally:
        if process.is_alive():
            process.terminate()
        process.join(10)
        if process.is_alive():
            process.kill()
            process.join()
            raise RuntimeError("Author benchmark server did not finish writing its trace.")


async def _edit(page: Page, source: Path, text: str, token: str) -> tuple[int, int, int]:
    def reload_requested(request) -> bool:
        return request.url == page.url and request.headers.get("hx-docs-author-reload") == "1"

    async with page.expect_request(reload_requested, timeout=10000):
        start = time.monotonic_ns()
        source.write_text(f"{text}\n```python\n{token}()\n```\n", encoding="utf-8")
    request = time.monotonic_ns()
    await page.wait_for_function(
        """token => document.querySelector('#page-root pre code')?.textContent.trim() === token""",
        arg=f"{token}()",
        timeout=10000,
    )
    await asyncio.wait_for(
        page.evaluate(
            "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))"
        ),
        timeout=5,
    )
    return start, request, time.monotonic_ns()


def _sample(window, events) -> dict[str, float]:
    start, request, visible = window
    stages = [(label, a, b, ok) for label, a, b, ok in events if start <= a <= b <= visible]
    published = [a for label, a, _, ok in stages if label == "publish" and ok]
    if len(published) != 1 or published[0] > request:
        raise RuntimeError(
            "Expected one publication before the preview request. Check the edit trace."
        )
    sample = {
        "wait_for_refresh": (published[0] - start) / 1e6,
        "save_to_request": (request - start) / 1e6,
        "request_to_preview": (visible - request) / 1e6,
        "save_to_preview": (visible - start) / 1e6,
    }
    for label in _STAGES:
        times = [b - a for stage, a, b, _ in stages if stage == label]
        if not times:
            raise RuntimeError(f"Missing {label} timing. Check author benchmark instrumentation.")
        sample[label] = sum(times) / 1e6
    return {key: round(ms, 3) for key, ms in sample.items()}


async def _measure(root: Path, pages: int, repeats: int, baseline: bool) -> dict:
    source = generate_author_corpus(root, page_count=pages)
    _write_author_config(root, source, theme_root=REPO / "app/theme")
    path = source / "docs/page-00001.md"
    text = path.read_text(encoding="utf-8")
    with _server(root, baseline) as url:
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch()
            try:
                page = await browser.new_page()
                await page.goto(url, wait_until="domcontentloaded")
                await page.wait_for_function(
                    "window.__furaAuthorReloadMode === 'sse'", timeout=10000
                )
                await _edit(page, path, text, "proof000")
                windows = []
                for index in range(repeats):
                    # Vary the phase relative to both the stream and filesystem clocks.
                    await asyncio.sleep((0.09, 0.49, 0.76, 0.31, 0.15, 0.61, 0.27)[index % 7])
                    windows.append(await _edit(page, path, text, f"proof{index + 1:03}"))
            finally:
                await browser.close()
    trace = root / "trace.json"
    if not trace.is_file():
        raise RuntimeError("Author server exited without writing its trace. Check its stderr.")
    events = json.loads(trace.read_text())
    samples = [_sample(window, events) for window in windows]
    return {
        "samples": samples,
        "median": {key: median(s[key] for s in samples) for key in samples[0]},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--synthetic-pages", type=int, default=12)
    parser.add_argument("--repeats", type=int, default=7)
    args = parser.parse_args()
    if not 1 <= args.repeats <= 100 or args.synthetic_pages < 2:
        parser.error("Use 1 to 100 repeats and at least 2 synthetic pages.")
    assert_free_threading()
    with tempfile.TemporaryDirectory() as tmp:
        runs = {
            mode: asyncio.run(
                _measure(Path(tmp) / mode, args.synthetic_pages, args.repeats, baseline)
            )
            for mode, baseline in (("regular", True), ("active", False))
        }
    print(
        json.dumps(
            {
                "environment": _environment_metadata(),
                "pages": args.synthetic_pages,
                "unit": "ms",
                "warmups": 1,
                "repeats": args.repeats,
                "runs": runs,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
