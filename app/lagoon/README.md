# Furatena’s Lagoon frontend

Edit the first-party docs layout and product site in `pages/**/*.plume`.
Shared navigation, search fragments, page actions and the document shell in
`pages/catalog` generate the corresponding files in
`src/furatena/catalog/_templates`. Theme views map to templates in both `app/theme` and `src/furatena/themes/docs`.
The error page goes to the catalog’s error template and the specimen goes to
the site’s article override. The toolbar and homepage example are standalone
Plume pages with fully rendered output in `specimens/`. Keep those examples outside the application and packaged template roots.

Run `sh app/lagoon/render.sh` after edits. Commit the generated templates with
the source. Use `sh app/lagoon/render.sh --check` for a read-only comparison or
`make plume-check` to also exercise clean generation and errors in a scratch tree.
The first run uses uv to fetch the Plume revision and Kida version pinned in
`build.py` for a separate free-threaded Python 3.14 environment.

## How a hosted page works

- Declare the data the layout reads as Plume inputs. Record types describe
  the fields used by that view. Plume checks the layout at build time.
  These declarations do not validate request data at runtime.
- Write the dynamic HTML and blocks in `@layout`. The compiler keeps the
  validated Kida expressions for the live request or export. Chirp supplies
  data, filters, URLs, authorization, and fragment selection.
- Declare inheritance and macro imports in `host.toml`. A block such as
  `{% block host_doc_article %}{% end %}` links a shared partial from
  `slots`. The optional `host_preamble` positions imports after leading
  comments. The aliases are forwarding views.
- The host owns the nonce-bearing scripts and pre-serialized JSON-LD in `host/`, the browser runtime
  in `partials/docs_runtime_scripts.html`, and the shared directive and print runtimes.
  Keep server behavior there. Routes, effects and data loading cannot be
  declared on hosted pages.

The application, frozen catalog and static exporter use the checked-in
templates. Plume RC1 requires a newer Kida than the current Chirp dependency
chain accepts, so deploying and installing Furatena do not require Plume.
Custom themes and the separate vanilla layout retain their existing contract.

## Gilded and Engraved

Gilded is the default finish for the Furatena homepage and reader. The gold
overlay and each Valley landscape share a 900 × 300 viewBox. Keep their crop
and position identical so the rings stay centered on the sun and moon.

For a special release, add `data-lagoon-finish="engraved"` to the relevant
hero or its page wrapper in the Plume source. This selects the standalone
contour art for that page in both themes. Leave the shell unchanged so the
choice ends when the reader navigates away. The skin ships all six SVGs
and the decorative ribbon under `src/furatena/themes/lagoon/skin`.
