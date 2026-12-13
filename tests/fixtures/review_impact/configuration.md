---
title: Configuration
description: All Environment configuration options
---

### bytecode_cache

`BytecodeCache(directory, readonly=True)` never creates or modifies files. Pair
it with `auto_reload=False` and a manifest from `Environment.precompile` (or
`kida compile`) to load by template name and ABI tag without hashing source.
A missing manifest entry or an ABI mismatch raises `PrecompiledCacheError`.
`on_mismatch="recompile"` compiles from source in memory instead. Writable
caches ignore `on_mismatch`. The ABI tag ends its Python segment with `t` on a
free-threaded build. See the [API reference](/docs/reference/api/) and
[CLI reference](/docs/reference/cli/).
