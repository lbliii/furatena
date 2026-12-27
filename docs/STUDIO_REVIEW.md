# Submit Studio changes for review

A trusted Studio writer can send **one saved Markdown page** to a draft GitHub pull request. The reviewer gets the commit and a protected preview of the saved page. A release operator can verify the merged file before selecting a deployment. Submitting, merging and deploying are separate actions.

## Review a release on GitHub

On a private GitHub repository, a publisher with review permission can send **2–20 Markdown pages** in one draft PR. Configure the GitHub transport below and leave the public path unset. Keep the author checkout pinned through verification. Use a separate checkout for deployment.

1. In **Pages → Releases**, include linked drafts, pending edits and any saved pages whose order or redirects changed. Review every file. **Saved** includes the entire current file, even where the impact view shows no local edits. Only selected Markdown files and an optional generated changelog fragment enter the Git tree. A move that needs to delete an old file, separate menu configuration or new media needs a separate Git workflow.
2. Select **Review changes** and **Preview site** to test the proposed group. Choose **Continue**. Check the page titles and who can see the files before choosing **Send for review**. GitHub readers can see the complete proposed files, including comments and metadata. Local drafts and files stay untouched. **More options → Apply locally instead** uses the existing source and rollback workflow for pending changes.
3. Give reviewers the **Protected preview** link and password separately. The preview shows each submitted page. Review the diff on GitHub, mark it ready and require independent approval. Resubmit the same set to update the draft. A new commit replaces preview access and requires fresh feedback. Changing membership starts a separate review.
4. Merge on GitHub and deploy through your existing release process. From **Releases → History**, expand the review and choose **Check status**. Recheck before refreshing the author checkout or discarding private copies. Studio keeps selection fingerprints for seven days, scoped to the same owner. Changed inputs require a new review.
5. When **Your changes are live** appears, open each page directly from its title. **Release details** includes the addresses, GitHub link and **Check again**. Select **Done** to return to Pages.

Verification requires approval on the PR head before merge, an exact match for each merged file, and one ready live revision throughout the check. Studio compares each article, sidebar link, negotiated Markdown, agent Markdown download, search entry and declared old addresses. Missing or conflicting evidence leaves the group unverified. The standard docs layout and inline sidebar are required. Probes allow 30 seconds total, 8 MB for the site-wide search index and 2 MB for each other response. No credentials are sent to the live site and redirects are inspected without following them.

For a bad deployment, restore the previous generation through the release operator. Studio's local rollback affects source files only.

## Get feedback before applying a file

Select a phrase in Studio and choose **Comments**, or open **Review → Comments**. On existing pages, **Copy review link** shares a fixed snapshot of the whole draft, including its Markdown metadata and changes outside the current section. Add a comment first to include a question in the snapshot. Only editors who already have access to the page can open the link. The snapshot stays separate from private autosaves. Sharing, commenting and approving leave the source, GitHub and published site untouched.

Use **Snapshot Markdown** to inspect the exact text, including metadata. Select a unique phrase in the preview to suggest a replacement. Use **Refresh comments** to see new feedback. The owner can resolve a comment, dismiss a suggestion, or accept it into the private draft. When the draft has changed, use **Compare with draft**, select the intended text and confirm the replacement. A different publisher identity can approve the exact snapshot once comments are resolved. New comments clear that decision. Accepted suggestions need a new snapshot. A local server sharing a single author identity cannot provide independent approval.

The author server stores one review per owner and page in private state for seven days. Verified gateway identities can reopen their own reviews across sessions. Local ownership is browser-session specific. **Share new snapshot** replaces the link and comments after confirmation. The owner can revoke access sooner. Access is checked again on every request, and a changed source file invalidates the old review. Studio approval is advisory and cannot satisfy a GitHub approval or authorize deployment.

## Choose the review transport

Unset the review settings to hide the controls. For an in-process rehearsal set `FURA_STUDIO_REVIEW_REPOSITORY` and `FURA_STUDIO_REVIEW_BASE` only. Studio allocates local review numbers, keeps submissions in memory and never contacts GitHub. Its test approval gate rejects the writer and stale approvals. Local reviews disappear on restart.

For GitHub, use a trusted author instance and a checkout of the repository at the exact base revision. Keep this instance behind the author access boundary. A local author process can default to an administrator. Do not expose a development server on the public internet. Use a dedicated identity scoped to the configured repository. Inject both secrets through the server’s secret store, outside the repository.

