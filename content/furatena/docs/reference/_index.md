---
title: "Furatena API, CLI and configuration reference"
owner: platform-docs
reviewed_at: "2026-07-07"
description: "Look up an HTTP endpoint, command flag, Python signature or configuration key for a documentation project."
draft: false
weight: 50
lang: en
type: doc
category: reference
icon: code

cascade:
  type: doc
nav_title: "Reference"
---

For a command, start with the [CLI reference](/docs/reference/cli/).
For a default value, use the [generated options](/docs/reference/generated-cli-config/).
For integrations, browse the [HTTP API](https://furatena.dev/http/) or [Python modules](https://furatena.dev/api/).

## Pages

| Page | Covers |
|------|--------|
| [[docs/reference/cli|CLI reference]] | Subcommands and flags |
| [[docs/reference/generated-cli-config|Generated CLI and configuration reference]] | Every parser option, field, default, and environment control |
| [[docs/reference/integrator-operations|Integrator and operations reference]] | MCP, sidecars, diagnostics, access, deployment, and source health |
| [[docs/reference/docs-yaml|docs.yaml]] | App, theme, site, views |
| [[docs/reference/mounts-yaml|docs.yaml (inline mounts)]] | Content mounts and federation |
| [[docs/reference/public-surface-inventory|Public surface inventory]] | Machine-readable documentation coverage |
| [[docs/reference/components|Kida component reference]] | Button links, cards, callouts, and keyboard tabs |
| [[docs/reference/glossary|Glossary]] | Furatena vocabulary |

## Machine-readable exports

[Follow one heading into the catalog](/docs/get-started/one-edit/#find-the-same-edit)
or inspect the files this site publishes.

| URL | Description |
|-----|-------------|
| [OpenAPI specification](/reference-data/openapi.json) | Inputs and response schemas for the [hosted HTTP API](https://furatena.dev/http/) |
| [Operation index](/catalog/api-operations.json) | Operation IDs, source information, and page links |
| [CLI reference](/reference-data/cli-reference.json) | Commands, flags, and defaults from the parser |
| [Python reference](/reference-data/python-reference.json) | Modules and signatures from the [hosted Python reference](https://furatena.dev/api/) |
| [`/catalog.json`](/catalog.json) | DCP v3 document graph |
| [`/search.json`](/search.json) | Keyword search index |
| [`/tools.json`](/tools.json) | Agent tool manifest |
| [`/llms.txt`](/llms.txt) | LLM-friendly page list |

Schema details: [Document Catalog Protocol](https://github.com/lbliii/furatena/blob/main/docs/DCP.md) in the repository.
