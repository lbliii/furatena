# Docs layout

The immutable `docs` presentation pack contains Furatena's complete documentation shell and
all built-in view kinds. Its templates were extracted from the proven application layout and
compose Furatena’s Kida partials for breadcrumbs, catalog rails, page navigation and page
actions. Routing, visibility, search and content policy remain in the catalog.

The home and marketing views import Furatena’s typed Kida components from
`components/marketing.html`. A site can override that template to customize its marketing
buttons, surfaces, and page headers while keeping the packaged views.

Sites can shadow individual template names through `templates/`, `theme/`, or ordered v1 override
packs without modifying this package.

## Shared assets

The Docs runtime lives in `src/furatena/themes/furatena/assets/js/` alongside the core
CSS and icons. The layout can run with no skin. A skin can supply its own scripts
under the existing trust rules. It inherits each built-in file it leaves out.
Put shared behavior in Docs core and register skin-specific behavior with
`FuraDocs.enhance.register`. Keep the scripts in the core package so the layout
manifest stays template-only.
