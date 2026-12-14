---
title: Theme showcase
description: Explore four live Furatena sites and the templates, styles and small interactions that make each one distinct.
layout: marketing_page
type: page
weight: 16
draft: false
lang: en
category: product
---

## Engraving

[Rosettes](https://lbliii.github.io/rosettes/) uses the **Engraving** pack. Choose a different ink, then switch the code sample between Rosettes and Pygments. The illustration changes while the token names stay put.

Three WebP plates share a single frame. A native radio group selects the image and CSS updates the accent color. Another group controls the selector comparison. Both work with JavaScript disabled.

[See the palette controls](https://github.com/lbliii/rosettes/blob/main/site/presentation/engraving/templates/views/home.html) · [Read the pack guide](https://github.com/lbliii/rosettes/tree/main/site/presentation/engraving) · [Open the docs](https://lbliii.github.io/rosettes/docs/) · [Browse the API](https://lbliii.github.io/rosettes/api/)

## Cipher

[Milo](https://lbliii.github.io/milo-cli/) uses the **Cipher** pack. Turn the dial to see one command as a terminal invocation, an MCP request or a discovery entry. Press Feed to print the selected example again.

The poster is inline SVG. The first transcript is HTML. A small script on the homepage updates the dial, trace and paper tape with prepared examples. It never runs a shell command.

[Read the console script](https://github.com/lbliii/milo-cli/blob/main/site/presentation/cipher/scripts/console.js) · [Read the pack guide](https://github.com/lbliii/milo-cli/tree/main/site/presentation/cipher) · [Open the docs](https://lbliii.github.io/milo-cli/docs/) · [Browse the API](https://lbliii.github.io/milo-cli/api/)

## Assembly

[Kida](https://lbliii.github.io/kida/) uses the **Assembly** pack. Assemble the component, then try the misspelled argument. The example pairs the bad call with the diagnostic a developer would see.

The SVG groups the parts of a template call into separate layers. A checkbox controls their position through CSS. Radio buttons switch between a valid call and a recorded diagnostic.

[Inspect the SVG layers](https://github.com/lbliii/kida/blob/main/site/presentation/assembly/templates/partials/art.html) · [Read the pack guide](https://github.com/lbliii/kida/tree/main/site/presentation/assembly) · [Open the docs](https://lbliii.github.io/kida/docs/) · [Browse the API](https://lbliii.github.io/kida/api/)

## Folio

[Patitas](https://lbliii.github.io/patitas/) uses the **Folio** pack. Follow a heading from its Markdown source to a tree node and its HTML output. The product pages open like facing pages of a book.

A picture element serves different renders of the same sculpture on wide and narrow screens. Native inputs select the sample. The stylesheet turns the two columns into a single reading order on phones.

[Explore the type and layout](https://github.com/lbliii/patitas/blob/main/site/presentation/folio/styles/product.css) · [Read the pack guide](https://github.com/lbliii/patitas/tree/main/site/presentation/folio) · [Open the docs](https://lbliii.github.io/patitas/docs/) · [Browse the API](https://lbliii.github.io/patitas/api/)

## Build your own

Start with the [docs layout and a skin](/docs/theming/tokens-and-skin/). Set your name and navigation in `docs.yaml`. Choose a [homepage](/docs/theming/homepages/) and keep the presentation pack in your project.

For a custom reader, share one palette and type scale across your views. Put your navigation in `partials/docs_shell_nav.html` and reuse it on the homepage. Leave the catalog layout in charge of search, sections, page formats and focus mode.

[Override a view](/docs/theming/views-overrides/) · [Inspect a theme](/docs/theming/customization-cli/)
