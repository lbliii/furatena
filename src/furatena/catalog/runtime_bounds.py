"""One rule for presentation-pack runtime bounds across releases.

A pack bound that must admit Furatena ``X.Y.Z`` keeps its lower bound and gets the
ceiling of the next minor release, ``<X.(Y+1).0``. The release step applies this
to every bundled pack, and the ``widen-pack-runtime`` configuration migration
applies it to a site's own packs, so no release needs manual bound edits.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

_CLAUSE = re.compile(r"^(>=|>|<=|<|==)([0-9]+\.[0-9]+\.[0-9]+)$")
_RUNTIME_FIELD = re.compile(r'("runtime"\s*:\s*")([^"]*)(")')


class RuntimeBoundError(ValueError):
    """A runtime bound cannot be widened automatically."""


def _semver(value: str) -> tuple[int, int, int]:
    major, minor, patch = value.split(".")
    return int(major), int(minor), int(patch)


def ceiling(version: str) -> str:
    """The exclusive upper bound that admits ``version``: the next minor release."""
    major, minor, _ = _semver(version)
    return f"{major}.{minor + 1}.0"


def admits(version: str, expression: str) -> bool:
    """Whether ``expression`` admits ``version``, matching presentation-pack checks."""
    if expression == "*":
        return True
    current = _semver(version)
    for clause in expression.split(","):
        match = _CLAUSE.fullmatch(clause.strip())
        if match is None:
            raise RuntimeBoundError(
                f"unsupported presentation pack runtime bound {expression!r}; expected comma-separated comparisons such as >=0.5.1,<0.8.0."
            )
        operator, expected_raw = match.groups()
        expected = _semver(expected_raw)
        if operator == ">=" and not current >= expected:
            return False
        if operator == ">" and not current > expected:
            return False
        if operator == "<=" and not current <= expected:
            return False
        if operator == "<" and not current < expected:
            return False
        if operator == "==" and current != expected:
            return False
    return True


def widen(expression: str, version: str) -> str:
    """Return ``expression`` widened to admit ``version``, or unchanged if it already does."""
    if admits(version, expression):
        return expression
    lowers: list[str] = []
    for clause in expression.split(","):
        match = _CLAUSE.fullmatch(clause.strip())
        if match is None:
            raise RuntimeBoundError(
                f"unsupported presentation pack runtime bound {expression!r}; expected comma-separated comparisons such as >=0.5.1,<0.8.0."
            )
        operator, expected = match.groups()
        if operator in {">=", ">"}:
            lowers.append(f"{operator}{expected}")
        elif operator == "==":
            lowers.append(f">={expected}")
    widened = ",".join([*lowers, f"<{ceiling(version)}"])
    if not admits(version, widened):
        raise RuntimeBoundError(
            f"The runtime bound {expression!r} excludes Furatena {version} below its lower bound; review it manually."
        )
    return widened


def widen_manifest(text: str, version: str) -> str:
    """Widen the ``runtime`` field of one presentation-pack manifest, preserving its formatting."""
    payload = json.loads(text)
    runtime = payload.get("runtime")
    if not isinstance(runtime, str):
        raise RuntimeBoundError(
            "The presentation pack manifest has no string runtime bound to widen."
        )
    widened = widen(runtime, version)
    if widened == runtime:
        return text
    updated, count = _RUNTIME_FIELD.subn(
        lambda m: f"{m.group(1)}{widened}{m.group(3)}", text, count=1
    )
    if count != 1 or json.loads(updated).get("runtime") != widened:
        raise RuntimeBoundError(
            "Could not rewrite the runtime bound in the presentation pack manifest."
        )
    return updated


def manifest_runtime(path: Path) -> str:
    runtime = json.loads(path.read_text(encoding="utf-8")).get("runtime")
    if not isinstance(runtime, str):
        raise RuntimeBoundError(
            f"The presentation pack manifest {path} has no string runtime bound."
        )
    return runtime
