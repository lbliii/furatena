#!/bin/sh
# Run from the repository root in the isolated Plume authoring environment.
set -eu
src=app/lagoon/toolbar.plume
tmp=$(mktemp -d)
trap 'rm -f "$tmp/lagoon_header.html" "$tmp/lagoon_modes.html"; rmdir "$tmp"' EXIT
python -m plume render "$src" > "$tmp/lagoon_header.html"
python -m plume render "$src" --block modes > "$tmp/lagoon_modes.html"
for dir in app/theme/partials src/furatena/themes/docs/partials; do
    for file in lagoon_header.html lagoon_modes.html; do
        if [ "${1:-}" = --check ]; then
            diff -u "$dir/$file" "$tmp/$file"
        else
            cp "$tmp/$file" "$dir/$file"
        fi
    done
done
