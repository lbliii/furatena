---
title: Examples you can copy
description: Try the building blocks of this site and copy their Markdown into a guide.
weight: 60
---

# Examples you can copy

Use the Copy button on a Markdown block. Paste it between blank lines in a guide
and save. Edit `examples.md` in `content/docs/reference/` to change this page.

## Linked cards

Change a label in `content/docs/_index.md`. Follow the card to confirm where it leads.

@@CARDS@@

```markdown
@@CARDS@@
```

## Steps and a tip

Add a third step to `content/docs/get-started.md` that tells the reader what to verify.

@@STEPS@@

@@TIP@@

```markdown
@@STEPS@@

@@TIP@@
```

## Tabs

Choose a preview method. Try the arrow keys while a tab has focus.
Edit the labels in `content/docs/get-started.md`.

@@TABS@@

````markdown
@@TABS@@
````

## A warning

Edit the warning in `content/docs/guides/check-a-guide.md`.
Tell the reader what to do next.

@@WARNING@@

```markdown
@@WARNING@@
```

## Expected output

In [Write a guide](/docs/guides/write-a-guide/), the Python example prints
the number of steps. Pair it with an output block so readers can compare
their result. Change the list and the expected count together.

@@COUNT_EXAMPLE@@

````markdown
@@COUNT_EXAMPLE@@
````

## Page order

In this file’s [front matter](/docs/reference/frontmatter/), change `weight` from
`60` to `40`. This page moves above **Front matter** in Reference. Restore
`60` to put it back.

[Make it yours](/docs/guides/make-it-yours/) when you’re ready to replace the examples.
