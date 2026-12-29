---
title: Get started
description: Add a step to a guide and find it in search.
weight: 20
---

# Get started

A reader runs `mkdir reports`. Nothing appears on screen. Did it work?
Give them a way to check. You’ll edit [Write a guide](/docs/guides/write-a-guide/) in this project.

## Edit the guide

@@STEPS@@

```markdown
## Add a checkpoint

Show readers how to tell a command worked.
After `mkdir reports`, ask them to run `ls` and look for `reports`.
```

@@TIP@@

## Preview your change

If you already have the live preview open, saving updates it automatically.
Otherwise, choose how to preview the site from your project folder.

@@TABS@@

## Find the new section

Open **Search**, enter `Add a checkpoint` and choose **Write a guide**.
You’ll land on the new heading. Copy the heading link and open it in a new tab.

## See what readers get

In another terminal, build from the project folder.

```sh
@@BUILD@@
```

Open `public/docs/guides/write-a-guide.md` and look for the same heading.
This reader copy omits front matter. Always edit the original in `content/`.
The heading also appears in `public/catalog.json` under `add-a-checkpoint`
so tools can link to it.

[Check a guide](/docs/guides/check-a-guide/) to see what happens when a heading changes.

## Try another edit

Open `content/docs/get-started.md`. Change this sentence and save.
The steps, tip and tabs on this page are [examples you can copy](/docs/reference/examples/).
