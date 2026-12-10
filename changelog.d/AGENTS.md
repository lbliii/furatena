<!-- generated from .stewards/manifest.toml — edit the manifest, not this file -->

# Steward: changelog

Owns: code: `changelog.d/` · tests: `scripts/check_changelog_fragments.py` · docs: `CHANGELOG.md`, `changelog.d/README.md`
- Configured Towncrier fragments produce a valid unreleased draft. — `make changelog-draft`
- Use `ISSUE.TYPE.md` and configured added, changed, deprecated, removed, fixed, or security categories.
- Fragments are complete sentences that name user or operator impact; they do not substitute for docs or migration notes.
