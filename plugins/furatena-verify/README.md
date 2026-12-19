# Furatena Verify

An opt-in Stop hook and a documentation verification skill for Claude Code
and Codex. The hook checks a project's mounted content with the installed
Fura CLI. The plugin does not add dependencies to the Furatena Python package.

## Install a development copy

Use macOS or Linux, Python 3.14, and Furatena 0.7.0 or later. Launch your
coding client with the desired installation's `fura` on its PATH. Review
your client's hook trust prompt before allowing its hooks.

From a local checkout of the plugin branch:

**Claude Code:**

```sh
claude --plugin-dir /absolute/path/to/furatena/plugins/furatena-verify
```

For a persistent install, use `/plugin marketplace add /absolute/path/to/furatena`
and `/plugin install furatena-verify@furatena`.

**Codex:**

```sh
codex plugin marketplace add /absolute/path/to/furatena
codex plugin add furatena-verify@furatena
```

Start Codex in your project and review the hook under `/hooks`.

## Opt in a trusted docs project

Add **.furatena-verify.json** to the project:

```json
{"app_root": "app"}
```

Use `"."` if docs.yaml is in the project root. `app_root` is relative to the
configuration file and cannot point outside that project. In a Git checkout
the hook searches up to the current worktree root; outside Git it checks the
current directory only. Without this file the automatic hook does nothing.

Before launching the coding client, authorize this exact local configuration
directory in your shell (normally the checkout root):

```sh
export FURATENA_VERIFY_TRUST_ROOT="$(pwd -P)"
```

Export this only in a shell for a checkout you trust. The automatic hook is
inert if this variable is unset or points elsewhere, even if the repository
ships a `.furatena-verify.json`. The manual command below does not require
the variable because you invoke it directly.

The hook runs `fura --app-root APP check --content-only --warnings-as-errors`.
Set `"agent_contracts": true` to add the installed CLI's `--agent` contract
check. Use this only with a checkout and docs configuration you trust.
The hook does not sync dependencies, run project-defined shell commands,
export a site, publish content, or run model calls. Fura may read local or
remote inputs declared in the project's docs configuration.

A failed check prompts one correction pass. If it still fails, the hook
surfaces the diagnostic without asking for another retry. The underlying
check has a 40-second limit; use a separate CI lane for larger corpora.
The hook does not replace protected CI or a reviewer.

## Check manually or in CI

```sh
python3 -I /absolute/path/to/furatena/plugins/furatena-verify/hooks/verify.py --root "$PWD"
```

The manual command fails on every failed or missing check. Local retrieval
fixtures and export validation are separate checks; see
[Agent workflows](../../docs/AGENT_WORKFLOWS.md#verify-a-retrieval-change).
To opt a project out, remove the configuration. To turn it off everywhere,
disable the plugin or its hook in your client.
