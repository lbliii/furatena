---
title: Give support a link that stays right.
description: A newer command can be the wrong fix. Start with the customer’s installed release, then share a guide that matches it.
layout: marketing_page
type: page
weight: 26
draft: false
lang: en
keywords:
- Technical support
- Troubleshooting
category: product
---

## The same error, two different fixes.

A sample support ticket for the fictional Canopy CLI. Pick an installed version before suggesting a command.

::::{tabs}
:::{tab} Ticket
Support / Connection failed

**“The command doesn’t exist.”**

The developer followed the newest guide. Ask for their version before suggesting a fix.

```text
canopy --version
```
:::{/tab}
:::{tab} v2.8
Pinned guide / v2.8

**Use the older command**

This version predates the connect command. Share the guide for the installed release.

```text
canopy link --region west
```
:::{/tab}
:::{tab} v3.1
Pinned guide / v3.1

**Check the region**

This version supports connect. Include the region from the matching example.

```text
canopy connect --region west
```
:::{/tab}
::::{/tabs}

1. **Ask for the version** Confirm which release and operating environment the customer uses.
2. **Send the section** Link to the relevant heading in the matching edition.
3. **Record the gap** If the question comes up again, improve the guide and add it to your evaluation set.

[Editions](/product/editions/) · [Get started](/start/)
