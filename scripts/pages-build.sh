#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP="$ROOT/app"
OUT="${1:-$APP/public}"
BASE_PATH="${FURA_BASE_PATH:-/furatena}"
SITE_URL="${FURA_BASE_URL:-https://lbliii.github.io/furatena}"

export PYTHON_GIL="${PYTHON_GIL:-0}"
export PYTHONPATH="$ROOT/src${PYTHONPATH:+:$PYTHONPATH}"

cd "$ROOT"
rm -rf "$OUT"
# Pages always publishes a full rebuild from source, never a pinned catalog.
env -u FURA_FROZEN_DIR uv run fura build "$OUT" \
  --full \
  --base-path "$BASE_PATH" \
  --base-url "$SITE_URL"

touch "$OUT/.nojekyll"
for required in index.html 404.html catalog.json sitemap.xml .nojekyll; do
  if [[ ! -f "$OUT/$required" ]]; then
    echo "missing required Pages artifact: $OUT/$required" >&2
    exit 1
  fi
done
echo "Furatena static site ready: $OUT"
