# Railway deployment

Railway is the recommended **hosted live platform** for Furatena. Open-source
installs come from PyPI (`furatena`); a Railway template can install that
package (or build from public source) and earn marketplace kickbacks without a
proprietary license boundary.

An optional digest-pinned GHCR image path still exists for experiments that pin
exact image subjects. Prefer PyPI-based templates for new adopter work. See
[OSS_DISTRIBUTION_DECISION.md](OSS_DISTRIBUTION_DECISION.md) and
[PYPI.md](PYPI.md).

See [RAILWAY_TEMPLATE_ARCHITECTURE.md](RAILWAY_TEMPLATE_ARCHITECTURE.md) for
architecture notes, [RELEASING.md](RELEASING.md) for package and optional image
operations, [LIVE_OPERATIONS.md](LIVE_OPERATIONS.md) for SLOs and incidents,
and [RAILWAY_TEMPLATE_EXPERIMENT.md](RAILWAY_TEMPLATE_EXPERIMENT.md) for the
privacy-safe 90-day marketplace experiment policy.

## Git deployments of this site

Staging and production build the checked-in Dockerfile directly on Railway.
Each build freezes the docs with the app and records a Git and catalog receipt.
Verify the deployment with the default [live monitor](LIVE_OPERATIONS.md).
To roll back, restore the preceding successful Railway deployment as a unit.
The team database remains on its own persistent volume.

## API playground

Use the embedded playground when Railway serves the docs. For a static site,
run the same playground as a separate Pounce service. Both deployments start
with live calls disabled. Local preview remains available without a service.

Select **Open client** on an operation to work with the request and response side
by side. Duplicate a request to compare up to eight drafts within that operation.
Changing modes clears the draft list. Live mode keeps a single editor. Drafts
do not store playground tokens. The response search matches scalar values and
JSON Pointer paths. Pin a sandbox or demo response to compare subsequent
results, then unpin to return to normal search. Closing the client discards the
comparison. The time includes the gateway round trip and the size is
measured on the compact JSON body. Cancel stops waiting for the reply and cannot
undo an upstream write.

### Connect a read-only public API

Deploy the public API and the gateway as separate services when a static
site needs live search or retrieval. The gateway accepts the same request
from hosted docs and static exports. Use a dedicated HTTPS origin for each
site. Origin checks limit browsers, so only expose data safe for anyone
to read. Non-browser clients can supply an Origin header themselves.

1. Build Furatena's own example with `python scripts/generate_furatena_openapi.py --write`
   and `python scripts/generate_furatena_references.py`. Run `fura build --full`.
   The example publishes the generated files from `app/reference-data/` at
   `/reference-data/`. Keep only the public `openapi.json`, `cli-reference.json`
   and `python-reference.json` files there. Copying a theme does not copy these
   files. For another project use its own OpenAPI input and public operation export.
2. Copy [the example policy](../config/playground-demo.json) outside the site.
   Set `demo.base_url` to the public API's fixed HTTPS base and `origins` to
   the exact reader origins. Include only the IDs, methods, paths and scope
   in that deployment's `catalog/api-operations.json`.
3. Run the standalone command below with the policy and that operation export.
   Set `FURA_PLAYGROUND_URL` to the gateway URL ending in `/_api/try-it` when
   serving or exporting the site. Permit its origin in any external
   `connect-src` policy. Leave `FURA_PLAYGROUND_CONFIG` unset on the API.
4. On the Furatena site open `/http/furatena/searchdocuments/`, choose
   **Try API**, and send `installation`. Use a returned node ID in
   `/http/furatena/retrievedocument/`. Static files alone cannot run
   ranked queries. Keep bulk downloads outside the 256 KiB playground limit.

Both `demo.enabled` and the operation's `demo` flag must be true. Only
unauthenticated GET operations are eligible. Allow individual query names
with `query`, mark mandatory ones in `required_query`, and set public,
editable `query_defaults` as strings. Never include credentials. The gateway
rejects bodies, unknown fields, sessions, and authorization headers in
demo requests. The existing live transport's timeout, response limit,
and per-process request budget apply. Keep writes in seeded sandboxes
or use the separately authorized live mode below.

### Prepare the sandbox

Keep the JSON policy outside the public build. Use synthetic records only.
Copy the tenant, site, mount and edition from the operation's `provenance` in
`/catalog/api-operations.json`. Each service binds one such scope. Pin each
allowed OpenAPI operation by its unique ID, method and path.

