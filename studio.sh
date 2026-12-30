#!/bin/sh
# Share the visual review pin without changing app dependencies.
set -eu
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  echo "Set up the project's development environment first." >&2
  exit 1
fi
if [ -n "${PLUME:-}" ]; then
  export PYTHON_GIL=0
  exec .venv/bin/python scripts/theme_preview.py studio "$@"
fi
unset PYTHON_GIL
version=$(sed -n "s/^ *plume-version: '\\([0-9][0-9]*\\.[0-9][0-9]*\\.[0-9][0-9]*\\)'$/\\1/p" .github/workflows/theme-review.yml)
[ -n "$version" ] || { echo "Missing Plume version in theme-review.yml" >&2; exit 1; }
tool="plume-pages[visual]==$version"
exec uv run --no-project --python 3.14 --with "$tool" --with playwright==1.66.0 sh -ec '
  playwright install chromium
  PLUME=$(command -v plume)
  export PLUME
  export PYTHON_GIL=0
  exec .venv/bin/python scripts/theme_preview.py studio "$@"
' studio "$@"
