---
title: Catch a breaking change before readers do.
description: Compare OpenAPI descriptions, inspect the affected operations and update the guide that shows developers what to send.
layout: marketing_page
type: page
weight: 25
draft: false
lang: en
keywords:
- API changes
- API documentation
category: product
---

## Follow a field change through the docs.

A fictional exports API makes a previously optional field mandatory. Inspect each step.

::::{tabs}
:::{tab} Before
POST /exports · v1

**Schedule an export**

An existing client can request an export with just a format.

```text
{ "format": "csv" }
```
:::{/tab}
:::{tab} After
POST /exports · v2

**The destination is now required**

A reader following the old guide would omit a required field.

```text
required: [format, destination]
```
:::{/tab}
:::{tab} Guide
Request example · v2

**Show a complete request**

Update the example and test it against the new API before publishing.

```text
{
  "format": "csv",
  "destination": "archive"
}
```
:::{/tab}
::::{/tabs}

1. **Compare specifications** Use fura api-diff to see which operations changed between specifications.
2. **Review consuming guides** Find the tutorials and reference examples that rely on the old request shape.
3. **Test the next request** Run examples in your own sandbox and keep the prior edition available to existing integrators.

[Editions](/product/editions/) · [Get started](/start/)