This example uses the `api-portal` starter named Atlas. Replace the origin with
the exact HTTPS origin serving the docs, without a path or trailing slash.
Use a dedicated trusted origin. Different path prefixes on the same origin
share browser storage and access to the playground.

```json
{
  "origins": ["https://docs.example.org"],
  "tenant": "default",
  "site": "default",
  "mount": "docs",
  "edition": "latest",
  "operations": {
    "listWidgets": {"method": "GET", "path": "/widgets", "collection": "widgets"}
  },
  "seed": {"widgets": [{"id": "widget-1", "name": "Example widget"}]},
  "ttl_seconds": 900,
  "max_sessions": 100
}
```

Seed each collection with an empty list or records with unique string IDs.
For stateful examples, map published POST and GET operations to the same
collection. POST assigns an ID. PUT, PATCH and DELETE address one item
through a path parameter such as `/widgets/{id}`. Add an `example` JSON
object to a write rule to prefill the request editor. Treat example values
as public.

### Choose a deployment

**Embedded.** Freeze the docs, then set these variables on the documentation
service. Use an absolute path to the private policy. Preview mode automatically
adds `/_api/try-it` to the API reference. The `--workers` flag controls indexing.

```sh
export FURA_PLAYGROUND_CONFIG=/path/policy.json
export FURA_SERVER_WORKERS=1
fura serve --preview --host 0.0.0.0 --port "$PORT"
```

**Static.** Set the public endpoint during export. Supply that release's
`catalog/api-operations.json` and the private policy to the separate service.
Allow the service origin in the static host's `connect-src` policy.

```sh
FURA_PLAYGROUND_URL=https://service.example.org/_api/try-it fura build
```

Use this Railway start command. The service listens on `0.0.0.0`, reads
`PORT` and exposes `/healthz` for health checks.

```sh
python -m furatena.catalog.playground /path/policy.json /path/catalog/api-operations.json
```

For local development, bind the separate service to loopback with
`FURA_PLAYGROUND_HOST=127.0.0.1`. HTTP origins are accepted only for
`localhost` and `127.0.0.1`. Include the port when it differs from the default.

Use **one replica and one serving process** for either deployment. Restarting
clears all sandbox records. The browser keeps the session token in the tab's
`sessionStorage`, scoped by endpoint, mount and edition. Treat the token as
private. Sessions expire 15 minutes after creation or reset by default.
Reset restores the seed and replaces the token. Each session holds up to 32
collections, 256 total records and 256 KiB of JSON.

### Verify with an agent

POST each JSON object separately to `/_api/try-it` with
`Content-Type: application/json` and `Origin: https://docs.example.org`.
Copy both IDs from the public manifest. Replace `SESSION` with the value of
`session` from the first response.

```json
{
  "action": "create",
  "operation_id": "listWidgets",
  "node_id": "docs:latest:api/rest/atlas-api/listwidgets"
}
```

```json
{
  "action": "execute",
  "operation_id": "listWidgets",
  "node_id": "docs:latest:api/rest/atlas-api/listwidgets",
  "mode": "sandbox",
  "session": "SESSION"
}
```

Expect `status` 200 and the seeded widget list in `body`. For `reset` or
`close`, send the action, both IDs and the session. Start a new session on
HTTP 410. Requests are limited to 32 KiB.

Agents can first send `action` set to `describe` with both IDs to discover
the enabled modes, allowed query keys, example body and session lifetime.
Send path values in `path_params` as a JSON object with one string per
placeholder. Provide a JSON object in `body` for writes. Omit it for GET and
DELETE. Treat the outer HTTP code as the service result and the inner
`status` as the API result.

### Enable a live operation

Live writes affect the upstream API. Use a public HTTPS demo API with
disposable data. Never connect customer or private endpoints. Keep secrets
out of the policy, OpenAPI specification, examples, exports and logs.

1. Under `autodoc.openapi.try_it.live` in the autodoc configuration, set
   `enabled: true` and `proxy_path: /_api/try-it`. Rebuild the public manifest.
2. Add `"live": true` only to approved operation rules. List any allowed
   query parameter names in the rule's `query` array.
3. Add a top-level `live` object with `enabled` set to true, a fixed HTTPS
   `base_url` and `access_token_env` naming a private Railway variable.
   Use 32–512 random printable ASCII characters without spaces.
   For authenticated upstream operations, set `credential_env` to the name of
   a separate, narrowly scoped server credential. The default upstream header
   is `Authorization` with a Bearer token. Select a different scheme with
   `live.scheme` as described below.
