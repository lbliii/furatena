# Submit Studio changes for review

New team? Start with the [first reviewed release](STUDIO_ONBOARDING.md) for setup, read-only checks and the staging handoff.

A trusted Studio writer can send **one saved Markdown page** to a draft GitHub pull request. The reviewer gets the commit and a protected preview. Connect a [full-site preview host](#host-full-site-reviewer-previews) to review public changes in context. A release operator can verify the merged file before selecting a deployment. Submitting, merging and deploying are separate actions.

## Publish from Studio

For a private GitHub repository and a managed public reader, **Pages → Releases** handles one to twenty Markdown pages. The publisher needs publish and review access. First complete the [one-time setup](#connect-a-managed-reader). Leave delivery disabled to keep your current deployment process.

1. **Preview.** Choose the correction and any linked pages. Select **Review changes → Preview site** to navigate the proposed site in Studio. Resolve blocking issues and inspect the complete files. Choose **Continue → Send for review**.
2. **Review.** Send the protected link and password separately. With [full-site previews](#host-full-site-reviewer-previews), check the banner against GitHub and follow links through the proposed site. The default link shows the submitted pages. Mark the draft ready on GitHub. A designated reviewer checks the diff and approves that head. A changed head needs a new approval. Merge on GitHub with a merge commit or squash. The live reader still serves the previous version.
3. **Publish.** In **History**, expand the review and choose **Check status**. At **Ready to publish**, choose **Publish to site**, check the domain and pages, then confirm. Studio rechecks GitHub and requests the exact merged commit. The reader freezes it in isolation and selects a complete generation. If the connection drops, check status before retrying.
4. **Verify.** Choose **Check again** to verify the published revision. Wait for **Your changes are live** and open the pages. Expand **Check a reader question** and enter a public question. Studio sends the text to browser search and the public agent endpoint. Search URLs may appear in server logs. Check the returned passage and open the citation. Run the instructions yourself before resolving the question. Studio does not execute commands or mark the inbox resolved.
5. **Recover.** If needed, choose **Restore previous site** and confirm. This restores the entire prior generation. It leaves GitHub, local files and drafts intact. Choose **Check again** to verify recovery. Studio checks the prior generation, readiness and recorded article, Markdown and search fingerprints. If you already changed a draft, open the original review in **History → Check recovery**. Recovery works without contacting GitHub. Access to the selected pages and the original Studio identity are still required.

Keep the same Studio identity and private state for subsequent releases. Check status after each deployment before starting another. The next submission uses the selected Git commit as its base. Studio leaves the local checkout untouched, so save or reconcile private drafts before making further edits. After recovery include **every page from the reverted release** in the next corrected review. Automatic startup refresh stays off. If another publisher advances the branch, the recovery pair changes, or the seven-day history expires, reconcile the checkout and deployment with an operator. Never reapply an old confirmation.

## Connect a managed reader

Use a dedicated private documentation repository. All of its contents and history must be suitable for storage on the reader host. Only public documentation is in scope for this workflow. Run Studio separately behind trusted authentication. Use one publisher identity per checkout and keep the reviewer accounts separate from all Studio writers and the integration identity.

| Where | Required configuration |
| --- | --- |
| GitHub | Enable automatic deletion of merged branches. On the target branch require a pull request, at least one approval, dismissal of stale reviews and enforcement for administrators. Remove review bypasses. Studio checks the [branch protection endpoint](https://docs.github.com/en/rest/branches/branch-protection#get-branch-protection). Rulesets alone do not supply this response. |
| Reader | Use the [managed reader setup](RAILWAY.md#service-shape), the standard docs layout and one serving process with `FURA_SERVER_WORKERS=1`. Select the same protected branch and an initial known-good commit matching the Studio checkout. Set `FURA_CONTENT_REPOSITORY=https://github.com/OWNER/REPO.git`, `FURA_CONTENT_REF` and `FURA_CONTENT_SUBDIRECTORY`. Give `FURA_CONTENT_GITHUB_TOKEN` read-only Contents access to this repository. Set `FURA_CONTENT_REFRESH_ON_START=0`, `FURA_CONTENT_RESTART_AFTER_PROMOTION=1` and `FURA_READER_MCP=1`. |
| Studio | Use the [GitHub transport](#choose-the-review-transport) with `FURA_STUDIO_REVIEW_LIVE_ORIGIN` set to the canonical HTTPS domain. Also grant the Studio GitHub integration Administration **read** access for branch policy. Set `FURA_STUDIO_REVIEWER_IDS` to comma-separated numeric GitHub user IDs of trusted reviewers. Studio excludes bots and the pull request author. Operators must keep the reviewer list disjoint from writers because a Studio identity is separate from a GitHub login. |
| Secret stores | Set a dedicated random bearer of at least 32 printable ASCII characters without spaces as `FURA_CONTENT_REFRESH_TOKEN` on the reader and `FURA_STUDIO_DELIVERY_TOKEN` on Studio. Keep it distinct from the signing secret and both GitHub credentials. Keep these settings out of the repository, browser and preview. |

The managed reader must already serve a healthy generation before first publication. Studio checks the latest merge against the approved Git tree and expected parent. The previous site stays available if staging fails. The managed reader finishes existing requests on their original revision while new requests use the replacement. Check the running revision before confirming publication. A failed verification leaves recovery available. The reader enforces both the selected and backup generation names under its rollback lock. A stale or repeated request cannot swap them back.

The [offline rehearsal](../tests/test_studio_delivery.py) uses Git objects and the real application routes with simulated GitHub and HTTPS connections. Before rollout, use a clean staging account and a real reviewer to exercise preview, publication, two corrections, recovery and a failed or expired approval on your domain.

## Host full-site reviewer previews

Use a dedicated HTTPS origin for one trusted private documentation repository. The host runs the same Furatena version and public documentation layout as the reader. It checks out the exact reviewed commit from GitHub, freezes the catalog in its own workspace and serves the public edition with a preview banner. Unchanged pages, links, assets, search and Markdown work together. Unsaved edits, other local files and private pages stay out. Reviewers do not need network access to Studio.

### Connect the host

1. Deploy a separate service from a trusted Furatena build with Git installed. Use the existing runtime image with the start command `python -m furatena.catalog.studio_preview`. The default bind address is `127.0.0.1:8080`. Set `HOST=0.0.0.0` and the provider's `PORT` behind an HTTPS proxy. Preserve Host and Authorization, redirect HTTP at the edge, disable shared caching and keep credentials out of logs. Use a fresh hostname without shared cookies, an existing service worker or other applications.
2. Set the following values in the deployment environment. Provision random secrets through your secret store.

| Service | Settings |
| --- | --- |
| Studio and preview | Set `FURA_STUDIO_PREVIEW_ORIGIN` to the preview HTTPS origin without a path. Share a dedicated `FURA_STUDIO_PREVIEW_SECRET` with at least 32 random printable ASCII characters and no spaces. Keep it separate from session, review signing, delivery and GitHub secrets. |
| Preview only | Set `FURA_BASE_URL` to that same preview origin. Match the reader's `FURA_CONTENT_REPOSITORY`, `FURA_CONTENT_REF` and `FURA_CONTENT_SUBDIRECTORY`. Give `FURA_CONTENT_GITHUB_TOKEN` read access to repository metadata, Contents and Pull requests for this repository only. Use an independent `FURA_SESSION_SECRET`. |
| Preview storage | Give the unprivileged process its own writable absolute paths for `FURA_CONTENT_STATE_ROOT`, `FURA_RUNTIME_STATE_ROOT` and `FURA_OUTPUT_ROOT`. Keep these away from the author and reader volumes. Use ephemeral disk and allow room for three cached checkouts with frozen catalogs and a new build. |

Keep Studio write credentials, delivery and refresh tokens, team databases and `FURA_PR_PREVIEW` unset on the preview host. Only use a trusted base repository and trusted publishers. The application renders the repository's configuration and themes. Never run the service from a review branch. Use separate hosts for unrelated sites. This pilot uses one worker, with a GitHub pull request check for each authenticated request including assets. Budget for GitHub rate limits. The first visit also waits for a checkout and freeze. Only the two process probes are public. A successful `/readyz` confirms the host is running. Check the actual protected link to verify a build.

### Review and revoke access

In **Pages → Releases**, choose **Preview full site** and send its link separately from the password in **Share preview access**. Open the link in a fresh browser profile for each review. Sign in as `preview`. Browsers can reuse Basic credentials across tabs on the same origin. Compare the banner with the exact GitHub head before approving. Follow a link to an unchanged page, search for the change and inspect its Markdown. Automation can send the password as a Bearer token. The protected `/preview-manifest.json` identifies the review, origin and head under `furatena.studio-preview.v1`.

Missing or mismatched credentials return 401 without contacting GitHub. A changed head or closed review returns 404. If verification or the build fails, the host returns 503 and withholds cached content. Reopening the same review at the same head can reactivate its password. To invalidate every password, rotate the shared preview secret on both services and restart them. To disable hosting, stop the preview service and remove both preview settings from Studio. The existing page preview remains available when hosting is disabled.

The editor's **Protected preview** also uses the host for public pages. A single draft or restricted file keeps the page-only preview on the trusted author host. For a proposed publication of a draft, submit it through **Releases**.

### Live rehearsal on December 27, 2026

A synthetic private GitHub repository used two distinct accounts under automation. The author submitted through Studio and the reviewer approved through GitHub's API. The reader and preview ran locally behind separate temporary public Cloudflare HTTPS domains. Production traffic and customer data were excluded.

| Check | Observed result |
| --- | --- |
| Preview | Anonymous requests were denied. Chromium followed the reviewed page to an unchanged page at desktop and phone widths. The protected manifest matched the review head. Search and Markdown contained the proposed change while the reader still served the previous version. |
| Approval | Editing an approved change expired the password. GitHub dismissed the stale approval and blocked merging until the second account approved the new head. Merge revoked preview access. |
| Delivery | Studio published an initial correction and a two-page update. The reader restarted on the approved commit. Browser search and the public agent agreed on the correction and citation. |
| Recovery | Restoring the previous generation brought back the earlier text and removed the new page. The next review included both pages. Retrying submission reused the open review. Chromium reopened it from History, published the corrected release and followed the live answer citation. |
| Containment | The public reader denied anonymous refresh and rollback requests. The temporary endpoints were stopped, the reviewer access removed and the private repository archived. |

The rehearsal used existing operator logins, automated approvals and temporary domains. It did not measure independent human usability, a fresh customer installation or long-term hosting. The [preview regression](../tests/test_studio_preview.py) and [delivery regression](../tests/test_studio_delivery.py) cover the repeatable offline checks.

## Review a release on GitHub

On a private GitHub repository, a publisher with review permission can send **2–20 Markdown pages** in one draft PR. Configure the GitHub transport below and leave the public path unset. Keep the author checkout pinned through verification. Use a separate checkout for deployment.

1. In **Pages → Releases**, include linked drafts, pending edits and any saved pages whose order or redirects changed. Review every file. **Saved** includes the entire current file, even where the impact view shows no local edits. Only selected Markdown files and an optional generated changelog fragment enter the Git tree. A move that needs to delete an old file, separate menu configuration or new media needs a separate Git workflow.
2. Select **Review changes** and **Preview site** to test the proposed group. Choose **Continue**. Check the page titles and who can see the files before choosing **Send for review**. GitHub readers can see the complete proposed files, including comments and metadata. Local drafts and files stay untouched. **More options → Apply locally instead** uses the existing source and rollback workflow for pending changes.
3. Give reviewers the **Preview full site** or **Protected preview** link and password separately. Review the diff on GitHub, mark it ready and require independent approval. Resubmit the same set to update the draft. A new commit replaces preview access and requires fresh feedback. Changing membership starts a separate review.
4. Merge on GitHub and deploy through your existing release process. From **Releases → History**, expand the review and choose **Check status**. Recheck before refreshing the author checkout or discarding private copies. Studio keeps selection fingerprints for seven days, scoped to the same owner. Changed inputs require a new review.
5. When **Your changes are live** appears, open each page directly from its title. **Release details** includes the addresses, GitHub link and **Check again**. Select **Done** to return to Pages.

Verification requires approval on the PR head before merge, an exact match for each merged file, and one ready live revision throughout the check. Studio compares each article, sidebar link, negotiated Markdown, agent Markdown download, search entry and declared old addresses. Missing or conflicting evidence leaves the group unverified. The standard docs layout and inline sidebar are required. Probes allow 30 seconds total, 8 MB for the site-wide search index and 2 MB for each other response. No credentials are sent to the live site and redirects are inspected without following them.

For a bad deployment, use **Restore previous site** on a connected managed reader or contact the release operator. Studio's local rollback affects source files only.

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

GitHub branch rules must require an independent reviewer and invalidate stale approvals on new commits. Keep the integration identity out of bypass lists. Review-only mode relies on GitHub to enforce these settings. Managed publishing checks them again. Studio never approves or merges for a writer. It uses [Git trees](https://docs.github.com/en/rest/git/trees), [commits](https://docs.github.com/en/rest/git/commits), [non-forced reference updates](https://docs.github.com/en/rest/git/refs) and [pull requests](https://docs.github.com/en/rest/pulls/pulls). It never pushes the local working tree. The operator owns the choice of checkout and base commit.

## Writer and reviewer

1. Open **Review** in Studio. For a changed draft, **Update file and submit for review** writes the file and submits that exact revision. If validation or the revision check fails, submission stops. A failed remote submission leaves the file update in place. For an unchanged file, **Submit for review** sends the current revision. Autosave alone keeps your draft on the author server. Studio checks the contributor’s review capability and reads the path from the catalog.
2. Follow the link to the draft PR. Review the diff for unexpected metadata or private notes. Use **Share preview access** to send the protected link and password separately. Keep credentials out of GitHub comments and logs. Page-only previews require access to the trusted Studio host.
3. Open **Protected preview** with username `preview` and the supplied password. A configured [preview host](#host-full-site-reviewer-previews) shows the full site for a public page. Otherwise, check the saved body and revision in the single-page preview.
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

Use the repository’s approved deployment process. A site configured for [managed public Git content](LIVE_OPERATIONS.md) can request the exact verified merge commit. For private source, configure the separate reader credential above or use the team's authorized build pipeline.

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
