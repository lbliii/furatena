#!/usr/bin/env python3
"""Resolve CI lane ownership from a Git name-status diff and the repository manifest."""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import sys
from collections.abc import Iterable
from pathlib import Path

MANIFEST = Path(__file__).resolve().parents[1] / "config" / "ci-impact.json"
LANES = {
    "fast",
    "contract",
    "public-safety",
    "coverage",
    "export",
    "browser",
    "agent",
    "release",
    "pdf",
    "image",
    "preview",
}


def _unique_fields(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"The CI impact manifest repeats the field named {key!r}.")
        result[key] = value
    return result


def _path_segments(path: str) -> list[str]:
    parts = path.split("/")
    if "\0" in path or any(part in {"", ".", ".."} for part in parts):
        raise ValueError(
            f"Provide a repository-relative CI impact path with complete segments: {path!r}."
        )
    return parts


def _strings(values: object, field: str) -> list[str]:
    if (
        not isinstance(values, list)
        or not values
        or not all(isinstance(v, str) and v for v in values)
    ):
        raise ValueError(f"The CI impact field {field!r} requires a nonempty list of strings.")
    if len(set(values)) != len(values):
        raise ValueError(f"The CI impact field {field!r} contains at least one duplicate entry.")
    return values


def _check_patterns(values: object) -> None:
    for pattern in _strings(values, "paths"):
        first, *tail = _path_segments(pattern)
        if (
            any(c in first for c in "*?[")
            or "[" in pattern
            or any("**" in part for part in tail[:-1])
            or (tail and "**" in tail[-1] and tail[-1] != "**")
        ):
            raise ValueError(
                f"Root the impact pattern in a named path and use recursive wildcards only as a trailing directory: {pattern!r}."
            )


def load_manifest(path: Path = MANIFEST) -> dict:
    manifest = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_fields)
    if not isinstance(manifest, dict) or manifest.keys() != {"version", "lanes", "full", "rules"}:
        raise ValueError("The CI impact manifest requires version, lanes, full and rules fields.")
    if type(manifest["version"]) is not int or manifest["version"] != 1:
        raise ValueError("The CI impact manifest must specify the supported integer version one.")
    owners = manifest["lanes"]
    if (
        not isinstance(owners, dict)
        or owners.keys() != LANES
        or any(not isinstance(owner, str) or not owner.strip() for owner in owners.values())
    ):
        raise ValueError("Declare a nonempty proof owner for each supported CI lane.")
    _check_patterns(manifest["full"])
    rules = manifest["rules"]
    if not isinstance(rules, list) or not rules:
        raise ValueError("Declare at least one ordinary CI impact ownership rule.")
    for rule in rules:
        if not isinstance(rule, dict) or rule.keys() != {"paths", "lanes"}:
            raise ValueError("Each CI impact rule requires both paths and lanes fields.")
        _check_patterns(rule["paths"])
        if not set(_strings(rule["lanes"], "lanes")) <= LANES:
            raise ValueError("A CI impact rule refers to an undeclared proof lane.")
    return manifest


def matches(path: str, pattern: str) -> bool:
    components = path.split("/")
    pieces = pattern.split("/")
    if pieces[-1] == "**":
        pieces.pop()
        if len(components) <= len(pieces):
            return False
    elif len(components) != len(pieces):
        return False
    return all(
        fnmatch.fnmatchcase(part, spec) for part, spec in zip(components, pieces, strict=False)
    )


def _owners(path: str, manifest: dict) -> set[str]:
    _path_segments(path)
    if any(matches(path, p) for p in manifest["full"]):
        return set(manifest["lanes"])
    return {
        lane
        for rule in manifest["rules"]
        if any(matches(path, p) for p in rule["paths"])
        for lane in rule["lanes"]
    }


def covered_by_manifest(path: str, manifest: dict) -> bool:
    return bool(_owners(path, manifest))


def classify_paths(
    paths: Iterable[str], *, force_all: bool = False, manifest: dict | None = None
) -> dict[str, bool]:
    manifest = load_manifest() if manifest is None else manifest
    wanted = set(manifest["lanes"]) if force_all else set()
    for path in paths:
        wanted.update(_owners(path, manifest) or manifest["lanes"])
    return {lane: lane in wanted for lane in manifest["lanes"]}


def parse_name_status(data: bytes) -> list[str]:
    if not data:
        return []
    if not data.endswith(b"\0"):
        raise ValueError("A complete Git CI diff must terminate with a NUL byte.")
    fields = iter(data[:-1].split(b"\0"))
    paths = []
    for status in fields:
        if status in {b"A", b"M", b"D", b"T"}:
            count = 1
        elif re.fullmatch(rb"[RC][0-9]{3}", status) and int(status[1:]) <= 100:
            count = 2
        else:
            raise ValueError(
                f"Git returned an unsupported status in the CI impact diff: {status!r}."
            )
        for _ in range(count):
            raw = next(fields, None)
            if raw is None:
                raise ValueError("The Git CI impact record is missing a required path.")
            path = os.fsdecode(raw)
            _path_segments(path)
            paths.append(path)
    return paths


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force-all", action="store_true")
    parser.add_argument("--github-output", type=Path)
    args = parser.parse_args(argv)
    try:
        manifest = load_manifest()
        paths = [] if args.force_all else parse_name_status(sys.stdin.buffer.read())
        result = classify_paths(paths, force_all=args.force_all, manifest=manifest)
        lines = "".join(
            f"{lane}-required={str(required).lower()}\n" for lane, required in result.items()
        )
        if args.github_output is None:
            sys.stdout.write(lines)
        else:
            with args.github_output.open("a", encoding="utf-8") as target:
                target.write(lines)
    except (OSError, ValueError) as error:
        parser.exit(1, f"CI impact classification failed: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
