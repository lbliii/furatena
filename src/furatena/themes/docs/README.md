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

Docs uses the Furatena framework templates `runtime/reader.html` and
`runtime/shell.html`. Any layout can use them. Furatena ships the scripts and
component styles in `catalog/browser_assets/`. The Docs compatibility include
keeps existing script URLs and loads Lagoon’s script only for the Lagoon skin.
Register additional behavior with `FuraDocs.enhance.register`.
