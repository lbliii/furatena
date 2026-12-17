"""Serve modes: author serves live source, preview serves the built catalog."""

from __future__ import annotations

import enum
from dataclasses import dataclass
from pathlib import Path


class ServeMode(enum.Enum):
    """Runtime posture for the docs app."""

    AUTHOR = "author"  # live index from source + watch
    PREVIEW = "preview"  # built catalog only, prod-like


@dataclass(frozen=True, slots=True)
class ServeConfig:
    mode: ServeMode
    frozen_dir: Path | None
    lazy_html: bool
    auto_reload: bool
    skip_contract_checks: bool = False


def resolve_serve_config(mode: ServeMode, *, frozen_dir: Path) -> ServeConfig:
    """Author always indexes live source; only preview reads what `fura build` wrote.

    The mode is an explicit choice. It never depends on what happens to be on disk.
    """
    if mode == ServeMode.AUTHOR:
        return ServeConfig(ServeMode.AUTHOR, None, False, True)
    built = (frozen_dir / "catalog.json").is_file()
    return ServeConfig(ServeMode.PREVIEW, frozen_dir if built else None, True, False)