4. Restart the service. A live client sends `mode` set to `live` and
   `Authorization: Bearer <playground-access-token>`. Omit `session`. Keep
   the upstream credential on the server. An origin check alone cannot
   authenticate a client.

The service permits eight concurrent live requests and 60 live calls per
minute across its access token. Use `query` for allowed string values.
Upstream responses must be uncompressed JSON of at most 256 KiB or an
empty 204 or 205 response. The service rejects redirects and times out
after ten seconds. Check the upstream state before retrying a timed-out
write. Rotate both secrets by changing their values and restarting the service.

### HTTP settings

Local preview accepts an HTTPS base URL, additional query parameters and
public headers. These edit the generated cURL, Python and JavaScript
examples only. Use the authentication selector for secrets. Examples
reference environment variables and JavaScript uses Node.js for authenticated
requests. Never paste secrets into the URL, query, body or custom headers.
Switching to a gateway mode excludes these local overrides.

| `live.scheme` | Server variable named by `credential_env` | Upstream request |
| --- | --- | --- |
| `bearer` | Token | Bearer authorization |
| `oauth2` | Already issued access token | Bearer authorization, no grant or refresh flow |
| `basic` | Printable ASCII `user:password` without spaces | Basic authorization |
| `api_key` | Key | `X-API-Key` (also selected by the legacy header setting) |
| `cookie` | Single cookie value | Set `live.cookie_name` to the cookie name |

To expose optional header fields, add e.g. `"headers": ["Accept-Language", "Prefer"]`
to an approved live operation rule. The remaining available names are
`If-Match`, `If-None-Match`, `X-Request-ID` and `X-GitHub-Api-Version`.
Use these exact names in the execution payload's `headers` object. Values
must contain 1–512 printable ASCII characters. The gateway never forwards
the reader's browser cookies. A sandbox or demo cannot send custom headers.

### Managed OAuth 2.0

To exchange grants in the API client, configure one provider per gateway.
Use a dedicated development client. The site operator determines the client,
allowed flows, scopes and upstream. Every reader with the playground token
can request any of these scopes on every approved live operation. Enable
client credentials only when sharing that machine identity is intended.

Replace the policy's `live` object with a configuration like this one. Omit
`credential_env` for managed OAuth. Keep the separate playground access token.

```json
{
  "enabled": true,
  "base_url": "https://api.example.org",
  "access_token_env": "PLAYGROUND_TOKEN",
  "scheme": "oauth2",
  "oauth2": {
    "client_id": "atlas-docs",
    "client_secret_env": "OAUTH_CLIENT_SECRET",
    "token_auth": "client_secret_basic",
    "authorization_url": "https://id.example.org/authorize",
    "token_url": "https://id.example.org/token",
    "grants": ["authorization_code", "client_credentials"],
    "scopes": ["repo:read", "repo:write"],
    "redirect_path": "/manual/docs-theme/local/examples/oauth.html"
  }
}
```

- Register the exact callback URL for each approved documentation origin.
  For this example use `https://docs.example.org/manual/docs-theme/local/examples/oauth.html`.
  Adjust `/manual` to the published base path. The default path has no prefix.
  Keep the callback HTML and JS together. Exclude callback query strings
  from access logs and analytics. Use a dedicated, trusted documentation origin.
- Authorization code uses PKCE with S256 and a single-use state. The reader
  needs popups and BroadcastChannel. The provider must support a query
  response with a code. For a public client, omit the secret and token auth
  fields and allow only `authorization_code`.
- For a machine client, include a secret and enable `client_credentials`.
  Omit `authorization_url` for machine-only deployments. Confidential clients
  can also use `client_secret_post`. Token endpoints must return JSON bearer
  grants. An empty scope list requests provider defaults. Explicit scope lists
  limit the reader's choices. Use a restricted client at the provider too.
- In **Live**, enter the playground token, select the grant and scopes, then
  **Authorize**. **Refresh** rotates the connection when the provider supplies
  a refresh token. Otherwise reconnect upon expiry. The client never retries
  a write after authorization. **Disconnect** drops the gateway connection.
  To revoke a provider grant, use the provider's account controls.

Pending consent expires in five minutes. The gateway bounds each active
connection to one hour per exchange, with a 15-minute access lifetime when
the provider omits expiry. It stores provider credentials in memory. The
opaque connection is bound to the calling origin and operation. Keep the
gateway on one worker. Leaving live mode or clearing the token drops the
browser handle. Reloading a page requires a new connection.

