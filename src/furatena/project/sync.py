"""Rewrite every generated command block from the project model."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Iterator
from pathlib import Path

from furatena.project.blocks import expand_commands

OPENING = "<!-- fura:commands "
DOC_SUFFIXES = (".md", ".markdown")
SKIP_DIRS = frozenset({".git", ".venv", "node_modules", "public", "frozen", "__pycache__"})


def documents(root: Path) -> Iterator[Path]:
    """Yield every Markdown or template file under root that can hold a command block."""
    for path in sorted(root.rglob("*")):
        if not path.is_file() or SKIP_DIRS.intersection(path.relative_to(root).parts):
            continue
        if path.suffix in DOC_SUFFIXES or "templates" in path.parts:
            yield path


def sync(root: Path, *, check: bool) -> list[Path]:
    """Expand command blocks under root; return the files that were (or would be) changed."""
    changed: list[Path] = []
    for path in documents(root):
        text = path.read_text(encoding="utf-8")
        if OPENING not in text:
            continue
        rendered = expand_commands(text)
        if rendered != text:
            changed.append(path)
            if not check:
                path.write_text(rendered, encoding="utf-8")
    return changed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fail if a command block is stale")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)
    changed = sync(args.root, check=args.check)
    for path in changed:
        print(path.relative_to(args.root))
    if args.check and changed:
        print("Stale command blocks. Run: uv run python -m furatena.project.sync", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