| Setting | GitHub pilot |
| --- | --- |
| `FURA_STUDIO_REVIEW_TRANSPORT` | `github` |
| `FURA_STUDIO_REVIEW_REPOSITORY` | One exact `owner/name` on GitHub.com |
| `FURA_STUDIO_REVIEW_BASE` | Protected target branch, for example `main` |
| `FURA_STUDIO_REVIEW_BASE_SHA` | Full 40-character commit of the clean base checkout before editing |
| `FURA_STUDIO_REVIEW_PREFIX` | One repository-relative content directory, for example `content/guides` |
| `FURA_STUDIO_REVIEW_TOKEN` | Server credential with repository metadata read access, contents and pull requests read/write |
| `FURA_STUDIO_REVIEW_SECRET` | Independent random signing secret of at least 32 bytes. Keep it stable across restarts and workers. |
| `FURA_STUDIO_REVIEW_CHANGELOG` | Optional. Set to `towncrier` for a generated `changelog.d/NUMBER.changed.md` alongside the page. |
| `FURA_STUDIO_REVIEW_LIVE_ORIGIN` | Optional trusted HTTPS origin of the deployed Furatena site, such as `https://docs.example.com`. Use the canonical host without credentials, a path, a query or a fragment. |
| `FURA_STUDIO_REVIEW_PUBLIC_PATH` | Leave unset for private repositories. For a public rehearsal, specify one exact approved Markdown path under the prefix. |

**A draft PR on a public repository is public immediately.** This includes the branch, commit history, raw front matter and comments inside the source. The protected preview cannot hide the GitHub copy. Use a public path only for content already approved for public distribution. The saved source must explicitly set `visibility: public` and `draft: false`. Restricted metadata, a nonpublic catalog page or an unexpected repository visibility blocks submission. For a private repository, every person and integration with repository access must be cleared for the drafts under the prefix.

