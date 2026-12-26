"""Resolve immutable reader comparisons from successful library Pages builds."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import tarfile
import time
from collections.abc import Iterator
from functools import cache
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import NamedTuple
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

DEFAULT = Path(__file__).resolve().parents[1] / "config/reader-baselines.json"
LIBRARIES = ("chirp", "kida", "milo-cli", "patitas", "pounce", "rosettes", "zoomies")
VERSION = r"(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)"


class Pin(NamedTuple):
    revision: str
    version: str
    lock_sha256: str
    wheel_sha256: str


type Snapshots = dict[str, dict[str, Pin]]


def load(path: Path = DEFAULT) -> Snapshots:
    data = json.loads(path.read_bytes())
    if set(data) != {"current", "previous"} or any(
        set(sites) != set(LIBRARIES) for sites in data.values()
    ):
        raise ValueError(f"{path}: expected both snapshots of all active libraries")
    result: Snapshots = {}
    wheels: dict[str, str] = {}
    for snapshot, sites in data.items():
        result[snapshot] = {}
        for name in LIBRARIES:
            pin = Pin(**sites[name])
            if not (
                re.fullmatch("[0-9a-f]{40}", pin.revision)
                and re.fullmatch(VERSION, pin.version)
                and re.fullmatch("[0-9a-f]{64}", pin.lock_sha256)
                and re.fullmatch("[0-9a-f]{64}", pin.wheel_sha256)
                and wheels.setdefault(pin.version, pin.wheel_sha256) == pin.wheel_sha256
            ):
                raise ValueError(f"{path}: invalid or conflicting pin for {snapshot}/{name}")
            result[snapshot][name] = pin
    for name, pin in result["current"].items():
        old = result["previous"][name]
        if pin.version == old.version or pin.revision == old.revision:
            raise ValueError(f"{path}: duplicate comparison for {name}")
    return result


def _publisher_contents_request(url: str) -> Request | None:
    """Read the same immutable publisher file through GitHub's Contents API."""
    match = re.fullmatch(
        r"https://raw\.githubusercontent\.com/lbliii/([^/]+)/([0-9a-f]{40})/"
        r"site/(publisher\.(?:in|txt))",
        url,
    )
    if not match or match[1] not in LIBRARIES:
        return None
    name, revision, filename = match.groups()
    # Do not inherit or attach workflow credentials to a publisher read.
    return Request(
        f"https://api.github.com/repos/lbliii/{name}/contents/site/{filename}?ref={revision}",
        headers={"Accept": "application/vnd.github.raw+json"},
    )


def fetch(url: str) -> bytes:
    request = Request(url)
    # Only the workflow's read token may reach the Pages API. Redirects,
    # publisher sources and PyPI downloads must stay unauthenticated.
    if (
        url.startswith("https://api.github.com/repos/lbliii/")
        and os.getenv("GITHUB_ACTIONS") == "true"
        and (token := os.getenv("GH_TOKEN"))
    ):
        request.add_unredirected_header("Authorization", f"Bearer {token}")
    for attempt, delay in enumerate((1, 2, 0), start=1):
        try:
            with urlopen(request, timeout=30) as response:
                return response.read()
        except (URLError, TimeoutError) as exc:
            if not delay or (isinstance(exc, HTTPError) and 400 <= exc.code < 500):
                raise
            if attempt == 2 and isinstance(exc, HTTPError) and exc.code in (502, 503, 504):
                alternate = _publisher_contents_request(url)
                if alternate is not None:
                    request = alternate
            time.sleep(delay)
    raise AssertionError("unreachable")


@cache
def wheel_digest(version: str) -> str:
    data = json.loads(fetch(f"https://pypi.org/pypi/furatena/{version}/json"))
    wheels = [
        file["digests"]["sha256"]
        for file in data["urls"]
        if file["filename"] == f"furatena-{version}-py3-none-any.whl"
        and file["packagetype"] == "bdist_wheel"
        and not file["yanked"]
    ]
    if len(wheels) != 1 or not re.fullmatch("[0-9a-f]{64}", wheels[0]):
        raise ValueError(f"Expected one published Furatena {version} wheel")
    return wheels[0]


def deployed_revisions(name: str) -> Iterator[str]:
    # PR builds do not deploy. Never follow a moving main ref for the actual files.
    url = f"https://api.github.com/repos/lbliii/{name}/actions/workflows/pages.yml/runs"
    for page in range(1, 21):
        runs = json.loads(fetch(f"{url}?branch=main&status=success&per_page=50&page={page}"))[
            "workflow_runs"
        ]
        for run in runs:
            if (
                run["event"] in {"push", "workflow_dispatch"}
                and run["head_branch"] == "main"
                and run["conclusion"] == "success"
            ):
                revision = run["head_sha"]
                if not re.fullmatch("[0-9a-f]{40}", revision):
                    raise ValueError(f"{name}: invalid Pages revision")
                yield revision
        if len(runs) < 50:
            break


