# Railway pull-request previews

Furatena uses Railway PR Environments as the ephemeral provider behind the
provider-neutral preview contract. Each eligible pull request receives a unique
environment and Railway domain. The runtime serves a protected
`/preview-manifest.json` that binds those provider IDs and URLs to the reviewed
head SHA, frozen catalog fingerprint, and readiness result.

## One-time project configuration

In GitHub, check the Railway GitHub App installation for the repository owner.
Keep any existing repository selections and include the repository that hosts
the pull requests. In Railway, open the project canvas, choose **Add** →
**GitHub Repository**, refresh the list and search for the exact repository.
Exit the picker without creating a service. A working public deployment alone
does not establish that Railway receives GitHub events.

Configure the Railway project with:

- PR environments enabled (`prDeploys=true`);
- `production` selected explicitly as the base environment;
- bot PR environments disabled (`botPrEnvironments=false`);
- focused PR environments disabled (`focusedPrEnvironments=false`); and
- a Railway-provided domain on the base service so ephemeral domains are
  provisioned automatically.

Railway can start a PR deployment before GitHub finishes validation. The
`[environments.pr.deploy]` start command in `railway.toml` forces
`FURA_PR_PREVIEW=1` from the first boot. The reader refuses to start until
the controller supplies the PR identity and sealed token. An initial deployment
can fail while the preview check is queued. Wait for the trusted workflow to
redeploy the reviewed revision and report it ready. If validation fails, fix
the failing check before retrying. Keep the PR override in place, including
when customizing the production start command.

Ephemeral deployments also use zero overlap and draining time. Production
keeps its normal start command and deployment timing.

Create a Railway workspace API token with access to this project, then add it
to the GitHub repository as the Actions secret `RAILWAY_API_TOKEN`. Create and
store that credential directly in the Railway and GitHub settings UIs; never
paste it into an issue, pull request, shell history, or workflow input. The
workflow pins Railway CLI `5.30.4` and uses the token only from the trusted
default-branch job.

## Per-PR identity and secret

Railway does not copy sealed variables into PR environments. On every eligible
internal, non-bot PR head, `.github/workflows/preview-report.yml` runs trusted
default-branch code that generates a fresh `FURA_PREVIEW_AUTH_TOKEN`, applies
it as a sealed Railway variable, and atomically applies these non-secret
identity variables in the same change:

```text
FURA_PR_PREVIEW=1
FURA_PREVIEW_PR_NUMBER=<number>
FURA_PREVIEW_SHA=<full immutable head SHA>
FURA_PREVIEW_REVIEW_URL=https://github.com/lbliii/furatena/pull/<number>
```

The Docker build records `FURA_BUILD_GIT_SHA`. Startup fails closed unless it
matches `FURA_PREVIEW_SHA`, and all surfaces except `/healthz` and `/readyz`
require the per-preview Basic/Bearer token. The generated token remains only in
the controller process and sealed Railway configuration: it is never placed in
a command argument, repository output, log, manifest, or PR comment. Automated
conformance uses it before the job exits. Distribution of an interactive human
review credential is a separate, out-of-band operator action.

The controller re-reads the GitHub pull request before touching Railway. It
rejects forks, bots, drafts and superseded SHAs. It waits for the matching
Railway PR environment by explicit project ID and its deterministic
`<repo>-pr-<number>` name. If a deployment for the same commit is still in
progress, the controller lets it finish first. Cancelling that deployment can
overwrite the new preview’s successful GitHub status. The controller ignores
all deployments observed before the edit when deciding whether to report ready.

After `railway environment edit`, the controller follows the new deployment.
If none appears within 20 seconds, it requests one source rebuild. A failed
build remains a failure. The controller verifies the PR is still eligible at
the reviewed commit before each write. Both waits share the existing timeout.
It never relies on mutable local Railway linking.

### Missing environments

An eligible PR by this repository's owner or an explicit manual configuration
request requires a provider environment. A timeout fails the preview check.
Other authors still get a neutral skip when no environment appears because
Railway limits automatic previews to eligible GitHub accounts.

Check GitHub App access, the author's linked GitHub account and workspace
membership, and the project's environment settings. See
[Railway's GitHub connection troubleshooting](https://docs.railway.com/deployments/github-autodeploys).
After restoring access, open a fresh eligible PR or reopen a test PR.
The preview label and manual controller retry can configure an existing
environment. Neither creates a missing one.

A Railway success is reported as ready only when its provider
metadata and protected manifest both match the current 40-character PR head
SHA. New synchronize events cancel older controller runs.

## Lifecycle mapping

| Railway state | Furatena state | Required evidence |
| --- | --- | --- |
| `INITIALIZING`, `QUEUED`, `WAITING`, `BUILDING`, `DEPLOYING` | `building` | provider IDs and pending deployment check |
| `SUCCESS` | `ready` | exact head SHA, domain, frozen fingerprint, and passing `/readyz` |
| `FAILED`, `CRASHED`, `CANCELED`, `SKIPPED`, `SLEEPING` | `failed` | structured retryable failure |
| `NEEDS_APPROVAL` | `failed` | structured authorization failure |
| `REMOVING` | `stopping` | teardown in progress |
| `REMOVED` | `stopped` | terminal timestamp; repeated close/delete is a no-op |

An observed deployment for an older head SHA is `failed` with the conflict code
`superseded_deployment`; it can never be reported as ready.

## Dogfood checklist

For both a content/theme PR and a runtime/agent PR, record only non-secret
evidence:

1. PR number and full head SHA.
2. Railway environment, deployment ID, and unique domain.
3. Build start, successful deployment, and readiness timestamps.
4. The protected preview manifest's artifact fingerprint and source SHA.
5. A second head commit proving the old deployment is superseded.
6. Merge/close time and confirmation that the environment was removed.

Also exercise build failure, readiness failure, supersession, and close during
deploy. Compare the production deployment configuration and `/readyz` before
and after the rollout. Railway usage is bounded to one replica per open PR and
the environment is removed on merge or close; report build minutes and active
wall-clock time as the cost proxy.

If the check says the PR environment was never provisioned, open the repository's
**Settings → GitHub Apps**. Confirm the Railway App appears on that repository.
An account-level installation can cover only a subset of repositories. Check
the PR author’s linked account and workspace membership and compare the project
settings above. After access is restored, reopen the PR once. If the environment
is still missing, check the GitHub integration events and compare the expected
name in the PR comment with Railway's environment list. The controller waits
for a provider-created environment and cannot provision one by retrying.

If a preview stalls, inspect the deployment logs and unauthenticated `/readyz`
first. A missing sealed token is an expected fail-closed startup path. Repair
variables in the ephemeral environment, rebuild the same head SHA, then verify
the manifest before sharing the authenticated URL.

For trusted recovery after the secret is configured, run **Report Furatena PR
preview** manually with the PR number, current full head SHA, an initial state,
and `configure_railway=true`. The same fork, bot, and current-head checks still
apply. Railway owns teardown. On close, merge, or conversion to draft, the
reporter checks that the PR is still closed or a draft at the same head.
It polls Railway for up to two minutes and reports `removed` only on an
explicit missing-environment response for that PR. A running environment
or inconclusive response fails verification. Inspect the environment and
domain in Railway, then rerun the cleanup job when the provider has finished.
The verifier cannot delete services or change source settings.
