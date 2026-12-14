#!/usr/bin/env bash
# Fetch only the public navigation targets of our own showcase. The normal
# artifact auditor still rejects unknown routes, assets and base-path escapes.
set -euo pipefail
sites=$(mktemp -d)
trap 'rm -rf -- "$sites"' EXIT
origin=https://lbliii.github.io
siblings=()
for project in rosettes milo-cli kida patitas; do
    root="$sites/$project"
    for route in '' docs/ api/; do
        mkdir -p "$root/$route"
        url="$origin/$project/$route"
        file="$root/$route/index.html"
        code=$(curl --silent --show-error --fail --retry 2 --max-time 25 \
            --output "$file" --write-out '%{response_code}' "$url")
        if [[ $code != 200 ]] || ! grep -qi '<html' "$file"; then
            echo "Expected a live HTML page at $url (HTTP $code)" >&2
            exit 1
        fi
    done
    siblings+=(--sibling-site "/$project=$root")
done
"$@" --base-path /furatena --site-url "$origin/furatena" "${siblings[@]}"