In the expanded editor, **Fields** opens the request schema. Use Ctrl/⌘ + F
for response search, Ctrl/⌘ + Shift + F in the body for JSON formatting,
and Ctrl/⌘ + Enter to send an enabled request.


## Optional private-image template

The following setup, conformance probes and independent rollback steps apply
to installations using a promoted image and separately managed content.

### Service shape

- source: exact `ghcr.io/lbliii/furatena@sha256:...` private-image subject;
- registry authority: Railway registry credential, read-only and hidden from
  the application environment;
- runtime: CPython 3.14t with `PYTHON_GIL=0`, UID/GID 65532, one worker, one replica;
- persistence: one volume mounted for `/data/furatena`;
- admission: `/readyz` with five-second overlap and 15-second drain;
- content: HTTPS Git URL, exact resolved commit, bounded checkout;
- activation: immutable generations plus atomic `active` and
  `last-known-good` selectors.

One replica is intentional in v1 because the filesystem lease and volume are
the generation authority. Multi-replica rollout requires a shared coordination
design and is outside this template version.

### Application-root composition

Managed startup does not replace the image's application tree with an adopter
checkout. It selects four independent roots:

- `FURA_APP_ROOT` is the receipt-bound site root containing adopter
  `docs.yaml`, mounts, content, locales, branding, and sparse overrides;
- `FURA_PLATFORM_ROOT=/app/app` is the immutable image-owned platform root,
  including supported semantic layouts;
- `FURA_RUNTIME_STATE_ROOT=/data/furatena/runtime-state` is the explicit
  writable cache, lease, and runtime-state root; and
- `FURA_OUTPUT_ROOT=/data/furatena/runtime-output` is the explicit writable
  output root.

The active receipt binds one generation's checkout, site, frozen artifacts,
and receipt. Startup fails if `FURA_APP_ROOT` or `FURA_FROZEN_DIR` names a
different generation. Promoted generation files are read-only. Template
precedence is project overrides, repository-local presentation paths,
image-owned platform layouts, packaged framework templates, then component
macros. Local applications retain the compatible single-root defaults unless
they explicitly configure these roots.

Managed configuration and mount paths must remain beneath the selected site
root. Absolute paths, traversal, symlink escapes, and generated/state
namespaces such as `.docs-cache`, `frozen`, `public`, and `dist` fail closed.
Local applications may continue to use explicit external mounts; an external
`--config` may not disagree with `--app-root`.

## Template variables

