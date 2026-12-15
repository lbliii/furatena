---
title: First Fragment App
description: Build a small htmx-backed Chirp app with Page, Fragment, forms, tests, and chirp check
---

## Build And Run

::::{steps}
:::{step} Create the project files

Make the project directory and its template/test folders:

```bash
mkdir notes-app
cd notes-app
mkdir templates tests
```
:::{warning}
Rename the `notes_list` block but forget to update the matching
`Page("notes.html", "notes_list", ...)` call and `chirp check` reports the
missing block at startup — before a request ever runs — instead of letting htmx
swap an empty or wrong response into the page.
:::
:::{/step}
:::{step} Run it

Start the dev server:

```bash
python app.py
```
:::{/step}
::::{/steps}
