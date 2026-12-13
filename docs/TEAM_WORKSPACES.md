# Private team workspaces

This opt-in backend lets a customer create an independent workspace, invite
collaborators, edit private text and approve a specific revision. It serves
JSON for a future client. The browser entry point is optional. Email delivery and
account key recovery are unavailable. A workspace does not grant access to the operator's catalog,
local Studio, previews, publication, MCP or another customer's workspace.
Team drafts never enter the reader graph, search, static output or PDF.

See [contributor access](CONTRIBUTOR_ACCESS.md) for GitHub sign-in,
company SSO and mixed public and private workspaces.

## Deploy on a single host

Set `FURA_TEAM_DB` to an absolute path in a service-owned private directory
on a persistent local volume outside the checkout, served files and exports.
Keep one replica, restrict the database to mode 0600 and terminate TLS before
the service. Never share the database between production and test environments.
The endpoint exists only when configured on a frozen reader outside a pull
request preview. Leave this setting unset on static builds and local author
servers. If storage cannot open, check the volume owner and permissions, then
restart. The service does not substitute a transient database.

For a Railway reader with a root-owned volume mounted at
`/data/furatena`, set `FURA_TEAM_DB=/data/furatena/private-teams/workspaces.sqlite`
and `RAILWAY_RUN_UID=0` for the image's ownership bootstrap. With no managed
content repository the bootstrap prepares only the private directory, then
drops privileges before starting the service. Verify unauthenticated `me`
returns 401 after deployment. A 503 indicates unavailable workspace storage.

Each request uses its own SQLite transaction. A membership change and a
document update serialize before the permission decision. A writer must
provide the integer revision it read. A change creates a new immutable revision,
including when restoring previous text. Submissions and approvals refer only
to the head. Any changed save clears both. Closing an HTTP connection does
not establish whether a commit succeeded. Read the head again before retrying.

Use the SQLite online backup API for a consistent private snapshot including
committed WAL state. Protect backups as customer data. Restore offline, check
integrity and reconcile removed memberships, canceled invitations and revoked
keys before serving. Never publish the DB, WAL, journal or backups as artifacts.
This beta retains accounts, events and document history until operator-managed
removal. It offers no automated customer erasure, multi-host coordination,
real-time cursor sync, billing or recovery guarantee.

## Browser sign-in

A frozen reader can offer GitHub and one enterprise OpenID Connect issuer.
Configure only the intended service. Keep the public Bengal reader, pull
request previews and static builds free of credentials. The account host
must use HTTPS and a dedicated origin with trusted content. Untrusted HTML
or scripts on the same origin can act with the visitor's session.

1. Configure the persistent team database above. Back it up before rollout.
   The first startup adds identity and session tables to the existing
   schema. Existing account keys and team memberships stay independent.
2. Set `FURA_SIGNIN_ORIGIN` to the exact public HTTPS origin with no trailing
   slash. The host header must match. Use separate clients for each environment.
3. For GitHub, register an OAuth app with a single exact callback at
   `/_fura/v1/signin/github/callback` under that origin. Set
   `FURA_GITHUB_CLIENT_ID` and `FURA_GITHUB_CLIENT_SECRET` in service variables.
   No email, organization or repository scopes are requested. The code flow
   uses PKCE. Furatena reads the numeric user ID, then discards the access
   token. The username is only a display label.
4. For work sign-in, register `/_fura/v1/signin/work/callback`. Set
   `FURA_OIDC_ISSUER`, `FURA_OIDC_AUTHORIZE_URL`, `FURA_OIDC_TOKEN_URL`,
   `FURA_OIDC_JWKS_URL`, `FURA_OIDC_CLIENT_ID`, `FURA_OIDC_CLIENT_SECRET`
   and `FURA_OIDC_GROUP`. Pin all URLs to trusted HTTPS endpoints. Use
   an issuer dedicated to the organization. The provider must support
   authorization code with S256 PKCE, client secret in the token request
   body, and RS256 ID tokens with a key ID, single audience, nonce,
   expiration, issue time, subject and a groups array containing the
   required group under the openid scope. Verify the group is controlled
   by the organization. Personal Google accounts are insufficient.
5. Open `/_fura/v1/signin` on the account host. Verify a private draft,
   sign out and check another account cannot open it. Test an expired
   callback and a user outside the permitted work group. Remove the origin
   setting and redeploy to turn off browser access. Revoke affected sessions
   before re-enabling a disabled provider.

Each first sign-in creates a draft workspace. Work accounts can invite other members who can read its entire draft history. GitHub contributors
can create, list, read and revise their own drafts. They cannot invite
others or grant themselves shared team access. A public contribution still
uses the upstream repository's pull request process. Drafts do not change
the published catalog, redirects, search, agent results or exports.

