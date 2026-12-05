# Docs layout

The immutable `docs` presentation pack contains Furatena's complete documentation shell and
all built-in view kinds. Its templates were extracted from the proven application layout and
continue to compose framework partials and Chirp UI components rather than duplicating routing,
visibility, search, or content policy.

The home and marketing views import Furatena’s typed Kida components from
`components/marketing.html`. A site can override that template to customize its marketing
buttons, surfaces, and page headers while keeping the packaged views.

Sites can shadow individual template names through `templates/`, `theme/`, or ordered v1 override
packs without modifying this package.
