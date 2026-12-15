"""Historical publisher isolation and public output checks for the migrated Docs lane."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from html import unescape
from pathlib import Path

# Reviewed publisher.txt digest -> published version and PyPI wheel digest.
# Never substitute a checkout (or a newer PyPI version) for a missing release.
RELEASES = {
    "915c087b9b9322eeb3a8fcf8f96ae67dd04b17dadfe729ac0cf5d3d87e8f520e": (
        "0.6.1",
        "0b608e2ccee194a3b940db0cdd46bb92e6ce941c6ec8907023a8c81b73b2b2c6",
    ),
    "69e6ecafbb76e04c4ab4b019d9f274f43712f830a0225ec2e851efe6d9925d3b": (
        "0.6.2",
        "5a6f98c0041a4bcf9138ad139886c3c223281cc3ab92bc6108862dfcceb435f7",
    ),
    # The Motion sites use Chirp 0.15, the remaining sites use 0.14.1.
    "7b96cfadd9ddef7e77a79a5ded5840ee83ae7de5ddbcb477516ad9619d9bc19c": (
        "0.6.3",
        "f46cdfb64b211f5fb24849141517f38d382c2bdeb0e394dc5e768666f5eed391",
    ),
    "bc9fe801119402185bfd3d3114b103003ae816a57aac3c57b2f8eb8eec684251": (
        "0.6.3",
        "f46cdfb64b211f5fb24849141517f38d382c2bdeb0e394dc5e768666f5eed391",
    ),
}


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class Publishers:
    released: Path | None
    candidate: Path
    provenance: dict[str, str]


def install(root: Path, lock: bytes | None, wheel: Path) -> Publishers:
    """Install two independent venvs, swapping only Furatena in the reviewed lock."""
    info = {"candidate": wheel.name, "candidate_sha256": digest(wheel.read_bytes())}
    root.mkdir()
    dependencies = root / "dependencies.txt"
    released = None
    if lock is not None:
        fingerprint = digest(lock)
        if fingerprint not in RELEASES:
            raise ValueError(f"Unreviewed site/publisher.txt SHA-256 {fingerprint}")
        version, sha = RELEASES[fingerprint]
        pin = f"furatena=={version}"
        lines = lock.decode().splitlines()
        lines.remove(pin)
        dependencies.write_text("\n".join(lines) + "\n")
        baseline = root / "released.txt"
        baseline.write_text(f"{pin} --hash=sha256:{sha}\n")
        info.update(released=version, released_sha256=sha, lock_sha256=fingerprint)
        released = _venv(root / "released", dependencies, ["--require-hashes", "-r", str(baseline)])
        subprocess.run(
            [
                released,
                "-I",
                "-c",
                "from importlib.metadata import version; "
                f"assert version('furatena') == {version!r}",
            ],
            check=True,
        )
    candidate = _venv(root / "candidate", dependencies, [str(wheel)])
    return Publishers(released, candidate, info)


def _venv(path: Path, dependencies: Path, requirement: list[str]) -> Path:
    subprocess.run(["uv", "venv", "--python", sys.executable, path], check=True)
    python = path / "bin/python"
    command = ["uv", "pip", "install", "--python", str(python), "--only-binary", ":all:"]
    if dependencies.exists():
        command.append("--no-deps")
        subprocess.run([*command, "-r", dependencies], check=True)
    subprocess.run([*command, *requirement], check=True)
    subprocess.run(["uv", "pip", "check", "--python", python], check=True)
    return python


def shard(names: tuple[str, ...], selection: str) -> tuple[str, ...]:
    index, total = map(int, selection.split("/"))
    if not 1 <= index <= total <= len(names):
        raise ValueError(f"Invalid reader shard {selection}")
    return names[index - 1 :: total]


def _identity(root: Path, filename: str, field: str) -> set[tuple[str, str, str]]:
    records = json.loads((root / filename).read_bytes())[field]
    return {(r["node_id"], r["url"].split("#")[0], r["title"]) for r in records}


def _compare_markup(path: Path, before: str, after: str, *, version: str) -> None:
    if (
        version in {"0.6.1", "0.6.2"}
        and 'data-reference-layout="python"' in after
        and "data-python=" in after
    ):
        # The symbol browser replaces the old outline. Still require all its
        # heading targets, and every link outside the retired navigation.
        before = re.sub(r'<aside id="toc-panel"[^>]*>.*?</aside>', "", before, flags=re.S)
    # Compare the generated HTML, including API members absent from the ToC.
    for label, pattern in (
        ("canonical", r'<link\b[^>]*\brel="canonical"[^>]*\bhref="([^"]+)"'),
        ("fragment", r'\sid="([^"]+)"'),
        ("link", r'<a\b[^>]*\shref="([^"]+)"'),
    ):
        old, new = (set(map(unescape, re.findall(pattern, text))) for text in (before, after))
        if version == "0.6.1" and label == "link" and path.parts[0] == "api":
            # Formerly exposed special members no longer get navigation entries.
            # Their destination IDs are checked unconditionally above.
            old = {
                x
                for x in old
                if not x.startswith("#")
                or not x.endswith(("__slots__", "__getattr__", "__dir__", "__test__"))
            }
        if old - new or (label == "canonical" and new != old):
            raise AssertionError(f"{path}: changed {label} {sorted(old ^ new)[:4]}")


def _released_api(text: str, version: str) -> str:
    # Earlier publishers emitted a second code-formatted module title.
    title = text.splitlines()[0].removeprefix("# ")
    text = text.replace("\n# `" + title + "`\n", "", 1)
    if version != "0.6.1":
        return text
    # Only 0.6.1 ignored include_special for module functions and class assignments.
    return re.sub(
        r"^#{2,3} `[\w.]+\.(?:__getattr__|__dir__|__slots__|__test__)`(?:\n|\Z).*?(?=^#{1,3} |\Z)",
        "",
        text,
        flags=re.M | re.S,
    )


def _without_generated_fields(text: str) -> str:
    # Generated Python references now append field/parameter tables and a
    # return annotation. Keep prose, signatures and arbitrary tables intact.
    return re.sub(
        r"^(?:\| (?:Field|Parameter) \| Type \| Default \|\n"
        r"\| --- \| --- \| --- \|\n(?:\| `[^`\n]+` \| [^\n|]* \| [^\n|]* \|(?:\n|\Z))+\n?"
        r"|\*\*Returns\*\* [^\n]+(?:\n\n|\n?\Z))",
        "",
        text,
        flags=re.M,
    )


def _compare_download(path: Path, before: str, after: str, *, version: str) -> None:
    if before == after:
        return
    if path.parts[0] == "api":
        before = _released_api(before, version)
        if version in {"0.6.1", "0.6.2"}:
            after = _without_generated_fields(after)
        if version == "0.6.1":
            # 0.6.2 already includes positional-only arguments and keyword-only separators.
            after = re.sub(r"^((?:async )?def \w+\().+?, /(?:, |(?=\)))", r"\1", after, flags=re.M)
            after = re.sub(r"^((?:async )?def \w+\(.*?)\*, ", r"\1", after, flags=re.M)
        if before.strip() == after.strip():
            return
    raise AssertionError(f"{path}: changed downloadable content")


def compare_exports(released: Path, candidate: Path, *, version: str) -> dict[str, int]:
    """No route, page, search member, authored download or deep link can disappear."""
    totals = {}
    for filename, field in (
        ("catalog.json", "pages"),
        ("search.json", "entries"),
        ("semantic.json", "chunks"),
    ):
        old, new = (_identity(root, filename, field) for root in (released, candidate))
        if not old or old != new:
            raise AssertionError(f"{filename}: changed membership {sorted(old ^ new)[:3]}")
        totals[filename] = len(old)
    for filename in ("routes.json", "catalog.json"):
        old_data, new_data = (
            json.loads((root / filename).read_bytes()) for root in (released, candidate)
        )
        if filename == "catalog.json":
            old_data, new_data = old_data["edges"], new_data["edges"]
        if old_data != new_data:
            raise AssertionError(f"{filename}: changed routes or graph edges")
    for ext in ("html", "md", "txt", "pdf"):
        old_paths, new_paths = (
            {p.relative_to(root) for p in root.rglob(f"*.{ext}")} for root in (released, candidate)
        )
        if old_paths != new_paths or (ext != "pdf" and not old_paths):
            raise AssertionError(f"Changed {ext} paths {sorted(old_paths ^ new_paths)[:4]}")
        totals[ext] = len(old_paths)
        for path in sorted(old_paths):
            if ext == "pdf" or path == Path("llms-full.txt"):
                if not (candidate / path).stat().st_size:
                    raise AssertionError(f"{path}: empty download")
                continue
            before, after = ((root / path).read_text() for root in (released, candidate))
            if ext == "html":
                _compare_markup(path, before, after, version=version)
            else:
                _compare_download(path, before, after, version=version)
    return totals
