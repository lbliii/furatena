#!/bin/sh
# Run from any checkout. Never switch, merge, or stash in the caller's checkout.
set -eu
topic=${1-}
case "$topic" in
    ''|[!a-z0-9]*|*[!a-z0-9-]*)
        echo "Usage: sh .stewards/start-worktree.sh lowercase-task-name" >&2
        exit 2 ;;
esac
parent="${CODEX_HOME:-$HOME/.codex}/worktrees/$topic"
if [ -e "$parent" ] || [ -L "$parent" ]; then
    echo "Choose a new task name. $parent already exists." >&2
    exit 1
fi
git fetch --no-tags origin refs/heads/main:refs/remotes/origin/main >&2
base=$(git rev-parse --verify 'refs/remotes/origin/main^{commit}')
git worktree add --no-track -b "codex/$topic" "$parent/furatena" "$base" >&2
printf '%s\n' "$parent/furatena"
