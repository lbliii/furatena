---
title: Check a guide
description: Catch a broken bookmark even when the site builds successfully.
weight: 70
---

# Check a guide

Someone bookmarked **Count the steps** in [Write a guide](/docs/guides/write-a-guide/).
The starter saved that destination in `questions.json`. This exercise works even
if you skipped the first edit.

## Check the original

In a second terminal, run both commands from your project folder.

```sh
@@BUILD@@
@@SITE_EVALS@@
```

Look for **link: passed**. The check found the bookmarked heading in the built HTML.
**Skipped** means this run didn’t test browser search, ask an agent or execute code.

@@WARNING@@

## Break the bookmark

In `content/docs/guides/write-a-guide.md`, change the heading **Count the steps**
to **Count each step**. Leave the saved question alone. Repeat both commands.

The site builds, but the check reports **link: failed**. The page exists and
the old `#count-the-steps` destination is gone. The Pages workflow would stop
before uploading this site.

## Repair it

Restore the original heading, save and run both commands again.
When the link passes, [make this site yours](/docs/guides/make-it-yours/).

## Optional exercise with trusted code

A working bookmark can lead to incorrect instructions. In a trusted local copy,
review **every** Python example in the guide first. Code runs with your permissions.
If you approve, change the expected output from `2` to `3` and run the commands below.

```sh
@@BUILD@@
@@SITE_EVALS@@ --run-reviewed content/docs/guides/write-a-guide.md
```

The link passes but the example fails. Restore `2` and repeat to verify the fix.
The starter workflow never runs these examples automatically.

## Still stuck?

[Report a starter problem](https://github.com/lbliii/furatena/issues/new?template=starter.yml).
The project README explains how to recover and share a local version report.
Use the sample guide. Omit your own content, file paths, credentials and logs.

Edit this lesson in `content/docs/guides/check-a-guide.md`.
