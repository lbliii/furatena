#!/usr/bin/env bash
# Replay the experimental stack without adding an unreleased dependency to uv.lock.
set -euo pipefail
repo=$(git rev-parse --show-toplevel)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
chirp_sha=89db6d1c5240145f0fb4403830d7a4f8943c187c
export PYTHON_GIL=0
unset FURA_HTMX_PREVIEW
mkdir "$work/furatena" "$work/wheels"
git -C "$repo" archive HEAD | tar -x -C "$work/furatena"
git init -q "$work/chirp"
git -C "$work/chirp" fetch --quiet --depth 1 https://github.com/lbliii/chirp.git "$chirp_sha"
git -C "$work/chirp" checkout --quiet --detach FETCH_HEAD
test "$(git -C "$work/chirp" rev-parse HEAD)" = "$chirp_sha"
uv build --python 3.14t --wheel --no-sources --out-dir "$work/wheels" "$work/chirp"
cd "$work/furatena"
uv build --python 3.14t --no-sources --out-dir "$work/dist"
uv venv --python 3.14t "$work/venv"
python="$work/venv/bin/python"
uv export --frozen --all-groups --no-hashes --no-header --no-annotate --no-emit-project \
  --no-emit-package bengal-chirp --no-emit-package bengal-pounce --no-emit-package kida-templates \
  --no-emit-package chirp-ui --no-emit-package milo-cli -o "$work/candidate.txt" >/dev/null
"$python" - "$work/wheels" "$work/candidate.txt" <<'PY'
from pathlib import Path
import sys

(wheel,) = Path(sys.argv[1]).glob('*.whl')
with Path(sys.argv[2]).open('a', encoding='utf-8') as pins:
    print(f'bengal-chirp @ {wheel.resolve().as_uri()}', file=pins)
    print('bengal-pounce==0.9.3', 'kida-templates==0.12.0', 'milo-cli==0.4.3', 'chirp-ui==0.11.4', sep='\n', file=pins)
PY
uv pip install --python "$python" -r "$work/candidate.txt" -e .
uv pip check --python "$python"
"$python" -m playwright install chromium
export CI=1 FURA_TEST_HTMX4_CANDIDATE=1
"$python" -m pytest -q tests/test_htmx4_preview.py tests/test_author_sse_browser.py -k 'htmx4_stable or vendor_manifest or preview_selector or stable_legacy_core'
FURA_HTMX_PREVIEW=4.0.2 "$python" -m pytest -q tests/test_builtin_layouts.py tests/test_csp.py tests/test_public_projection.py
FURA_HTMX_PREVIEW=4.0.2 UV_CONSTRAINT="$work/candidate.txt" "$python" scripts/check_distributions.py --dist-dir "$work/dist"
