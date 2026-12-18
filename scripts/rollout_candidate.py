"""Build the rollout candidate for a library: its deployed site migrated by the target Furatena.

The library auto-rollout and the library-site checks share this module, so both
produce the same change: bump the Furatena pin and run the target version's
configuration migrations. The migration runs in the candidate interpreter, so a
check exercises exactly the migrations that ship with the version under test.
"""

from __future__ import annotations

import subprocess
import tempfile
from collections.abc import Mapping
from pathlib import Path

SITE = "site"

_MAIN = "from furatena.cli.main import main; raise SystemExit(main())"


def migrate_command(python: Path | str, app_root: Path, *, dry_run: bool = False) -> list[str]:
    command = [str(python), "-I", "-c", _MAIN, "--app-root", str(app_root), "migrate", "--config"]
    if dry_run:
        command.append("--dry-run")
    return command


def migrate_site(python: Path | str, app_root: Path) -> str:
    """Apply the target version's configuration migrations to app_root. Idempotent."""
    result = subprocess.run(
        migrate_command(python, app_root),
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise RuntimeError(
            f"configuration migration failed for {app_root}:\n{result.stdout}{result.stderr}"
        )
    return result.stdout


def migration_changes(
    files: Mapping[str, bytes | None],
    python: Path | str | None = None,
) -> dict[str, str | None]:
    """Return the file changes the configuration migrations make to a library site.

    files maps site-relative names (docs.yaml, mounts.yaml) to their bytes, or None
    when the file does not exist. The result maps repository paths to new text, or
    to None when the migration deletes the file. An empty result means the site is
    already migrated.
    """
    with tempfile.TemporaryDirectory(prefix="rollout-candidate-") as tmp:
        root = Path(tmp)
        for name, data in files.items():
            if data is not None:
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_bytes(data)
        if python is None:
            from furatena.catalog.migrate.config import migrate_config

            migrate_config(root)
        else:
            migrate_site(python, root)
        changes: dict[str, str | None] = {}
        names = set(files)
        # Migrations may also rewrite files the caller did not list, such as packs.
        names.update(
            path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()
        )
        for name in names:
            before = files.get(name)
            path = root / name
            after = path.read_bytes() if path.is_file() else None
            if after != before:
                changes[f"{SITE}/{name}"] = None if after is None else after.decode("utf-8")
        return changes
