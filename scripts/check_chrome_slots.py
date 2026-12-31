"""Verify shell nav templates declare the chrome slots CI and browsers expect."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = (
    ROOT / "src/furatena/themes/docs/templates/partials/docs_shell_nav.html",
    ROOT / "app/theme/templates/partials/docs_shell_nav.html",
)
REQUIRED = ("primary-nav", "search", "theme")


def missing_slots(path: Path) -> tuple[str, ...]:
    """Return required data-chrome values that are absent from one template."""
    text = path.read_text(encoding="utf-8")
    return tuple(slot for slot in REQUIRED if f'data-chrome="{slot}"' not in text)


def main() -> int:
    findings: list[str] = []
    for path in TEMPLATES:
        relative = path.relative_to(ROOT)
        if not path.is_file():
            findings.append(f"{relative} is missing")
            continue
        absent = missing_slots(path)
        if absent:
            listed = ", ".join(f'data-chrome="{slot}"' for slot in absent)
            findings.append(f"{relative} is missing {listed}")
    if findings:
        print("Chrome slot check failed:", file=sys.stderr)
        for finding in findings:
            print(f"  - {finding}", file=sys.stderr)
        return 1
    print("Chrome slots present in both shell nav templates.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
