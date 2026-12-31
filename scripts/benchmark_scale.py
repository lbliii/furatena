"""Qualify a wheel against pinned multilingual catalogs in a private scratch directory."""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import math
import os
import re
import shutil
import signal
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen


@dataclass(frozen=True)
class Site:
    pages: int
    locales: int
    entries: int
    article: str
    edit: str
    needle: str
    queries: tuple[str, ...]
    static_locales: str


UPSTREAM = {
    "datadog": ("DataDog/documentation", "720930298b8022bef43133fbff542613a07ae4d8"),
    "kubernetes": ("kubernetes/website", "3b070172275083039fe503a2e8be7a33449f589c"),
}


def fetch_pinned(site: str, destination: Path) -> None:
    """Materialize only the pinned documentation. Never run upstream build code."""
    repository, revision = UPSTREAM[site]
    with tempfile.TemporaryDirectory(dir=destination.parent) as objects:
        # Discard the object database before importing multi-gigabyte media.
        def git(*args: str) -> None:
            subprocess.run(["git", *args], cwd=destination, check=True, timeout=900)

        destination.mkdir()
        git("init", "--quiet", "--separate-git-dir", str(Path(objects) / "repo"))
        if site == "datadog":
            git("sparse-checkout", "set", "hugo")
        git("remote", "add", "origin", f"https://github.com/{repository}.git")
        git("fetch", "--quiet", "--depth=1", "--no-tags", "--filter=blob:none", "origin", revision)
        git("checkout", "--quiet", "--detach", revision)
        (destination / ".git").unlink()


SITES = {
    "datadog": Site(
        20532,
        5,
        20532,
        "/logs/explorer/search_syntax/",
        "logs/error_tracking/dynamic_sampling",
        "Because Error Tracking billing",
        (
            "Log Search Syntax",
            "Log Explorer",
            "Docker Agent",
            "APM",
            "install",
            "metrics",
            "kubernetes",
            "logs",
            "dashboards",
            "traces",
            "AWS",
            "RUM",
            "monitor",
            "service catalog",
        ),
        "en",
    ),
    "kubernetes": Site(
        6458,
        17,
        6441,
        "/docs/concepts/workloads/controllers/job/",
        "docs/concepts/architecture/self-healing",
        "Kubernetes is designed",
        (
            "Jobs",
            "CronJob",
            "Pods",
            "Deployments",
            "kubectl",
            "Services",
            "install",
            "Node",
            "deployment",
            "network policies",
            "configmap",
            "persistent volumes",
            "kubeadm",
            "kubectl apply",
        ),
        "en,zh-cn,ja,ko,fa",
    ),
}
# Compare on the same runner. RSS is normalized to MiB on Darwin and Linux.
BUDGETS = {
    **{
        f"{phase}_{metric}": factor
        for phase in ("catalog", "export", "edit", "undo")
        for metric, factor in (("seconds", 1.25), ("cpu", 1.20), ("mib", 1.20))
    },
    # The reference predates the public policy fast path. Demand a gain
    # instead of allowing a complete reversion to that slower implementation.
    "search_rps": 1.50,
    "search_p95_ms": 0.85,
    "suggest_rps": 1.10,
    "suggest_p95_ms": 1.05,
    "mixed_rps": 1.10,
    "mixed_p95_ms": 1.05,
}
# Read each child's own high-water mark, never RUSAGE_CHILDREN across several builds.
ENTRY = """
import json,resource,sys
from pathlib import Path
root = Path(sys.argv.pop(1))
metrics = Path(sys.argv.pop(1))
sys.path.insert(0, str(root))
from furatena.cli import entry
if not Path(entry.__file__).resolve().is_relative_to(root):
    raise RuntimeError("Unexpected Furatena installation")
try:
    entry.main()
finally:
    r = resource.getrusage(resource.RUSAGE_SELF)
    metrics.write_text(json.dumps(dict(cpu=r.ru_utime+r.ru_stime,
        mib=r.ru_maxrss/(1048576 if sys.platform=='darwin' else 1024))))
"""
Sample = dict[str, float]


def check_budget(baseline: Sample, candidate: Sample) -> list[str]:
    issues = []
    for key, factor in BUDGETS.items():
        a, b = baseline.get(key), candidate.get(key)
        if not all(
            isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and x > 0
            for x in (a, b)
        ):
            issues.append(f"{key} missing or invalid")
        elif (
            a is not None
            and b is not None
            and (b < a * factor if key.endswith("_rps") else b > a * factor)
        ):
            issues.append(f"{key} {a:.2f} -> {b:.2f}, required factor {factor:g}")
    return issues


def command(root: Path, work: Path, *args: str) -> list[str]:
    return [
        sys.executable,
        "-P",
        "-s",
        "-X",
        "gil=0",
        "-c",
        ENTRY,
        str(root),
        str(work / "usage.json"),
        *args,
    ]


