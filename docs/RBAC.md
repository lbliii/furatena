# RBAC Model

For organization, workspace, site settings and remote standards permissions, see [Brand kit and documentation standards](BRAND_AND_STANDARDS.md).

Furatena uses one small role-based access model for browser routes, static and
agent exports, authoring, and administration. The model is intentionally
conservative: pages are public only when lifecycle visibility is public and no
extra access policy is declared.

The role model is applied to concrete browser, CLI, and MCP mutation boundaries
in [AUTHOR_MUTATION_THREAT_MODEL.md](AUTHOR_MUTATION_THREAT_MODEL.md).

Mount and page `access` entries are mappings. Use `visibility`, `roles`, `teams` or `admin_only`. Lists and comma-separated strings are supported for role and team names. Furatena raises `AccessPolicyError` for a malformed declaration or an unrecognized required role so the owner can correct the source. Unknown visibility names retain the administrator-only boundary.

## Roles

Roles are ordered. A higher role includes the lower-role capabilities.

| Role | Intended user | Baseline permissions |
|------|---------------|----------------------|
| `anonymous` | Public visitor or static crawler | `read`, `search`, `retrieve`, `export` for public pages only |
| `reader` | Signed-in viewer | Public plus private, internal, and unlisted read surfaces |
| `contributor` | Author | Reader plus `author`; can read draft pages |
| `publisher` | Release owner | Contributor plus `publish` |
| `admin` | Site operator | All permissions including `configure` and `administer` |

## Permissions

The built-in permission names are:

- `read`: render a page or mount surface.
- `search`: include content in search results.
- `retrieve`: return a node through catalog retrieval, MCP, or agent APIs.
- `export`: include content in frozen/static/agent exports.
- `author`: read and edit source in authoring workflows.
- `publish`: move lifecycle state into or out of public output.
- `configure`: change mount, site, or delivery configuration.
- `administer`: inspect or mutate operational/admin-only surfaces.

## Visibility

Lifecycle visibility sets the minimum role for read-like permissions:

| Visibility | Minimum role for read/search/retrieve/export |
|------------|----------------------------------------------|
| `public` | `anonymous` |
| `unlisted` | `reader` |
| `internal` | `reader` |
| `private` | `reader` |
| `draft` | `contributor` |
| `archived` | `admin` |

Author, publish, configure, and administer permissions use their role minimums
even on public pages.

## Author Mutation Matrix

Every author transport evaluates the same operation policy before reading or
changing source:

| Operation | Minimum role | Permission |
|-----------|--------------|------------|
| create draft | `contributor` | `author` |
| edit or save source | `contributor` | `author` |
| mark draft | `contributor` | `author` |
| publish | `publisher` | `publish` |
| unpublish | `publisher` | `publish` |
| archive | `admin` | `administer` |

Anonymous and reader subjects fail closed. Mount and page access policies are
also evaluated, so a role alone cannot bypass team or admin-only restrictions.
Dry runs use the same authorization decision as writes.

The browser subject is server-owned and stored in its signed session. MCP roles
and teams come from `MCPAccessPolicy` (or the server's repeatable `--role` and
`--team` options), not tool arguments. Actor, role, team, and tenant fields
submitted by a browser form or MCP tool cannot elevate the request or change
the audit identity. Local CLI author
commands use an explicit local-OS admin subject; remote author serving is
loopback-only until a trusted identity integration is configured.

## Mount Policy

Mounts can declare access in `docs.yaml (inline mounts)`. Mount policy is evaluated before page
policy, so it can protect an entire documentation boundary.

```yaml
mounts:
  - id: partner
    label: Partner Docs
    content_root: content/partner
    url_prefix: /partner
    access:
      visibility: internal
      teams: [partners]
```

The example requires a signed-in reader on the `partners` team before any page in
the mount can be read, searched, retrieved, or exported.

## Page Policy

Pages can declare access in front matter. Page policy combines with lifecycle
visibility and mount policy.

```yaml
---
title: Launch Plan
visibility: private
access:
  teams: [launch]
---
```

This page requires at least `reader` plus membership in the `launch` team.

```yaml
---
title: Site Operations
access:
  admin_only: true
---
```

This page is admin-only even if its lifecycle visibility would otherwise be
public. Admin-only and team-restricted pages are excluded from public output by
default.

