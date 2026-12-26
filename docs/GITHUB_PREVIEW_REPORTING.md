# GitHub preview conformance reporting

Furatena reports one lifecycle check and one marker-addressable pull-request
comment per preview head SHA. Provider automation sends the portable state
(`queued`, `building`, `ready`, `failed`, `removed`, or `skipped`); the reporter owns GitHub
presentation and cross-surface verification. `skipped` is a neutral check: Railway did not
create a pull-request environment, and that result does not block the pull request.

The workflow in `.github/workflows/preview-report.yml` accepts trusted
`repository_dispatch` callbacks with event type `furatena-preview`, and also has
a manual dispatch for recovery. Where repository policy permits the trusted
event, a ready, same-repository PR from a human author publishes `queued` when
its changed paths affect the preview or a maintainer adds the `preview` label.
Closing the PR or converting it to draft publishes `removed`. Railway
configuration requires successful fast validation for the current head SHA.
The reporter runs trusted default-branch code. [CI routing](CI.md#branch-gates-and-artifacts)
It grants `checks: write` for the lifecycle check and `pull-requests: write`
for the marker comment; repository contents remain read-only.

For a ready callback, provide the PR number, full current head SHA, preview
origin, and optional provider diagnostics URL. Generic provider callbacks may
use the sealed Actions secret `FURA_PREVIEW_AUTH_TOKEN`. Furatena's Railway
controller instead generates a fresh per-head token in the trusted job and
stores it directly as a sealed variable in that PR environment. In both paths,
the token is sent only to the protected preview and never appears in the check,
comment, JSON output, or logs.

The Railway controller uses the repository Actions secret
`RAILWAY_API_TOKEN`, revalidates the current internal non-bot PR through the
GitHub API, and follows the deployment started by applying commit-bound
identity. It [requests a rebuild](RAILWAY_PR_PREVIEWS.md#per-pr-identity-and-secret)
only if no deployment appears. Railway metadata and the protected manifest
must both report the requested commit before the preview is ready. Manual recovery
sets `configure_railway=true`; synchronize events cancel older runs so they
cannot bless a superseded URL.

Before success, `scripts/preview_report.py` verifies:

- the requested preview origin, manifest response, redirects, and every
  advertised surface retain one exact HTTPS origin before a credential is sent;
- `/readyz` returns ready;
- `/preview-manifest.json` reports the current PR head and matching artifact SHA;
- HTML and `Accept: text/markdown` representations;
- the `.md` alias and `llms.txt`;
- catalog, catalog query, search, and metadata JSON surfaces.

The PR comment leads with review links, immutable build/freeze identity, and
concise results. Provider IDs stay in an expandable diagnostic block. Updates
reuse the `<!-- furatena-preview -->` marker and a stable check `external_id`, so
pushes and retries do not create comment spam. A newer head gets a new check;
the comment is replaced and never continues presenting an old URL as current.

Example provider callback:

```json
{
  "event_type": "furatena-preview",
  "client_payload": {
    "pr_number": 123,
    "state": "ready",
    "expected_sha": "0123456789abcdef0123456789abcdef01234567",
    "preview_url": "https://preview.example.test",
    "details_url": "https://provider.example.test/deployments/abc"
  }
}
```

On failure, send `state=failed`; the comment remains the single remediation
location. On teardown, send `state=removed` (the close event is a fallback),
which removes active review links from the comment and completes the check
neutrally.

## When the reporter fails before any job starts

If the run summary says GitHub restricted `pull_request_target`, a repository
administrator can enable automatic reporting under **Settings → Actions →
Policies**. Target the exact workflow path `.github/workflows/preview-report.yml`
and activate an event policy allowing `pull_request_target`,
`repository_dispatch`, and `workflow_dispatch`. Keep the workflow's default-branch
checkouts and existing token permissions. [GitHub's event policy guide](https://docs.github.com/en/actions/reference/security/securely-using-pull_request_target#default-policy-for-pull_request_target)

Verify the next PR close or conversion to draft. The `pull_request_target` run
should complete the scope and report jobs, skip the Railway job, and update
the PR's marker comment and head check to `removed` (neutral).