def resolve_site(name: str, seed: Snapshots) -> tuple[Pin, Pin]:
    reviewed = [sites[name] for sites in seed.values()]
    pins: list[Pin] = []
    for revision in deployed_revisions(name):
        base = f"https://raw.githubusercontent.com/lbliii/{name}/{revision}/site"
        lock = fetch(f"{base}/publisher.txt")
        match = re.search(rf"^furatena==({VERSION})$", lock.decode(), re.M)
        if not match:
            raise ValueError(f"{name}@{revision}: missing stable Furatena pin in publisher.txt")
        version = match[1]
        if pins and pins[0].version == version:
            continue
        if fetch(f"{base}/publisher.in").strip() != f"furatena[woff2]=={version}".encode():
            raise ValueError(f"{name}@{revision}: publisher.in disagrees with publisher.txt")
        # A release can change the publisher line only. Never auto-trust new
        # dependencies, options, URLs or indexes from a downstream lockfile.
        if not any(
            hashlib.sha256(
                lock.replace(match[0].encode(), f"furatena=={pin.version}".encode(), 1)
            ).hexdigest()
            == pin.lock_sha256
            for pin in reviewed
        ):
            raise ValueError(f"{name}@{revision}: review changed publisher.txt dependencies")
        wheel = wheel_digest(version)
        # A wheel already reviewed for another library must match here too,
        # even when the offline pins capture a staggered rollout.
        if any(
            pin.version == version and pin.wheel_sha256 != wheel
            for sites in seed.values()
            for pin in sites.values()
        ):
            raise ValueError(f"{name}: published {version} wheel digest changed")
        pins.append(Pin(revision, version, hashlib.sha256(lock).hexdigest(), wheel))
        if len(pins) == 2:
            return pins[0], pins[1]
    raise ValueError(f"{name}: need two distinct deployed publisher versions")


def resolve(seed: Snapshots) -> Snapshots:
    result: Snapshots = {"current": {}, "previous": {}}
    for name in LIBRARIES:
        current, previous = resolve_site(name, seed)
        result["current"][name] = current
        result["previous"][name] = previous
        print(
            f"{name}: {current.version}@{current.revision} (previous {previous.version}@{previous.revision})"
        )
    return result


PACK_MANIFEST = "presentation-pack.json"
_SEMVER_RE = re.compile(
    r"^(?P<major>0|[1-9][0-9]*)\.(?P<minor>0|[1-9][0-9]*)\."
    r"(?P<patch>0|[1-9][0-9]*)(?:-[0-9A-Za-z.-]+)?$"
)
_CLAUSE_RE = re.compile(
    r"^(>=|>|<=|<|==)((?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*))$"
)


class PackBound(NamedTuple):
    manifest: str
    pack: str
    runtime: str


def _semver(value: str) -> tuple[int, int, int] | None:
    match = _SEMVER_RE.fullmatch(value)
    if match is None:
        return None
    return int(match["major"]), int(match["minor"]), int(match["patch"])


def runtime_excludes(version: str, expression: str) -> bool:
    """Return True only when a valid pack runtime bound provably rejects the version.

    Unknown, malformed or unparsable bounds return False so the reader check
    still runs and fails loudly instead of being skipped.
    """
    current = _semver(version)
    if current is None or expression == "*":
        return False
    excluded = False
    for clause in expression.split(","):
        match = _CLAUSE_RE.fullmatch(clause)
        if match is None:
            return False
        expected = _semver(match[2])
        if expected is None:
            return False
        operator = match[1]
        satisfied = {
            ">=": current >= expected,
            ">": current > expected,
            "<=": current <= expected,
            "<": current < expected,
            "==": current == expected,
        }[operator]
        excluded = excluded or not satisfied
    return excluded


def site_pack_bounds(archive: bytes) -> list[PackBound]:
    """Read runtime bounds of the site-local presentation packs in a library source archive."""
    bounds: list[PackBound] = []
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        for member in sorted(tar.getmembers(), key=lambda item: item.name):
            parts = member.name.split("/")
            if (
                not member.isfile()
                or len(parts) < 3
                or parts[0] != "site"
                or parts[1] != "presentation"
                or parts[-1] != PACK_MANIFEST
            ):
                continue
            stream = tar.extractfile(member)
            if stream is None:
                continue
            try:
                payload = json.loads(stream.read())
            except UnicodeDecodeError, json.JSONDecodeError:
                continue
            if isinstance(payload, dict) and isinstance(payload.get("runtime"), str):
                bounds.append(
                    PackBound(member.name, str(payload.get("id", "")), payload["runtime"])
                )
    return bounds


def previous_snapshot_skip(
    snapshot: str, name: str, bounds: list[PackBound], version: str
) -> str | None:
    """Explain why a previous library snapshot cannot run under version, or None to run it.

    Current snapshots are never skipped: an unsupported current pack is a real failure.
    """
    if snapshot != "previous":
        return None
    excluded = [bound for bound in bounds if runtime_excludes(version, bound.runtime)]
    if not excluded:
        return None
    detail = "; ".join(
        f"presentation pack {bound.pack!r} ({bound.manifest}) requires Furatena {bound.runtime}"
        for bound in excluded
    )
    return f"skipped previous {name}: {detail}; runtime under test is {version}"


def record_skip(message: str, report_dir: Path) -> None:
    """Make a skip visible in the job log, the step summary and the uploaded reader reports."""
    print(f"::notice title=Older library snapshot skipped::{message}", flush=True)
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "skipped.txt").write_text(message + "\n", encoding="utf-8")
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(f"- {message}\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument(
        "--check", action="store_true", help="Compare deployments to the checked-in pins"
    )
    modes.add_argument("--write", type=Path, help="Write a complete snapshot for replay")
    args = parser.parse_args()
    seed = load()
    result = resolve(seed)
    if args.check:
        if result != seed:
            raise SystemExit("Deployed reader pins differ from config/reader-baselines.json")
        return
    output = args.write
    output.parent.mkdir(parents=True, exist_ok=True)
    raw = {
        snapshot: {name: pin._asdict() for name, pin in sites.items()}
        for snapshot, sites in result.items()
    }
    with NamedTemporaryFile(dir=output.parent, delete=False) as stream:
        stream.write((json.dumps(raw, indent=2) + "\n").encode())
    temporary = Path(stream.name)
    try:
        load(temporary)
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
