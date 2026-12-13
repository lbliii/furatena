---
title: One product. Several right answers.
description: A developer on a released version needs the instructions for that version. Give every release a stable link and make the moving branch explicit.
layout: marketing_page
type: page
weight: 22
draft: false
lang: en
keywords:
- Editions
- Versioned documentation
category: product
---

## The command depends on the edition.

Switch between a branch and two released tags in this illustrative CLI guide.

::::{tabs}
:::{tab} Latest
Branch / main

**Connect a workspace**

A new profile flag is under development. The default page follows the branch.

```text
canopy connect --profile coast
```
:::{/tab}
:::{tab} v3.1
Release / v3.1

**Connect a workspace**

This team points its stable alias at the released tag. The profile flag is unavailable.

```text
canopy connect --region west
```
:::{/tab}
:::{tab} v2.8
Release / v2.8

**Connect a workspace**

Older clients use a different subcommand. Keep this link with the installed version.

```text
canopy link --region west
```
:::{/tab}
::::{/tabs}

1. **Choose a source** Use a branch for work in progress and an immutable tag for a shipped version.
2. **Pin a release** Point stable at a selected release. Share the edition link with a customer.
3. **Explain support** Keep preview material out of broad results. Automated nightly promotion remains a proposal.

[Technical support](/use-cases/technical-support/) · [Get started](/start/)
