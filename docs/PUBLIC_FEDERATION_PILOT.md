# Patitas public federation pilot

On December 26, 2026, an independent reader served the
[installation guide](https://patitas-reader-pilot.up.railway.app/v0.7.3/patitas/installation/)
from a [public hub](https://patitas-shards-pilot.up.railway.app/hub.json).
The reader had no Patitas checkout, local documents, frozen catalog or local
embedding chunks. This was a single public library and a manual promotion.
Production defaults are unchanged.

## Publication record

- The [pilot tag push](https://github.com/lbliii/patitas/actions/runs/52004116708)
  ran a [tag-only workflow](https://github.com/lbliii/patitas/blob/4da71b852a8f743e5561b9c6eea5d7c50f57199c/.github/workflows/furatena-pilot.yml).
  It froze the [getting started pages](https://github.com/lbliii/patitas/tree/53066cb2f1ec1aa0de40a46b208ba910d9bb7aeb/site/content/docs/get-started)
  from Patitas v0.7.3 with [this publisher](https://github.com/lbliii/furatena/tree/bc33da262b23187ef8412c5b86f6a79440db4439).
  The [pilot script](https://github.com/lbliii/patitas/blob/4da71b852a8f743e5561b9c6eea5d7c50f57199c/.github/pilot/publish.py)
  called the Python `publish_shard` API with a create-only directory backend.
  Replaying publication wrote no new objects. This run did not exercise the
  CLI or a production storage backend.
- A separate download matched the GitHub [archive](https://github.com/lbliii/patitas/actions/runs/52004116708/artifacts/17933293855)
  digest below. The run log and archive agreed on the pin. The shard manifest,
  inventory and source revision were checked before copying only the public
  directory to a static Railway service. Every object fetched over HTTPS
  matched the downloaded bytes.
- A separate Railway service ran a wheel built from the publisher revision
  plus the remote lifecycle and readiness fixes in this change. Its SHA-256
  was `b3f5cefbb55cda4b7aa14065a9c4a744d0ac3a149f73483c93bc6d8b5b66a800`.
  It started with empty remote state and a separately supplied pin. A pilot
  verifier checked the hub and manifest digests, DSSE signatures, source,
  workflow claim, subjects and expiry. The public key came from the same
  run as the archive. This proves consistency only. A different public key failed
  an offline check of the downloaded hub. Production still needs independent
  publisher identity verification and signed retrieval receipts.

## Check the result

Run in a new empty directory with authenticated GitHub CLI access to Actions
artifacts, curl, shasum and jq. The archive has limited retention. The reader
refuses requests from January 25, 2027 at 20:27:39 UTC. Expiry does not stop
the Railway services. Retire both services after review.

```sh
set -eu
gh api repos/lbliii/patitas/actions/artifacts/17933293855/zip > patitas.zip
echo '56124b6e6f6b4d0c2e859d220bc0ee41628c1a97a781c6d33947fb99693d7df0  patitas.zip' | shasum -a 256 -c -
unzip -q patitas.zip
curl -fsS https://patitas-shards-pilot.up.railway.app/hub.json > live.json
cmp public/hub.json live.json
fp=5420246490d3e283c125a900d53b2ba7a0056be3248daa32596b8fdba80b36bd
test "$(jq -r '.shards["patitas:0.7.3"].fingerprint' live.json)" = "$fp"
reader=https://patitas-reader-pilot.up.railway.app
curl -fsS "$reader/search/semantic?scope=patitas&q=installation" > search.json
jq -e --arg fp "$fp" '.results[0] | .node_id == "patitas:0.7.3:installation" and .shard_fingerprint == $fp' search.json
fetch="$reader/catalog/retrieve?id=patitas%3A0.7.3%3Ainstallation&shard_fingerprint"
curl -fsS "$fetch=$fp" > page.json
jq -e --slurpfile hit search.json '.node_id == $hit[0].results[0].node_id and .shard_fingerprint == $hit[0].results[0].shard_fingerprint and (.chunks | tostring | contains("Python 3.14"))' page.json
test "$(curl -sS -o /dev/null -w '%{http_code}' "$fetch=$(printf '%064d' 0)")" = 404
```

The [scoped search](https://patitas-reader-pilot.up.railway.app/search?scope=patitas&q=installation)
opened the versioned HTML guide. Keyword search and in-process MCP also
returned the same citation. MCP ran as a startup check. The public service
accepted only GET and HEAD. The standalone Markdown route returned metadata
only, so use the HTML guide or the retrieval chunks for the passage.

The [remote preview regression](../tests/test_remote_shards.py) exercises
cold start, versioned links, the catalog and withdrawal offline. A local
preview [still requires its freeze](../tests/test_operational_status.py).
