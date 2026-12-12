#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
export PYTHON_GIL=0
exec uv run --no-project --python 3.14t --script app/lagoon/build.py "$@"
