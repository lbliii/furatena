---
title: Reference
owner: platform-docs
reviewed_at: "2026-07-07"
description: HTTP API, command-line options, Python signatures, and configuration
draft: false
weight: 50
lang: en
type: doc
category: reference
icon: code

cascade:
  type: doc
---

:::{cards}
:columns: 3
:gap: medium

:::{card} HTTP API
:icon: code
:link: /http/
Search the catalog and retrieve a document. Choose Try API on enabled operations to send a real request.
:::{/card}

:::{card} Command line
:icon: terminal
:link: /docs/reference/generated-cli-config/
Find a fura command, check its options, and look up configuration defaults.
:::{/card}

:::{card} Python
:icon: book-open
:link: /api/
Browse modules, signatures, and docstrings extracted from the package.
:::{/card}

:::{/cards}

Start with [keyword search](/http/furatena/searchdocuments/). On a live server, enter `installation` for `q`. Copy a result ID into [document retrieval](/http/furatena/retrievedocument/) to read the page. Local preview builds a request without sending it.

## Pages

| Page | Covers |
|------|--------|
| [[docs/reference/cli|CLI reference]] | Subcommands and flags |
| [[docs/reference/generated-cli-config|Generated CLI and configuration reference]] | Every parser option, field, default, and environment control |
| [[docs/reference/integrator-operations|Integrator and operations reference]] | MCP, sidecars, diagnostics, access, deployment, and source health |
| [[docs/reference/docs-yaml|docs.yaml]] | App, theme, site, views |
| [[docs/reference/mounts-yaml|mounts.yaml]] | Content mounts and federation |
| [[docs/reference/public-surface-inventory|Public surface inventory]] | Machine-readable documentation coverage |
| [[docs/reference/components|Kida component reference]] | Button links, cards, callouts, and keyboard tabs |
| [[docs/reference/glossary|Glossary]] | Furatena vocabulary |

## Machine-readable exports

| URL | Description |
|-----|-------------|
| [OpenAPI specification](/reference-data/openapi.json) | Public GET operations, inputs, and response schemas |
| [Operation index](/catalog/api-operations.json) | Operation IDs, source information, and page links |
| [CLI reference](/reference-data/cli-reference.json) | Commands, flags, and defaults from the parser |
| [Python reference](/reference-data/python-reference.json) | Modules, symbols, and signatures from the source |
| [`/catalog.json`](/catalog.json) | DCP v3 document graph |
| [`/search.json`](/search.json) | Keyword search index |
| [`/tools.json`](/tools.json) | Agent tool manifest |
| [`/llms.txt`](/llms.txt) | LLM-friendly page list |

Schema details: [Document Catalog Protocol](https://github.com/lbliii/furatena/blob/main/docs/DCP.md) in the repository.
