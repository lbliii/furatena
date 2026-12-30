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
rev=$(sed -n 's|.*lbliii/plume/\.github/workflows/theme-review\.yml@\([a-f0-9]\{40\}\)$|\1|p' .github/workflows/theme-review.yml)
[ "${#rev}" = 40 ] || { echo "Missing Plume revision in theme-review.yml" >&2; exit 1; }
tool="plume-pages[visual] @ git+https://github.com/lbliii/plume.git@$rev"
exec uv run --no-project --python 3.14 --with "$tool" --with playwright==1.66.0 sh -ec '
  playwright install chromium
  PLUME=$(command -v plume)
  export PLUME
  export PYTHON_GIL=0
  exec .venv/bin/python scripts/theme_preview.py studio "$@"
' studio "$@"