def measure(root: Path, app: Path, phase: str) -> Sample:
    mode = "--incremental" if phase in ("edit", "undo") else "--full"
    args = ["--catalog-only"] if phase == "catalog" else ["--base-path", "/manual"]
    usage = app.parent / "usage.json"
    usage.unlink(missing_ok=True)
    start = time.monotonic()
    subprocess.run(
        command(
            root,
            app.parent,
            "--app-root",
            str(app),
            "build",
            mode,
            "--workers",
            "4",
            *args,
            "--json",
        ),
        cwd=app.parent,
        check=True,
        timeout=1200,
        stdout=subprocess.DEVNULL,
    )
    sample = {"seconds": time.monotonic() - start, **json.loads(usage.read_bytes())}
    print(root.name, phase, sample, flush=True)
    return {f"{phase}_{key}": value for key, value in sample.items()}


def catalog_check(app: Path, site: Site) -> None:
    frozen = app / "frozen"
    pages = json.loads((frozen / "meta.json").read_bytes())["pages"]
    ids = {p["node_id"] for p in pages}
    langs = {
        path.split("/")[1] if path.startswith("_locale/") else "en"
        for p in pages
        if (path := p["source_path"])
    }
    if (
        len(ids) != len(pages)
        or len(ids) != site.pages
        or len(langs) != site.locales
        or len({p["url"] for p in pages}) != site.pages
    ):
        raise ValueError(
            f"Wrong catalog size or languages: {len(ids)} pages and {len(langs)} locales"
        )
    entries = json.loads((frozen / "search.json").read_bytes())["entries"]
    hits = {row["node_id"] for row in entries}
    if len(hits) != len(entries) or len(hits) != site.entries or hits - ids:
        raise ValueError("Missing, duplicate or orphaned search documents")


def fetch(origin: str, path: str) -> bytes:
    with urlopen(origin + path, timeout=30) as response:
        body = response.read()
        if response.status != 200 or not body or response.url != origin + path:
            raise RuntimeError(f"Bad benchmark response for {path}")
        return body


def traffic(origin: str, site: Site) -> Sample:
    search = ["/search?q=" + quote(q) for q in site.queries]
    suggest = ["/search/suggest?q=" + quote(q) for q in site.queries]
    routes = {"search": search, "suggest": suggest}
    for i, path in enumerate(search):
        body = fetch(origin, path)
        if i == 0:
            hit = re.search(rb'search-product-card__title[^>]*>\s*<a[^>]+href="([^"]*)"', body)
            if not hit or hit[1].decode() != site.article:
                raise ValueError("Known search no longer ranks the target first")
        suggestion = fetch(origin, suggest[i])
        if i == 0 and site.article.encode() not in suggestion:
            raise ValueError("Missing known suggestion")
    routes["mixed"] = [
        path
        for pair in zip(search, suggest, strict=True)
        for path in (site.article, pair[1], site.article, pair[0])
    ]
    samples: dict[str, list[float]] = defaultdict(list)

    def request(path: str) -> float:
        start = time.monotonic()
        fetch(origin, path)
        return (time.monotonic() - start) * 1000

    with concurrent.futures.ThreadPoolExecutor(max_workers=24) as pool:
        for _ in range(3):
            for kind, paths in routes.items():
                sequence = [paths[i % len(paths)] for i in range(96)]
                start = time.monotonic()
                latencies = sorted(pool.map(request, sequence))
                samples[kind + "_rps"].append(len(sequence) / (time.monotonic() - start))
                samples[kind + "_p95_ms"].append(latencies[math.ceil(0.95 * len(sequence)) - 1])
    return {key: statistics.median(values) for key, values in samples.items()}