GitHub branch rules must require an independent reviewer and invalidate stale approvals on new commits. Keep the integration identity out of bypass lists. The adapter does not verify these settings, approve changes or merge on behalf of a writer. It uses [Git trees](https://docs.github.com/en/rest/git/trees), [commits](https://docs.github.com/en/rest/git/commits), [non-forced reference updates](https://docs.github.com/en/rest/git/refs) and [pull requests](https://docs.github.com/en/rest/pulls/pulls). It never pushes the local working tree. The operator owns the choice of checkout and base commit.

## Writer and reviewer

1. Open **Review** in Studio. For a changed draft, **Update file and submit for review** writes the file and submits that exact revision. If validation or the revision check fails, submission stops. A failed remote submission leaves the file update in place. For an unchanged file, **Submit for review** sends the current revision. Autosave alone keeps your draft on the author server. Studio checks the contributor’s review capability and reads the path from the catalog.
2. Follow the link to the draft PR. Review the diff for unexpected metadata or private notes. Use **Share preview access** to send the protected link and password separately. Keep credentials out of GitHub comments and logs. The reviewer needs network access to the trusted Studio host.
3. Open **Protected preview** with username `preview` and the supplied password. The page shows the saved body and revision. The preview is a single page. A [full-site PR environment](GOVERNED_PR_PREVIEWS.md) requires its own controller and credentials.
4. For a correction, apply changes and submit again. Studio updates the same open PR. An unchanged retry reuses its commit. A new commit retires the previous preview password. Opening or reading a preview does not approve the change.
5. Mark the PR ready and request an independent review on GitHub. After approval and the required checks, merge there. **Check review status** opens a read-only report for the saved revision without replacing unsaved edits. A merged result verifies the file at GitHub’s merge commit. Only **Your changes are live** confirms that Studio also checked the deployed page.

### Check feedback on the saved revision

Choose **Check review status** to see what to do next. For a draft, check the preview and mark the pull request ready on GitHub. For a ready PR, Studio checks [submitted GitHub reviews](https://docs.github.com/en/rest/pulls/reviews#list-reviews-for-a-pull-request) against the exact commit. If feedback belongs to an earlier revision, ask for another review. After a request for changes, read the comments on GitHub, edit the original Studio tab, apply changes and submit again.

Studio shows the latest decision per reviewer on this commit. A request for changes takes precedence over another reviewer’s approval. Comments, bots and the PR author do not count as approvals. Studio keeps review text and reviewer names out of the report. If the lookup fails or returns a full page of 100 reviews, check GitHub directly because the list may be incomplete.

An approval means GitHub recorded feedback. Only GitHub can confirm reviewer eligibility, branch rules and required checks. Studio cannot establish that a GitHub account and a Studio writer belong to different people.

### Verify a deployed correction

After the release, choose **Check review status** again in the original Studio tab. Under **Your changes are live**, select the page title to check the correction as a reader. Expand **Release details** for the commit and GitHub link. The report describes the moment you checked. Check again after another release or rollback.

With a live origin configured, Studio looks for a submitted approval on the exact PR head at or before merge. A change request on that head, incomplete evidence or a missing approval leaves the deployment unverified. Studio only contacts the live site for public catalog pages whose saved source explicitly declares `visibility: public` and `draft: false`. It sends anonymous GET requests to the configured origin without following redirects. No draft text, review token, GitHub credential or browser cookie goes with them.

The check requires a ready Furatena server with matching content identity in `/meta.json` before and after reading the page. Managed content must have an active, running generation. An embedded Railway build needs matching build and deployment commits. Studio compares the rendered article and the negotiated Markdown on the same page URL with the saved page's catalog output. The pilot supports the standard docs article layout and canonical root-relative paths. Other layouts, static-only sites, unavailable evidence and responses over 2 MB require manual verification.

If another revision is serving, ask the release operator which release is active. If the page differs, compare both responses before deciding whether to [roll back](#release-operator). A rollback hold keeps the prior generation selected. Studio never triggers a deployment, clears a hold or grants approval.

### Repositories that require release notes

The optional Towncrier setting adds a short note based on the document filename. GitHub assigns the number only after opening the draft, so the first submit makes a second commit. Wait for the final head before reviewing checks. Further page edits retain the note. Studio refuses to overwrite a pre-existing fragment. To write a more specific release note, finish Studio edits first, then have the maintainer take over the branch. That independent edit ends automatic Studio updates and expires the protected page preview.

### New pages and navigation

When the catalog excludes unlisted pages, Studio warns if a public page is missing from the local navigation tree. A writer can still submit the draft. Studio never edits site configuration. In this repository, each docs page needs exactly one journey in `app/docs.yaml`. Check for a section that already covers the page before adding a specific entry.

Finish the page and review its protected preview first. A maintainer can then add the navigation entry on the draft branch and run `uv run pytest tests/test_docs_journeys.py`. This handoff retires Studio preview credentials and stops Studio updates and status verification. Review the final diff on GitHub, request approval on that head and verify the merged page through the release pipeline.

### Failure recovery

- A lost response can leave a branch or PR on GitHub. Retry the same saved revision. The adapter checks the managed branch, commit metadata and PR before making a change. If a PR still shows the previous commit after a branch update, Studio briefly retries reads.
- A changed base stops new page edits. A retry can complete a missing generated fragment on an existing, authenticated draft with identical source after the base advances. A foreign branch edit, mismatched signature or wrong file blocks updates. Keep the local draft, reconcile with the repository owner and refresh the checkout and pin together. Do not force-push. A closed review with a retained head needs branch retirement before a new submission.
- The signing secret authenticates managed commits and preview access. Replacing it invalidates earlier preview credentials and prevents updates based on old signatures. Resolve outstanding reviews before rotation when possible.
- Preview reads require the matching open PR head, file revision and valid signed token. Closing or merging the PR ends access. Invalid credentials never trigger GitHub reads. A provider failure suppresses the preview.

## Release operator

Use the repository’s approved deployment process. A site configured for [managed public Git content](LIVE_OPERATIONS.md) can request the exact verified merge commit. The managed public fetcher cannot fetch a private draft repository with the Studio credential. For private source, publish through the team's separately authorized build pipeline.

On a configured managed content service, check the active commit before refresh. Use `none` only for the first activation. Reuse the same operation key for a retry of the same request.

```sh
fura content status
fura content refresh --expected-active-commit "$ACTIVE" --requested-commit "$MERGED" --idempotency-key "$OPERATION"
fura content status
```

Wait for the serving process to load the selected generation. Verify the running revision, reader page, search result and agent text. If the selected build fails those checks, an authorized operator can return to the previous verified generation.

```sh
fura content rollback --reason "The deployed instructions failed the reader and agent check"
fura content status
```

Verify the restored revision and the same reader and agent surfaces. Keep the rollback hold until the correction is reviewed. See the [publication workflow service](PUBLICATION_WORKFLOW_SERVICE.md) for plan-bound approvals and artifact promotion. This review transport does not grant those capabilities.

## HTTP contract

`POST /docs/_author/studio/review` accepts the existing CSRF-protected Studio form with slug and source revision. GitHub writes require `review_action=submit`. The status form uses `review_action=status`. Missing or unrecognized actions in GitHub mode only inspect. The local transport retains its original form behavior.

`GET /docs/_review/{pull_number}/{revision_hex}` accepts the preview credential through Bearer authentication or Basic username `preview`. Tokens are excluded from URLs. Review receipts and current preview bodies use private, no-store caching. The preview also excludes indexing. The preview token is separate from the server credential.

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
