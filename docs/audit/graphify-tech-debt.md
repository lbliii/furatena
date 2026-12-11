# Graphify tech-debt report

Status: planning record. This note does not change catalog, CLI, or render behavior.
Package Python is unchanged. Evidence is `docs/audit/graphify-baseline.md` from Graphify
`0.9.112` at `57910c00ee61`: 258 modules, 3,892 import statements, 11,351 nodes,
39,434 edges. Import findings are from the AST scan. Call hubs are not Python
architecture: the top ten are minified names in `catalog/vendor/mermaid.min.js`.

| Priority | Finding | Impact | Effort | Next step |
| --- | --- | --- | --- | --- |
| 1 | Catalog imports `furatena.cli.main._build_parser` from docs inventory and reference | Medium | Low | Give reference generation a public parser builder and drop the two internal-import rows |
| 2 | One component cycle: catalog, cli, and themes | Medium | Medium | Remove the catalog → cli back edge (14 imports); keep themes on the catalog surface |
| 3 | 51-module import cycle inside `furatena.catalog` | High | High | Make `content_ir` and `config` imports one-way, then remeasure |
| 4 | Private Chirp imports: `_db_var` and `resolve_app` | Medium | Medium | Replace with public Chirp APIs and delete the two boundary rows |
| 5 | 152 Patitas imports, mostly directives and content IR | Medium | Medium | Inventory the Patitas symbols Furatena needs before adding a facade |
| 6 | Graphify call hubs are vendored Mermaid | Low | Low | Exclude `catalog/vendor` before treating call hubs as code structure |
