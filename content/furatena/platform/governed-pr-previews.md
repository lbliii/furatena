---
title: Live previews for pull requests
description: Run a protected Furatena site for each reviewed commit on Railway, post its link to GitHub, and remove it on close.
weight: 35
owner: docs-product
reviewed_at: "2026-12-14"
tags: [previews, railway, github, governance, agents]
---

# Live previews for pull requests

Keep your published site on [GitHub Pages](/docs/get-started/first-github-pages-deploy/)
and give reviewers a temporary site for a proposed change. A reviewer can read
the page, try search and inspect the Markdown an agent will receive. Closing
the pull request removes the temporary site. Publishing still follows your
normal release workflow.

**You run this integration.** You need a GitHub repository, an administrator
for its Actions settings and a Railway project you control. Railway charges for
usage. For a review without a hosted runtime, run `uv run fura freeze` and
`uv run fura serve --preview` locally on a trusted branch.

## What runs where

```mermaid
flowchart TD
  PR[Open or update a pull request] -->|Railway GitHub App| Site[Railway creates a preview]
  Site -->|Set the commit and seal the token| Ready[Send GitHub a ready event]
  Ready -->|Workflow on the default branch| Verify[GitHub Actions verifies access]
  Verify -->|Post the review link on the PR| Review[Review the change]
  Review -->|Close or merge| Cleanup[Railway removes the preview]
```

The ready event carries the preview URL and commit. The token stays in Railway
and GitHub Actions secrets.

The `governed-preview` starter supplies a Dockerfile, Railway settings and a
reporter. **You supply the connection between them.** This walkthrough uses a
maintainer to configure one preview and send the ready event. The Furatena
project automates those steps for its own repository. Its infrastructure and
GitHub sign-in are separate from your deployment.

## 1. Prepare a trusted base

