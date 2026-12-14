"""Workflow installed by explicit site opt-in. Candidate code has no write token."""

from __future__ import annotations


def workflow() -> str:
    return r"""name: Furatena updates

on:
  schedule:
    - cron: '23 6 * * *'
  workflow_dispatch:

permissions:
  contents: read

concurrency:
  group: furatena-updates
  cancel-in-progress: false

jobs:
  preview:
    if: github.ref_name == github.event.repository.default_branch
    runs-on: ubuntu-latest
    timeout-minutes: 25
    outputs:
      target: ${{ steps.plan.outputs.target }}
      action: ${{ steps.plan.outputs.action }}
      preview: ${{ steps.preview.outputs.artifact-url }}
    env:
      PYTHON_GIL: '0'
    steps:
      - uses: actions/checkout@v4
        with:
          persist-credentials: false
      - uses: astral-sh/setup-uv@v8.2.0
        with:
          python-version: '3.14t'
          enable-cache: false
      - id: plan
        name: Resolve and verify the candidate in a disposable checkout
        run: |
          if ! grep -qx 'runner = "github"' .furatena/updates.toml || grep -qx 'policy = "pinned"' .furatena/updates.toml; then
            echo "Scheduled updates paused." >> "$GITHUB_STEP_SUMMARY"
            exit 0
          fi
          uvx --isolated --python 3.14t --from furatena fura upgrade --prepare-pr --json > "$RUNNER_TEMP/result.json" || {
            jq -r '.summary' "$RUNNER_TEMP/result.json"
            exit 1
          }
          jq -r '.summary' "$RUNNER_TEMP/result.json" >> "$GITHUB_STEP_SUMMARY"
          jq -r 'select(.data.applied == true) | "target=\(.data.target)\naction=\(.data.action)"' "$RUNNER_TEMP/result.json" >> "$GITHUB_OUTPUT"
      - if: steps.plan.outputs.target
        name: Render the public home page
        run: |
          uv run --no-project --with playwright python -m playwright install --with-deps chromium
          uv run --no-project --with playwright python - <<'PY'
          from pathlib import Path
          from urllib.parse import unquote, urlsplit
          from playwright.sync_api import sync_playwright

          root = Path("public" if Path("docs.yaml").is_file() else "app/public").resolve()
          def serve(route):
              url = urlsplit(route.request.url)
              file = (root / unquote(url.path).lstrip("/")).resolve()
              if file.is_dir():
                  file = (file / "index.html").resolve()
              if url.netloc == "preview.invalid" and file.is_relative_to(root) and file.is_file():
                  route.fulfill(path=file)
              else:
                  route.abort()

          with sync_playwright() as pw:
              browser = pw.chromium.launch()
              for mode in ("light", "dark"):
                  page = browser.new_page(color_scheme=mode, reduced_motion="reduce", service_workers="block")
                  page.route("**/*", serve)
                  assert page.goto("https://preview.invalid/").ok
                  page.screenshot(path=f"site-{mode}.png", animations="disabled")
              browser.close()
          PY
      - if: steps.plan.outputs.target
        id: preview
        uses: actions/upload-artifact@v4
        with:
          name: site-preview
          path: |
            site-light.png
            site-dark.png
          if-no-files-found: error
          retention-days: 14
      - if: steps.plan.outputs.target
        uses: actions/upload-artifact@v4
        with:
          name: dependency-update
          path: |
            pyproject.toml
            uv.lock
          if-no-files-found: error
          retention-days: 1

  propose:
    needs: preview
    if: needs.preview.outputs.target != ''
    runs-on: ubuntu-latest
    permissions:
      contents: write
      pull-requests: write
    steps:
      - uses: actions/checkout@v4
        with:
          persist-credentials: false
      - uses: actions/download-artifact@v4
        with:
          name: dependency-update
          path: ${{ runner.temp }}/candidate
      - name: Propose the verified dependency files
        env:
          GH_TOKEN: ${{ secrets.FURA_UPGRADE_TOKEN || github.token }}
          CAN_MERGE: ${{ secrets.FURA_UPGRADE_TOKEN != '' }}
          BASE: ${{ github.event.repository.default_branch }}
          TARGET: ${{ needs.preview.outputs.target }}
          ACTION: ${{ needs.preview.outputs.action }}
          PREVIEW: ${{ needs.preview.outputs.preview }}
        run: |
          set -euo pipefail
          [[ "$TARGET" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]
          branch="furatena/upgrade-$TARGET"
          gh auth setup-git
          if [[ -n "$(gh pr list --base "$BASE" --head "$branch" --state open --json number --jq '.[].number')" ]]; then
            echo "An update is already open for $TARGET." >> "$GITHUB_STEP_SUMMARY"
            exit 0
          fi
          test "$(git ls-remote origin "refs/heads/$BASE" | cut -f1)" = "$GITHUB_SHA"
          # A cancelled or closed proposal must never be force-pushed.
          if [[ -n "$(git ls-remote origin "refs/heads/$branch")" ]]; then
            echo "Branch $branch already exists. Review it before retrying." >> "$GITHUB_STEP_SUMMARY"
            exit 1
          fi
          git switch -c "$branch"
          cp "$RUNNER_TEMP/candidate/pyproject.toml" "$RUNNER_TEMP/candidate/uv.lock" .
          git add -f -- pyproject.toml uv.lock
          git -c user.name='github-actions[bot]' -c user.email='41898282+github-actions[bot]@users.noreply.github.com' commit -m "Upgrade Furatena to $TARGET"
          git push origin "HEAD:refs/heads/$branch"
          pr=$(gh pr create --base "$BASE" --head "$branch" --title "Upgrade Furatena to $TARGET" \
            --body "Fresh export and site checks passed. [Download light and dark previews]($PREVIEW). [Release notes](https://github.com/lbliii/furatena/releases). Revert this update to restore the previous pin.")
          echo "$pr" >> "$GITHUB_STEP_SUMMARY"
          if [[ "$ACTION" == automatic && "$CAN_MERGE" == true ]]; then
            test "$(git ls-remote origin "refs/heads/$BASE" | cut -f1)" = "$GITHUB_SHA"
            gh pr merge "$pr" --squash --auto --match-head-commit "$(git rev-parse HEAD)"
          fi
"""
