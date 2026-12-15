---
title: Views and overrides
description: Choose page features, add reading tools to guides, and override individual templates
draft: false
weight: 20
lang: en
type: doc
tags: [templates, views, kida]
category: theming
---

A site uses one layout and can mix several page types. For example, a product
homepage can link to a blog and a set of guides. Use the `home` view for the
homepage, `page` for posts and `doc` for guides. Each view can use Furatena’s
shared tools, and a skin can change how they look.

## Add reading tools to guides

Select Vanilla in `docs.yaml` to start with native links and search forms.

```yaml
presentation:
  layout: vanilla
```

Create `templates/views/doc.html` alongside `docs.yaml`. Keep Vanilla’s article
and outline, then add the reader controls and their scripts.

```jinja
{% extends "layouts/base.html" %}
{% block outline %}{% include "partials/toc.html" %}{% end %}
{% block content %}
<div data-reader-article>{% include "partials/article.html" %}</div>
{% include "partials/reader_tools.html" %}
{% end %}
{% block body_after %}{% include "runtime/reader.html" %}{% end %}
```

Open a guide and choose **Focus mode** to hide the sidebar and outline.
Choose **Show navigation** to bring them back. The homepage and posts keep
their existing controls. No skin is required.

For a post that needs only a search dialog, add a button with the
`data-fura-search` attribute and include `partials/search_modal.html` in the
page. Include `runtime/search.html` in `body_after`. The reader already includes
the search script, so load it only once. If navigation replaces the page content
without reloading the shell, put the scripts in the persistent shell and keep
each view’s controls in `#page-root`.

## How Furatena finds a template

Kida uses the first matching template. Project files in `templates/` take
priority, followed by the ordered override packs, the configured theme template
directory and the project’s `theme/` directory. Furatena then checks the selected
layout, any platform theme and finally the framework defaults in `catalog/_templates/`.

## Override one file

To change sidebar markup without copying the whole theme:

```
app/templates/partials/docs_sidebar.html   # wins over framework default
```

Or shadow via theme pack path:

```
app/theme/templates/partials/docs_shell_nav.html
```

## Override a view

Per-slug in `docs.yaml`:

```yaml
overrides:
  docs/get-started/installation: views/landing.html
```

Or per-page front matter:

```yaml
view: views/page.html
```

## View kinds vs templates

Authors set **`layout:`** (view kind). Developers register templates in the **`views:`** map.
See [[docs/concepts/views-and-shell|Views and shell]].

## Directives

Directive HTML lives in `catalog/_templates/directives/`. Shadow individual directives under
`theme/templates/directives/` when markup changes are required.

## Lint

`fura check` validates Kida view templates against context contracts in `catalog/view_lint.py`.

## Related

- [VIEWS.md](https://github.com/lbliii/furatena/blob/main/docs/VIEWS.md)