From a fresh GitHub session choose **Connect work account** within five
minutes and authenticate with the organization's issuer. Linking records
a shared profile and switches into the work context. The two identities
keep different account IDs, roles and workspaces. A conflict stops linking.
Signing in separately creates an independent profile. There is no automatic
email matching, profile merger or conversion from an account key.

### Browser session API

The browser uses a Secure, HttpOnly, SameSite=Lax host cookie. Each
authorization attempt uses a browser-bound, single-use state valid for
five minutes. Sessions expire in 30 minutes. A fresh session requires
provider authentication. Directory changes are evaluated at the next
sign-in. Workspace removal takes effect on the next workspace request.
Immediate directory revocation, SCIM, hosted private readers, automated
pull requests and publication remain outside this pilot.

For a same-origin browser client, send a JSON POST to
`/_fura/v1/signin/{action}` with the action fields below. The origin must
match exactly. GitHub allows me, documents, create, read, save, history
and version. A work login additionally supports invitations, member
management, events, submission and review within its issuer. Transfer,
key rotation, passwordless key login and signup are unavailable through
this session. Logout redirects to sign-in. Browser errors are HTML with
the corresponding HTTP status. The bearer API below remains independent.

## First session with an account key

Send a JSON object with `Content-Type: application/json` over HTTPS to
`POST /_fura/v1/team/{action}`. Replace the action with a name below.
Successful responses wrap fields under `data`. Keep keys and invitations
out of URLs, logs, source control and shared browser storage. The bearer API does not use cookies. Do not retry signup automatically.

1. Call `signup` with `{"name":"Writer","workspace_name":"Guides"}`. Every
   signup creates a new account and a new private workspace. The server chooses
   both IDs. Save the returned `account_key` in a secret manager immediately.
   The response also contains `account_id`, `workspace_id`, `session` and
   `expires` in Unix seconds. Names are labels. Verify people using account IDs.
2. For `login`, send `{}` with `Authorization: Bearer <account_key>`.
   For `rotate`, use the same request to replace the key and invalidate every
   existing session. Save the new key immediately. Keys are random and stored
   only as digests. There is no recovery mechanism for a lost key.
3. All other calls require `Authorization: Bearer <session>`. Sessions expire
   after 24 hours. The newest ten sessions are retained. Use `me` with `{}`
   to list memberships and `logout` with `{}` to end this session.

## Membership

All actions below require `workspace_id` in the JSON body except `accept`.
Unknown fields are refused. Roles apply only to the workspace named in the
request. Members can read workspace documents and history.

| Action | Additional fields | Behavior |
| --- | --- | --- |
| `members` | None | List account IDs, names and roles. The owner also sees pending invitation IDs. |
| `invite` | `role` | Owner creates a single-use invitation for a reader, editor or reviewer. Deliver the secret privately. Anyone with that secret and an account can redeem it within 48 hours. |
| `cancel` | `invitation_id` | Owner invalidates a pending invitation. |
| `accept` | `invitation` only | A signed-in account joins the workspace bound to the invitation. |
| `role` | `account_id`, `role` | Owner changes another member to reader, editor or reviewer. Prior current approvals by that member are cleared. |
| `remove` | `account_id` | Owner removes another member, including their active approvals. The next request checks membership again. |
| `transfer` | `account_id` | Owner transfers ownership to a member and becomes an editor. Pending invitations are canceled. |
| `events` | None | Owner reads up to 100 recent events with actor IDs and subjects. |

## Editing and review

Include `workspace_id` in every call. Treat draft bodies as untrusted plain text.
No action publishes or merges a change.

| Action | Additional fields | Behavior |
| --- | --- | --- |
| `create` | `title`, `body` | Owner or editor receives `document_id` and initial `revision`. |
| `documents` | None | List heads, author, submission state and reviewer. |
| `read`, `history` | `document_id` | Fetch the current text or list saved revisions. |
| `version` | `document_id`, `revision` | Read an earlier version. To restore it, save its text against the current head. |
| `save` | `document_id`, `revision`, `title`, `body` | Owner or editor saves against the expected head. Identical saves keep the existing revision. |
| `submit` | `document_id`, `revision` | The author of the current version submits it for review while still an editor or owner. |
| `approve` | `document_id`, `revision` | A different reviewer or owner approves an already submitted revision. |

A `409` requires refreshing state. Keep local edits, read the head and reconcile
before retrying. A `401` requires sign-in, a `403` requires the right role and a
`404` can indicate an inaccessible workspace or document. Use `400`, `413` and
`415` to correct the payload. Back off on `429` and check storage on `503`.

Requests are capped at 128 KiB and bodies at 65,536 characters. Each workspace
supports 100 members, 50 outstanding invitations, 100 documents, 500 versions
per document, 1,000 versions overall and 4 MiB of historical body text. The
shared beta database is capped at 131,072 pages. The service admits 100 signup
attempts per hour, 300 login attempts and 300 rotation attempts per minute,
and 120 successful authenticated actions per account per minute. Apply edge
traffic controls and monitor free space before increasing exposure.
