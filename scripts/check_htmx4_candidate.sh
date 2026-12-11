#!/usr/bin/env bash
# Verify the locked, published stack and the self-hosted htmx 4.0.2 default.
set -euo pipefail

repo=$(git rev-parse --show-toplevel)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export PYTHON_GIL=0
unset FURA_HTMX_PREVIEW

mkdir "$work/furatena"
git -C "$repo" archive HEAD | tar -x -C "$work/furatena"
cd "$work/furatena"
export UV_PROJECT_ENVIRONMENT="$work/venv"
uv sync --locked --group dev
python="$UV_PROJECT_ENVIRONMENT/bin/python"
uv pip check --python "$python"
uv build --python 3.14t --no-sources --out-dir "$work/dist"
uv export --locked --no-dev --no-emit-project --no-hashes --no-header --no-annotate \
  --output-file "$work/constraints.txt" >/dev/null

"$python" -m playwright install chromium
export CI=1
"$python" -m pytest -q tests/test_htmx4_preview.py
"$python" -m pytest -q tests/test_author_sse_browser.py -k htmx4_stable
FURA_HTMX_PREVIEW=4.0.2 "$python" -m pytest -q tests/test_builtin_layouts.py tests/test_csp.py tests/test_public_projection.py
FURA_HTMX_PREVIEW=4.0.2 UV_CONSTRAINT="$work/constraints.txt" "$python" scripts/check_distributions.py --dist-dir "$work/dist"
