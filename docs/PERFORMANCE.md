# Performance benchmarks

Run the repeatable catalog benchmark with free-threaded Python:

```bash
make benchmark
```

Benchmark retrieval quality and cost against the versioned known-answer corpus:

```bash
make retrieval-benchmark
make retrieval-benchmark BENCHMARK_ARGS="--repeats 5 --limit 12 --output benchmarks/retrieval-baseline.json"
```

The retrieval report compares keyword-only ranking, TF-IDF-only ranking,
additive hybrid fusion, and keyword-guarded hybrid reranking. Each mode reports
Recall@3, MRR, no-result rate, median query latency, estimated index memory, and
serialized index size. The same run verifies mount, edition, tag, URL-prefix,
and public/private access filters for every algorithm.

`reranked_hybrid` is the default. It preserves deterministic keyword ordering
when lexical evidence exists, then uses semantic matches as fallback. Tuning
controls are the result `limit`, semantic candidate limit (`max(limit * 3,
64)`), ranking mode (`keyword_guarded` or `additive`), and the five filters
listed above. The benchmark rejects candidate rerankers that reduce measured
quality even when they are technically valid.

Read the quality measures separately. Recall@3 is the share of answerable
questions with an accepted target in the first three hits. Mean reciprocal
rank (MRR) averages the reciprocal of the first accepted rank, counting a miss
as zero. The no-result rate here covers only questions explicitly marked
`no_results`. It is not the fraction of all reader queries that failed.
[Scoring implementation](../src/furatena/catalog/retrieval_metrics.py) · [Citation checks](AGENT_WORKFLOWS.md#verify-a-retrieval-change)

The committed `benchmarks/retrieval-baseline.json` records the selected
free-threaded baseline and every quality, cost, and filter result. Latency is
informational across machines; quality and filter outcomes are deterministic
contracts covered in fast CI.

The command measures full index, body-only incremental reindex, full freeze,
`/catalog/query.json`-equivalent graph queries, and ranked search against two isolated
corpora: a copy of the Furatena dogfood documentation and a deterministic synthetic
corpus. Cold operations construct fresh state; warm query/search operations perform one
warmup and report per-operation time. Each result includes every sample and its median.

Tune the corpus and sample counts without editing the harness:

```bash
make benchmark BENCHMARK_ARGS="--synthetic-pages 1000 --repeats 5 --query-iterations 25"
```

The harness refuses a GIL-enabled interpreter. `make benchmark` sets `PYTHON_GIL=0`
through the shared `UV_RUN` command, matching CI and production validation. Results are
informational rather than pass/fail thresholds because host hardware and load materially
affect wall-clock time. The committed `benchmarks/catalog-baseline.json` captures the
initial methodology, environment, samples, and medians; regenerate it after intentional
performance work:

```bash
make benchmark BENCHMARK_ARGS="--output benchmarks/catalog-baseline.json"
```

## Live public HTTP reads

Run the in-process comparison from the checkout root. Use the same benchmark
script with both source trees and the same locked environment.

```bash
export PYTHON_GIL=0 PYTHONHASHSEED=1 SOURCE_DATE_EPOCH=1700000000
baseline=$(mktemp -d)
git archive 65b4ef66 src | tar -x -C "$baseline"
PYTHONPATH="$baseline/src" uv run python benchmarks/live_backend.py
PYTHONPATH="$PWD/src" uv run python benchmarks/live_backend.py
```

The benchmark serves 1,000 deterministic linked pages in preview mode with
one indexing worker, autodoc off and no frozen files. It warms the HTTP stack
with a robots request and records each first read separately. It then times
21 sequential rounds with Chirp's test client, checking the response bytes
outside the timer. A round sums one GET per row below. An additional series
uses a different search string on each request.

Free-threaded CPython 3.14.8 on arm64 macOS 27.2.1 produced these times in
milliseconds. Each column shows the median of three runs, using the median
within each run for repeated requests. All six body digests matched across
revisions.

| Request | First before | First after | Warm before | Warm after |
| --- | ---: | ---: | ---: | ---: |
| `/catalog.json` | 52.557 | 50.660 | 27.701 | 0.102 |
| `/catalog/query.json?tag=benchmark` | 12.799 | 12.766 | 2.954 | 0.093 |
| `/search.json` | 14.662 | 18.032 | 14.423 | 0.115 |
| `/search.json?q=documentation` | 7.111 | 5.924 | 5.853 | 0.115 |
| `/structure.json` | 6.720 | 4.000 | 6.626 | 0.104 |
| `/llms-full.txt` | 8.429 | 6.751 | 6.808 | 0.103 |

The median warm round fell from 65.895 ms to 0.641 ms (102.8×). Distinct
searches fell from 5.560 ms to 4.922 ms. The first search index request took
longer in this sample, with substantial variation between runs.
These measurements exclude network transfer, HTML rendering and production
traffic variability. Large exports account for much of the warm gain.

Each app retains up to 128 encoded responses and 32 MiB of bodies per local
catalog generation. Entries vary by edition and mount policy. Concurrent
requests for the same representation share one render. Frozen files take
precedence. Privileged subjects, remote catalogs, scoped searches and HTTP
QUERY requests bypass the response cache.
Batch access checks reuse decisions only within one subject and permission
and still check the policy of each page in an allowed mount.
[HTTP checks](../tests/test_chirp_docs_graph_query.py) ·
[Cache checks](../tests/test_live_artifact_cache.py)

## First and distinct searches on a frozen site

Build the site once from the same checkout for both implementations. Use
the frozen search script from the updated tree for both runs.

```bash
export PYTHON_GIL=0 PYTHONHASHSEED=1
uv run fura build --catalog-only --workers 2
baseline=$(mktemp -d)
git archive 10aa761f src | tar -x -C "$baseline"
PYTHONPATH="$baseline/src" uv run python benchmarks/frozen_search.py
PYTHONPATH="$PWD/src" uv run python benchmarks/frozen_search.py
```

[The benchmark](../benchmarks/frozen_search.py) sends a readiness request
through Chirp's in-process client, then requests `installation` and 20 more
distinct terms per route. Each run uses a fresh app with one worker. The
timer excludes app startup, network transfer and client-side JSON decoding.

Current local catalogs precompute TF-IDF weights during a freeze. Keep
`semantic.tfidf` beside `semantic.json` in the frozen directory for fast
first searches and missing-page suggestions. This private file stays out
of the static export. If it is absent, stale or damaged, the first semantic
request builds the weights in memory, as in the measurements below.
Measure catalog build time, storage and startup alongside request latency.

The live `fura serve` command prepares scoring from current source alongside
startup checks. On all-local sites it also prepares the link graph used
by missing-page suggestions. The first launch after a text change can take longer. Later
launches reuse `author.tfidf` in the runtime state directory (by default
`.docs-cache`) only when its fingerprint matches the live passages. Keep
this directory private because the vocabulary can contain draft terms.
Deleting the file is safe. The next launch rebuilds it from source.

The table shows median milliseconds across three runs on arm64 macOS
27.2.1, free-threaded CPython 3.14.8, with 424 frozen pages. The last two
columns use each run's median over the 20 distinct follow-up queries.

| Route | First before | First after | Distinct before | Distinct after |
| --- | ---: | ---: | ---: | ---: |
| `/search.json` | 17.668 | 7.210 | 48.348 | 4.619 |
| `/search/semantic` | 66.397 | 54.959 | 50.149 | 6.757 |

All sampled result IDs, ordering and scores matched. Snippets can differ
because they use the indexed plain text when available. This avoids opening
syntax trees and parsing Markdown during ranking. The semantic index keeps
one vector length per chunk and skips scoring chunks without a shared term.

## Tiered shard residency profile

Measure descriptor memory, cold-first and hot node-id routing, and Python
object-accounting overhead for a 100-mount × 4-edition composition with 300
pages per immutable shard (120,000 logical pages):

```bash
make shard-residency-benchmark
make shard-residency-benchmark BENCHMARK_ARGS="--output benchmarks/profiles/issue-362-tiered-residency.json"
```

The deterministic harness uses an in-process immutable object-store stand-in,
so cold-first latency is the routing, decoding, composition, and accounting
floor; it deliberately excludes network and provider variance. It starts
`tracemalloc` before allocating the 400 eager descriptors, resolves one
`mount:edition:node` identity through the node-id API, then proves the other 399
shards and 119,700 pages were not materialized. The committed free-threaded
CPython 3.14.2 profile records 0.42 MiB of current descriptor allocations, a
58.68 ms cold-first route, a 0.03 ms hot route, and one 0.37 MiB accounted
resident graph. Cycle-safe admission accounting took 31.70 ms under active
allocation tracing and runs
only when a graph is admitted, never on a hot lookup. These host timings are
evidence rather than portable pass/fail thresholds; correctness and configured
entry/byte bounds are executable test contracts.

## Federated shard search profile

Run the independent per-shard index profile with free-threaded Python:

```bash
PYTHON_GIL=0 uv run python benchmarks/federated_search.py \
  --documents-per-mount 25 --repeats 3 --workers 16 --limit 12
```

The harness measures publisher-side index construction separately from cold
decoded-index parse/query/merge and warm query/merge. Transport, signature
verification, and decompression are excluded so origin latency does not hide
reader CPU and memory behavior. Memory is the `tracemalloc` peak while parsing
the immutable indexes; latency uses `time.perf_counter`. Every repeat must
produce the same complete result order.

On 2026-08-04 with free-threaded CPython 3.14.2, five local samples over 25
documents per shard measured:

| Scenario | Registered topology | Fan-out | Workers | Registered / selected wire | Selected resident | Peak cold memory | Publish | Cold | Resident accounting | Warm |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Pilot | 8 mounts × 4 editions = 32 shards | 8 | 8 | 541,440 / 135,776 B | 811,144 B | 2,240,984 B | 19.166 ms | 10.233 ms | 4.906 ms | 0.893 ms |
| Synthetic scale | 100 mounts × 4 editions = 400 shards | 100 | 16 | 6,768,000 / 1,697,200 B | 10,139,300 B | 27,728,776 B | 271.936 ms | 127.103 ms | 61.534 ms | 6.528 ms |

Each mount registers `latest/current`, `1.2/legacy`, `next/preview`, and
`0.9/eol`. Default channel and lifecycle selection happens before index parse
or worker submission, so the pilot filters 24 of 32 registered shards and the
synthetic case filters 300 of 400. Resident accounting deeply walks each parsed
immutable object graph once at cold load, never in the warm query path; its
time and transient allocation are included in the cold figures. All ten
cold/warm observations produced the
same total tie order, beginning with `mount-000:latest:page-0000`.

These wall-clock values are evidence, not cross-machine thresholds. The
portable contracts are bounded fan-out/workers/cache, deterministic ordering,
index validation, and the absence of a hub-wide corpus index.

## Tiered shard residency profile

Measure descriptor memory, cold-first and hot node-id routing, and Python
object-accounting overhead for a 100-mount × 4-edition composition with 300
pages per immutable shard (120,000 logical pages):

```bash
make shard-residency-benchmark
make shard-residency-benchmark BENCHMARK_ARGS="--output benchmarks/profiles/issue-362-tiered-residency.json"
```

The deterministic harness uses an in-process immutable object-store stand-in,
so cold-first latency is the routing, decoding, composition, and accounting
floor; it deliberately excludes network and provider variance. It starts
`tracemalloc` before allocating the 400 eager descriptors, resolves one
`mount:edition:node` identity through the node-id API, then proves the other 399
shards and 119,700 pages were not materialized. The committed free-threaded
CPython 3.14.2 profile records 0.42 MiB of current descriptor allocations, a
58.68 ms cold-first route, a 0.03 ms hot route, and one 0.37 MiB accounted
resident graph. Cycle-safe admission accounting took 31.70 ms under active
allocation tracing and runs
only when a graph is admitted, never on a hot lookup. These host timings are
evidence rather than portable pass/fail thresholds; correctness and configured
entry/byte bounds are executable test contracts.

## Incremental shard-link profile

Measure one changed shard against 400 shards with 300 pages and one cross-shard
edge per page (120,000 nodes and edges):

```bash
make link-reconciliation-benchmark
make link-reconciliation-benchmark BENCHMARK_ARGS="--output benchmarks/profiles/issue-364-incremental-links.json"
```

The free-threaded CPython 3.14.2 profile records a 22.51 ms update that scans
the changed shard's 300 old and 300 new source nodes, touches 900 old/new/inbound
neighborhood edges (0.75% of the graph), preserves 399 shard records, and writes
one 93,963-byte authenticated atomic shard-state record. Peak allocations during the delta
were 567,351 bytes. Initial construction took 1,285.55 ms and produced 35.84
MiB of persistent state. Wall time and allocation bytes are host evidence, not
portable thresholds; the executable contract asserts changed/untouched shards,
bounded neighborhood work, and per-shard persistence.

## Save-to-preview timing

Local author mode checks up to 32 open sources more frequently while the browser
is watching them. The watcher waits for two matching observations of file size
and modification time before reporting an edit early. Interest expires after
1.25 seconds without renewal. Regular scans still cover the whole catalog,
including inactive files, deletions and new sources. An edit wakes waiting author
streams without passing any source data. Each stream checks its own access and
revision again. A 250 ms timeout also catches changes outside the watcher.

Run the comparison with the development dependencies and Playwright Chromium installed.

```bash
PYTHON_GIL=0 uv run python scripts/benchmark_author_preview.py --synthetic-pages 12 --repeats 7
```

The script starts two isolated local author servers in sequence. The regular run
disables active-file checks and early stream wakeups. The active run uses the
default watcher. Each run warms up once, then replaces equal-length Python
examples in one Markdown file.
Chromium waits for the new code and two animation frames as a proxy for visibility.
This measures external file saves. Studio form submissions have a separate write path.

The JSON report includes the environment, individual samples and medians in
milliseconds. `wait_for_refresh` ends when the server starts processing a nonempty
batch. `publish` includes `refresh` and `graph`, and `refresh` includes `scan`.
These timings overlap. `save_to_request` and `request_to_preview` together cover
`save_to_preview`. Compare repeated runs on the same machine with similar load.
The trace runs only in the benchmark process and records no source text or paths.

## Author-runtime profile

Measure the author-mode paths separately from catalog indexing:

```bash
make author-benchmark
make author-benchmark BENCHMARK_ARGS="--synthetic-pages 25 --repeats 5 --output benchmarks/profiles/author-runtime.json"
```

The default profile uses an isolated deterministic corpus. Add `--dogfood` to use the
repository's configured mounts. The versioned v1 report independently measures author
`DocsApp` construction, cold and warm composed serve preflight (freeze plus the one Chirp
contract pass), the first and warm full-page request, page status JSON, explicit
validation, and the full docs validation pipeline. It also records corpus size,
dependency versions, free-threading state, and per-phase profiler timings. The
`startup_contract_checks` operation uses the same typed preflight service as `fura serve`,
with Pounce networking and terminal rendering excluded from the timing.

Every operation includes structural call counts for secondary `DocsApp` construction and
full `check_catalog()` execution. These counts are stable CI signals; wall-clock samples
remain informational across machines. The command requires free-threaded CPython with
`PYTHON_GIL=0`, like the catalog and retrieval benchmarks. The report contract is
`author-runtime-benchmark-v1.schema.json` in the packaged catalog schemas.

`benchmarks/profiles/issue-373-before.json` and `issue-374-after.json` are the matched
pre/post snapshot profiles. Their methodology, medians, and proposed relative diagnostic
budgets are recorded in `benchmarks/profiles/issue-373-author-runtime.md`. Fast CI guards
the portable structural contract: unchanged ordinary page/status requests perform zero
full validation runs and construct zero secondary `DocsApp` instances.

`benchmarks/profiles/issue-486-after.json` records the phase-aware serve-preflight path
with a 12-page synthetic corpus, one sample, one worker, and no autodoc. The cold
preflight performs one full validation and zero secondary `DocsApp` constructions; the
warm preflight performs zero full validations and zero secondary constructions. Its
wall-clock samples are environment evidence, not a threshold or a direct comparison to
the earlier three-repeat profile.

## Optimization profiles

Profile evidence and methodology for applied optimizations live under
`benchmarks/profiles/`. The issue 222 profile removes duplicate frontmatter parsing and
defers search snippet extraction until after ranking/limit selection. On the 1,000-page
synthetic profile this reduced search time by 79%, full-index time by 24%, and total
function calls from 75.0 million to 54.2 million without changing ranking or output
contracts.

Incremental reindexing records its last computed regions per slug through
`DocCatalog.invalidation_regions_for()`. Fast CI instruments graph finalization and fails
if a body-only edit triggers backlink/edge recomputation; separate metadata and link-edit
cases assert their exact region and rebuild behavior.

## Frozen bulk artifacts

Preview servers return the frozen bytes for `/catalog.json`, the unfiltered
`/search.json`, `/semantic.json`, `/structure.json`, `/tools.json`,
`/catalog/api-operations.json`, `/llms.txt`, and `/llms-full.txt`. Freeze writes the JSON
sidecars compactly, and the runtime reads the files without rebuilding page records,
structure indexes, or serialized payloads. A filtered `/search.json?q=...` remains a
live query over the loaded frozen index.

Frozen responses include a SHA-256 `ETag`, file `Last-Modified`, and
`Cache-Control: public, max-age=0, must-revalidate`. Conditional requests are answered
with `304 Not Modified`. Author mode keeps live serialization because its graph is
mutable and may include authorized private content.

## Large-site release checks

[Python qualification](../.github/workflows/python-qualify.yml) runs
[the scale benchmark](../scripts/benchmark_scale.py) against the staged wheel.
Datadog and Kubernetes run on separate Linux hosts. Each host compares one
candidate and a pinned reference with the same free-threaded Python, locked
dependencies, imported content, seed and four build workers. The reference
revision lives in the workflow. The upstream revisions live in `UPSTREAM`.
Changing a pin or budget requires review of the before and after reports.

| Workload | Datadog | Kubernetes |
| --- | --- | --- |
| All-language catalog | 20,532 pages in 5 languages | 6,458 pages in 17 languages |
| Search entries | 20,532 | 6,441, excluding language home pages |
| Static export under `/manual` | English | English, Chinese, Japanese, Korean and Persian |
| Edited article | Error Tracking Dynamic Sampling | Kubernetes Self-Healing |
| First search destination | Log Search Syntax | Jobs |

On a multi-worker build, Furatena prepares local search weights while the main
thread writes the catalog and keyword index. It waits for both writers before
packaging. A failed writer aborts the update. Single-worker builds and external
embedding providers keep serial execution.

The catalog runs in reference, candidate, candidate, reference order, with
fresh outputs and a new interpreter each time. The median for each version
includes both runs. File system caches can stay warm. Each version also does
one full static export, three consecutive edits and one undo. A marker must
reach HTML, Markdown, plain text, search, the catalog and combined Markdown.
The original HTML must return after undo.

For a verified body edit, the static exporter compares the source fingerprints
for each language against the staged generation. It reuses unchanged localized
catalogs and search indexes only after verifying the staged files. A metadata
change, a missing receipt or damaged output forces regeneration. This also
protects edits that alternate between languages.

Preview checks warm the query set, then use 24 clients for separate search,
suggestion and mixed page/search workloads. Each workload takes the median
throughput and median 95th-percentile latency of three rounds of 96 requests.
Redirects, HTTP errors, missing responses, wrong known destinations, shortened
catalogs and missing or invalid metrics fail qualification.

| Metric | Limit relative to the fixed reference |
| --- | ---: |
| Catalog, export, median edit and undo wall time | At most 1.25× |
| CPU time and peak process memory for those operations | At most 1.20× |
| Full search requests per second | At least 1.50× |
| Full search 95th-percentile latency | At most 0.85× |
| Mixed and suggestion requests per second | At least 1.10× |
| Mixed and suggestion 95th-percentile latency | At most 1.05× |

The reference predates the public policy optimization. Requiring a search
speedup prevents a return to the old behavior from qualifying. These limits
are release budgets for a shared runner. Compare the individual
measurements in the retained JSON when diagnosing a failure. A rerun uses
the same pinned inputs. Avoid running unrelated builds during comparisons.

### Run locally

Build the distributions with `make ci-release`. Set `REFERENCE_SRC` to the
absolute `src` directory of the workflow's fixed Furatena revision. Use a
separate checkout of the pinned documentation and allow space for a working
copy, a frozen catalog and two generations of static output.

```sh
PYTHON_GIL=0 uv run --locked python scripts/benchmark_scale.py \
  --site kubernetes --source "$KUBERNETES_WEBSITE" \
  --baseline "$REFERENCE_SRC" --dist dist --report build/scale-results/kubernetes.json
```

For Datadog, use `--site datadog` and the documentation checkout containing
`hugo/`. To fetch the pinned public repositories instead, place the reference
checkout at `build/scale-reference` and run `make ci-scale SCALE_SITE=datadog`
or `make ci-scale SCALE_SITE=kubernetes`. Only the explicit fetch mode clones
upstream content. It reads the documentation without running upstream builds.
The local `--prepared` mode accepts existing imported pairs named `dd5` and
`dd`, or `k17` and `km`, and copies them before editing. Release jobs always
use fresh imports.
