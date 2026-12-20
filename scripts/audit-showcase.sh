#!/usr/bin/env bash
# Fetch only the public navigation targets of our own showcase. The normal
# artifact auditor still rejects unknown routes, assets and base-path escapes.
set -euo pipefail
sites=$(mktemp -d)
trap 'rm -rf -- "$sites"' EXIT
origin=https://lbliii.github.io
siblings=()
fetch_library() {
    local project="$1" root route url file code
    shift
    root="$sites/$project"
    for route in search/ "$@"; do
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
}

# Keep the four theme showcases and the exact destinations used by the
# reader questions. Unlisted routes still fail the artifact audit.
fetch_library kida '' docs/ api/ api/kida/tokens/ docs/advanced/scoped-slots/
fetch_library patitas '' docs/ api/ api/patitas/ docs/get-started/quickstart/
fetch_library rosettes '' docs/ api/ api/rosettes/profiling/ docs/highlighting/line-highlighting/
fetch_library milo-cli '' docs/ api/ api/milo/commands/ docs/build-clis/mcp/
fetch_library chirp api/chirp/pages/types/ docs/get-started/search/
fetch_library plume docs/pages/ docs/get-started/
fetch_library zoomies docs/ docs/concepts/connection-lifecycle/
fetch_library pounce docs/deployment/workers/

"$@" --base-path /furatena --site-url "$origin/furatena" "${siblings[@]}"
