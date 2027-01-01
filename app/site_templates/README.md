# Furatena’s site templates

Edit the first-party docs layout and product site in `pages/**/*.plume`.
Shared navigation, search fragments, page actions and the document shell in
`pages/catalog` generate the corresponding files in
`src/furatena/catalog/_templates`. Theme views map to templates in both `app/theme` and `src/furatena/themes/docs`.
The error page goes to the catalog’s error template and the specimen goes to
the site’s article override. The toolbar and homepage example are standalone
Plume pages with fully rendered output in `specimens/`. The retired design
showcase compiles to a Kida partial in
`specimens/gilded_design.html` for reference. Keep these examples outside
the application and packaged template roots.

Run `sh app/site_templates/render.sh` after edits. Commit the generated templates with
the source. Use `sh app/site_templates/render.sh --check` for a read-only comparison or
`make plume-check` to also exercise clean generation and errors in a scratch tree.
The first run uses uv to fetch the Plume and Kida releases pinned in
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
  in `catalog/_templates/runtime/`, and the shared directive and print runtimes.
  The Docs include `partials/docs_runtime_scripts.html` composes these resources.
  Keep server behavior there. Routes, effects and data loading cannot be
  declared on hosted pages.

The application, frozen catalog and static exporter use the checked-in
templates. The site pins the published Plume 0.5.1 compiler in its isolated
build environment. The compiler and the host both use Kida 0.17.1. Installing
or serving Furatena does not require the Plume package.
The compiler also emits the licensed Plume Motion assets for the opt-in
`runtime/motion.html` include. Keep them in sync with `make plume-check`.
Custom themes and the separate vanilla layout retain their existing contract.

## Checking a compiler upgrade

Run `make plume-check` to verify every generated file, exercise separate
header and modes renders, and confirm that a valid local Plume interaction
is rejected in a hosted view. Run `make ci-browser` and `make ci-export` for
the reader and the deployed subpath.

Plume RC2 keeps the toolbar header in `page.plume` so `modes` remains
independently callable. The skipped header warning is expected. The check
splits the toolbar in a temporary directory, compares the full header and
each named block, then folds it back to the exact original bytes. It repeats
this check with edits inside and outside `modes`.

For a toolbar split with RC1, start again from the standalone source. If
your edits exist only in the split project, fold a trusted copy using RC1
first. Keep the original hosted sources and `host.toml` together. Chirp
supplies their globals, routes and CSP-protected scripts.

## Gilded and Engraved

Gilded is the default finish for the Furatena homepage and reader. The gold
overlay and each Valley landscape share a 900 × 300 viewBox. Keep their crop
and position identical so the rings stay centered on the sun and moon.

For a special release, add `data-docs-finish="engraved"` to the relevant
hero or its page wrapper in the Plume source. This selects the standalone
contour art for that page in both themes. Leave the shell unchanged so the
choice ends when the reader navigates away. The skin ships all six SVGs
and the decorative ribbon under `app/theme/site/skin`.
