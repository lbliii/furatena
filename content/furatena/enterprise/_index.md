---
title: Let teams ship at their own pace.
description: Bring independently maintained sources into one catalog. Explore how teams could share a guide while keeping the release each product needs.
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

[Editions](/product/editions/) · [Get started](/start/)
