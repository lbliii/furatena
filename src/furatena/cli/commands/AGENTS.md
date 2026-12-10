<!-- generated from .stewards/manifest.toml — edit the manifest, not this file -->

# Steward: cli_commands

Owns: code: `src/furatena/cli/commands/` · tests: `tests/test_cli_command_modules.py` · docs: `docs/CLI_CONTRACT.md`, `content/furatena/docs/reference/generated-cli-config.md`
- Command modules remain lazily dispatched with stable parser and handler contracts. — `uv run pytest tests/test_cli_command_modules.py -q`
- Commands do not duplicate catalog policy; they translate arguments, call one owning service, and present results.
- Mutating, server, export, migration, publication, and author commands make side effects and trust posture explicit.
