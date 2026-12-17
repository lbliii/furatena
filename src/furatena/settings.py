"""Typed process settings, loaded once from the environment at an entry point.

This is the only module allowed to read ``os.environ``. Everything else receives
a :class:`Settings` value, or the part of it it needs, as an argument, so its
behavior never depends on whatever environment happens to surround it.

To migrate another variable later, add a typed field to the group it belongs to
(or a new group on :class:`Settings`) and read it in that group's ``from_env``.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType


def _path(value: str | None) -> Path | None:
    return Path(value) if value else None


@dataclass(frozen=True, slots=True)
class GitHubActions:
    """The GitHub Actions context of the current run, empty outside Actions."""

    event_name: str | None = None
    ref: str | None = None
    step_summary: Path | None = None
    output: Path | None = None

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> GitHubActions:
        return cls(
            event_name=env.get("GITHUB_EVENT_NAME") or None,
            ref=env.get("GITHUB_REF") or None,
            step_summary=_path(env.get("GITHUB_STEP_SUMMARY")),
            output=_path(env.get("GITHUB_OUTPUT")),
        )

    @property
    def scheduled(self) -> bool:
        return self.event_name == "schedule"


@dataclass(frozen=True, slots=True)
class LibraryRollout:
    """Inputs of the library rollout workflow (``.github/workflows/reader-rollout.yml``)."""

    operation: str = ""
    mode: str = "draft"
    upgrade_enabled: bool = False
    upgrade_live: bool = False
    write_token: str | None = None

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> LibraryRollout:
        return cls(
            operation=env.get("OPERATION", ""),
            mode=env.get("ROLLOUT_MODE", "draft"),
            upgrade_enabled=env.get("AUTO_UPGRADE_ENABLED") == "true",
            upgrade_live=env.get("AUTO_UPGRADE_LIVE") == "true",
            write_token=env.get("READER_WRITE_TOKEN") or None,
        )


@dataclass(frozen=True, slots=True)
class Settings:
    """Every setting a Furatena process reads from its environment."""

    github: GitHubActions
    rollout: LibraryRollout
    process_env: Mapping[str, str]
    """The environment child processes inherit, captured when settings were loaded."""

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> Settings:
        return cls(
            github=GitHubActions.from_env(env),
            rollout=LibraryRollout.from_env(env),
            process_env=MappingProxyType(dict(env)),
        )

    @classmethod
    def load(cls) -> Settings:
        """Read the process environment once. Call only from an entry point."""
        return cls.from_env(os.environ)
