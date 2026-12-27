#!/usr/bin/env python3
"""Deterministic visual-diff harness for Furatena static exports.

Builds BASE and HEAD refs in isolated temporary git worktrees (or reuses
pre-built export directories), serves each with a threaded HTTP server,
captures a fixed page x mode matrix plus key interactions in Playwright
Chromium (async API for free-threaded Python 3.14t compatibility) with
animations disabled and /_nav/ hydration settled, pixel-diffs every pair,
writes side-by-side PNGs and REPORT.md, and exits non-zero on unexpected
diffs or console/page errors.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import functools
import http.server
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageDraw
from playwright.async_api import Browser, Page, async_playwright
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

DISABLE_ANIMATIONS_CSS = """
*, *::before, *::after {
  animation-duration: 0s !important;
  animation-delay: 0s !important;
  transition-duration: 0s !important;
  transition-delay: 0s !important;
  scroll-behavior: auto !important;
  caret-color: transparent !important;
}
"""

DEFAULT_MATRIX = Path(__file__).with_name("visual_matrix.json")


@dataclass
class CellResult:
    cell_id: str
    kind: str
    path: str
    mode: str
    diff_pixels: int
    total_pixels: int
    diff_pct: float
    size_mismatch: bool
    base_errors: list[str]
    head_errors: list[str]
    pair_image: str | None
    status: str


class HighBacklogHTTPServer(http.server.ThreadingHTTPServer):
    request_queue_size = 128
    allow_reuse_address = True
    daemon_threads = True


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return

    def copyfile(self, source: Any, outputfile: Any) -> None:
        with contextlib.suppress(BrokenPipeError, ConnectionResetError):
            super().copyfile(source, outputfile)


def start_threaded_server(
    directory: Path, port: int = 0
) -> tuple[http.server.ThreadingHTTPServer, int]:
    handler = functools.partial(QuietHandler, directory=str(directory))
    server = HighBacklogHTTPServer(("127.0.0.1", port), handler)
    actual_port = int(server.server_address[1])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, actual_port


def build_ref_export(repo_root: Path, ref: str, out_dir: Path, fura_bin: Path) -> None:
    tmp_wt = Path(tempfile.mkdtemp(prefix="fura-vdiff-wt-"))
    try:
        subprocess.run(
            ["git", "-C", str(repo_root), "worktree", "add", "--detach", str(tmp_wt), ref],
            check=True,
            capture_output=True,
            text=True,
        )
        env = os.environ.copy()
        env["PYTHON_GIL"] = "0"
        # The shared entry point otherwise imports the editable checkout for both refs.
        env["PYTHONPATH"] = str(tmp_wt / "src")
        subprocess.run(
            [str(fura_bin), "--app-root", "app", "build", str(out_dir)],
            cwd=str(tmp_wt),
            env=env,
            check=True,
        )
    finally:
        subprocess.run(
            ["git", "-C", str(repo_root), "worktree", "remove", "--force", str(tmp_wt)],
            capture_output=True,
            text=True,
        )
        shutil.rmtree(tmp_wt, ignore_errors=True)


async def wait_for_settled(page: Page, *, js_enabled: bool, timeout_ms: int = 15000) -> None:
    await page.wait_for_load_state("load", timeout=timeout_ms)
    if not js_enabled:
        # Browser automation can await fonts even when site scripts are disabled.
        await page.evaluate("() => document.fonts.ready")
        return
    await page.wait_for_load_state("networkidle", timeout=timeout_ms)
    with contextlib.suppress(Exception):
        await page.add_style_tag(content=DISABLE_ANIMATIONS_CSS)
        await page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")
    with contextlib.suppress(Exception):
        await page.wait_for_function(
            """() => {
                const aside = document.querySelector('#docs-sidebar[data-fura-nav-src]');
                if (!aside) return true;
                return aside.dataset.furaNavLoaded === aside.getAttribute('data-fura-nav-src');
            }""",
            timeout=timeout_ms,
        )
    await page.wait_for_load_state("networkidle", timeout=timeout_ms)


async def capture_page(
    browser: Browser,
    origin: str,
    path: str,
    viewport: dict[str, int],
    *,
    color_scheme: str,
    js_enabled: bool,
    screenshot_path: Path,
    allow_404: bool = False,
    steps: list[dict[str, Any]] | None = None,
) -> list[str]:
    errors: list[str] = []
    context = await browser.new_context(
        viewport={"width": viewport["width"], "height": viewport["height"]},
        has_touch=bool(viewport.get("touch")),
        color_scheme=color_scheme,
        reduced_motion="reduce",
        java_script_enabled=js_enabled,
    )
    try:
        page = await context.new_page()
        page.on("pageerror", lambda exc: errors.append(f"pageerror: {exc}"))
        page.on(
            "console",
            lambda msg: (
                errors.append(f"console.{msg.type}: {msg.text}") if msg.type == "error" else None
            ),
        )
        url = f"{origin}{path}"
        resp = await page.goto(url, wait_until="load", timeout=30000)
        if resp is not None and resp.status >= 400 and not (allow_404 and resp.status == 404):
            errors.append(f"http {resp.status} for {path}")
        await wait_for_settled(page, js_enabled=js_enabled)

        for step in steps or []:
            action = step["action"]
            if action in {"click", "hover", "center", "fill", "visible"}:
                target = page.locator(step["selector"]).filter(visible=True).first
                try:
                    await target.wait_for(state="visible", timeout=5000)
                    if action == "click" and viewport.get("touch"):
                        await target.tap(timeout=5000)
                    elif action == "click":
                        await target.click(timeout=5000)
                    elif action == "hover":
                        await target.hover(timeout=5000)
                    elif action == "fill":
                        await target.fill(step["value"], timeout=5000)
                    elif action == "center":
                        await target.evaluate(
                            "el => el.scrollIntoView({block:'center', behavior:'instant'})"
                        )
                except PlaywrightTimeoutError:
                    errors.append(f"{action} failed for {step['selector']}")
                    break
                if action in {"click", "fill"}:
                    await wait_for_settled(page, js_enabled=js_enabled)
            elif action == "press":
                await page.keyboard.press(step["key"])
            elif action == "expand_and_click":
                await page.evaluate(
                    """sel => {
                        const target = document.querySelector(sel);
                        if (!target) return;
                        let node = target.parentElement;
                        while (node) {
                            if (node.tagName === 'DETAILS' && !node.open) node.open = true;
                            if (node.id) {
                                const btn = document.querySelector('button[aria-controls="' + node.id + '"][aria-expanded="false"]');
                                if (btn) btn.click();
                            }
                            node = node.parentElement;
                        }
                        target.scrollIntoView({ block: 'center' });
                    }""",
                    step["selector"],
                )
                vis = page.locator(f"{step['selector']} >> visible=true").first
                if await vis.count() == 0:
                    await page.evaluate(
                        "sel => document.querySelector(sel)?.click()", step["selector"]
                    )
                else:
                    await vis.click()
                await wait_for_settled(page, js_enabled=js_enabled)
            elif action == "click_first_visible":
                clicked = False
                for sel in step["selectors"]:
                    # A closed overflow menu can precede the visible rail switcher.
                    loc = page.locator(sel).filter(visible=True).first
                    if await loc.count() > 0:
                        await loc.click()
                        await wait_for_settled(page, js_enabled=js_enabled)
                        clicked = True
                        break
                if not clicked:
                    errors.append(f"no visible selector matched: {step['selectors']}")
            elif action == "wait_url":
                await page.wait_for_function(
                    "substr => window.location.pathname.includes(substr)",
                    arg=step["contains"],
                    timeout=10000,
                )
                await wait_for_settled(page, js_enabled=js_enabled)
            else:
                raise ValueError(f"Unknown visual step: {action}")

        await page.screenshot(path=str(screenshot_path), full_page=False, animations="disabled")
    finally:
        await context.close()
    return errors


def compare_images(
    base_path: Path, head_path: Path, pair_path: Path | None
) -> tuple[int, int, bool]:
    base_img = Image.open(base_path).convert("RGBA")
    head_img = Image.open(head_path).convert("RGBA")
    size_mismatch = base_img.size != head_img.size
    w = max(base_img.width, head_img.width)
    h = max(base_img.height, head_img.height)
    if size_mismatch:
        b_pad = Image.new("RGBA", (w, h), (255, 0, 255, 255))
        b_pad.paste(base_img, (0, 0))
        h_pad = Image.new("RGBA", (w, h), (255, 0, 255, 255))
        h_pad.paste(head_img, (0, 0))
        base_img, head_img = b_pad, h_pad

    diff = ImageChops.difference(base_img, head_img)
    # An RGBA bounding box defaults to alpha only. Browser screenshots are
    # opaque, so compare all channels and count each changed pixel once.
    red, green, blue, alpha = diff.split()
    changed = ImageChops.lighter(ImageChops.lighter(red, green), ImageChops.lighter(blue, alpha))
    total_pixels = w * h
    diff_pixels = total_pixels - changed.histogram()[0]

    if pair_path is not None:
        header_h = 28
        canvas = Image.new("RGB", (w * 3, h + header_h), (24, 24, 28))
        draw = ImageDraw.Draw(canvas)
        draw.text((8, 6), "BASE", fill=(230, 230, 230))
        draw.text((w + 8, 6), "HEAD", fill=(230, 230, 230))
        draw.text((w * 2 + 8, 6), f"DIFF ({diff_pixels} px)", fill=(255, 120, 120))
        canvas.paste(base_img.convert("RGB"), (0, header_h))
        canvas.paste(head_img.convert("RGB"), (w, header_h))
        amp = ImageChops.lighter(diff.convert("RGB"), alpha.convert("RGB")).point(
            lambda v: min(255, v * 8)
        )
        canvas.paste(amp, (w * 2, header_h))
        pair_path.parent.mkdir(parents=True, exist_ok=True)
        canvas.save(pair_path)

    return diff_pixels, total_pixels, size_mismatch


def write_report(
    output_dir: Path,
    *,
    base_label: str,
    head_label: str,
    results: list[CellResult],
    elapsed_s: float,
    max_diff_pixels: int,
) -> None:
    failed = [r for r in results if r.status != "PASS"]
    lines = [
        "# Furatena Visual Diff Report",
        "",
        f"- **Generated (UTC):** {datetime.now(UTC).strftime('%Y-%m-%d %H:%M:%S UTC')}",
        f"- **Base:** `{base_label}`",
        f"- **Head:** `{head_label}`",
        f"- **Cells checked:** {len(results)}",
        f"- **Passed:** {len(results) - len(failed)}",
        f"- **Failed:** {len(failed)}",
        f"- **Max allowed diff pixels:** {max_diff_pixels}",
        f"- **Elapsed:** {elapsed_s:.1f}s",
        "",
        "## Summary",
        "",
        "| Cell | Kind | Path | Mode | Diff px | Diff % | Errors | Status | Pair |",
        "|---|---|---|---|---:|---:|---:|---|---|",
    ]
    for r in results:
        err_cnt = len(r.base_errors) + len(r.head_errors)
        pair_cell = f"[{r.pair_image}]({r.pair_image})" if r.pair_image else "-"
        lines.append(
            f"| `{r.cell_id}` | {r.kind} | `{r.path}` | {r.mode} | {r.diff_pixels} | {r.diff_pct:.4f}% | {err_cnt} | **{r.status}** | {pair_cell} |"
        )
    if failed:
        lines.extend(["", "## Failures", ""])
        for r in failed:
            lines.append(f"### `{r.cell_id}` ({r.status})")
            lines.append(f"- Path: `{r.path}` ({r.mode})")
            lines.append(
                f"- Diff pixels: {r.diff_pixels} ({r.diff_pct:.4f}%), size_mismatch={r.size_mismatch}"
            )
            if r.base_errors:
                lines.append(f"- Base errors: {r.base_errors}")
            if r.head_errors:
                lines.append(f"- Head errors: {r.head_errors}")
            if r.pair_image:
                lines.append(f"- Pair: [{r.pair_image}]({r.pair_image})")
            lines.append("")
    (output_dir / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (output_dir / "report.json").write_text(
        json.dumps(
            {
                "base": base_label,
                "head": head_label,
                "elapsed_seconds": round(elapsed_s, 2),
                "total": len(results),
                "failed": len(failed),
                "results": [asdict(r) for r in results],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


async def run_matrix(
    matrix: dict[str, Any],
    *,
    base_origin: str,
    head_origin: str,
    raw_dir: Path,
    pairs_dir: Path,
    max_diff_pixels: int,
    save_all_pairs: bool,
    cell_filter: str,
    concurrency: int = 2,
) -> list[CellResult]:
    results: list[CellResult] = []
    sem = asyncio.Semaphore(concurrency)

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:

            async def run_one(
                cell_id: str,
                kind: str,
                path: str,
                mode_label: str,
                vp: dict[str, int],
                color_scheme: str,
                js_enabled: bool,
                allow_404: bool,
                steps: list[dict[str, Any]] | None,
            ) -> CellResult:
                async with sem:
                    b_png = raw_dir / f"{cell_id}__base.png"
                    h_png = raw_dir / f"{cell_id}__head.png"
                    b_err, h_err = await asyncio.gather(
                        capture_page(
                            browser,
                            base_origin,
                            path,
                            vp,
                            color_scheme=color_scheme,
                            js_enabled=js_enabled,
                            screenshot_path=b_png,
                            allow_404=allow_404,
                            steps=steps,
                        ),
                        capture_page(
                            browser,
                            head_origin,
                            path,
                            vp,
                            color_scheme=color_scheme,
                            js_enabled=js_enabled,
                            screenshot_path=h_png,
                            allow_404=allow_404,
                            steps=steps,
                        ),
                    )
                    diff_px, total_px, size_mismatch = compare_images(b_png, h_png, None)
                    has_fail = (
                        diff_px > max_diff_pixels or size_mismatch or bool(b_err) or bool(h_err)
                    )
                    pair_rel: str | None = None
                    if has_fail or save_all_pairs:
                        pair_file = pairs_dir / f"{cell_id}.png"
                        compare_images(b_png, h_png, pair_file)
                        pair_rel = f"pairs/{cell_id}.png"
                    return CellResult(
                        cell_id=cell_id,
                        kind=kind,
                        path=path,
                        mode=mode_label,
                        diff_pixels=diff_px,
                        total_pixels=total_px,
                        diff_pct=(diff_px / total_px * 100.0) if total_px else 0.0,
                        size_mismatch=size_mismatch,
                        base_errors=b_err,
                        head_errors=h_err,
                        pair_image=pair_rel,
                        status="FAIL" if has_fail else "PASS",
                    )

            tasks = []
            for page_spec in matrix["pages"]:
                for mode in matrix["modes"]:
                    cell_id = f"{page_spec['id']}__{mode['id']}"
                    if cell_filter and cell_filter not in cell_id:
                        continue
                    tasks.append(
                        run_one(
                            cell_id,
                            "page",
                            page_spec["path"],
                            mode["id"],
                            matrix["viewport"][mode["device"]],
                            mode["color_scheme"],
                            mode["java_script_enabled"],
                            bool(page_spec.get("allow_404", False)),
                            None,
                        )
                    )
            for inter in matrix["interactions"]:
                cell_id = f"interaction__{inter['id']}"
                if cell_filter and cell_filter not in cell_id:
                    continue
                tasks.append(
                    run_one(
                        cell_id,
                        "interaction",
                        inter["start_path"],
                        f"{inter['device']}-{inter['color_scheme']}",
                        matrix["viewport"][inter["device"]],
                        inter["color_scheme"],
                        True,
                        False,
                        inter["steps"],
                    )
                )
            results = list(await asyncio.gather(*tasks))
        finally:
            await browser.close()
    return results


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Furatena static export visual diff harness.")
    parser.add_argument("--base", default="origin/main", help="Base git ref (default: origin/main)")
    parser.add_argument("--head", default="HEAD", help="Head git ref (default: HEAD)")
    parser.add_argument("--base-dir", type=Path, help="Pre-built base export directory")
    parser.add_argument("--head-dir", type=Path, help="Pre-built head export directory")
    parser.add_argument(
        "--matrix", type=Path, default=DEFAULT_MATRIX, help="Path to visual_matrix.json"
    )
    parser.add_argument(
        "--output", type=Path, required=True, help="Output directory for REPORT.md and PNGs"
    )
    parser.add_argument("--base-port", type=int, default=0, help="Port for base server (0 = auto)")
    parser.add_argument("--head-port", type=int, default=0, help="Port for head server (0 = auto)")
    parser.add_argument(
        "--max-diff-pixels", type=int, default=0, help="Fail when diff pixels exceed this value"
    )
    parser.add_argument(
        "--save-all-pairs", action="store_true", help="Write side-by-side PNGs even when diff is 0"
    )
    parser.add_argument("--filter", default="", help="Optional substring filter on cell_id")
    parser.add_argument(
        "--concurrency", type=int, default=2, help="Concurrent cell captures (default: 2)"
    )
    return parser.parse_args()


def main() -> int:
    t0 = time.monotonic()
    args = parse_args()
    repo_root = Path(
        subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True).strip()
    )
    fura_bin = repo_root / ".venv" / "bin" / "fura"
    if not fura_bin.exists():
        fura_bin = Path(shutil.which("fura") or "fura")

    matrix = json.loads(args.matrix.read_text(encoding="utf-8"))
    output_dir = args.output.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    raw_dir = output_dir / "raw"
    pairs_dir = output_dir / "pairs"
    raw_dir.mkdir(exist_ok=True)

    temp_builds: list[Path] = []
    base_server = head_server = None
    try:
        if args.base_dir:
            base_dir = args.base_dir.resolve()
            base_label = str(base_dir)
        else:
            base_dir = Path(tempfile.mkdtemp(prefix="fura-vdiff-base-"))
            temp_builds.append(base_dir)
            base_sha = subprocess.check_output(
                ["git", "-C", str(repo_root), "rev-parse", "--short", args.base], text=True
            ).strip()
            base_label = f"{args.base} ({base_sha})"
            print(f"[visual_diff] Building BASE {base_label} -> {base_dir}", flush=True)
            build_ref_export(repo_root, args.base, base_dir, fura_bin)

        if args.head_dir:
            head_dir = args.head_dir.resolve()
            head_label = str(head_dir)
        else:
            head_dir = Path(tempfile.mkdtemp(prefix="fura-vdiff-head-"))
            temp_builds.append(head_dir)
            head_sha = subprocess.check_output(
                ["git", "-C", str(repo_root), "rev-parse", "--short", args.head], text=True
            ).strip()
            head_label = f"{args.head} ({head_sha})"
            print(f"[visual_diff] Building HEAD {head_label} -> {head_dir}", flush=True)
            build_ref_export(repo_root, args.head, head_dir, fura_bin)

        base_server, base_port = start_threaded_server(base_dir, args.base_port)
        head_server, head_port = start_threaded_server(head_dir, args.head_port)
        base_origin = f"http://127.0.0.1:{base_port}"
        head_origin = f"http://127.0.0.1:{head_port}"
        print(f"[visual_diff] Serving BASE at {base_origin}, HEAD at {head_origin}", flush=True)

        results = asyncio.run(
            run_matrix(
                matrix,
                base_origin=base_origin,
                head_origin=head_origin,
                raw_dir=raw_dir,
                pairs_dir=pairs_dir,
                max_diff_pixels=args.max_diff_pixels,
                save_all_pairs=args.save_all_pairs,
                cell_filter=args.filter,
                concurrency=args.concurrency,
            )
        )

        elapsed_s = time.monotonic() - t0
        write_report(
            output_dir,
            base_label=base_label,
            head_label=head_label,
            results=results,
            elapsed_s=elapsed_s,
            max_diff_pixels=args.max_diff_pixels,
        )
        failed_count = sum(1 for r in results if r.status != "PASS")
        print(
            f"[visual_diff] Done in {elapsed_s:.1f}s: {len(results)} cells, {failed_count} failed. Report: {output_dir / 'REPORT.md'}",
            flush=True,
        )
        return 1 if failed_count else 0
    finally:
        if base_server is not None:
            base_server.shutdown()
            base_server.server_close()
        if head_server is not None:
            head_server.shutdown()
            head_server.server_close()
        for d in temp_builds:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
