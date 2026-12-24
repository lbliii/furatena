# Security policy

## Supported versions

Furatena is currently an alpha project. Security fixes are applied to the
latest released version and `main`; older alpha versions are not maintained as
separate security branches.

## Report a vulnerability

Use GitHub's private vulnerability reporting or open a private security
advisory for `lbliii/furatena`. Do not disclose credentials, exploit details,
private content, or affected deployments in a public issue.

Include the affected version or commit, attack prerequisites, impact,
reproduction steps, and any suggested mitigation. Maintainers will acknowledge
the report, assess severity and affected versions, coordinate a fix, and
publish an advisory when users can act safely.

## Release incidents

For a compromised or incorrectly published distribution, follow
[docs/RELEASING.md](docs/RELEASING.md): stop publishing, preserve evidence, yank
affected versions with a reason, verify hashes and attestations, and publish a
new version. Never reuse a compromised version or filename.

## Threat model and agent autonomy boundaries

Detailed subsystem threat models live in:
- [docs/AUTHOR_MUTATION_THREAT_MODEL.md](docs/AUTHOR_MUTATION_THREAT_MODEL.md) (browser author surface, `fura author`, MCP authoring)
- [docs/PREVIEW_BROKER_THREAT_MODEL.md](docs/PREVIEW_BROKER_THREAT_MODEL.md) (hosted PR preview broker)
- [docs/PUBLIC_SAFETY_PROOF_MAP.md](docs/PUBLIC_SAFETY_PROOF_MAP.md) (visibility and projection safety)
- [docs/SAFE_HTML_BOUNDARIES.md](docs/SAFE_HTML_BOUNDARIES.md) (HTML sanitization and trusted capabilities)

### What is trusted
- The local developer checkout and `app/docs.yaml` when running `fura` locally on loopback (`127.0.0.1`).
- Protected CI on `main` and signed GitHub releases/attestations.
- Explicit trusted capabilities declared in `docs.yaml` (`trusted_capabilities`).

### What attackers can reach
- **Anonymous readers:** static exported HTML/CSS/JS, `/llms.txt`, `/*.md`, `/search.json`, `/catalog.json`, and public HTTP endpoints. They must **never** see `draft`, `private`, `protected`, or `archived` content, author tokens, or internal paths.
- **Untrusted PRs / external content:** Markdown/front matter/shortcodes from third-party repos or forks (risk: XSS via unsafe HTML, path traversal in mounts/importers, prompt injection in retrieved docs).
- **Remote network callers:** if `fura serve` or a deployment is exposed beyond loopback, unauthenticated callers must not reach `/docs/_author/*` mutations or local admin identity.

### What coding agents may do freely (no need to hesitate)
- Read any file in the repository, run `make preflight`, `make ci-fast`, `make ci-contract`, `make ci-public-safety`, `make verify-visual`, `fura check`, `fura build`, `fura evals`, and Playwright Chromium against local loopback servers on disposable ports.
- Create isolated git worktrees and feature branches, commit local changes, and run local benchmarks.
- Inspect public GitHub Actions logs, PR metadata, and read-only repo settings via `gh`.

### What requires explicit owner approval
- Pushing to `main`, force-pushing, merging PRs, publishing packages/container images, or changing GitHub repository/ruleset settings.
- Exposing local `fura serve` beyond `127.0.0.1` or altering visibility/RBAC/auth gates to broaden access.
- Deleting external data, sending messages/outreach, or opening PRs/issues against upstream third-party repos (e.g. Kubernetes, Datadog).