| Variable | Purpose |
| --- | --- |
| `FURA_BASE_URL` | Public HTTPS origin |
| `FURA_CONTENT_REPOSITORY` | Adopter-owned HTTPS Git URL |
| `FURA_CONTENT_GITHUB_TOKEN` | Optional read-only credential for a dedicated private GitHub docs repository. Use the exact HTTPS repository URL ending in `.git`. |
| `FURA_CONTENT_REFRESH_ON_START` | Set to `0` for [publication from Studio](STUDIO_REVIEW.md#connect-a-managed-reader). First activation still requires an initial checkout. |
| `FURA_CONTENT_REF` | Branch, tag, or exact commit policy input |
| `FURA_CONTENT_SUBDIRECTORY` | App root within the repository; default `app` |
| `FURA_CONTENT_REFRESH_TOKEN` | Independent 32+ character refresh/rollback bearer |
| `FURA_IMAGE_VERSION` | Promoted commercial version |
| `FURA_IMAGE_CHANNEL` | `stable` for a production-approved digest |
| `FURA_IMAGE_DIGEST` | Exact deployed `sha256:...` digest for runtime identity |
| `FURA_SERVER_WORKERS` | Pounce serving-process count; defaults to `1` for the private image |
| `FURA_SESSION_SECRET` | Stable production session secret |
| `FURA_PLATFORM_ROOT` | Immutable image-owned platform application root; startup supplies `/app/app` |
| `FURA_RUNTIME_STATE_ROOT` | Writable runtime state/cache root; startup supplies a volume path |
| `FURA_OUTPUT_ROOT` | Writable generated-output root; startup supplies a volume path |
| `RAILWAY_RUN_UID` | Required value `0` for the bounded volume bootstrap; the application immediately drops to UID/GID 65532 |

`FURA_SERVER_WORKERS` is separate from `FURA_WORKERS`: the former controls
Pounce serving processes, while the latter controls parallel catalog indexing.
Keep the serving value at `1` for the v1 volume-backed template. Local
development leaves it unset so Pounce may size its serving pool automatically.

Optional bounds and behavior are documented in the architecture configuration
table. Never place the GHCR registry credential in a normal application
variable. Configure it only through Railway's private image credentials.

Every composer-visible variable has a purpose description. Optional variables
carry safe defaults, release-bound image identity is supplied by the promoted
release, and secrets use Railway's generated-secret function rather than a
committed value.

### Public domains and canonical base URL

The template enables public networking and derives `FURA_BASE_URL` from
`https://${{RAILWAY_PUBLIC_DOMAIN}}`. Railway defines that variable as the
service's public or customer domain, so the template does not commit a hostname.

For a custom domain, attach the domain to the Furatena service and add the DNS
ownership and routing records supplied by Railway. Wait until Railway reports
both domain verification and certificate readiness before making it canonical.
Confirm that `RAILWAY_PUBLIC_DOMAIN` resolves to the intended hostname; if the
service has multiple public domains, set `FURA_BASE_URL` to the one canonical
HTTPS origin and redeploy so generated URLs use the same origin.

Probe `/readyz`, representative reader and search routes, `/catalog.json`, and
`/llms.txt` through the custom origin. Keep the Railway-provided origin available
for comparison during DNS or certificate recovery, but do not change the image
or content generation when only the custom-domain path is unhealthy. Follow
Railway's [domain setup and verification guide](https://docs.railway.com/networking/domains/working-with-domains)
for the current DNS record requirements.

Railway mounts volumes as root, so a non-root image needs the platform's
`RAILWAY_RUN_UID=0` compatibility setting. Furatena uses that authority only to
validate `/data/furatena` and repair its ownership, then `exec`s the server as
UID/GID 65532. A missing or mismatched volume path fails before Python starts;
the application, Git checkout, freeze, and HTTP server never run as root.

## First activation

1. Promote a scanned candidate digest through the protected
   `private-image-production` environment.
2. Configure the Railway service from that exact digest and attach the volume.
3. Set required variables and deploy. Startup runs `fura content reconcile`;
   with no active generation it must successfully fetch and freeze content
   before the server starts.
4. Wait for the newest deployment to reach `SUCCESS` and `/readyz` to return
   HTTP 200.
5. Run the smoke and SLO gates below and preserve their JSON receipts.

Do not treat a queued deployment as complete. Do not switch the template or
production to a candidate tag, a channel tag, or an unverified digest.

### Startup failure recovery

Managed-content configuration and storage failures stop startup before the
server accepts traffic. Expected failures are reported as concise `content
failed:` diagnostics with identifier `fura.content_deployment`, without a
Python traceback. Correct the named `FURA_*` setting and redeploy.

`FURA_CONTENT_STATE_ROOT` defaults to `/data/furatena` and must resolve inside
the writable persistent Railway volume. A diagnostic that names a read-only,
permission-denied, quota, or disk-capacity failure means the volume is absent,
mounted at the wrong path, or cannot accept the generation state. Attach or
repair the volume at `/data/furatena`; do not make the application root
writable as a workaround. Startup remains nonzero when no last-known-good
generation is available.

## Smoke gate

Replace `$ORIGIN` with the Railway HTTPS origin and require every command to
succeed:

```console
curl --fail --silent --show-error "$ORIGIN/healthz"
curl --fail --silent --show-error "$ORIGIN/readyz"
curl --fail --silent --show-error "$ORIGIN/meta.json"
curl --fail --silent --show-error "$ORIGIN/_fura/content/status"
curl --fail --silent --show-error "$ORIGIN/catalog/query.json"
curl --fail --silent --show-error "$ORIGIN/search/semantic?q=deployment"
curl --fail --silent --show-error "$ORIGIN/tools.json"
curl --fail --silent --show-error "$ORIGIN/llms.txt"
curl --fail --silent --show-error "$ORIGIN/sitemap.xml"
curl --fail --silent --show-error \
  -H 'Accept: text/markdown' "$ORIGIN/docs/get-started/"
python scripts/verify-live-artifacts.py "$ORIGIN"
python scripts/check_live_slo.py --identity-profile private-image-managed --origin "$ORIGIN" --output /tmp/furatena-slo.json
```

For the isolated eight-mount versioned-corpus pilot, also run the exact-identity
and edition-aware verifier documented in [B_STACK_PILOT.md](B_STACK_PILOT.md).
Its retained JSON receipt covers edition routes and redirects, scoped agent
queries, lifecycle banners, and the Pounce cross-version diff; it does not
replace this service-wide artifact and SLO gate.

`/meta.json` must report:

- `distribution=private-image`;
- the expected image version, `stable` channel, exact digest, and source commit;
- an active content generation and exact resolved Git commit;
- known server dependency versions and a non-empty freeze fingerprint.

The artifact verifier rejects truncated bodies and count mismatches across the
catalog, graph query, search, semantic, and agent bulk surfaces. The SLO probe
adds latency, availability, identity, and evidence checks.

## Routine changes

- Content-only change: POST a v1 refresh request containing the current active
  commit, exact requested commit, and idempotency key. HTTP 202 identifies the
  durable status operation. Wait for readiness and verify the running content
  revision in `/meta.json`. The image digest remains unchanged.
  Poll `GET /_fura/content/operations/{operation_id}` with the same bearer for
  the versioned operation state and sanitized verification result.
- Content rollback: call the rollback endpoint; it selects last-known-good and
  revalidates that recorded generation's manifest, artifact hashes, and
  image/build compatibility. Supply a nonempty `reason` and the live and
  recovery generation names in `expected_generations` for a conditional
  rollback. Recovery uses the existing files without fetching or rebuilding.
- Application change: build one candidate image, scan/attest/smoke the digest,
  promote that digest, canary it, then update production.
- Image rollback: select the prior stable digest from its durable release
  record. Do not rebuild the old commit.

### Publish while serving requests

Use the managed startup script with one replica, `FURA_SERVER_WORKERS=1` and
`FURA_CONTENT_RESTART_AFTER_PROMOTION=1` (the default). The script supplies
the initial generation and frozen paths. Give the service enough memory for
both readers during a change. Supply the exact runtime image digest and
`FURA_BUILD_GIT_SHA` for readiness verification.

For HTTP refresh and rollback, the server loads the verified candidate and
starts its application before switching traffic. If startup fails, the prior
reader remains selected. Requests already in progress finish on their original
revision. The process keeps its listening socket and reports
`restart_scheduled=false` after a successful handoff. Confirm that
`/readyz` succeeds and that the running and selected generations in
`/meta.json` agree. Use `FURA_CONTENT_REFRESH_ON_START=0` for Studio so
process startup cannot publish an unreviewed change.

Setting `FURA_CONTENT_RESTART_AFTER_PROMOTION=0` retains manual activation.
Offline CLI changes, application upgrades and deployments outside the managed
single-worker launch path still require separate restart planning.

### Railway rehearsal on December 28, 2026

A disposable project in an existing account served the public Acme starter
from a candidate wheel. With the released 0.9.1 reader, publication and
recovery had interrupted service for roughly 45–50 seconds each. With
in-process activation, the same deployment served the original Quickstart,
its update and the restored page without restarting. Continuous requests
to readiness, HTML, Markdown, search and the full agent export returned
HTTP 200 throughout, both with connection reuse and with fresh connections.
Search and MCP cited the matching revision after each change. A repeated
rollback with stale generation names returned 409.

This small-site rehearsal leaves production load and clean-account setup
untested. The [reader regression](../tests/test_managed_reader.py) also
covers a slow request across publication and a failed reader startup.

### Image updates

Railway Docker-image templates do not receive repository-based update
notifications. Discover stable, deprecated, and revoked image records through
the public `https://github.com/lbliii/furatena/releases.atom` feed, download the
attached `image-record.json`, and validate its v1 schema before changing a
service. Apply only the exact `image@sha256:...` subject; never use a mutable
channel or version tag as deployment or rollback identity. The stable record
names compatibility, migration, support, and the prior known-good digest.

For an upgrade, keep the existing volume and all adopter configuration attached
while changing only the application image subject. Canary the new digest and
require readiness, public-projection checks, build identity, and active content
continuity. A failed gate leaves production unchanged and restores the canary
to the recorded rollback digest.

All normal diagnosis and recovery uses HTTP contracts, GitHub evidence, and
Railway deployment/log/metrics controls. Container SSH is break-glass only and
is not part of the verification or rollback procedure.

The request body cannot override the one configured repository, ref, or
subdirectory, and cannot supply actor identity. Empty-body refresh is a v1-only
migration compatibility mode that follows the configured ref without exact
commit or caller idempotency guarantees. Webhooks are not a v1 transport.

New generations include `manifest.json` and `verification.json` beside their
receipt. These records bind source, configuration, presentation/runtime
fingerprints, build identity, refresh operation, and every source/frozen file
size and SHA-256 digest. Startup performs the full artifact check before
serving. Pre-contract generations are reported as `legacy_v1` during the v1
migration window and are not described as cryptographically verified.
