## Reading this baseline

`furatena.catalog` is the coupling hub: 169 imports in and 19 out. The heaviest edge is `furatena.cli` → `furatena.catalog` (167). The only component cycle is catalog, cli, and themes. The back edge to break is catalog → cli (14), starting with `furatena.cli.main._build_parser` in the docs inventory and reference generators.

The largest module cycle is 51 modules inside catalog. Component grain is only four names, so that cycle is the real split. Next step: make `content_ir` and `config` import one way.

Worst private reach is two Chirp sites: `static_export.py` sets `chirp.data.database._db_var`, and `check.py` calls `chirp.cli._resolve.resolve_app`. Next step: replace both with public Chirp APIs and delete the baseline rows.

Graphify's top call hubs are minified functions in `catalog/vendor/mermaid.min.js`. Use the AST import table for architecture. Next step: exclude that vendor tree before reading call hubs. Patitas accounts for 152 of the foreign imports; inventory that surface before adding another facade.
