# Studio submit for review

A trusted Studio writer can submit one saved page for review before anyone approves a publication plan. For isolated customer drafts and durable approvals, see [team workspaces](TEAM_WORKSPACES.md). The Studio submission keeps a review-only record for one configured repository. It does not merge, publish, or contact GitHub or Railway.

Set both of these to show **Submit for review** in Studio:

- `FURA_STUDIO_REVIEW_REPOSITORY` as `owner/name`
- `FURA_STUDIO_REVIEW_BASE` as the base branch, such as `main`

Leave `FURA_STUDIO_REVIEW_TRANSPORT` unset or set it to `memory`. The local transport assigns a pull number in this process and reuses that number when the same page is submitted again. Unset `FURA_STUDIO_REVIEW_TOKEN`. This pilot does not read a GitHub token and does not deploy a preview to Railway.

A contributor, publisher, or admin can submit a saved revision. A reader cannot. Studio disables **Submit for review** while you have unsaved changes. Save the page or undo your edits to enable the button. Browsers that support a leave-page prompt also warn before leaving an unsaved draft. When metadata changes require a full reload, Studio keeps an unsaved draft open and shows a warning. If a live update replaces the saved revision, copy your edits before reloading and reconcile them with the new source.

Without JavaScript, the button submits the last saved revision and opens the receipt in a new tab. Save first to include your changes. The original tab keeps your unsaved text.

`POST /docs/_author/studio/review` returns the local pull number, the source revision, and a protected preview URL. Retrying the same revision returns the same pull number and the same preview token. A later saved edit updates that same open review, rotates the preview token, and marks the previous revision's preview invalid. Closing a review makes the next submission allocate a new number.

`GET /docs/_review/{pull_number}/{revision_hex}` serves the rendered page for the current head only. Send the preview token as `Authorization: Bearer` or as Basic username `preview`. The token is not accepted in the query string. Share it outside the review. A missing or wrong token is rejected with no page body. A superseded revision responds that it is no longer current and does not include the old page. Responses are `private, no-store` and `noindex`.

GitHub review is required before merge. The writer cannot approve their own revision. An approval of a previous revision cannot authorize the current edit. A current approval from a different reviewer opens the merge gate and still does not publish the catalog or merge a pull request.

These diagnostics name the Studio review surface:

- `fura.studio_review.rejected` means the submission or approval was refused. Save the page, submit that revision to the configured repository, or ask a different reviewer to approve the current preview.
- `fura.studio_review.preview` means the saved page could not be rendered. Correct the source and submit the new revision.

The live GitHub pull request, required reviews on the remote branch, Railway preview environments, and publication after merge are later pilot work.

## Concurrent source saves

Run local author processes under the same account on a POSIX filesystem supporting
directory locks, hard links and atomic rename. Furatena serializes saves in each
directory, compares the saved revision, then stages and syncs a complete file.
If another writer wins, keep your draft, reload the current source and reconcile
before retrying. If a sync fails, reread the revision before retrying because a
rename can succeed before the directory sync fails.

Replace preserves ordinary permission bits and creates a new inode. Use ordinary
source files without hard-link aliases or custom metadata. External editors bypass
the advisory lock. Use a shared transactional store for independent replicas.
Source persistence does not extend the lifetime of the local review transport.