## Evaluation Rules

Access is allowed only when all of these are true:

1. The subject has the minimum role for the requested permission.
2. The subject has the minimum role implied by lifecycle visibility.
3. If policy lists `roles`, the subject has one of those roles or a stronger role.
4. If policy lists `teams`, the subject belongs to one of those teams, unless the
   subject is an admin.
5. `admin_only: true` requires the `admin` role.

The runtime model exposes mount and page checks through the catalog registry so
output filters can evaluate the same policy for routes, search, catalog JSON,
MCP resources, `llms.txt`, and static exports.

`AccessEvaluationService` is the shared policy boundary behind those registry
checks and `accessible_nodes()`. Browser routes, static export, and MCP therefore
use the same mount-then-page decision path. The service is immutable and accepts
the catalog, subject, permission, and nodes explicitly.

## Public Output Filtering

Public output surfaces evaluate anonymous permissions by default. A page is
omitted when its page policy, lifecycle visibility, or mount policy denies the
required permission.

Filtered public surfaces include:

- browser search snapshots and `search.json`
- `catalog.json`, API operation manifests, `tools.json`, `meta.json`, and
  structure indexes
- `llms.txt` and `llms-full.txt`
- sitemap and static export routes, including `index.txt`
- MCP node resources, node retrieval, graph traversal children, and semantic
  search results

Author/private mode can build subject-filtered indexes with
`include_private=true` so authorized authors can inspect and validate protected
pages locally. The flag enables protected output; it does not bypass role,
team, or mount policy on browser and MCP surfaces. Public static output, GitHub
Pages builds, and unauthenticated MCP/browser surfaces remain anonymous.

## Build a protected reader snapshot

Run this from the trusted application root on the build machine. Replace
the origin with the authenticated host's origin.

```sh
fura build --audience reader --base-url https://guide.example.org --base-path "" --json
```

