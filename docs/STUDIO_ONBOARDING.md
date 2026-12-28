# First reviewed release

Start with a staging copy of one public guide and a reader question it answers incorrectly. Use synthetic content on a team-controlled domain. The rehearsal is complete when the reviewer can independently inspect the change, the publisher can restore it and the team can publish a second correction without a maintainer.

## Set up before inviting writers

| Owner | Setup | Evidence to keep |
| --- | --- | --- |
| Repository administrator | Create a dedicated private GitHub repository with a working docs site on a protected branch. Configure [required approvals and automatic branch deletion](STUDIO_REVIEW.md#connect-a-managed-reader). Use a separate reviewer with permission to approve. | Initial branch commit, reviewer login and numeric ID. |
| Operator | Run the [managed reader](RAILWAY.md#service-shape) and [preview service](STUDIO_REVIEW.md#connect-the-host) on separate HTTPS domains with the same trusted Furatena build. Keep Studio and its persistent private state isolated from both. | Reader and preview origins, build version and recovery owner. |
| Publisher | Use one clean Git checkout at the initial commit, one durable identity with review and publish permissions, and the [Studio GitHub settings](STUDIO_REVIEW.md#choose-the-review-transport). Keep the author process on loopback or behind [trusted authentication](TRUSTED_GATEWAY_IDENTITY.md). | Initial page URL, public question, current answer and expected correction. |

Start with the standard docs layout. For a site at `app/docs.yaml` with pages in `app/content/docs`, set the reader and preview subdirectory to `app` and the Studio prefix to `app/content`. Pin Studio to the exact initial branch commit. Configure the [managed delivery settings](STUDIO_REVIEW.md#connect-a-managed-reader) in addition to the GitHub settings. Confirm the reviewer IDs exclude every writer and the integration account.

Keep secrets in service-specific secret stores. Share only the delivery bearer between Studio and reader, and only the preview signing key between Studio and preview. Give each service its own scoped GitHub credential. Never put a password, cookie or token in the handoff record.

## Check the initial connection

From the **documentation checkout**, using the Furatena interpreter and Studio environment, run this once before editing.

```sh
git status --short
python -m furatena.catalog.studio_preflight --check
```

Start with an empty status listing. The second command reads GitHub, the reader and the preview host. It checks the configured base against HEAD, repository visibility, branch policy, running generation and anonymous preview denial. It returns a nonzero exit code at the first failure. Fix that setting and rerun. After first publication Studio tracks the new base separately, so the initial check no longer applies.

Successful reads leave write permissions, reviewer eligibility, shared secrets, process restart and recovery to be proved by this staging exercise. Leave production delivery disconnected during rehearsal.

## Run the handoff

1. **Publisher** — Save a correction in Studio. In **Pages → Releases**, select the page, inspect the diff and follow a link in **Preview site**. Send for review. Confirm a retry opens the same review. Share the link and password separately.
2. **Reviewer** — Confirm a fresh signed-out browser requires a password. Sign in as `preview`. Match the banner to the GitHub head. Check the original question, a linked page, search and Markdown. Check the diff for private content. Mark the review ready if necessary and approve in GitHub.
3. **Publisher and reviewer** — Change one word and resubmit. Verify the old preview and approval no longer work. Review the new head and merge using a merge commit or squash. Confirm the reader still serves the earlier version.
4. **Publisher** — Open **Releases → History → Check status**. Confirm the destination and pages before publishing. After restart, choose **Check again**. Open each live page and use **Check a reader question**. Follow the citation and carry out the instructions.
5. **Recovery owner** — With the original publisher, choose **Restore previous site**. This affects the entire reader. Verify the earlier answer and Markdown after restart. The merged files remain in GitHub. Submit a corrected review including every reverted page, publish it and repeat the citation check.

If a request times out, reopen **History** before retrying. If the working draft has changed, use **Check recovery**. Stop on a mismatched destination, missing independent approval, unexpected branch change or unverified restoration. Keep the previous healthy generation and contact the recovery owner. See [release operations](STUDIO_REVIEW.md#release-operator).

Record the review link, verified page and citation, restoration result, second correction and any step that needed maintainer intervention. Repeat setup with the production repository and its own secrets only after the team accepts the staging results.
