---
title: Test the guide for each release.
description: A search can find the right guide for one team and the wrong version for another. See how two teams could check the same question against different releases.
layout: marketing_page
type: page
weight: 28
draft: false
lang: en
keywords:
- Enterprise
- Product families
category: product
---

## Two products share one network guide.

This local planning pilot uses synthetic releases. Select a team to see why its dependency stays available. The example illustrates a proposed workflow for shared guides.

::::{tabs}
:::{tab} Robotics
Stable / Robotics 4.2

**Keep the compatible guide**

The controller still depends on Networking 2.8. A newer guide has different instructions.

```text
Robotics 4.2  →  Networking 2.8
```
:::{/tab}
:::{tab} Compute
Nightly / Compute

**Hold the last passing build**

The next nightly failed validation. Keep the previous build with Networking 3.1.

```text
Compute 1212  →  Networking 3.1
```
:::{/tab}
:::{tab} Field support
Collection / Both products

**Preserve both answers**

The right section depends on the product. Ask which one the reader has before recommending a command.

```text
Robotics 4.2  →  Networking 2.8
Compute 1212  →  Networking 3.1
```
:::{/tab}
::::{/tabs}

1. **Available today** Combine public sources, publish immutable artifacts and inspect a versioned catalog.
2. **In the local pilot** Preview release choices, dependency holds and incomplete collections without changing a live site.
3. **On the roadmap** Delegated organization access, private cross-team search and managed MCP hosting remain proposed capabilities.

## What can teams check today?

Ask “Which networking guide do I need?” in each product’s preview. Record the expected URL for Robotics and the one for Compute separately. A change to one product can then fail its own [release check](/use-cases/release-checks/) without changing what counts as a good result for the other.

Run these checks in your own CI. Review the returned passages with each team before publishing. The pilot illustrates how to coordinate those decisions across products.

[Editions](/product/editions/) · [Get started](/start/)
