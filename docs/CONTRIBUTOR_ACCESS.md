# Sign in once, contribute where allowed

**Access model and rollout.** A visitor can read a public guide, propose a fix with
GitHub, then switch to company SSO to review a private guide. Each action
has its own access check. Being a public contributor never implies being
an employee.

## What works today

The [Bengal reader](AGENT_WORKFLOWS.md#verify-a-bengal-release) links each
starter guide to the [GitHub editor](https://docs.github.com/en/repositories/working-with-files/managing-files/editing-files).
GitHub handles sign-in, forks and pull requests. Maintainers decide what
to merge. The published reader changes only after a reviewed snapshot.
The isolated reader stores no accounts. Its GitHub editor links do not
create a Furatena session.

The optional [workspace backend](TEAM_WORKSPACES.md) issues an account key,
creates a separate workspace on signup and supports invitations. The
[trusted gateway](TRUSTED_GATEWAY_IDENTITY.md) is a separate integration.
The [browser pilot](TEAM_WORKSPACES.md#browser-sign-in) supports GitHub,
one group-gated OIDC issuer, explicit profile linking and automatic
enrollment in a private draft workspace. Use GitHub first if you intend
to link a new work identity. Existing independent profiles remain separate.
The remaining journeys describe the target design. Directory sync,
multi-organization routing and public promotion remain proposals.

## Three customer journeys

| Organization | Read | Join and propose | Review and publish |
| --- | --- | --- | --- |
| Open source | Public releases are anonymous. | Choose **Suggest an edit**. Use a GitHub pull request without joining, or sign in to save a personal proposal when the project enables it. | The owning maintainers review the exact revision. A separate release decision advances the public channel. |
| Private | Require the tenant's identity provider and an explicit grant before revealing the catalog. | Map an approved directory group to a specific team and role. A signed-in employee without a grant sees a request-access path for known resources only. | Review stays inside the tenant. Publishing an internal release writes only to its authenticated audience. |
| Mixed | Serve a public catalog to everyone. After company SSO, authorized employees can include internal material in the same search. | GitHub can authorize a public proposal. A private edit also needs the required organization session and a grant on that product. | An internal merge cannot change public visibility. A public copy requires a separately reviewed revision and a public-only build. |

A startup can begin with GitHub invitations and later require company SSO
for selected teams. An open project can let a verified GitHub account join
a **project contributor** group automatically. Its initial grant is to
create and revise the contributor's own proposals on public pages. It
excludes the organization roster, other drafts, repository write access,
review, publishing and billing. Offer this entry path for free.

## Access decisions

```mermaid
flowchart TD
    A[Choose a page or task] --> B{Public read?}
    B -->|Yes| C[Serve published public revision]
    B -->|No| D[Identify person and organization]
    C --> E[Suggest an edit]
    E --> F[GitHub fork and pull request]
    E --> D
    D --> G{Allowed sign-in and active grant for this resource?}
    G -->|No| H[Require company SSO or deny]
    G -->|Yes| I[Read permitted revision or propose an edit]
    F --> J[Owner reviews exact revision]
    I -->|Proposal| J
    J --> K[Publisher verifies audience and promotes snapshot]
```

- **Person and sign-in.** Bind a GitHub identity to its [durable user ID](https://docs.github.com/en/apps/creating-github-apps/about-creating-github-apps/best-practices-for-creating-a-github-app)
  and an [OpenID Connect identity](https://openid.net/specs/openid-connect-core-1_0.html#ClaimStability) to issuer and subject.
  Require fresh proof of both accounts to link them. Never join accounts
  by matching email, username or company domain. Permit separate managed
  accounts where the organization forbids linking.
- **Organization and team.** The organization sets allowed sign-in methods,
  session lifetime and minimum review requirements. Teams can narrow those
  rules. Grant access by invitation, verified group mapping or explicit
  project opt-in. Company SSO can use OIDC or a SAML integration. Keep
  [directory provisioning](https://www.rfc-editor.org/rfc/rfc7644) independent from login.
  Track who granted each role, its source, scope and expiration. Reconcile
  removals as well as additions. Signing back in cannot revive a revoked grant.
- **Resource and action.** Check tenant, session assurance, active grants,
  requested action, resource visibility and release audience on the server.
  Team ownership, search collections and product families are independent.
  A collection selects from material the current viewer can already read.
  One account can have different roles across products.
- **Publication.** Store a proposal against its base revision and audience.
  Flag conflicts on upstream changes. Any edit invalidates review. Require
  fresh authorization at submission, approval and promotion. Separate the
  GitHub sign-in flow from repository installation permissions. Never give
  a fork build access to private sources or production credentials.

## Mixed organization example

One team maintains public SDK guides and private migration notes. A second
team maintains hardware guides. Both join a developer collection. A guest
searches public SDK and hardware releases. A contractor signs in with
GitHub and proposes a correction to an SDK page. A staff member signs in
through company SSO and gets the SDK notes through a group grant. The same
search still excludes restricted hardware material. Removing the staff
grant immediately hides the notes, including earlier citations and links.
Public contributions remain attributed to the contributor.

## GitHub first, work account later

Start at the invitation or organization URL. Preserve the requested page
and the signed-in personal account. Offer **Connect work account** and
**Use a separate work profile**. Route to the issuer configured by that
organization, even if the person originally used GitHub or a personal
Google account. Require fresh proof of the existing account and work
identity, show which organization will gain access to the work profile
and ask for confirmation. Return to the requested page after authorization.

Email is a delivery address. A magic link proves mailbox control. A
personal Google login, a managed Workspace identity and an enterprise
SSO session have different assurances. Check the organization's required
issuer, audience and [managed domain claim](https://developers.google.com/identity/gsi/web/guides/verify-google-id-token)
where applicable, then check membership. A matching email in a GitHub
profile never satisfies those checks. A different email does not prevent
a properly verified connection.

If the work identity belongs to another account, stop linking. Offer to
switch accounts or recover the existing account without disclosing details
to an unauthenticated caller. Preserve both histories and independent grants.
A recycled address, changed provider or lost personal account needs reviewed
recovery. Block removal of the last permitted sign-in method until a verified
replacement exists. Offboarding invalidates organization sessions and tokens,
including delegated agent access. A personal login cannot restore them.

## Who can publish what?

The [capability policy](CAPABILITY_POLICY.md) already separates editing,
approval, promotion, deployment and administration. [Workspace roles](TEAM_WORKSPACES.md#membership)
govern private drafts. Every workspace member can read its document history.
Do not assign workspace reader to a public contributor. The following
operating model is proposed for the connection between these systems.

| Duty | Allowed scope | Boundary |
| --- | --- | --- |
| Guest contributor | Propose a patch to an open guide in a fork or isolated draft | No shared edits, private previews, review, redirects or release action |
| Editor | Edit and submit in assigned paths | Cannot approve own work or move a channel |
| Reviewer | Accept a specific revision in an owned collection | A new revision or changed audience requires fresh review |
| Publisher | Promote a verified snapshot to an assigned collection and channel | No site policy changes or implicit rights to other products |
| Site administrator | Review site-wide routes, landing pages, navigation, domains and integrations | No implicit rights to all private drafts or self-approval |
| Release automation | Promote a verified revision under an explicit repository, path, audience and channel rule | No personal credentials, policy edits, broader audience or fallback to another target |

**Automatic.** A trusted merge to the configured protected branch can
satisfy editorial review only when the exact commit and required reviews
are verified. Check [branch protection and bypass rules](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches).
Reject a direct push or bypass without equivalent evidence. Resolve all
affected collections, pin their sources, build once, run content, visibility,
link and retrieval gates, then reauthorize promotion. Advance only the
configured channel if the expected head still matches. Deduplicate events
and reject out-of-order completions. A team's latest pointer can follow
dev, nightly or stable. A merge never updates every channel by default.

**Manual.** A publisher selects the target, reviews the exact artifact,
affected routes, audience and rollback point, then promotes those bytes.
Use this path for embargoes, stable releases and shared site changes.
Any changed artifact, permissions or policy invalidates stale approvals.
Record actor, evidence, old and new targets. Failure holds the last good
snapshot. Roll back by repointing to an eligible verified snapshot after
checking current access policy. A rollback cannot restore revoked access.

**Protect the result.** Evaluate the effective route and rendered change,
including front matter, aliases, redirects, inherited navigation, templates,
includes, shared assets, embedded HTML, outbound destinations and audience.
A guest patch that changes a homepage via a shared include needs site
review even if it touched an ordinary guide. Prevent path collisions and
redirect loops. Block unapproved external redirects and active content.
A mixed patch waits for all required owners. An untrusted build cannot
modify its own gates, read tenant secrets or publish artifacts.

**Link ownership.** Resolve a document reference once with source mount,
edition, locale and visibility. Preserve explicit cross-product targets
and existing matches. A same-library fallback must resolve unambiguously.
Share the resolved identity across links, search, exports and MCP. Check
rendered destinations and fragments independently. Keep site redirects
in a reviewed route registry outside contributor-controlled content.

## Release gates

1. **Public contributions.** Open an upstream proposal from a guide, review
   it, rebuild that library alone and verify the citation. Track proposal
   completion and time to review. Do not count GitHub link clicks as merges.
2. **Free contributor accounts.** Implement GitHub sign-in and opt-in personal
   drafts. Test duplicate identities, revoked access, spam limits, stale
   reviews, conflicting changes and attempts to modify another user's work.
3. **Private teams.** Validate company SSO, directory mapping, removal,
   recovery and audit history with two independent tenants. Deny access
   on missing, stale or untrusted identity. Test that GitHub cannot bypass
   an organization's SSO requirement even with linked identities.
4. **Mixed search and agents.** Before rollout, test a unique private phrase
   across reader HTML, direct links, search suggestions, result counts,
   source coverage, snippets, PDFs, static files, indexes, MCP search and
   subsequent fetches. Verify absence in anonymous output and after revocation.
   Reject stale sessions and cached responses. Bind each agent request to a
   principal and scope, and recheck access when resolving a citation. Do not
   distribute restricted data in public files and rely on the UI to hide it.
