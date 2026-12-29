"""Print a local, allowlisted starter report without reading the project or environment."""

from __future__ import annotations

import json
import re
import sys

from furatena import __version__


def official_revision() -> str | None:
    """Expose only an exact revision from the official Furatena repository."""
    from importlib.metadata import PackageNotFoundError, distribution

    try:
        origin = distribution("furatena").origin
    except PackageNotFoundError:
        return None
    repository = "https://github.com/lbliii/furatena"
    if getattr(origin, "url", "").removesuffix(".git") not in {
        repository,
        "ssh://git@github.com/lbliii/furatena",
    }:
        return None
    vcs = getattr(origin, "vcs_info", None)
    commit = getattr(vcs, "commit_id", None)
    if (
        getattr(vcs, "vcs", None) == "git"
        and isinstance(commit, str)
        and re.fullmatch("[0-9a-f]{40}", commit)
    ):
        return commit
    return None


def starter_info() -> dict[str, str | bool | None]:
    """Only include known platforms, numeric versions and a public revision."""
    version = __version__ if re.fullmatch(r"[0-9]+(?:[.][0-9]+){2}", __version__) else None
    return {
        "os": {"darwin": "macOS", "win32": "Windows", "linux": "Linux"}.get(sys.platform, "other"),
        "python": ".".join(map(str, sys.version_info[:3])),
        "gil_enabled": sys._is_gil_enabled(),
        "furatena": version,
        "official_revision": official_revision(),
    }


if __name__ == "__main__":
    print(json.dumps(starter_info()))
