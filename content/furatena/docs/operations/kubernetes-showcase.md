---
title: Kubernetes Documentation Showcase (Unofficial)
description: Unofficial migration report, link audit, scale benchmarks, and multilingual retrieval results for importing the Kubernetes docs into Furatena.
owner: security-operations
reviewed_at: "2026-12-31"
weight: 90
---

# Kubernetes Documentation Showcase (Unofficial)

> **Unofficial Showcase — Attribution & License Notice**
> This showcase is an independent, unofficial technical demonstration built by Furatena to test large-scale, multilingual documentation imports. **It is not affiliated with, endorsed by, or sponsored by the Cloud Native Computing Foundation (CNCF) or the Kubernetes project.**
> Kubernetes® is a registered trademark of The Linux Foundation. Imported documentation content is copyright **The Kubernetes Authors** and licensed under **CC-BY-4.0** (documentation) and **Apache-2.0** (code samples), sourced from the public `kubernetes/website` repository. No outreach has been sent to the Kubernetes project.

## 1. Migration Report

Furatena imported the `docs` section of `kubernetes/website` (Hugo + Docsy, 17 upstream locales detected) into a native Furatena project (`k8s-5loc-furatena`, 5 representative locales including CJK and RTL Persian) in **3.95 seconds**.

| Locale | Dir | Imported | Missing | Coverage |
|---|---|---:|---:|---:|
| `en` (English) | LTR | 1,784 | 0 | 100.0% |
| `zh-cn` (中文) | LTR | 1,693 | 191 | 89.3% |
| `ja` (日本語) | LTR | 588 | 1,224 | 31.4% |
| `ko` (한국어) | LTR | 564 | 1,235 | 30.8% |
| `fa` (فارسی) | RTL | 164 | 1,620 | 9.2% |
| **Total (5 locales)** | **LTR+RTL** | **4,793** | **4,270** | **`en` fallback** |

### Hugo Shortcode Conversion

- **Converted natively:** 31,731 occurrences across 28 shortcodes (**99.4%** coverage).
- **Graceful fallback:** 188 occurrences across 17 specialized upstream shortcodes (`api-reference` 75, `tutorials` 36, `example` 13, `legacy-repos-deprecation` 12, `feature-gate-table` 9, `dockershim-removal` 9, and 11 others with 2–4 occurrences each).
- **Hugo aliases:** 18 alias redirects captured automatically in `data/url_rewrites.yaml` and `data/redirects.json`.

## 2. Internal Link Audit

- **Internal links scanned:** 30,733
- **Resolved:** 28,658 (**93.2%**)
- **Unresolved references:** 2,075 across 276 unique targets

Almost all unresolved targets fall into two expected categories outside the Markdown `docs/` tree:

1. **Build-time generated API/CLI references** (not stored as Markdown): `/docs/reference/generated/kubernetes-api/v1.38/` (490), `/docs/reference/generated/kubectl/kubectl-commands/` (395), `/docs/reference/kubernetes-api/workload-resources/pod-v1/` (95), and related generated API schemas.
2. **Out-of-scope sections** excluded by the `--section docs` filter: `/releases/version-skew-policy/` (29), `/releases/download/` (20), `/blog/` (20).

## 3. Scale & Multilingual Retrieval Results (Local Mac Mini)

All measurements below were collected **locally on a Mac mini (Apple M6, 32 GB RAM, CPU-only)**.

### Full 17-Locale Scale Benchmark (6,458 Pages)

| Metric | Baseline | Current | Ratio |
|---|---:|---:|---:|
| Search throughput (`search_rps`) | 76.76 req/s | **283.08 req/s** | 3.69× |
| Search p95 latency (`search_p95_ms`) | 399.01 ms | **115.52 ms** | 0.29× |
| Suggest throughput (`suggest_rps`) | 161.57 req/s | **351.19 req/s** | 2.17× |
| Mixed workload (`mixed_rps`) | 205.78 req/s | **427.42 req/s** | 2.08× |
| Catalog load (6,458 pages) | 10.87 s | **10.54 s** | 0.97× |
| Static export (5 locales) | 94.69 s | **47.51 s** | 0.50× |

### Multilingual Retrieval Evaluation (60 Queries across `en`, `zh-cn`, `ja`, `ko`, `fa`)

Comparing Furatena's keyword search against the optional CPU ONNX multilingual embedding prototype (`furatena[embeddings]`, `paraphrase-multilingual-MiniLM-L12-v2`, Apache-2.0) and RRF blend with confidence cutoff:

| Method | All K8s Recall@3 | Non-English Recall@3 (`zh-cn`/`ja`/`ko`/`fa`) | False-Hit Rate (Traps) |
|---|---:|---:|---:|
| Keyword only | 0.35 | 0.389 | 0.75 |
| Built-in ONNX MiniLM alone | 0.21 | 0.250 | 0.08 |
| **Blended (Keyword + MiniLM RRF)** | **0.48** | **0.500** | **0.08** |
| Blended (Keyword + E5-small RRF) | 0.46 | 0.500 | 0.08 |
| Local Ollama `nomic-embed-text` | 0.25 | 0.250 | 0.42 |

## 4. Publishing & Deployment Options (Not Deployed)

This showcase is verified locally and has **not** been deployed. Two target hosts are ready once approved:

- **Static export (GitHub Pages / Cloudflare Pages):** Export the 5-locale site (`47.5 s` build) for zero-server hosting with static HTML, `.md`, `llms.txt`, and `search.json`.
- **Dynamic preview (Railway):** Provision an ephemeral preview service under the `furatena` Railway project to serve live content negotiation (`Accept: text/markdown`), MCP endpoints, and optional `furatena[embeddings]` dense search.