def preview(root: Path, app: Path, site: Site) -> Sample:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    cmd = command(
        root,
        app.parent,
        "--app-root",
        str(app),
        "serve",
        "--preview",
        "--workers",
        "4",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
    )
    proc = subprocess.Popen(
        cmd,
        cwd=app.parent,
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 240
        while proc.poll() is None and time.monotonic() < deadline:
            try:
                fetch(origin, "/")
            except OSError:
                time.sleep(0.1)
            else:
                return traffic(origin, site)
        raise RuntimeError(f"Preview failed to start for {root.name}")
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()


def static(root: Path, app: Path, site: Site) -> Sample:
    page = app / "public" / site.edit / "index.html"
    source = app / "content" / (site.edit + ".md")
    original = source.read_bytes()
    needle = site.needle.encode()
    if needle not in original:
        raise ValueError("Edit fixture has drifted")
    result = measure(root, app, "export")
    before = page.read_bytes()
    edits = []
    try:
        for i in range(3):
            marker = f"ScaleCheckMarker{i}".encode()
            source.write_bytes(original.replace(needle, needle + b" " + marker, 1))
            edits.append(measure(root, app, "edit"))
            for path in (
                page,
                page.with_suffix(".md"),
                page.with_suffix(".txt"),
                app / "public/search.json",
                app / "public/catalog.json",
                app / "public/llms-full.txt",
            ):
                if marker not in path.read_bytes():
                    raise ValueError(f"Missing update in {path.name}")
    finally:
        source.write_bytes(original)
    result.update({k: statistics.median(m[k] for m in edits) for k in edits[0]})
    result.update(measure(root, app, "undo"))
    if (
        page.read_bytes() != before
        or b"ScaleCheckMarker" in (app / "public/search.json").read_bytes()
    ):
        raise ValueError("Stale edit after undo")
    return result


def prepare(
    args: argparse.Namespace, site: Site, work: Path, candidate: Path, *, full: bool
) -> Path:
    app = work / "site"
    if args.prepared:
        # Local replays can reuse already imported fixtures. Never write to them.
        src = (
            args.prepared
            / (
                {"datadog": "dd5" if full else "dd", "kubernetes": "k17" if full else "km"}[
                    args.site
                ]
            )
        )
        app.mkdir()
        for name in ("content", "docs.yaml", "data", "locales", "theme"):
            if (src / name).exists():
                command_line = ["cp", "-cR"] if sys.platform == "darwin" else ["cp", "-R"]
                subprocess.run([*command_line, str(src / name), str(app / name)], check=True)
    else:
        upstream = args.source.resolve()
        flags = [] if full else ["--locales", site.static_locales]
        if args.site == "kubernetes":
            flags.extend(["--section", "docs"])
        else:
            upstream = upstream / "hugo"
        subprocess.run(
            command(
                candidate,
                work,
                "migrate",
                "--hugo",
                str(upstream),
                *flags,
                "--output",
                str(app),
                "--report-dir",
                str(work / "review"),
            ),
            check=True,
            timeout=900,
            cwd=work,
            stdout=subprocess.DEVNULL,
        )
    return app


def exercise(args: argparse.Namespace, report: dict) -> None:
    site = SITES[args.site]
    wheels = list(args.dist.glob("furatena-*.whl"))
    if len(wheels) != 1:
        raise ValueError("Expected one candidate wheel")
    wheel = wheels[0]
    report["wheel_sha256"] = hashlib.sha256(wheel.read_bytes()).hexdigest()
    baseline = args.baseline.resolve()
    if not (baseline / "furatena/cli/entry.py").is_file():
        raise ValueError("Missing reference source tree")
    with tempfile.TemporaryDirectory() as temp:
        scratch = Path(temp).resolve()
        candidate = scratch / "candidate"
        with zipfile.ZipFile(wheel) as archive:
            archive.extractall(candidate)
        if args.fetch_pinned:
            args.source = scratch / "upstream"
            report["upstream"] = UPSTREAM[args.site]
            fetch_pinned(args.site, args.source)
        versions = {"baseline": baseline, "candidate": candidate}
        for mode in ("catalog", "static"):
            with tempfile.TemporaryDirectory(dir=scratch) as directory:
                work = Path(directory)
                app = prepare(args, site, work, candidate, full=mode == "catalog")
                if args.fetch_pinned and mode == "static":
                    # Only the temporary checkout created above is disposable.
                    shutil.rmtree(scratch / "upstream")
                order = (
                    ("baseline", "candidate", "candidate", "baseline")
                    if mode == "catalog"
                    else ("candidate", "baseline")
                )
                for version in order:
                    root = versions[version]
                    values = report[version]
                    if mode == "catalog":
                        run = measure(root, app, "catalog")
                        catalog_check(app, site)
                        report["catalog_runs"][version].append(run)
                        if "search_rps" not in values:
                            values.update(preview(root, app, site))
                    else:
                        values.update(static(root, app, site))
                    for output in ("public", "frozen", ".docs-cache"):
                        if (app / output).exists():
                            shutil.rmtree(app / output)
        for version, runs in report["catalog_runs"].items():
            report[version].update(
                {key: statistics.median(row[key] for row in runs) for key in runs[0]}
            )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", choices=SITES, required=True)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--fetch-pinned", action="store_true", help="Fetch the pinned public fixture from GitHub"
    )
    source.add_argument("--source", type=Path, help="Pinned local upstream checkout")
    source.add_argument("--prepared", type=Path, help="Local directory of already imported sites")
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True, help="Reference src directory")
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    os.environ.update(PYTHONHASHSEED="42", PYTHON_GIL="0")
    report = {
        "site": args.site,
        "limits": BUDGETS,
        "baseline": {},
        "candidate": {},
        "catalog_runs": {"baseline": [], "candidate": []},
        "passed": False,
    }
    try:
        exercise(args, report)
        issues = check_budget(report["baseline"], report["candidate"])
        report.update(issues=issues, passed=not issues)
        for issue in issues:
            print(issue, file=sys.stderr)
        return int(bool(issues))
    finally:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    sys.exit(main())