This opt-in export writes sensitive files to `protected/`. Keep the entire
directory behind authentication, including assets, search and download URLs.
Each snapshot represents one audience. For different memberships, build
[separate team editions](#serve-team-editions).
The host must authenticate requests, enforce expiry and revocation, and prevent
shared caches from serving responses to other visitors. The exporter issues no
credentials and starts no server. Never upload this directory to Pages, a public
bucket or a static server. A manifest cannot enforce access on an arbitrary host.

By default the builder evaluates the `reader` role without teams against
both mount and page policy. Each document needs read, search, retrieve and
export access. Eligible public, private, internal and unlisted guides retain
their source metadata. Drafts, archived pages, team-restricted material and
admin-only sources stay out. If lifecycle flags, `visibility` and
`access.visibility` conflict, the highest required role wins on all surfaces.
Malformed policy, unsupported lifecycle values, forbidden direct Markdown
links and detected excluded content block the build.

Use local filesystem mounts under the application, free of symlinks and
separate from the output. This version targets one root-mounted guide using
the current documents. It does not fetch Git or remote shards, generate
autodoc pages or copy an application shell, theme assets or author routes.
It renders approved source files in a temporary catalog with a fresh cache.
It promotes the completed snapshot only after validation, replacing any
previous marked edition. A failed rebuild leaves the previous files in place.
After a permission change, withdraw the previous edition from service until
the replacement is verified.

`reader-manifest.json` records `schema_version: 1`, `audience: reader`,
`requires_authentication: true`, the mount policies and each page's URL,
visibility, access policy and fragment path. Use the fragment to embed a
page in a trusted custom shell. It contains the rendered article body
without navigation or an added heading. Review source HTML before embedding.
A guide at `/docs/terrain/` produces the following files.

- `docs/terrain/index.html` and `docs/terrain/index.fragment.html`
- `docs/terrain.md`, `docs/terrain/index.md` and `docs/terrain/index.txt`
- Entries in the catalog, search and agent indexes for indexed documents,
  including `llms.txt`, `llms-full.txt` and the mount's `llms/<mount>.txt`

Use a separate ordinary `fura build` for the anonymous edition. Public
export, freeze and deployment checks reject marked reader trees. Those
checks do not protect copied files after the marker has been removed.

## Serve a protected reader snapshot

Use `fura reader` for local testing or mount `furatena.reader.create_app` at
the root of a dedicated HTTPS origin. Both load trusted exports into
memory. The host validates reader access at the page and mount levels,
checks catalog and search routes, and rejects symlinks and unexpected files.
It serves the loaded copy until restart. Keep the build and all theme files
under trusted control. The manifest contains no signatures or content hashes.

For [individual reader accounts](#manage-individual-reader-accounts), issue
a personal key to each reader and configure a separate agent digest.
For shared access, generate two independent keys, each with at least 32 random bytes
encoded as URL-safe text. Give the first to readers and the second only to
the intended agent. Store them securely. Configure the server with the
lowercase SHA-256 hex digest of each exact key string, without a trailing
newline. Use random keys because a fast digest gives weak protection to
human-chosen passwords. Never put raw keys in URLs, logs or command lines.

- `GUIDE_ORIGIN` is the exact external origin such as `https://guide.example.org`,
  including a non-default port when applicable. Omit the trailing slash.
- `READER_HASH` and `AGENT_HASH` contain the distinct digests.
- `PORT` defaults to 8000. The CLI binds to loopback by default.

For a direct local TLS test, use a certificate trusted by your browser for
the configured host. Match the origin port to the listening port.

```sh
GUIDE_ORIGIN=https://localhost:8443 fura reader protected --port 8443 \
  --certfile localhost.pem --keyfile localhost-key.pem
```

For deployment, use one WSGI worker. This example assumes a trusted HTTPS
proxy. Put it in a module outside the snapshot and run it with a WSGI server
such as `gunicorn --workers 1 --threads 4 service:app`.

```python
import os
from furatena.reader import create_app

app = create_app(
    "protected",
    origin=os.environ["GUIDE_ORIGIN"],
    reader_hash=os.environ["READER_HASH"],
    agent_hash=os.environ["AGENT_HASH"],
    trust_proxy=True,
)
```

Enable `trust_proxy=True` (CLI `--trust-proxy`) only when the server is
reachable exclusively through a trusted ingress that enforces HTTPS,
preserves the exact Host and overwrites X-Forwarded-Proto with a single
`https` value. Block direct access to that listener. For direct HTTPS leave
proxy mode off and ensure the server derives the WSGI scheme from TLS,
ignoring client forwarding headers. Disable request logging of private paths,
headers and bodies and bypass any proxy cache. All responses carry
`Cache-Control: private, no-store`. Public GET or HEAD `/healthz` checks
skip origin and TLS validation and return only a health signal.

Browser navigation to a protected page returns a sign-in form with HTTP 401.
Same-origin POST `/session` accepts form field `key` and an optional
`return_to` pointing to a known HTML page. Success redirects with HTTP 303.
The Secure, HttpOnly, SameSite=Lax `__Host-guide` cookie contains a random
token. The host stores its digest, expiry and issuing credential in memory.
A new login rotates
the presented session. Same-origin POST `/logout` revokes it immediately.
Sessions expire after eight hours by default. Set `session_seconds` (CLI
`--session-seconds`) between 1 and 86400. At most 64 sessions remain active,
with the oldest evicted first.

Use `Authorization: Bearer <agent-key>` for GET and HEAD of Markdown,
plain-text indexes and downloads, search and catalog JSON. The agent has
no HTML, session, mutation or authoring access. This server offers no MCP
endpoint. The agent can access only the no-team edition. Rotate the affected
key and restart to withdraw shared access. Restart also clears all sessions
and rate counters. The process admits up to 20 sign-in attempts and 300
authorization-header reads per minute across callers. Use a single replica
and one worker to keep sessions and counters consistent. Rebuild and restart
after policy or content changes.

For an optional custom theme, place `www/` beside `reader-manifest.json`.
Keep all reader indexes and article aliases in `www/`, render each
`index.html` from its approved fragment, and omit the fragment files.
An optional home `index.html` must match an approved page when no root
article exists. The host also accepts protected `guide.css`, `guide.js`,
`fulltext.json` (an array of entries with approved URLs), `login.html` and
`retry.html`. The last two supply the public sign-in and retry responses.
Include `<!-- reader-return -->` in both forms to preserve chapter links,
and add a POST logout form to the signed-in theme. Only these root assets
are public by filename: `login.css`, `spark.png`, `wordmark.png`,
`landscape.svg`, `pixel-display.ttf` and `pixel-display-OFL.txt`. Review
their contents and both login templates for public release.

## Manage individual reader accounts

An operator can give each person a separate reader key. By default,
active readers share the no-team snapshot. Account IDs grant no additional role, team,
authoring or agent privileges. There is no public registration or account
management route.

Keep keys and account data outside the snapshot, source checkout and build
artifacts. Start in a private directory on a trusted POSIX machine. Use a
short, non-sensitive account ID. IDs contain up to 64 lowercase ASCII
letters, digits, periods, underscores and hyphens, starting with a letter
or digit.

```sh
mkdir -m 700 private
fura reader-account add alice --accounts-file private/readers.json --key-file private/alice.key
fura reader-account add guest --accounts-file private/readers.json --key-file private/guest.key \
  --expires-at 2030-01-01T00:00:00Z
```

Each command creates a new owner-only file containing a random key without a
trailing newline. The CLI never prints or overwrites a key. Deliver it to the
intended recipient using a private channel, then remove the local copy when
safe. The account directory contains only IDs, SHA-256 digests and policy.
Store it privately. Use a separate high-entropy agent key as described above.

Choose exactly one source for browser credentials. Remove the other
settings entirely, including empty environment variables.

| Source | CLI | WSGI factory | Updates |
| --- | --- | --- | --- |
| Private JSON file | `--accounts-file private/readers.json` | `accounts_file="private/readers.json"` | Next protected request |
| JSON string | `READER_ACCOUNTS_JSON` | `accounts_json=os.environ["READER_ACCOUNTS_JSON"]` | Restart or redeploy |
| Shared reader key | `READER_HASH` | `reader_hash=os.environ["READER_HASH"]` | Restart or redeploy |

For example, set `GUIDE_ORIGIN` and `AGENT_HASH` and run the local TLS host
against the file created above.

```sh
fura reader protected --accounts-file private/readers.json --port 8443 \
  --certfile localhost.pem --keyfile localhost-key.pem
```

Readers enter their personal key in the existing sign-in form. An
authenticated browser can GET `/me.json` to retrieve its own ID and any team memberships,
for example `{"id":"alice"}`. The route returns 401 without authentication,
403 for an agent bearer and 404 for a signed-in shared-key reader.

Rotate a lost key into a fresh file or revoke the account entirely.

```sh
fura reader-account rotate alice --accounts-file private/readers.json --key-file private/alice-new.key
fura reader-account revoke guest --accounts-file private/readers.json
```

Rotation preserves the existing expiry unless given a new future
`--expires-at`. Revocation sets `enabled` to false and reserves the ID.
The CLI updates the directory atomically. The file-backed server rechecks
credentials on protected requests, invalidating sessions for removed,
changed, disabled or expired accounts. Editing one valid account leaves
the others signed in. Replacing the JSON environment value requires a
restart, which clears all sessions. Never restore old credentials from a
stale copy.

The directory has the form `{"schema_version":1,"accounts":[]}`. Each
entry requires `id` and `key_hash` (64 lowercase hexadecimal digits).
Optional `enabled` defaults to true. Optional `expires_at` is an absolute
UTC instant in `YYYY-MM-DDTHH:MM:SSZ` format. Keep the host clock accurate.
An empty list disables all browser access. Duplicate fields, IDs or digests,
unknown fields and reuse of the agent digest are rejected. Invalid settings
prevent startup. A missing, malformed or symlinked file during operation
clears sessions and returns HTTP 503 on protected reads and sign-in until
restored. The public health endpoint reports process liveness only.

## Serve team editions

Build a separate protected export for every combination of teams in use.
Each export contains all pages a reader with exactly those memberships can
read, search, retrieve and export. With two teams and readers in both,
build these four editions from the same reviewed source revision.

```sh
fura build --audience reader --base-path "" --base-url https://guide.example.org
fura build --audience reader --base-path "" --base-url https://guide.example.org --team design
fura build --audience reader --base-path "" --base-url https://guide.example.org --team research
fura build --audience reader --base-path "" --base-url https://guide.example.org --team design --team research
```

The output directories are `protected`, `protected-design`,
`protected-research` and `protected-design+research`. The no-team manifest
retains version 1. Version 2 adds the exact sorted `teams` array for a team
edition. The builder checks the existing marker before replacing files,
and the server checks each marker against its configured memberships.
Keep all editions private. Generate any custom theme, navigation, home page
and full-text data independently from the corresponding approved edition.

Use a lowercase team ID of up to 32 ASCII letters, digits, underscores or
hyphens with an alphanumeric first character. Each team can appear once.
The joined IDs including plus separators can have up to 160 characters.

Each `access.teams` list matches any one listed team. A page still requires
access at both the mount and page levels. For example, a design-only mount
containing a research-only page requires both memberships. Team membership
never raises the reader role. Draft, archived and administrator-only pages
stay excluded. Do not link a shared page directly to a restricted page.
Build edition-specific navigation from each approved catalog.

Use the operator CLI to assign or replace memberships. The account directory
continues to use version 1, with an optional `teams` array per account.

```sh
fura reader-account add alex --accounts-file private/readers.json --key-file private/alex.key --team design
fura reader-account set-teams alex --accounts-file private/readers.json --team research --team design
```

Use `fura reader-account set-teams alex --accounts-file private/readers.json --clear-teams`
to return Alex to the no-team edition. Membership changes keep the existing
key and expiry and invalidate that account's sessions when the file is next
read. Key rotation preserves membership. An account with teams receives its
sorted list alongside `id` at `/me.json`. Accounts without teams receive
only their ID.

Configure the HTTPS host with the no-team root first, then supply the
additional editions. Set `GUIDE_ORIGIN` and `AGENT_HASH` as above. For
a local TLS test use the matching localhost origin and certificate.

```sh
fura reader protected --accounts-file private/readers.json --port 8443 \
  --certfile localhost.pem --keyfile localhost-key.pem \
  --team-snapshot design=protected-design \
  --team-snapshot research=protected-research \
  --team-snapshot design,research=protected-design+research
```

For direct TLS through WSGI, use a server that sets the scheme from the
actual connection. The host also accepts an exact mapping from team tuples
to paths.

```python
import os
from furatena.reader import create_app

app = create_app(
    "protected",
    origin=os.environ["GUIDE_ORIGIN"],
    agent_hash=os.environ["AGENT_HASH"],
    accounts_file="private/readers.json",
    team_snapshots={
        ("design",): "protected-design",
        ("research",): "protected-research",
        ("design", "research"): "protected-design+research",
    },
)
```

Only the account directory selects a browser's edition. Without an exact
match, sign-in fails with HTTP 401. The server never combines files across
editions. Agent bearer requests, shared-key readers, sign-in forms and
public login assets always use the no-team root. In particular, a bearer
request carrying a browser cookie never inherits that browser's teams.
All configured snapshots stay in memory. Rebuild and restart the host
when source policies or available editions change.

## Audit protected reader access

Auditing is opt-in. For bounded durable history, configure
[SQLite retention](#retain-reader-decisions-across-restarts). For simple
logging, use a private JSON Lines file for a local reader, or
send structured decisions to a trusted logging service through stdout.
Do not enable generic HTTP access logging alongside it. Check reverse
proxies and application servers separately for path, query, body or header
logging.

```sh
fura reader protected --accounts-file private/readers.json \
  --certfile localhost.pem --keyfile localhost-key.pem --port 8443 \
  --audit-file private/reader-events.jsonl
```

For the WSGI host, supply an append-only sink. This example assumes direct
TLS. If using a trusted ingress apply the isolation rules above.

```python
import os
import sys
from furatena.reader import create_app
from furatena.reader_audit import JsonLinesAuditStream

app = create_app(
    "protected",
    origin=os.environ["GUIDE_ORIGIN"],
    accounts_json=os.environ["READER_ACCOUNTS_JSON"],
    agent_hash=os.environ["AGENT_HASH"],
    audit_store=JsonLinesAuditStream(sys.stdout),
)
```

Alternatively pass `furatena.catalog.audit_store.JsonLinesAuditStore` with
a private file path, or `InMemoryAuditStore` for tests. The stream sink
flushes every line. It cannot confirm storage or retention by a downstream
collector. The file store appends with mode 0600 and calls fsync. Use
a dedicated directory under operator control, separate from served files,
credentials and backups of published content. Restrict access and retention
as you would for an identified activity history. The file store defaults
to 90 days when queried or purged. Appending alone does not purge records.
Schedule offline purge or rotation separately with writers stopped.
Configure retention and access policies independently for hosted logs.

### Match a decision to a request

Filter JSON records on `event_type == "furatena.reader.audit"`. Each
audited response carries `X-Furatena-Audit-Id` matching a server-generated
`event_id`. Successful public health and sign-in asset requests are omitted.
The ID grants no access. No HTTP endpoint exposes logs or resolves IDs.

| Field | Meaning |
| --- | --- |
| `schema_version`, `timestamp` | Schema 1 and Unix seconds at decision time |
| `event_id`, `correlation_id` | Same generated ID for this decision |
| `tenant`, `site` | Null in this reader |
| `actor` | `anonymous`, `shared`, `reader:ID`, `agent` or local `operator` |
| `action` | `reader.login`, `reader.logout`, `reader.read`, `reader.request` or `reader.account.<operation>` |
| `target` | Resource class such as `html`, `markdown`, `search`, `session` or `account` |
| `outcome`, `status`, `reason` | Allow, deny or error, numeric status and a fixed decision code |
| `method` | HTTP GET, HEAD, POST or OTHER, omitted for account operations |
| `session_effects` | Optional list of affected actors and causes such as `membership_changed`, `session_expired`, `key_rotated` or `revoked` |
| `document_ref` | Optional opaque reference for an approved article read |
| `account_id` | Validated subject of an authorized operator change |

The actor comes from validated credentials. An unknown or invalid identity
is anonymous. File-backed changes appear as session effects when a request
observes them, potentially on a different reader's request. Restarting the
process clears sessions without emitting individual revocation events.

A successful article response identifies an authorized GET or HEAD decision.
It does not prove the response arrived or the reader viewed the content.
No article reference is emitted for a denial, unknown route, search or
catalog request. Aliases share the same reference within a single edition.
To resolve one, run the following on a trusted operator machine with the
matching protected edition.

```sh
fura reader-audit-ref protected-design "$DOCUMENT_REF" --json
```

The lookup returns the canonical route. Keep its output private. References
are deterministic namespace UUIDs based on the route and sorted team list.
They are stable across restarts and content revisions and repeat across
sites using the same routes and memberships. Someone who can guess those
inputs can reproduce the reference. Retain the appropriate manifest and
deployment history to interpret older records. Use non-sensitive account
IDs. Audit records include those IDs but omit raw URLs, bodies, query text,
forwarded identities, user agents, IP addresses, keys, digests and cookies.

### Audit account changes and handle failures

Enable auditing separately on every local administration command. For example,
record the authorization to revoke an account in a dedicated private file.

```sh
fura reader-account revoke alex --accounts-file private/readers.json \
  --audit-file private/operator-events.jsonl
```

Successful validation records `authorized` before publishing a key or
directory change. Rejected inputs record `invalid_operation` without the
submitted ID. Filesystem failures can emit a subsequent `write_error`.
Check the command exit status to confirm the update. Argument parsing and
invalid sink configuration can fail before an audit sink is available.
Administrative status values use 200 for authorization, 400 for rejection
and 503 for a storage error. The local actor label `operator` does not
identify an OS user. Direct edits to the account file bypass this CLI.

If the configured sink raises an error, protected requests return an
empty 503 without issuing a cookie, redirect, content or audit ID.
The host discards any newly issued session. Existing revocations stay in
effect. Account operations stop if the pre-write decision cannot be
recorded. Monitor sink failures outside the reader. The health endpoint
continues to report process liveness during an audit outage.

## Retain reader decisions across restarts

Use the opt-in SQLite sink when operators need a bounded local history.
The default window is 90 days and the default cap is the 100,000 most
recently received events. A record leaves the log when it reaches either
limit. The retention clock starts at receipt by the store. The event's
original decision timestamp and ID remain unchanged. The cap applies to
all events together, including denied requests and operator changes.
Heavy traffic can shorten the available history.

### Choose storage and policy

Mount persistent local disk at a path available to one serving worker.
Use a POSIX filesystem with SQLite locking and a dedicated subdirectory
owned by the runtime user. The store creates the directory with mode 0700
if absent and the database with mode 0600. Keep both outside every site,
reader snapshot, source tree and credential directory. Do not share a
database over network storage or replace it under a running server.
Provision enough space for the database, journals, exports and growth.
The event cap bounds rows. SQLite can retain freed pages for reuse,
so deletion does not guarantee a smaller file.

For a local server with the required origin, agent key digest and TLS
settings already configured, enable private storage and an optional
secondary JSON Lines mirror.

```sh
fura reader protected --accounts-file private/readers.json \
  --certfile localhost.pem --keyfile localhost-key.pem --port 8443 \
  --audit-db private/audit/events.sqlite --audit-stdout \
  --audit-retention-days 90 --audit-max-events 100000
```

Pass the same `--audit-db` on `fura reader-account` to retain local
administration decisions. Omit the limit flags to use the persisted
policy. They set limits on creation. A conflicting setting on reopen
fails before modifying stored events. To change policy, plan a cutover
to a fresh database with the intended limits. Manage the old file and
any external copies separately. Existing JSON Lines history is not imported.

### Run expiry in the serving worker

The standalone reader CLI automatically starts hourly maintenance. In a
WSGI service, create the store in the worker after any fork, start the
maintenance loop once and call `close()` during worker shutdown. Use a
single worker with threads and avoid server preload. This example assumes
direct TLS and a writable persistent volume mounted at `/data`. Configure
`trust_proxy=True` only with the trusted isolation described above.

```python
import atexit
import os
import sys
from furatena.reader import create_app
from furatena.reader_audit import JsonLinesAuditStream
from furatena.reader_retention import SQLiteReaderAuditStore

store = SQLiteReaderAuditStore(
    "/data/private/events.sqlite",
    retention_days=90,
    max_events=100_000,
    mirror=JsonLinesAuditStream(sys.stdout),
)
app = create_app(
    "protected",
    origin=os.environ["GUIDE_ORIGIN"],
    accounts_json=os.environ["READER_ACCOUNTS_JSON"],
    agent_hash=os.environ["AGENT_HASH"],
    audit_store=store,
)
store.start_maintenance(interval_seconds=3600)
atexit.register(store.close)
```

Server startup, every append and each operator read enforce expiry.
During inactivity the maintenance loop removes expired rows on the next
successful sweep. Use a positive interval no greater than one day.
A stopped service cannot run sweeps. On restart the server purges expired
records before serving. Use scheduled local `purge` invocations if the
host can remain stopped. Set separate retention rules for stdout logs,
database backups, volume snapshots and exported files.

SQLite commits the event and enforces the row cap in one transaction.
A required database failure denies protected requests with HTTP 503 and
stops new audited account changes. The optional stdout mirror receives
only committed events. A mirror exception cannot undo a commit or block
a successful decision. The worker reports a fixed warning on stderr and
increments `store.mirror_failures`. Idle cleanup failures also produce
a fixed warning and increment `store.maintenance_failures`. These
counters last only for the current worker. Monitor both warnings and
database availability. A health probe alone cannot verify audit storage.

### Review records privately

Run operator commands locally as the volume owner. They require an
existing valid database. The CLI neither creates one on a typo nor resets
the stored limits. No reader or agent route exposes audit records.

```sh
DB=/data/private/events.sqlite
fura reader-audit status --audit-db "$DB" --json
fura reader-audit query --audit-db "$DB" --event-id "$EVENT_ID" --json
fura reader-audit query --audit-db "$DB" --actor reader:alex --outcome deny --limit 25 --json
fura reader-audit purge --audit-db "$DB" --json
fura reader-audit export --audit-db "$DB" --output /data/private/review.jsonl --json
```

When a deployment only includes the native WSGI package, use
`python -m furatena.reader_retention` with the same operation and flags.
This entry point needs only the standard library and Furatena.
The `--json` result includes an `ok` flag and a `data` object.

- `status` reports active count, configured limits, oldest and newest
  decision timestamps in receipt order and the newest event ID.
- `query` returns the newest matching decisions first, 20 by default
  and up to 1000. Combine exact actor, outcome and event ID filters.
- `purge` removes only expired records and reports the number removed.
- `export` writes retained events to a new private JSONL file in oldest
  receipt order. Use an existing 0700 directory and a new filename.
  A large export holds a database transaction while copying records.
  Schedule it outside peak traffic and protect the result independently.

Use the local `reader-audit-ref` lookup for canonical article routes.
The privacy limits for opaque references and trusted account IDs above
also apply to the database, operator terminal and exports.