For a new repository, start with the [Furatena CLI](/docs/get-started/installation/)
and uv. Install the [GitHub CLI](https://cli.github.com/) and sign in with
`gh auth login` for the reporting steps. For an existing site, generate this example in a separate directory
and compare files before copying anything. The starter assumes `docs.yaml`
is at the repository root.

```bash
fura init review-site --starter governed-preview
cd review-site
export PYTHON_GIL=0
uv sync --python 3.14t
uv run fura check --content-only --warnings-as-errors
uv run fura freeze --full --workers 1
```

Check the existing PR block in `railway.toml` **before enabling PR deployments**.
If your starter only sets replica and timing options, add the start command
under the existing heading. The starter uses `sh` to run its script.

```toml
[environments.pr.deploy]
startCommand = "/usr/bin/env FURA_PR_PREVIEW=1 sh /app/scripts/railway-start.sh"
numReplicas = 1
overlapSeconds = 0
drainingSeconds = 0
```

This forces authentication on the first boot, even if Railway starts before
you configure the preview. Leave the normal `[deploy]` command alone.
Commit the reviewed files and lockfile to your default branch.

## 2. Connect GitHub and Railway once

1. In GitHub, open **Repository settings → GitHub Apps**. Confirm the Railway
   App can access this repository. An account installation can cover only
   selected repositories. No Furatena GitHub App is required.
2. Connect the repository to a dedicated Railway project. Use safe public
   sample content for the first run. Give the base service a Railway domain
   and check that `/readyz` returns 200. A custom domain alone is insufficient.
3. In **Project Settings → Environments**, enable
   [PR environments](https://docs.railway.com/environments#pr-environments).
   Choose `production` as the base in that project. Leave bot and focused PR
   environments off for this single-service setup. Use an author whose linked
   GitHub account has access to the Railway project.
4. Review `.github/workflows/preview-report.yml` on your default branch. It
   needs `contents: read`, `checks: write` and `pull-requests: write`.
   If GitHub restricts `pull_request_target`, scope the exception to this
   reporter. Keep its checkout on the trusted default branch.
   [GitHub Actions security guidance](https://docs.github.com/en/actions/reference/security/secure-use)

Only build trusted, same-repository changes. A PR can change its Dockerfile
and startup command. Keep production credentials, private data and author
sessions out of the base that previews inherit. Restrict who can edit workflows
and send callbacks. Anyone able to redirect an authenticated check could
receive its token.

## 3. Configure one review

Open a non-draft PR that changes a sentence. Wait for validation and locate
the temporary environment in Railway. The initial boot can fail while it
waits for credentials. In a trusted checkout of the default branch, use
the authenticated GitHub CLI to read the current revision.

```bash
PR=42  # Replace with your pull request number
gh pr view "$PR" --json url,headRefOid,isDraft,isCrossRepository
SHA=$(gh pr view "$PR" --json headRefOid --jq .headRefOid)
```

In the **temporary service only**, set the values from `.env.preview.example`.

| Variable | Value |
| --- | --- |
| `FURA_PR_PREVIEW` | `1` |
| `FURA_PREVIEW_PR_NUMBER` | The number without a leading hash |
| `FURA_PREVIEW_SHA` | The full head commit from GitHub |
| `FURA_PREVIEW_REVIEW_URL` | The HTTPS pull request URL |
| `FURA_PREVIEW_AUTH_TOKEN` | A fresh random password of at least 32 characters, sealed before deployment |

Generate the password in a password manager and retain it there for authorized
reviewers. [Railway sealed variables](https://docs.railway.com/variables#sealed-variables)
cannot be read back and do not carry over from the base. Keep the password
out of Git, build arguments, commands, URLs, comments and logs.

Apply the changes and rebuild **from the PR source**. Confirm Railway shows
the same commit as GitHub. Copy the HTTPS origin from that environment.
Check `/readyz` for 200 and open the root in a private window. It must ask for
credentials. Stop and disable the deployment if it serves the page anonymously.

## 4. Attach the verified link

In GitHub, open **Settings → Secrets and variables → Actions** in the
trusted repository. Add `FURA_PREVIEW_AUTH_TOKEN` as a temporary repository
secret with the same password. If the name is already in use, stop and
coordinate with the owner before changing it.
The generated workflow reads one repository secret. Use this method only
with trusted writers and one active review. For concurrent PRs, provide
separate per-revision credentials through your own trusted controller.

Replace the example origin with the one you verified in Railway, without a
path or trailing slash. Recheck that the PR is open and the commit still
matches before sending this event from the same checkout.

```bash
ORIGIN=https://review.example.com
gh api --method POST 'repos/{owner}/{repo}/dispatches' \
  -f event_type=furatena-preview \
  -F "client_payload[pr_number]=$PR" \
  -f 'client_payload[state]=ready' \
  -f "client_payload[expected_sha]=$SHA" \
  -f "client_payload[preview_url]=$ORIGIN"
```

Wait for **Furatena preview conformance** on that commit. A successful event
submission only means GitHub accepted the request. The reporter checks the
protected manifest, HTML, Markdown, search, catalog and metadata before it
posts the review link. Remove the temporary Actions secret after verification.
Leave the sealed Railway value in place for reviewers.

## 5. Review, update and close

- **Review.** Open the link in the PR comment. Use `preview` as the Basic
  username and the password shared through your secure channel. Agents can
  send the same value as a Bearer token. A contributor login does not unlock
  the preview.
- **Push another change.** Wait for the new revision, repeat steps 3 and 4
  with a new password and confirm the comment points to the latest commit.
  Treat the previous link as stale even if the domain stays the same.
- **Close or merge.** Confirm that Railway removed the environment, the
  old URL no longer serves the site and the comment no longer offers a link.
  The starter reports closure from GitHub. Verify removal in Railway too.

## Automate repeated reviews

For a team, move the manual steps into trusted automation on the default
branch. Check the author, repository, PR state and current head before
each deployment. Obtain the environment and domain from Railway, generate a
fresh token and use it only for this revision. Verify the protected manifest
before posting the link. Deliver the password through a separate approved
channel and confirm teardown on close.

The [reference workflow](https://github.com/lbliii/furatena/blob/main/.github/workflows/preview-report.yml)
uses repository-specific validation jobs, scripts and Railway identifiers.
Use it as a design example. Copying it unchanged would target the wrong
project. The generated reporter alone cannot provision a deployment.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| No environment | Check the Railway App on this exact repository, the author's linked account and the PR environment switch. Reopen a test PR after fixing access. |
| Stuck at queued | The starter needs a ready event. Confirm the workflow is on the default branch and the event reached Actions. |
| A build fails after a push | Compare the full head SHA with the service variables, rotate the token and rebuild from source. |
| Reviewer gets 401 | Check the username and the password for the current commit. If the password was lost, replace it and rerun verification. |
| Deployment remains after close | Check Railway's project activity and remove only the affected temporary environment. |

For other hosting options, compare [deployment profiles](/docs/operations/deployment-profiles/).
