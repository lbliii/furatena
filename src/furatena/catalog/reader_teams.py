"""Canonical audience identifiers shared by protected builds and hosts."""

from __future__ import annotations

import re
from typing import Any


def reader_teams(values: tuple[str, ...] | list[str]) -> tuple[str, ...]:
    """Validate an explicit set of team IDs before using it as a path or policy key."""
    if (
        not isinstance(values, (list, tuple))
        or any(
            not isinstance(v, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,31}", v)
            for v in values
        )
        or len(set(values)) != len(values)
        or len("+".join(values)) > 160
    ):
        raise ValueError(
            "Use distinct lowercase team IDs with letters, digits, underscores or hyphens."
        )
    return tuple(sorted(values))


def reader_output_name(teams: tuple[str, ...]) -> str:
    """Keep the original no-team edition separate from every team combination."""
    return "protected-" + "+".join(teams) if teams else "protected"


def audience_fields(teams: tuple[str, ...]) -> dict[str, Any]:
    """Keep the no-team manifest compatible and make earlier readers reject team editions."""
    fields: dict[str, Any] = {
        "schema_version": 2 if teams else 1,
        "audience": "reader",
        "requires_authentication": True,
    }
    if teams:
        fields["teams"] = list(teams)
    return fields


def matches_reader_audience(manifest: object, teams: tuple[str, ...]) -> bool:
    """Never infer permission or the desired team set from a folder name."""
    return (
        isinstance(manifest, dict)
        and type(manifest.get("schema_version")) is int
        and manifest.get("requires_authentication") is True
        and ("teams" in manifest) == bool(teams)
        and all(manifest.get(key) == value for key, value in audience_fields(teams).items())
        and isinstance(manifest.get("pages"), list)
        and bool(manifest.get("pages"))
        and isinstance(manifest.get("mounts"), dict)
        and bool(manifest.get("mounts"))
    )
