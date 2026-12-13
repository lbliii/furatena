---
title: Choose a Bengal stack project
description: Start with documentation publishing, an interactive web app or one Python library.
weight: 3
---

## Publish documentation

[Use Furatena](/docs/get-started/one-edit/) to publish a guide and check the
same change in search and machine-readable output. Keep the publisher in a
separate environment from the products it documents.

## Build an interactive application

[Start with Chirp](https://lbliii.github.io/chirp/docs/get-started/) to return
a full page and a fragment from one template. The application owns its HTML,
Kida components and CSS.

## Use a library directly

- [Kida](https://lbliii.github.io/kida/) — Kida checks named arguments and literal values against the component definition. Use named slots for the parts each caller supplies. Install `kida-templates`.
- [Pounce](https://lbliii.github.io/pounce/) — Run the app locally, watch the first chunk arrive and check what happens to open requests during shutdown. Install `bengal-pounce`.
- [Patitas](https://lbliii.github.io/patitas/) — Patitas turns Markdown into a typed tree. Inspect its structure, collect links or build a table of contents before rendering HTML. Install `patitas`.
- [Rosettes](https://lbliii.github.io/rosettes/) — Render a snippet and compare its token classes with the selectors in your Pygments stylesheet. Install `rosettes`.
- [Zoomies](https://lbliii.github.io/zoomies/) — Zoomies handles protocol state. Your event loop delivers datagrams, drives timers and sends the resulting packets. Install `bengal-zoomies`.
- [Milo](https://lbliii.github.io/milo-cli/) — Declare parameters once and use the same function from a terminal or an MCP client. Check both interfaces before publishing. Install `milo-cli`.
- [Plume](https://github.com/lbliii/plume) — Keep the data, layout and interactions together. Validate the file before connecting a handler or starting a server. Install `plume-pages`.

## Maintain an existing integration

Chirp UI is deprecated. The [Chirp UI reference](https://lbliii.github.io/chirp-ui/docs/) covers existing
components and assets. Check the versions your application uses before replacing a field.
