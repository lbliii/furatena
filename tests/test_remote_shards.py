"""Compose-by-reference remote shard mount contracts."""

from __future__ import annotations

import copy
import hashlib
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from furatena.catalog.federation_artifacts import hub_payload_digest
from furatena.catalog.federation_publish import (
    PublishShardOptions,
    build_published_shard,
    hub_entry,
)
from furatena.catalog.remote_shards import (
    RemoteHTTPResponse,
    RemoteShardFetchError,
    RemoteShardMountRegistry,
    RemoteShardUnavailableError,
    RemoteShardVerificationError,
    StrictHTTPSFetcher,
)

ORIGIN = "https://hub.example"
HUB_URL = f"{ORIGIN}/federation/hub.json"


class MemoryTransport:
    def __init__(self, objects: dict[str, bytes] | None = None) -> None:
        self.objects = objects or {}
        self.calls: list[str] = []
        self.final_urls: dict[str, str] = {}
        self.content_lengths: dict[str, int] = {}
        self.blockers: dict[str, tuple[threading.Event, threading.Event]] = {}
        self._lock = threading.Lock()

    def fetch(self, url: str, *, max_bytes: int, timeout_seconds: float) -> RemoteHTTPResponse:
        _ = max_bytes, timeout_seconds
        with self._lock:
            self.calls.append(url)
        blocker = self.blockers.get(url)
        if blocker is not None:
            started, release = blocker
            started.set()
            if not release.wait(timeout=10):
                raise TimeoutError(f"timed out waiting to release {url}")
        value = self.objects[url]
        return RemoteHTTPResponse(
            value,
            self.final_urls.get(url, url),
            self.content_lengths.get(url, len(value)),
        )


class RecordingVerifier:
    def __init__(self) -> None:
        self.hubs = 0
        self.shards: list[str] = []
        self.fail_mounts: set[str] = set()

    def verify_hub(self, manifest: Any, *, fetcher: StrictHTTPSFetcher) -> dict[str, Any]:
        _ = manifest, fetcher
        self.hubs += 1
        return {"verified": True, "authority": "test-hub-root"}

    def verify_shard(self, manifest: Any, *, fetcher: StrictHTTPSFetcher) -> dict[str, Any]:
        _ = fetcher
        mount = str(manifest["identity"]["mount"])
        self.shards.append(str(manifest["identity"]["key"]))
        if mount in self.fail_mounts:
            raise ValueError(f"untrusted publisher for {mount}")
        return {"verified": True, "authority": f"test-publisher:{mount}"}


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def _source(tmp_path: Path, mount: str, marker: str, *, edition: str = "latest") -> Path:
    source = tmp_path / "frozen" / marker / "mounts" / mount / edition
    source.mkdir(parents=True)
    node_id = f"{mount}:{edition}:guide"
    catalog = {
        "schema_version": 3,
        "channel": edition,
        "edition": edition,
        "mount": mount,
        "page_count": 1,
        "pages": [
            {
                "content": {
                    "directives": [],
                    "extensions": [],
                    "headings": [{"anchor": "guide", "level": 1, "line": 1, "text": "Guide"}],
                    "links": [],
                },
                "edition": edition,
                "mount": mount,
                "node_id": node_id,
                "backlinks": [{"title": f"Backlink {marker}", "href": f"/{mount}/source/"}],
                "sections": [{"depth": 1, "heading": "Guide", "id": "guide", "text": marker}],
                "slug": "guide",
                "title": f"Guide {marker}",
                "url": (
                    f"/{mount}/guide/" if edition == "latest" else f"/{mount}/{edition}/guide/"
                ),
            }
        ],
        "edges": [],
        "namespaces": [],
    }
    (source / "catalog.json").write_bytes(_canonical(catalog))
    pages = source / "pages"
    pages.mkdir()
    (pages / "guide.html").write_text(
        f"<article><h1>Guide</h1><p>{marker}</p></article>\n", encoding="utf-8"
    )
    source_fingerprint = hashlib.sha256(f"{mount}:{marker}".encode()).hexdigest()
    (source / "fingerprint.json").write_text(
        json.dumps(
            {
                "mount": mount,
                "edition": edition,
                "fingerprint": source_fingerprint,
                "contracts": {
                    "dcp": 3,
                    "content_ir": 3,
                    "adapter": 1,
                    "presentation": 1,
                },
                "source": {
                    "provider": "git",
                    "repo": f"https://github.com/example/{mount}.git",
                    "ref": "main",
                    "resolved_ref": hashlib.sha1(marker.encode()).hexdigest(),
                    "path": "docs",
                },
            }
        ),
        encoding="utf-8",
    )
    return source


def _artifact(
    tmp_path: Path,
    mount: str,
    marker: str,
    *,
    lifecycle_status: str = "current",
    edition: str = "latest",
) -> tuple[dict[str, Any], dict[str, bytes]]:
    artifact, manifest = build_published_shard(
        PublishShardOptions(
            source_shard=_source(tmp_path, mount, marker, edition=edition),
            staging_dir=tmp_path / "published" / marker / mount,
            public_base_url=f"{ORIGIN}/shards",
            verification={
                "signatures": [
                    {
                        "kind": "sigstore-bundle",
                        "url": f"{ORIGIN}/signatures/{mount}-{marker}.json",
                        "sha256": "a" * 64,
                        "issuer": "https://token.actions.githubusercontent.com",
                        "identity": f"https://github.com/example/{mount}/publish@main",
                    }
                ],
                "attestations": [
                    {
                        "predicate_type": "https://slsa.dev/provenance/v1",
                        "url": f"{ORIGIN}/attestations/{mount}-{marker}.json",
                        "sha256": "b" * 64,
                    }
                ],
            },
            lifecycle_status=lifecycle_status,
            retention_days=30,
            pinned_by=(),
        )
    )
    objects = {
        str(manifest["artifact_base_url"]) + "manifest.json": (
            artifact / "manifest.json"
        ).read_bytes()
    }
    objects.update(
        {
            str(manifest["artifact_base_url"]) + str(item["object_url"]): (
                artifact / str(item["object_url"])
            ).read_bytes()
            for item in manifest["inventory"]
        }
    )
    return manifest, objects


def _hub(manifests: list[dict[str, Any]]) -> dict[str, Any]:
    shards: dict[str, Any] = {}
    channels: dict[str, Any] = {}
    for manifest in manifests:
        identity = str(manifest["identity"]["key"])
        manifest_size = len(_canonical(manifest))
        shards[identity] = hub_entry(manifest, manifest_size=manifest_size)
        mount = str(manifest["identity"]["mount"])
        channel = channels.setdefault(
            mount,
            {"latest": None, "stable": None, "editions": []},
        )
        channel["editions"].append(identity)
        lifecycle = str(manifest["lifecycle"]["status"])
        if lifecycle == "current":
            channel["latest"] = identity
            channel["stable"] = identity
        elif channel["stable"] is None and lifecycle not in {"preview", "eol"}:
            channel["stable"] = identity
    for channel in channels.values():
        channel["editions"].sort()
    hub = {
        "schema_version": 1,
        "manifest_type": "furatena-federation-hub",
        "generated_at": "2026-08-03T00:00:00Z",
        "contracts": {
            "artifact": 1,
            "dcp_reader_min": 2,
            "dcp_reader_max": 3,
            "content_ir_reader_min": 3,
            "content_ir_reader_max": 3,
        },
        "shards": dict(sorted(shards.items())),
        "channels": dict(sorted(channels.items())),
        "discovery": {
            "channels_field": "remote_federation",
            "hub_manifest_url": HUB_URL,
            "refresh_after_seconds": 300,
            "max_manifest_bytes": 4194304,
            "max_shards": 10000,
            "failure_mode": "last-known-good-or-unavailable",
        },
        "integrity": {"algorithm": "sha256", "payload_sha256": "0" * 64},
        "signatures": [
            {
                "kind": "sigstore-bundle",
                "url": f"{ORIGIN}/signatures/hub.json",
                "sha256": "d" * 64,
                "subject_sha256": "0" * 64,
                "issuer": "https://token.actions.githubusercontent.com",
                "identity": "https://github.com/example/hub/publish@main",
            }
        ],
    }
    digest = hub_payload_digest(hub)
    hub["integrity"]["payload_sha256"] = digest
    hub["signatures"][0]["subject_sha256"] = digest
    return hub


def _registry(
    tmp_path: Path, transport: MemoryTransport, verifier: RecordingVerifier
) -> RemoteShardMountRegistry:
    return RemoteShardMountRegistry(
        hub_url=HUB_URL,
        state_root=tmp_path / "remote-state",
        fetcher=StrictHTTPSFetcher(HUB_URL, transport=transport),
        verifier=verifier,
    )


def _install_hub(transport: MemoryTransport, hub: dict[str, Any]) -> None:
    transport.objects[HUB_URL] = _canonical(hub)


def _presentation_cache_stats(catalog: Any) -> dict[str, int]:
    cache = catalog._remote_presentation_cache
    assert cache is not None
    return cache.stats()


def _remote_docs_app(
    tmp_path: Path,
    registry: RemoteShardMountRegistry,
    *mount_ids: str,
    app_name: str,
    private_mounts: frozenset[str] = frozenset(),
    scopes: dict[str, Any] | None = None,
) -> Any:
    from furatena.catalog.docs_app import DocsApp
    from furatena.catalog.runtime import ServeConfig, ServeMode

    app_root = tmp_path / app_name
    app_root.mkdir()
    if scopes:
        (app_root / "search-scopes.json").write_text(json.dumps(scopes))
    (app_root / "docs.yaml").write_text(
        """shell: shell.html
views:
  doc: views/doc.html
  doc_list: views/doc_list.html
  api_reference: views/api_reference.html
  home: views/home.html
  default: views/doc.html
theme:
  use: vanilla
  id: furatena
  templates: theme/templates
""",
        encoding="utf-8",
    )
    mounts = []
    for index, mount in enumerate(mount_ids):
        access = "    access:\n      visibility: private\n" if mount in private_mounts else ""
        mounts.append(
            f"""  - id: {mount}
    label: {mount.title()}
    content_root: corpus-{mount}-does-not-exist
    url_prefix: /{mount}
    default: {str(index == 0).lower()}
    source:
      provider: remote-shard
{access}
"""
        )
    with (app_root / "docs.yaml").open("a", encoding="utf-8") as _f:
        _f.write("mounts:\n" + "".join(mounts))
    return DocsApp.from_paths(
        app_root / "docs.yaml",
        repo_root=tmp_path,
        autodoc=False,
        serve=ServeConfig(ServeMode.AUTHOR, None, False, False),
        remote_shards=registry,
    )


def _object_url(manifest: dict[str, Any], role: str) -> str:
    item = next(item for item in manifest["inventory"] if item["role"] == role)
    return str(manifest["artifact_base_url"]) + str(item["object_url"])


def test_strict_fetcher_rejects_cross_origin_privileged_and_unbounded_urls() -> None:
    transport = MemoryTransport({f"{ORIGIN}/ok": b"ok"})
    fetcher = StrictHTTPSFetcher(HUB_URL, transport=transport)

    assert fetcher.fetch(f"{ORIGIN}/ok", max_bytes=2) == b"ok"
    for url in (
        "http://hub.example/unsafe",
        "https://other.example/unsafe",
        "https://user:secret@hub.example/unsafe",
        "https://hub.example/unsafe?token=secret",
        "https://hub.example/a/%2e%2e/private",
        "https://hub.example/a\\private",
        "https://hub.example/a\nprivate",
    ):
        with pytest.raises(RemoteShardFetchError, match="same-origin HTTPS"):
            fetcher.fetch(url, max_bytes=32)

    with pytest.raises(RemoteShardFetchError, match="invalid HTTPS port"):
        fetcher.fetch("https://hub.example:invalid/unsafe", max_bytes=32)
    with pytest.raises(ValueError, match="absolute HTTPS URL"):
        StrictHTTPSFetcher("https://user:secret@hub.example/root", transport=transport)

    transport.content_lengths[f"{ORIGIN}/ok"] = 3
    with pytest.raises(RemoteShardFetchError, match="above the 2 byte bound"):
        fetcher.fetch(f"{ORIGIN}/ok", max_bytes=2)
    transport.content_lengths[f"{ORIGIN}/ok"] = 2
    transport.final_urls[f"{ORIGIN}/ok"] = "https://other.example/redirect"
    with pytest.raises(RemoteShardFetchError, match="same-origin HTTPS"):
        fetcher.fetch(f"{ORIGIN}/ok", max_bytes=2)


def test_zero_local_registry_activates_catalog_then_fetches_node_and_semantic_lazily(
    tmp_path: Path,
) -> None:
    manifest, objects = _artifact(tmp_path, "alpha", "v1")
    transport = MemoryTransport(objects)
    hub = _hub([manifest])
    _install_hub(transport, hub)
    verifier = RecordingVerifier()
    registry = _registry(tmp_path, transport, verifier)

    report = registry.refresh()
    generation = registry.generation("alpha")
    fragment_url = next(
        str(manifest["artifact_base_url"]) + str(item["object_url"])
        for item in manifest["inventory"]
        if item["role"] == "fragment"
    )
    presentation_url = next(
        str(manifest["artifact_base_url"]) + str(item["object_url"])
        for item in manifest["inventory"]
        if item["role"] == "presentation"
    )
    semantic_url = next(
        str(manifest["artifact_base_url"]) + str(item["object_url"])
        for item in manifest["inventory"]
        if item["role"] == "semantic"
    )
    search_url = next(
        str(manifest["artifact_base_url"]) + str(item["object_url"])
        for item in manifest["inventory"]
        if item["role"] == "search"
    )

    assert report.mounts[0].status == "activated"
    assert registry.mounts() == ("alpha",)
    assert generation.shards[generation.latest].catalog["page_count"] == 1
    assert fragment_url not in transport.calls
    assert presentation_url not in transport.calls
    assert semantic_url not in transport.calls
    assert search_url not in transport.calls
    assert verifier.hubs == 1
    assert verifier.shards == ["alpha:latest"]

    node = registry.fetch_node("alpha", "latest", "alpha:latest:guide")
    semantic = registry.fetch_semantic_index("alpha", "stable")
    search = registry.search("v1")

    assert node.fragment["sections"][0]["text"] == "v1"
    assert b"<p>v1</p>" in node.presentation
    assert semantic["records"][0]["node_id"] == node.node_id
    assert search.hits[0].node_id == node.node_id
    assert fragment_url in transport.calls
    assert presentation_url in transport.calls
    assert semantic_url in transport.calls
    assert search_url in transport.calls
    receipt = (
        tmp_path
        / "remote-state"
        / "mounts"
        / "alpha"
        / "generations"
        / generation.generation_id
        / "receipt.json"
    )
    assert receipt.is_file()
    assert not (tmp_path / "content").exists()

    generation_id = generation.generation_id
    original_presentation = transport.objects[presentation_url]
    transport.objects[presentation_url] = b"x" * len(original_presentation)
    with pytest.raises(RemoteShardFetchError, match="digest differs"):
        registry.fetch_node("alpha", "latest", "alpha:latest:guide")
    assert registry.generation("alpha").generation_id == generation_id
    transport.objects[presentation_url] = original_presentation

    restarted = _registry(tmp_path, MemoryTransport(objects), RecordingVerifier())
    assert restarted.generation("alpha").generation_id == generation.generation_id


def test_search_scopes_before_fanout_skips_eol_and_rank_merges_deterministically(
    tmp_path: Path,
) -> None:
    alpha, alpha_objects = _artifact(tmp_path, "alpha", "needle-alpha")
    beta, beta_objects = _artifact(tmp_path, "beta", "needle-beta")
    retired, retired_objects = _artifact(
        tmp_path,
        "alpha",
        "needle-retired",
        lifecycle_status="eol",
        edition="old",
    )
    transport = MemoryTransport(alpha_objects | beta_objects | retired_objects)
    _install_hub(transport, _hub([alpha, beta, retired]))
    registry = _registry(tmp_path, transport, RecordingVerifier())
    registry.refresh()

    search_urls = {
        str(manifest["identity"]["key"]): next(
            str(manifest["artifact_base_url"]) + str(item["object_url"])
            for item in manifest["inventory"]
            if item["role"] == "search"
        )
        for manifest in (alpha, beta, retired)
    }
    scoped = registry.search("needle", mounts=("alpha",), limit=5)

    assert scoped.searched_shards == ("alpha:latest",)
    assert [hit.mount for hit in scoped.hits] == ["alpha"]
    assert search_urls["alpha:latest"] in transport.calls
    assert search_urls["beta:latest"] not in transport.calls
    assert search_urls["alpha:old"] not in transport.calls

    merged = registry.search("needle", limit=5)

    assert merged.searched_shards == ("alpha:latest", "beta:latest")
    assert merged.skipped_shards == ()
    assert [hit.mount for hit in merged.hits] == ["alpha", "beta"]
    assert search_urls["beta:latest"] in transport.calls
    assert search_urls["alpha:old"] not in transport.calls
    wire_bytes = sum(
        int(
            next(
                item["uncompressed_size"]
                for item in manifest["inventory"]
                if item["role"] == "search"
            )
        )
        for manifest in (alpha, beta)
    )
    cache_stats = registry.search_cache_stats()
    assert cache_stats["entries"] == 2
    assert cache_stats["bytes"] > wire_bytes

    excluded = registry.search("needle", mounts=("alpha",), edition="old", limit=5)

    assert excluded.hits == ()
    assert excluded.searched_shards == ()
    assert excluded.skipped_shards == ("alpha:old",)
    assert search_urls["alpha:old"] not in transport.calls

    included = registry.search(
        "needle",
        mounts=("alpha",),
        edition="old",
        include_eol=True,
        limit=5,
    )

    assert [(hit.mount, hit.edition) for hit in included.hits] == [("alpha", "old")]
    assert search_urls["alpha:old"] in transport.calls


def test_search_enforces_bounded_fanout_before_fetch(tmp_path: Path) -> None:
    alpha, alpha_objects = _artifact(tmp_path, "alpha", "needle-alpha")
    beta, beta_objects = _artifact(tmp_path, "beta", "needle-beta")
    transport = MemoryTransport(alpha_objects | beta_objects)
    _install_hub(transport, _hub([alpha, beta]))
    registry = RemoteShardMountRegistry(
        hub_url=HUB_URL,
        state_root=tmp_path / "remote-state",
        fetcher=StrictHTTPSFetcher(HUB_URL, transport=transport),
        verifier=RecordingVerifier(),
        max_search_fanout=1,
    )
    registry.refresh()
    search_urls = [
        str(manifest["artifact_base_url"]) + str(item["object_url"])
        for manifest in (alpha, beta)
        for item in manifest["inventory"]
        if item["role"] == "search"
    ]

    with pytest.raises(RemoteShardUnavailableError, match="scope the query by mount"):
        registry.search("needle")

    assert not set(search_urls) & set(transport.calls)


def test_concurrent_cold_search_coalesces_one_verified_index_load(tmp_path: Path) -> None:
    manifest, objects = _artifact(tmp_path, "alpha", "needle-alpha")
    transport = MemoryTransport(objects)
    _install_hub(transport, _hub([manifest]))
    registry = _registry(tmp_path, transport, RecordingVerifier())
    registry.refresh()
    search_url = next(
        str(manifest["artifact_base_url"]) + str(item["object_url"])
        for item in manifest["inventory"]
        if item["role"] == "search"
    )
    started = threading.Event()
    release = threading.Event()
    transport.blockers[search_url] = (started, release)

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(registry.search, "needle")
        assert started.wait(timeout=10)
        second = executor.submit(registry.search, "needle")
        release.set()
        assert first.result(timeout=10).hits[0].node_id == "alpha:latest:guide"
        assert second.result(timeout=10).hits[0].node_id == "alpha:latest:guide"

    assert transport.calls.count(search_url) == 1
    assert registry.search_cache_stats()["entries"] == 1


def test_wire_small_decoded_large_search_index_is_not_admitted(tmp_path: Path) -> None:
    manifest, objects = _artifact(tmp_path, "alpha", "needle-alpha")
    transport = MemoryTransport(objects)
    _install_hub(transport, _hub([manifest]))
    wire_bytes = int(
        next(
            item["uncompressed_size"] for item in manifest["inventory"] if item["role"] == "search"
        )
    )
    registry = RemoteShardMountRegistry(
        hub_url=HUB_URL,
        state_root=tmp_path / "remote-state",
        fetcher=StrictHTTPSFetcher(HUB_URL, transport=transport),
        verifier=RecordingVerifier(),
        max_search_cache_bytes=wire_bytes,
    )
    registry.refresh()

    result = registry.search("needle")

    assert result.hits[0].node_id == "alpha:latest:guide"
    assert registry.search_cache_stats() == {"entries": 0, "bytes": 0}


def test_tiered_catalog_residency_routes_before_load_and_reports_churn(tmp_path: Path) -> None:
    alpha, alpha_objects = _artifact(tmp_path, "alpha", "v1")
    beta, beta_objects = _artifact(tmp_path, "beta", "v1")
    transport = MemoryTransport(alpha_objects | beta_objects)
    _install_hub(transport, _hub([alpha, beta]))
    registry = RemoteShardMountRegistry(
        hub_url=HUB_URL,
        state_root=tmp_path / "remote-state",
        fetcher=StrictHTTPSFetcher(HUB_URL, transport=transport),
        verifier=RecordingVerifier(),
        resident_shard_entries=1,
        resident_shard_bytes=8 * 1024 * 1024,
    )
    registry.refresh()
    alpha_catalog = _object_url(alpha, "catalog")
    beta_catalog = _object_url(beta, "catalog")

    assert alpha_catalog not in transport.calls
    assert beta_catalog not in transport.calls
    assert registry.shard("alpha").catalog["page_count"] == 1
    first = registry.residency_status()

    assert alpha_catalog in transport.calls
    assert beta_catalog not in transport.calls
    assert {item["identity"]: item["tier"] for item in first["shards"]} == {
        "alpha:latest": "hot",
        "beta:latest": "cold",
    }
    assert first["resident_entries"] == 1
    assert first["resident_bytes"] <= first["max_resident_bytes"]

    assert registry.shard("beta").catalog["page_count"] == 1
    second = registry.residency_status()
    assert second["evictions"] == 1
    assert {item["identity"]: item["tier"] for item in second["shards"]} == {
        "alpha:latest": "warm",
        "beta:latest": "hot",
    }

    transport.calls.clear()
    assert registry.shard("alpha").catalog["page_count"] == 1
    third = registry.residency_status()
    assert alpha_catalog not in transport.calls
    assert third["warm_loads"] == 1
    assert third["evictions"] == 2


def test_catalog_first_load_coalesces_without_blocking_unrelated_shards(tmp_path: Path) -> None:
    alpha, alpha_objects = _artifact(tmp_path, "alpha", "v1")
    beta, beta_objects = _artifact(tmp_path, "beta", "v1")
    transport = MemoryTransport(alpha_objects | beta_objects)
    _install_hub(transport, _hub([alpha, beta]))
    registry = _registry(tmp_path, transport, RecordingVerifier())
    registry.refresh()
    alpha_catalog = _object_url(alpha, "catalog")
    beta_catalog = _object_url(beta, "catalog")
    started = threading.Event()
    release = threading.Event()
    transport.blockers[alpha_catalog] = (started, release)

    with ThreadPoolExecutor(max_workers=3) as pool:
        alpha_owner = pool.submit(lambda: registry.shard("alpha").catalog["page_count"])
        assert started.wait(timeout=10)
        alpha_waiter = pool.submit(lambda: registry.shard("alpha").catalog["page_count"])
        beta_result = pool.submit(lambda: registry.shard("beta").catalog["page_count"])
        assert beta_result.result(timeout=10) == 1
        release.set()
        assert alpha_owner.result(timeout=10) == 1
        assert alpha_waiter.result(timeout=10) == 1

    status = registry.residency_status()
    assert transport.calls.count(alpha_catalog) == 1
    assert transport.calls.count(beta_catalog) == 1
    assert status["coalesced_loads"] == 1
    assert status["in_flight"] == 0


def test_failed_catalog_flight_wakes_waiters_is_removed_and_can_retry(tmp_path: Path) -> None:
    manifest, objects = _artifact(tmp_path, "alpha", "v1")
    transport = MemoryTransport(objects)
    _install_hub(transport, _hub([manifest]))
    registry = _registry(tmp_path, transport, RecordingVerifier())
    registry.refresh()
    catalog_url = _object_url(manifest, "catalog")
    original = transport.objects[catalog_url]
    started = threading.Event()
    release = threading.Event()
    transport.blockers[catalog_url] = (started, release)

    def load() -> int:
        return int(registry.shard("alpha").catalog["page_count"])

    with ThreadPoolExecutor(max_workers=2) as pool:
        owner = pool.submit(load)
        assert started.wait(timeout=10)
        waiter = pool.submit(load)
        for _ in range(1_000):
            if registry.residency_status()["coalesced_loads"] == 1:
                break
            threading.Event().wait(0.001)
        assert registry.residency_status()["coalesced_loads"] == 1
        transport.objects.pop(catalog_url)
        release.set()
        with pytest.raises(RemoteShardFetchError, match="Remote HTTPS fetch failed"):
            owner.result(timeout=10)
        with pytest.raises(RemoteShardFetchError, match="Remote HTTPS fetch failed"):
            waiter.result(timeout=10)

    failed = registry.residency_status()
    assert failed["in_flight"] == 0
    assert failed["load_failures"] == 1
    transport.blockers.pop(catalog_url)
    transport.objects[catalog_url] = original
    assert load() == 1
    assert registry.residency_status()["cold_loads"] == 1


def test_evicted_generation_remains_safe_and_corrupt_warm_catalog_refetches(
    tmp_path: Path,
) -> None:
    from furatena.catalog.registry import CatalogRegistry, MountConfig
    from furatena.catalog.sources.types import MountSourceConfig

    alpha, alpha_objects = _artifact(tmp_path, "alpha", "v1")
    beta, beta_objects = _artifact(tmp_path, "beta", "v1")
    transport = MemoryTransport(alpha_objects | beta_objects)
    _install_hub(transport, _hub([alpha, beta]))
    remote = RemoteShardMountRegistry(
        hub_url=HUB_URL,
        state_root=tmp_path / "remote-state",
        fetcher=StrictHTTPSFetcher(HUB_URL, transport=transport),
        verifier=RecordingVerifier(),
        resident_shard_entries=1,
        resident_shard_bytes=8 * 1024 * 1024,
    )
    remote.refresh()
    mounts = tuple(
        MountConfig(
            id=mount,
            label=mount.title(),
            content_root=tmp_path / f"missing-{mount}",
            url_prefix=f"/{mount}",
            default=mount == "alpha",
            source=MountSourceConfig(provider="remote-shard"),
        )
        for mount in ("alpha", "beta")
    )
    catalog = CatalogRegistry(
        mounts,
        repo_root=tmp_path,
        app_root=tmp_path,
        autodoc=False,
        remote_shards=remote,
        remote_resident_shard_entries=1,
        remote_resident_shard_bytes=8 * 1024 * 1024,
    )
    alpha_shard = catalog._active_shard("alpha")
    assert alpha_shard is not None
    alpha_node = alpha_shard.get("/alpha/guide/")
    assert alpha_node is not None
    assert catalog._active_shard("beta") is not None

    # LRU eviction drops only the cache's reference. A request that already
    # captured the immutable composed generation can safely finish.
    assert alpha_shard.get("/alpha/guide/") is alpha_node

    catalog_item = next(item for item in alpha["inventory"] if item["role"] == "catalog")
    warm = tmp_path / "remote-state" / "object-cache" / "sha256" / f"{catalog_item['sha256']}.json"
    warm.write_bytes(b"corrupt")
    alpha_catalog_url = _object_url(alpha, "catalog")
    before_calls = transport.calls.count(alpha_catalog_url)

    # Loading beta evicted alpha from both bounded tiers. The corrupt warm
    # candidate is rejected and atomically replaced from the immutable origin.
    assert remote.shard("alpha").catalog["page_count"] == 1
    assert transport.calls.count(alpha_catalog_url) == before_calls + 1
    assert hashlib.sha256(warm.read_bytes()).hexdigest() == catalog_item["sha256"]


def test_refresh_during_cold_compose_serves_captured_generation_without_recaching_it(
    tmp_path: Path,
) -> None:
    from furatena.catalog.registry import CatalogRegistry, MountConfig
    from furatena.catalog.sources.types import MountSourceConfig

    first, first_objects = _artifact(tmp_path, "alpha", "v1")
    transport = MemoryTransport(first_objects)
    _install_hub(transport, _hub([first]))
    remote = _registry(tmp_path, transport, RecordingVerifier())
    remote.refresh()
    catalog = CatalogRegistry(
        (
            MountConfig(
                id="alpha",
                label="Alpha",
                content_root=tmp_path / "missing-alpha",
                url_prefix="/alpha",
                default=True,
                source=MountSourceConfig(provider="remote-shard"),
            ),
        ),
        repo_root=tmp_path,
        app_root=tmp_path,
        autodoc=False,
        remote_shards=remote,
    )
    first_catalog_url = _object_url(first, "catalog")
    started = threading.Event()
    release = threading.Event()
    transport.blockers[first_catalog_url] = (started, release)

    with ThreadPoolExecutor(max_workers=2) as pool:
        loading = pool.submit(catalog._active_shard, "alpha")
        assert started.wait(timeout=10)
        second, second_objects = _artifact(tmp_path, "alpha", "v2")
        transport.objects.update(second_objects)
        _install_hub(transport, _hub([second]))
        refreshed = pool.submit(catalog.refresh_remote_shards)
        refreshed.result(timeout=10)
        release.set()
        captured = loading.result(timeout=10)

    assert captured is not None
    captured_node = captured.get("/alpha/guide/")
    assert captured_node is not None
    assert captured_node.title == "Guide v1"
    after_old = catalog.remote_residency_status()
    assert after_old["composed"]["resident_entries"] == 0

    current = catalog._active_shard("alpha")
    assert current is not None
    current_node = current.get("/alpha/guide/")
    assert current_node is not None
    assert current_node.title == "Guide v2"
    assert catalog.remote_residency_status()["composed"]["resident_entries"] == 1


def test_refresh_prunes_stale_identity_but_keeps_process_lifetime_counters(tmp_path: Path) -> None:
    first, first_objects = _artifact(tmp_path, "alpha", "v1")
    transport = MemoryTransport(first_objects)
    _install_hub(transport, _hub([first]))
    remote = _registry(tmp_path, transport, RecordingVerifier())
    remote.refresh()
    assert remote.shard("alpha").catalog["page_count"] == 1

    second, second_objects = _artifact(tmp_path, "alpha", "v2")
    transport.objects.update(second_objects)
    _install_hub(transport, _hub([second]))
    remote.refresh()
    status = remote.residency_status()

    assert status["cold_loads"] == 1
    assert status["resident_entries"] == 0
    assert status["shards"] == [{"identity": "alpha:latest", "mount": "alpha", "tier": "cold"}]


def test_hub_discovery_lists_mounts_before_requesting_a_remote_catalog(tmp_path: Path) -> None:
    import asyncio
    import re

    from chirp.testing import TestClient

    alpha, alpha_objects = _artifact(tmp_path, "alpha", "v1")
    beta, beta_objects = _artifact(tmp_path, "beta", "v1")
    transport = MemoryTransport(alpha_objects | beta_objects)
    _install_hub(transport, _hub([alpha, beta]))
    remote = _registry(tmp_path, transport, RecordingVerifier())
    remote.refresh()
    docs = _remote_docs_app(
        tmp_path, remote, "alpha", "beta", app_name="discovery", private_mounts=frozenset({"beta"})
    )
    alpha_catalog = _object_url(alpha, "catalog")
    beta_catalog = _object_url(beta, "catalog")

    docs.app.freeze()
    docs.app.check()
    assert alpha_catalog not in transport.calls and beta_catalog not in transport.calls

    async def follow_links() -> None:
        async with TestClient(docs.create_app()) as client:
            hub = await client.get("/llms.txt")
            sitemap = await client.get("/sitemap.xml")
            assert hub.status == sitemap.status == 200
            assert "[Alpha](/llms/alpha.txt)" in hub.text
            assert "/sitemaps/alpha.xml" in sitemap.text
            assert "beta" not in hub.text and "beta" not in sitemap.text
            assert alpha_catalog not in transport.calls and beta_catalog not in transport.calls

            mount_index = await client.get("/llms/alpha.txt")
            assert mount_index.status == 200
            link = re.search(r"\]\((/alpha/[^)]+\.md)\)", mount_index.text)
            assert link, mount_index.text
            leaf = await client.get(link.group(1))
            assert leaf.status == 200 and leaf.content_type.startswith("text/markdown")
            assert "v1" in leaf.text
            assert alpha_catalog in transport.calls and beta_catalog not in transport.calls

    asyncio.run(follow_links())


def test_catalog_registry_materializes_only_the_routed_remote_mount(tmp_path: Path) -> None:
    from furatena.catalog.registry import CatalogRegistry, MountConfig
    from furatena.catalog.sources.types import MountSourceConfig

    alpha, alpha_objects = _artifact(tmp_path, "alpha", "v1")
    beta, beta_objects = _artifact(tmp_path, "beta", "v1")
    transport = MemoryTransport(alpha_objects | beta_objects)
    _install_hub(transport, _hub([alpha, beta]))
    remote = _registry(tmp_path, transport, RecordingVerifier())
    remote.refresh()
    mounts = tuple(
        MountConfig(
            id=mount,
            label=mount.title(),
            content_root=tmp_path / f"missing-{mount}",
            url_prefix=f"/{mount}",
            default=mount == "alpha",
            source=MountSourceConfig(provider="remote-shard"),
        )
        for mount in ("alpha", "beta")
    )
    catalog = CatalogRegistry(
        mounts,
        repo_root=tmp_path,
        app_root=tmp_path,
        autodoc=False,
        remote_shards=remote,
        remote_resident_shard_entries=1,
        remote_resident_shard_bytes=8 * 1024 * 1024,
    )
    alpha_catalog = _object_url(alpha, "catalog")
    beta_catalog = _object_url(beta, "catalog")

    assert alpha_catalog not in transport.calls
    assert beta_catalog not in transport.calls
    node = catalog.get("/alpha/guide/")

    assert node is not None
    assert node.node_id == "alpha:latest:guide"
    assert "v1" in catalog.body_html(node)
    assert alpha_catalog in transport.calls
    assert beta_catalog not in transport.calls
    status = catalog.remote_residency_status()
    assert status["composed"]["resident_entries"] == 1
    assert status["composed"]["resident_bytes"] <= status["composed"]["max_resident_bytes"]
    health = catalog.source_health(mount="alpha")
    assert health["mount_count"] == 1
    assert health["mounts"][0]["status"] == "healthy"
    assert {item["mount"] for item in health["remote_residency"]["objects"]["shards"]} == {"alpha"}
    catalog.refresh_remote_shards()
    refreshed = catalog.remote_residency_status()
    assert refreshed["counter_scope"] == "process_lifetime"
    assert refreshed["composed"]["loads"] == 1
    assert refreshed["composed"]["resident_entries"] == 1


def test_broken_publish_is_mount_local_and_previous_generation_can_be_pinned(
    tmp_path: Path,
) -> None:
    alpha_v1, alpha_v1_objects = _artifact(tmp_path, "alpha", "v1")
    beta_v1, beta_v1_objects = _artifact(tmp_path, "beta", "v1")
    transport = MemoryTransport(alpha_v1_objects | beta_v1_objects)
    _install_hub(transport, _hub([alpha_v1, beta_v1]))
    verifier = RecordingVerifier()
    registry = _registry(tmp_path, transport, verifier)
    first = registry.refresh()
    alpha_old = registry.generation("alpha")
    beta_old = registry.generation("beta")
    assert {item.status for item in first.mounts} == {"activated"}

    alpha_v2, alpha_v2_objects = _artifact(tmp_path, "alpha", "v2")
    beta_v2, beta_v2_objects = _artifact(tmp_path, "beta", "v2")
    transport.objects.update(alpha_v2_objects | beta_v2_objects)
    updated_hub = _hub([alpha_v2, beta_v2])
    _install_hub(transport, updated_hub)
    verifier.fail_mounts.add("beta")

    second = registry.refresh()
    outcomes = {item.mount: item for item in second.mounts}

    assert outcomes["alpha"].status == "activated"
    assert outcomes["beta"].status == "failed"
    assert outcomes["beta"].retained_last_known_good is True
    assert registry.generation("alpha").generation_id != alpha_old.generation_id
    assert registry.generation("beta").generation_id == beta_old.generation_id
    assert b"<p>v2</p>" in registry.fetch_node("alpha", "latest", "alpha:latest:guide").presentation
    assert b"<p>v1</p>" in registry.fetch_node("beta", "latest", "beta:latest:guide").presentation

    rolled_back = registry.rollback("alpha", str(alpha_v1["fingerprint"]))

    assert rolled_back.generation_id == alpha_old.generation_id
    assert rolled_back.rollback_pin == alpha_v1["fingerprint"]
    assert b"<p>v1</p>" in registry.fetch_node("alpha", "latest", "alpha:latest:guide").presentation

    pinned = registry.refresh()
    assert {item.mount: item.status for item in pinned.mounts}["alpha"] == "pinned"
    assert registry.generation("alpha").generation_id == alpha_old.generation_id

    registry.unpin("alpha")
    resumed = registry.refresh()
    assert {item.mount: item.status for item in resumed.mounts}["alpha"] == "activated"
    assert b"<p>v2</p>" in registry.fetch_node("alpha", "latest", "alpha:latest:guide").presentation

    verifier.fail_mounts.clear()
    _install_hub(transport, _hub([alpha_v2]))
    removed = registry.refresh()
    assert {item.mount: item.status for item in removed.mounts}["beta"] == "removed"
    assert registry.mounts() == ("alpha",)
    restarted = _registry(tmp_path, MemoryTransport(transport.objects), RecordingVerifier())
    assert restarted.mounts() == ("alpha",)


def test_unrelated_mount_update_preserves_generation_and_warm_presentation_cache(
    tmp_path: Path,
) -> None:
    import asyncio

    from chirp.testing import TestClient

    alpha_v1, alpha_objects = _artifact(tmp_path, "alpha", "v1")
    beta_v1, beta_objects = _artifact(tmp_path, "beta", "v1")
    transport = MemoryTransport(alpha_objects | beta_objects)
    _install_hub(transport, _hub([alpha_v1, beta_v1]))
    registry = _registry(tmp_path, transport, RecordingVerifier())
    first_report = registry.refresh()
    docs = _remote_docs_app(tmp_path, registry, "alpha", "beta", app_name="locality-app")
    alpha_generation = registry.generation("alpha")
    composed_generation = docs.catalog.generation
    alpha_presentation_url = next(
        str(alpha_v1["artifact_base_url"]) + str(item["object_url"])
        for item in alpha_v1["inventory"]
        if item["role"] == "presentation"
    )

    async def get(path: str) -> str:
        client = TestClient(docs.create_app())
        async with client:
            response = await client.get(path)
        assert response.status == 200
        return response.text

    assert "v1" in asyncio.run(get("/alpha/guide/"))
    assert transport.calls.count(alpha_presentation_url) == 1
    alpha_catalog = docs.catalog._active_shard("alpha")
    assert alpha_catalog is not None

    reused = docs.refresh_remote_shards()
    assert {item.mount: item.status for item in reused.mounts} == {
        "alpha": "reused",
        "beta": "reused",
    }
    assert docs.catalog.generation == composed_generation
    assert docs.catalog._active_shard("alpha") is alpha_catalog

    beta_v2, beta_v2_objects = _artifact(tmp_path, "beta", "v2")
    transport.objects.update(beta_v2_objects)
    _install_hub(transport, _hub([alpha_v1, beta_v2]))
    updated = docs.refresh_remote_shards()
    outcomes = {item.mount: item.status for item in updated.mounts}

    assert outcomes == {"alpha": "reused", "beta": "activated"}
    assert registry.generation("alpha").generation_id == alpha_generation.generation_id
    assert registry.generation("alpha").hub_payload_sha256 == first_report.hub_payload_sha256
    assert updated.hub_payload_sha256 != first_report.hub_payload_sha256
    assert docs.catalog._active_shard("alpha") is alpha_catalog
    assert _presentation_cache_stats(alpha_catalog)["entries"] == 1
    assert "v1" in asyncio.run(get("/alpha/guide/"))
    assert transport.calls.count(alpha_presentation_url) == 1
    assert "v2" in asyncio.run(get("/beta/guide/"))


def test_same_mount_refreshes_are_serialized_and_publish_one_complete_generation(
    tmp_path: Path,
) -> None:
    manifest, objects = _artifact(tmp_path, "alpha", "v1")
    transport = MemoryTransport(objects)
    _install_hub(transport, _hub([manifest]))
    registry = _registry(tmp_path, transport, RecordingVerifier())

    with ThreadPoolExecutor(max_workers=4) as pool:
        reports = tuple(pool.map(lambda _: registry.refresh(), range(4)))

    generation_ids = {report.mounts[0].generation_id for report in reports}
    generations = list((tmp_path / "remote-state" / "mounts" / "alpha" / "generations").iterdir())
    assert len(generation_ids) == 1
    assert len(generations) == 1
    assert (tmp_path / "remote-state" / "mounts" / "alpha" / "current" / "selection.json").is_file()


def test_invalid_hub_verification_preserves_all_last_known_good_mounts(tmp_path: Path) -> None:
    manifest, objects = _artifact(tmp_path, "alpha", "v1")
    transport = MemoryTransport(objects)
    hub = _hub([manifest])
    _install_hub(transport, hub)
    verifier = RecordingVerifier()
    registry = _registry(tmp_path, transport, verifier)
    registry.refresh()
    generation_id = registry.generation("alpha").generation_id

    corrupted = copy.deepcopy(hub)
    corrupted["generated_at"] = "2026-08-04T00:00:00Z"
    _install_hub(transport, corrupted)

    with pytest.raises(
        RemoteShardVerificationError, match="hub manifest failed contract validation"
    ):
        registry.refresh()
    assert registry.generation("alpha").generation_id == generation_id


def test_verifier_must_return_explicit_serializable_verified_evidence(tmp_path: Path) -> None:
    manifest, objects = _artifact(tmp_path, "alpha", "v1")
    transport = MemoryTransport(objects)
    _install_hub(transport, _hub([manifest]))

    class EmptyVerifier(RecordingVerifier):
        def verify_hub(self, manifest: Any, *, fetcher: StrictHTTPSFetcher) -> dict[str, Any]:
            _ = manifest, fetcher
            return {}

    registry = _registry(tmp_path, transport, EmptyVerifier())
    with pytest.raises(RemoteShardVerificationError, match="explicit verified evidence"):
        registry.refresh()


def test_tampered_local_receipt_is_not_silently_loaded(tmp_path: Path) -> None:
    manifest, objects = _artifact(tmp_path, "alpha", "v1")
    transport = MemoryTransport(objects)
    _install_hub(transport, _hub([manifest]))
    registry = _registry(tmp_path, transport, RecordingVerifier())
    registry.refresh()
    generation = registry.generation("alpha")
    receipt_path = (
        tmp_path
        / "remote-state"
        / "mounts"
        / "alpha"
        / "generations"
        / generation.generation_id
        / "receipt.json"
    )
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    receipt.pop("hub_verification")
    receipt_path.write_text(json.dumps(receipt), encoding="utf-8")

    restarted = _registry(tmp_path, MemoryTransport(objects), RecordingVerifier())

    assert restarted.mounts() == ()
    assert any("lacks cryptographic evidence" in error for error in restarted.startup_errors)


def test_zero_local_hub_serves_remote_route_and_catalog_without_source_indexing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio

    from chirp.testing import TestClient

    from furatena.catalog.docs_app import DocsApp
    from furatena.catalog.runtime import ServeConfig, ServeMode
    from furatena.catalog.sources.scanner import FilesystemScanner

    manifest_v1, objects_v1 = _artifact(tmp_path, "alpha", "remote-v1")
    transport = MemoryTransport(objects_v1)
    _install_hub(transport, _hub([manifest_v1]))
    registry = _registry(tmp_path, transport, RecordingVerifier())
    registry.refresh()

    app_root = tmp_path / "hub-app"
    app_root.mkdir()
    (app_root / "docs.yaml").write_text(
        """shell: shell.html
views:
  doc: views/doc.html
  doc_list: views/doc_list.html
  api_reference: views/api_reference.html
  home: views/home.html
  default: views/doc.html
theme:
  use: vanilla
  id: furatena
  templates: theme/templates
""",
        encoding="utf-8",
    )
    missing_source = app_root / "corpus-does-not-exist"
    with (app_root / "docs.yaml").open("a", encoding="utf-8") as _f:
        _f.write(
            f"""mounts:
  - id: alpha
    label: Alpha
    content_root: {missing_source}
    url_prefix: /alpha
    default: true
    source:
      provider: remote-shard
""",
        )

    def reject_scan(*args: Any, **kwargs: Any) -> list[Any]:
        _ = args, kwargs
        raise AssertionError("a remote mount attempted local source indexing")

    monkeypatch.setattr(FilesystemScanner, "scan", reject_scan)
    docs = DocsApp.from_paths(
        app_root / "docs.yaml",
        repo_root=tmp_path,
        autodoc=False,
        serve=ServeConfig(ServeMode.AUTHOR, None, False, False),
        remote_shards=registry,
    )
    assert not missing_source.exists()
    assert docs.embedding_index.chunks == ()
    search_hits = docs._search_hits("remote-v1", limit=4)
    assert [hit.node.node_id for hit in search_hits] == ["alpha:latest:guide"]
    assert search_hits[0].keyword_score > 0
    assert search_hits[0].semantic_score > 0
    presentation_url = next(
        str(manifest_v1["artifact_base_url"]) + str(item["object_url"])
        for item in manifest_v1["inventory"]
        if item["role"] == "presentation"
    )
    assert presentation_url not in transport.calls

    async def catalog_export() -> None:
        client = TestClient(docs.create_app())
        async with client:
            exported = await client.get("/catalog.json")
            assert exported.status == 200
            catalog = json.loads(exported.text)
            assert catalog["page_count"] == 1
            assert catalog["pages"][0]["node_id"] == "alpha:latest:guide"

    asyncio.run(catalog_export())
    started = threading.Event()
    release = threading.Event()
    transport.blockers[presentation_url] = (started, release)

    def fetch_page() -> str:
        async def request() -> str:
            client = TestClient(docs.create_app())
            async with client:
                response = await client.get("/alpha/guide/")
            assert response.status == 200
            return response.text

        return asyncio.run(request())

    with ThreadPoolExecutor(max_workers=2) as pool:
        old_request = pool.submit(fetch_page)
        assert started.wait(timeout=10)
        manifest_v2, objects_v2 = _artifact(tmp_path, "alpha", "remote-v2")
        transport.objects.update(objects_v2)
        _install_hub(transport, _hub([manifest_v2]))
        report = docs.refresh_remote_shards()
        assert report.mounts[0].status == "activated"
        release.set()
        old_html = old_request.result(timeout=10)

    assert "Guide remote-v1" in old_html
    assert "remote-v1" in old_html
    assert "Backlink remote-v1" in old_html
    assert "remote-v2" not in old_html
    updated_html = fetch_page()
    assert "Guide remote-v2" in updated_html
    assert "remote-v2" in updated_html
    assert "Backlink remote-v2" in updated_html
    assert "Backlink remote-v1" not in updated_html
    assert transport.calls.count(presentation_url) == 1

    entered_publication = threading.Event()
    finish_publication = threading.Event()
    query_started = threading.Event()
    original_finalize = docs.catalog._finalize_federated

    def paused_finalize() -> None:
        entered_publication.set()
        assert finish_publication.wait(timeout=10)
        original_finalize()

    monkeypatch.setattr(docs.catalog, "_finalize_federated", paused_finalize)
    manifest_v3, objects_v3 = _artifact(tmp_path, "alpha", "remote-v3")
    transport.objects.update(objects_v3)
    _install_hub(transport, _hub([manifest_v3]))

    def read_graph() -> Any:
        query_started.set()
        return docs.catalog.query_graph_snapshot()

    with ThreadPoolExecutor(max_workers=2) as pool:
        refreshing = pool.submit(docs.refresh_remote_shards)
        assert entered_publication.wait(timeout=10)
        reading = pool.submit(read_graph)
        assert query_started.wait(timeout=10)
        assert not reading.done()
        finish_publication.set()
        refreshing.result(timeout=10)
        graph = reading.result(timeout=10)
    assert graph["pages"][0]["title"] == "Guide remote-v3"
    assert graph["namespaces"][0]["page_count"] == 1


def test_federated_query_surfaces_prescope_indexes_and_materialize_only_result_shards(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio

    from chirp.testing import TestClient

    from furatena.catalog.access import AccessRole, AccessSubject
    from furatena.catalog.mcp import FuraMCPServer
    from furatena.catalog.search_experience import (
        build_search_catalog_snapshot,
        search_lint_context,
    )
    from furatena.cli.commands.serve import _compose_serve_preflight

    alpha, alpha_objects = _artifact(tmp_path, "alpha", "needle-alpha")
    alpha_old, alpha_old_objects = _artifact(
        tmp_path,
        "alpha",
        "needle-retired",
        lifecycle_status="eol",
        edition="old",
    )
    beta, beta_objects = _artifact(tmp_path, "beta", "unrelated-beta")
    secret, secret_objects = _artifact(tmp_path, "secret", "needle-secret")
    manifests = (alpha, alpha_old, beta, secret)
    transport = MemoryTransport(alpha_objects | alpha_old_objects | beta_objects | secret_objects)
    _install_hub(transport, _hub(list(manifests)))
    registry = _registry(tmp_path, transport, RecordingVerifier())
    registry.refresh()
    search_urls = {
        str(manifest["identity"]["key"]): _object_url(manifest, "search") for manifest in manifests
    }
    catalog_urls = {
        str(manifest["identity"]["key"]): _object_url(manifest, "catalog") for manifest in manifests
    }
    transport.calls.clear()

    docs = _remote_docs_app(
        tmp_path,
        registry,
        "alpha",
        "beta",
        "secret",
        app_name="federated-query-app",
        private_mounts=frozenset({"secret"}),
    )

    anonymous_snapshot = build_search_catalog_snapshot(docs.catalog)
    admin = AccessSubject.from_values(actor="catalog-admin", roles=[AccessRole.ADMIN])
    authorized_snapshot = build_search_catalog_snapshot(docs.catalog, subject=admin)

    assert anonymous_snapshot.remote_mount_counts == {"alpha": 1, "beta": 1}
    assert authorized_snapshot.remote_mount_counts == {"alpha": 1, "beta": 1, "secret": 1}

    # Startup, lint, and MCP construction use only the local registry projection.
    assert docs.embedding_index.chunks == ()
    assert search_lint_context(docs.catalog)["search_oob"] is False
    server = FuraMCPServer(docs)
    assert not set(search_urls.values()) & set(transport.calls)
    assert not set(catalog_urls.values()) & set(transport.calls)

    app = docs.create_app()
    materialized: list[str] = []
    original_compose = docs.catalog._build_remote_generation_shard

    def record_compose(
        mount: Any,
        remote: Any,
        *,
        route_edition: str,
        admission_edition: str | None = None,
    ) -> Any:
        materialized.append(str(mount.id))
        return original_compose(
            mount,
            remote,
            route_edition=route_edition,
            admission_edition=admission_edition,
        )

    monkeypatch.setattr(docs.catalog, "_build_remote_generation_shard", record_compose)
    contract_checks: list[bool] = []

    def observed_contract_check(snapshot: Any, _result: Any) -> None:
        contract_checks.append(snapshot.router is not None)

    app.register_contract_check(observed_contract_check)
    startup = _compose_serve_preflight(
        docs,
        configured_url="http://127.0.0.1:8001/",
        run_contract_checks=True,
    )
    assert startup.ok is True
    assert startup.page_count == 3
    assert contract_checks == [True, True]
    assert materialized == []
    assert not set(catalog_urls.values()) & set(transport.calls)

    async def browse_search() -> str:
        client = TestClient(app)
        async with client:
            response = await client.get("/search")
            assert response.status == 200
            return response.text

    search_page = asyncio.run(browse_search())
    assert "All mounts" in search_page
    assert "Alpha" in search_page
    assert "Beta" in search_page
    assert 'href="/search?mount=alpha"' in search_page
    assert 'href="/search?mount=beta"' in search_page
    all_scope = search_page.split('title="All mounts"', 1)[1].split("</a>", 1)[0]
    alpha_scope = search_page.split('title="Alpha"', 1)[1].split("</a>", 1)[0]
    beta_scope = search_page.split('title="Beta"', 1)[1].split("</a>", 1)[0]
    assert ">2</small>" in all_scope
    assert ">1</small>" in alpha_scope
    assert ">1</small>" in beta_scope
    assert "Secret" not in search_page
    assert not set(search_urls.values()) & set(transport.calls)
    assert not set(catalog_urls.values()) & set(transport.calls)

    async def query_surfaces() -> tuple[dict[str, Any], tuple[str, ...], tuple[str, ...]]:
        client = TestClient(app)
        async with client:
            response = await client.get("/search.json?q=needle")
            assert response.status == 200
            payload = json.loads(response.text)
            after_json = tuple(transport.calls)
            suggest = await client.get("/search/suggest?q=needle")
            assert suggest.status == 200
            after_suggest = tuple(transport.calls)
        return payload, after_json, after_suggest

    payload, after_json, after_suggest = asyncio.run(query_surfaces())

    assert payload["version"] == 1
    assert payload["query"] == "needle"
    assert payload["count"] == 1
    assert payload["results"][0]["node_id"] == "alpha:latest:guide"
    assert search_urls["alpha:latest"] in transport.calls
    assert search_urls["beta:latest"] in transport.calls
    assert search_urls["secret:latest"] not in transport.calls
    assert search_urls["alpha:old"] not in transport.calls
    assert catalog_urls["alpha:latest"] in transport.calls
    assert set(materialized) == {"alpha"}
    assert docs.catalog.remote_residency_status()["composed"]["resident_entries"] == 1
    assert catalog_urls["beta:latest"] not in after_json
    assert catalog_urls["beta:latest"] not in after_suggest
    assert catalog_urls["secret:latest"] not in transport.calls
    assert catalog_urls["alpha:old"] not in transport.calls
    # Admission happens only after digest, schema, identity, and public-node-set validation.
    assert registry.search_cache_stats()["entries"] == 2

    transport.calls.clear()
    repeated, _after_json, _after_suggest = asyncio.run(query_surfaces())
    mcp = server.call_tool("semantic_search", {"query": "needle"})

    assert repeated == payload
    assert mcp["isError"] is False
    assert mcp["structuredContent"]["results"][0]["node_id"] == "alpha:latest:guide"
    assert transport.calls == []

    excluded = docs.catalog.federated_search_hits(
        "needle-retired",
        edition="old",
        limit=4,
    )
    assert excluded == ()
    assert search_urls["alpha:old"] not in transport.calls
    assert catalog_urls["alpha:old"] not in transport.calls

    included = docs.catalog.federated_search_hits(
        "needle-retired",
        edition="old",
        include_eol=True,
        limit=4,
    )
    assert [hit.node.node_id for hit in included] == ["alpha:old:guide"]
    assert search_urls["alpha:old"] in transport.calls
    assert catalog_urls["alpha:old"] in transport.calls

    authorized = docs.catalog.federated_search_hits(
        "needle-secret",
        mount="secret",
        subject=admin,
        limit=4,
    )
    assert [hit.node.node_id for hit in authorized] == ["secret:latest:guide"]


def test_federated_search_resolves_hit_from_exact_generation_across_refresh(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    old_manifest, old_objects = _artifact(tmp_path, "alpha", "needle-old")
    transport = MemoryTransport(old_objects)
    _install_hub(transport, _hub([old_manifest]))
    registry = _registry(tmp_path, transport, RecordingVerifier())
    registry.refresh()
    docs = _remote_docs_app(tmp_path, registry, "alpha", app_name="search-refresh-race-app")

    new_manifest, new_objects = _artifact(tmp_path, "alpha", "needle-new")
    original_search = registry._search_generations
    refreshed = False

    def search_then_refresh(*args: Any, **kwargs: Any) -> Any:
        nonlocal refreshed
        result = original_search(*args, **kwargs)
        if not refreshed:
            refreshed = True
            transport.objects.update(new_objects)
            _install_hub(transport, _hub([new_manifest]))
            docs.refresh_remote_shards()
        return result

    monkeypatch.setattr(registry, "_search_generations", search_then_refresh)

    hits = docs.catalog.federated_search_hits("needle-old", limit=4)

    assert [hit.node.title for hit in hits] == ["Guide needle-old"]
    assert registry.shard("alpha").fingerprint == new_manifest["fingerprint"]
    assert docs.catalog.remote_residency_status()["composed"]["resident_entries"] == 0

    current = docs.catalog.federated_search_hits("needle-new", limit=4)

    assert [hit.node.title for hit in current] == ["Guide needle-new"]
    assert docs.catalog.remote_residency_status()["composed"]["resident_entries"] == 1


def test_federated_search_does_not_admit_rotated_stable_alias_target(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    old_manifest, old_objects = _artifact(
        tmp_path,
        "alpha",
        "needle-old-stable",
        edition="v1",
    )
    transport = MemoryTransport(old_objects)
    _install_hub(transport, _hub([old_manifest]))
    registry = _registry(tmp_path, transport, RecordingVerifier())
    registry.refresh()
    docs = _remote_docs_app(tmp_path, registry, "alpha", app_name="stable-alias-race-app")

    new_manifest, new_objects = _artifact(
        tmp_path,
        "alpha",
        "needle-new-stable",
        edition="v2",
    )
    original_search = registry._search_generations
    refreshed = False

    def search_then_rotate_stable(*args: Any, **kwargs: Any) -> Any:
        nonlocal refreshed
        result = original_search(*args, **kwargs)
        if not refreshed:
            refreshed = True
            transport.objects.update(new_objects)
            _install_hub(transport, _hub([old_manifest, new_manifest]))
            docs.refresh_remote_shards()
        return result

    monkeypatch.setattr(registry, "_search_generations", search_then_rotate_stable)

    old = docs.catalog.federated_search_hits(
        "needle-old-stable",
        edition="stable",
        limit=4,
    )

    assert [hit.node.title for hit in old] == ["Guide needle-old-stable"]
    assert registry.shard("alpha", "stable").fingerprint == new_manifest["fingerprint"]
    assert registry.shard("alpha", "v1").fingerprint == old_manifest["fingerprint"]
    assert docs.catalog.remote_residency_status()["composed"]["resident_entries"] == 0

    current = docs.catalog.federated_search_hits(
        "needle-new-stable",
        edition="stable",
        limit=4,
    )

    assert [hit.node.title for hit in current] == ["Guide needle-new-stable"]
    assert docs.catalog.remote_residency_status()["composed"]["resident_entries"] == 1


def test_read_only_http_request_pins_search_to_one_composed_generation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio

    from chirp.testing import TestClient

    manifest_v1, objects_v1 = _artifact(tmp_path, "alpha", "v1")
    transport = MemoryTransport(objects_v1)
    _install_hub(transport, _hub([manifest_v1]))
    registry = _registry(tmp_path, transport, RecordingVerifier())
    registry.refresh()
    docs = _remote_docs_app(tmp_path, registry, "alpha", app_name="request-snapshot-app")
    app = docs.create_app()
    catalog = docs.catalog
    nodes_read = threading.Event()
    continue_read = threading.Event()
    generations: list[tuple[str, int]] = []
    from furatena.catalog.snapshot import CatalogSnapshot

    original_all_doc_nodes = CatalogSnapshot.all_doc_nodes
    original_ast_documents = CatalogSnapshot.ast_documents

    def paused_all_doc_nodes(self: CatalogSnapshot) -> list[Any]:
        generations.append(("nodes", self.generation))
        nodes = original_all_doc_nodes(self)
        nodes_read.set()
        assert continue_read.wait(timeout=10)
        return nodes

    def observed_ast_documents(self: CatalogSnapshot) -> dict[str, Any]:
        generations.append(("ast", self.generation))
        return original_ast_documents(self)

    monkeypatch.setattr(CatalogSnapshot, "all_doc_nodes", paused_all_doc_nodes)
    monkeypatch.setattr(CatalogSnapshot, "ast_documents", observed_ast_documents)

    def fetch_search() -> dict[str, Any]:
        async def request() -> dict[str, Any]:
            client = TestClient(app)
            async with client:
                response = await client.get("/search.json")
            assert response.status == 200
            return json.loads(response.text)

        return asyncio.run(request())

    with ThreadPoolExecutor(max_workers=2) as pool:
        reading = pool.submit(fetch_search)
        assert nodes_read.wait(timeout=10)
        manifest_v2, objects_v2 = _artifact(tmp_path, "alpha", "v2")
        transport.objects.update(objects_v2)
        _install_hub(transport, _hub([manifest_v2]))
        docs.refresh_remote_shards()
        continue_read.set()
        payload = reading.result(timeout=10)

    assert {kind for kind, _generation in generations} == {"nodes", "ast"}
    assert {generation for _kind, generation in generations} == {1}
    assert catalog.generation == 2
    assert payload["entries"][0]["title"] == "Guide v1"


def test_pinned_remote_catalog_fetches_presentation_from_its_own_generation(
    tmp_path: Path,
) -> None:
    manifest_v1, objects_v1 = _artifact(tmp_path, "alpha", "v1")
    transport = MemoryTransport(objects_v1)
    _install_hub(transport, _hub([manifest_v1]))
    registry = _registry(tmp_path, transport, RecordingVerifier())
    registry.refresh()
    docs = _remote_docs_app(tmp_path, registry, "alpha", app_name="bound-loader-app")

    snap = docs.catalog.snapshot(include_remote=True)
    node = snap.get("/alpha/guide/")
    assert node is not None
    manifest_v2, objects_v2 = _artifact(tmp_path, "alpha", "v2")
    transport.objects.update(objects_v2)
    _install_hub(transport, _hub([manifest_v2]))
    docs.refresh_remote_shards()
    assert "v1" in snap.body_html(node)

    current = docs.catalog.get("/alpha/guide/")
    assert current is not None
    assert "v2" in docs.catalog.body_html(current)


def test_mcp_resource_and_read_tool_pin_one_composed_generation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from furatena.catalog.mcp import FuraMCPServer

    manifest_v1, objects_v1 = _artifact(tmp_path, "alpha", "v1")
    transport = MemoryTransport(objects_v1)
    _install_hub(transport, _hub([manifest_v1]))
    registry = _registry(tmp_path, transport, RecordingVerifier())
    registry.refresh()
    docs = _remote_docs_app(tmp_path, registry, "alpha", app_name="mcp-snapshot-app")
    server = FuraMCPServer(docs)
    resource_started = threading.Event()
    continue_resource = threading.Event()
    resource_generations: list[int] = []
    original_resource_payload = server._resource_payload

    def paused_resource_payload(uri: str) -> dict[str, Any]:
        snap = docs.catalog.snapshot()
        resource_generations.append(snap.generation)
        resource_started.set()
        assert continue_resource.wait(timeout=10)
        resource_generations.append(snap.generation)
        return original_resource_payload(uri)

    monkeypatch.setattr(server, "_resource_payload", paused_resource_payload)
    with ThreadPoolExecutor(max_workers=2) as pool:
        reading = pool.submit(server.read_resource, "fura://catalog/graph")
        assert resource_started.wait(timeout=10)
        manifest_v2, objects_v2 = _artifact(tmp_path, "alpha", "v2")
        transport.objects.update(objects_v2)
        _install_hub(transport, _hub([manifest_v2]))
        docs.refresh_remote_shards()
        continue_resource.set()
        resource = reading.result(timeout=10)
    assert resource["uri"] == "fura://catalog/graph"
    assert resource_generations == [1, 1]

    monkeypatch.setattr(server, "_resource_payload", original_resource_payload)
    tool_started = threading.Event()
    continue_tool = threading.Event()
    tool_generations: list[int] = []

    def paused_semantic_search(arguments: dict[str, Any]) -> dict[str, Any]:
        _ = arguments
        snap = docs.catalog.snapshot()
        tool_generations.append(snap.generation)
        tool_started.set()
        assert continue_tool.wait(timeout=10)
        tool_generations.append(snap.generation)
        return {"schema_version": 1, "query": "guide", "count": 0, "results": []}

    monkeypatch.setattr(server, "_semantic_search", paused_semantic_search)
    with ThreadPoolExecutor(max_workers=2) as pool:
        reading = pool.submit(server.call_tool, "semantic_search", {"query": "guide"})
        assert tool_started.wait(timeout=10)
        manifest_v3, objects_v3 = _artifact(tmp_path, "alpha", "v3")
        transport.objects.update(objects_v3)
        _install_hub(transport, _hub([manifest_v3]))
        docs.refresh_remote_shards()
        continue_tool.set()
        result = reading.result(timeout=10)
    assert result["isError"] is False
    assert tool_generations == [2, 2]
    assert docs.catalog.generation == 3


def test_remote_presentation_cache_coalesces_same_node_but_not_unrelated_nodes(
    tmp_path: Path,
) -> None:
    from furatena.catalog.loader import DocCatalog

    raw = {
        "channel": "latest",
        "edition": "latest",
        "edges": [],
        "pages": [
            {
                "edition": "latest",
                "mount": "alpha",
                "node_id": f"alpha:latest:{slug}",
                "slug": slug,
                "title": slug.title(),
                "url": f"/alpha/{slug}/",
            }
            for slug in ("one", "two")
        ],
    }
    barrier = threading.Barrier(2)
    calls: list[str] = []
    calls_lock = threading.Lock()

    def parallel_loader(node_id: str) -> bytes:
        with calls_lock:
            calls.append(node_id)
        barrier.wait(timeout=10)
        return f"<p>{node_id}</p>".encode()

    parallel = DocCatalog.from_remote(
        raw,
        mount="alpha",
        edition="latest",
        presentation_loader=parallel_loader,
        content_root=tmp_path / "missing",
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        values = tuple(pool.map(parallel.body_html, parallel.nodes))
    assert len(calls) == 2
    assert all("alpha:latest:" in value for value in values)

    started = threading.Event()
    release = threading.Event()
    same_key_calls = 0
    counter_lock = threading.Lock()

    def coalesced_loader(node_id: str) -> bytes:
        nonlocal same_key_calls
        with counter_lock:
            same_key_calls += 1
        started.set()
        assert release.wait(timeout=10)
        return f"<p>{node_id}</p>".encode()

    coalesced = DocCatalog.from_remote(
        raw,
        mount="alpha",
        edition="latest",
        presentation_loader=coalesced_loader,
        content_root=tmp_path / "missing",
    )
    node = coalesced.nodes[0]
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(coalesced.body_html, node) for _ in range(8)]
        assert started.wait(timeout=10)
        release.set()
        values = [future.result(timeout=10) for future in futures]
    assert same_key_calls == 1
    assert len(set(values)) == 1
    assert _presentation_cache_stats(coalesced)["flights"] == 0


def test_remote_presentation_cache_is_bounded_evicts_and_never_caches_failures(
    tmp_path: Path,
) -> None:
    from furatena.catalog.loader import DocCatalog

    raw = {
        "channel": "latest",
        "edition": "latest",
        "edges": [],
        "pages": [
            {
                "edition": "latest",
                "mount": "alpha",
                "node_id": f"alpha:latest:{slug}",
                "slug": slug,
                "title": slug.title(),
                "url": f"/alpha/{slug}/",
            }
            for slug in ("one", "two", "three")
        ],
    }
    calls: list[str] = []

    def loader(node_id: str) -> bytes:
        calls.append(node_id)
        return f"<p>{node_id}</p>".encode()

    bounded = DocCatalog.from_remote(
        raw,
        mount="alpha",
        edition="latest",
        presentation_loader=loader,
        content_root=tmp_path / "missing",
        presentation_cache_entries=2,
        presentation_cache_bytes=1_024,
    )
    one, two, three = bounded.nodes
    bounded.body_html(one)
    bounded.body_html(two)
    bounded.body_html(one)
    bounded.body_html(three)
    bounded.body_html(two)
    assert calls.count(one.node_id) == 1
    assert calls.count(two.node_id) == 2
    assert _presentation_cache_stats(bounded) == {
        "entries": 2,
        "bytes": len(f"<p>{three.node_id}</p>".encode()) + len(f"<p>{two.node_id}</p>".encode()),
        "flights": 0,
        "max_entries": 2,
        "max_bytes": 1_024,
    }

    oversized_calls = 0

    def oversized_loader(node_id: str) -> bytes:
        nonlocal oversized_calls
        oversized_calls += 1
        return f"<p>{node_id}</p>".encode()

    oversized = DocCatalog.from_remote(
        raw,
        mount="alpha",
        edition="latest",
        presentation_loader=oversized_loader,
        content_root=tmp_path / "missing",
        presentation_cache_entries=2,
        presentation_cache_bytes=4,
    )
    assert oversized.body_html(oversized.nodes[0])
    assert oversized.body_html(oversized.nodes[0])
    assert oversized_calls == 2
    assert _presentation_cache_stats(oversized)["entries"] == 0

    attempts = 0
    failure_started = threading.Event()
    release_failure = threading.Event()

    def flaky_loader(node_id: str) -> bytes:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            failure_started.set()
            assert release_failure.wait(timeout=10)
            raise RemoteShardFetchError(
                "The injected remote presentation fetch failed during testing.",
                mount="alpha",
                operation="remote_shard_read",
            )
        return f"<p>{node_id}</p>".encode()

    flaky = DocCatalog.from_remote(
        raw,
        mount="alpha",
        edition="latest",
        presentation_loader=flaky_loader,
        content_root=tmp_path / "missing",
    )
    flaky_cache = flaky._remote_presentation_cache
    assert flaky_cache is not None
    with ThreadPoolExecutor(max_workers=2) as pool:
        owner = pool.submit(flaky.body_html, flaky.nodes[0])
        assert failure_started.wait(timeout=10)
        waiter = pool.submit(flaky.body_html, flaky.nodes[0])
        with flaky_cache._lock:
            flight = flaky_cache._flights[flaky.nodes[0].node_id]
        assert flight.coalesced.wait(timeout=10)
        release_failure.set()
        errors = [future.exception(timeout=10) for future in (owner, waiter)]
    assert all(isinstance(error, RemoteShardFetchError) for error in errors)
    assert {error.code for error in errors if isinstance(error, RemoteShardFetchError)} == {
        "fura.remote_shard.fetch"
    }
    assert {
        tuple(sorted(error.context.items()))
        for error in errors
        if isinstance(error, RemoteShardFetchError)
    } == {(("mount", "alpha"), ("operation", "remote_shard_read"))}
    assert _presentation_cache_stats(flaky)["flights"] == 0
    assert flaky.body_html(flaky.nodes[0])
    assert attempts == 2


def test_product_scopes_bind_independent_public_indexes(tmp_path: Path) -> None:
    import asyncio

    from chirp.testing import TestClient

    from furatena.catalog.mcp import FuraMCPServer, MCPError

    assets = [
        _artifact(tmp_path, "robotics", "needle-robotics"),
        _artifact(tmp_path, "compute", "needle-compute"),
        _artifact(tmp_path, "networking", "needle-v2", edition="2.8", lifecycle_status="legacy"),
        _artifact(tmp_path, "networking", "needle-v3", edition="3.1"),
        _artifact(tmp_path, "networking", "needle-retired", edition="1.0", lifecycle_status="eol"),
        _artifact(tmp_path, "secret", "needle-hidden"),
    ]
    objects = {k: v for _, files in assets for k, v in files.items()}
    transport = MemoryTransport(objects)
    _install_hub(transport, _hub([manifest for manifest, _ in assets]))
    registry = _registry(tmp_path, transport, RecordingVerifier())
    registry.refresh()
    transport.calls.clear()
    config = {
        "products": {
            "robotics": {"robotics": "latest", "networking": "2.8"},
            "compute": {"compute": "latest", "networking": "3.1", "secret": "latest"},
            "networking": {"networking": "latest"},
            "historic": {"historic": "latest", "networking": "1.0"},
            "secret": {"secret": "latest", "networking": "2.8"},
        },
        "families": {"field": ["robotics", "robotics"]},
        "groups": {"equipment": ["field", "compute"]},
        "collections": {
            "support": ["equipment", "field", "networking"],
            "partial": ["equipment", "networking", "historic"],
        },
    }

    def portal(name: str) -> Any:
        return _remote_docs_app(
            tmp_path,
            registry,
            "robotics",
            "compute",
            "networking",
            "secret",
            app_name=name,
            private_mounts=frozenset({"secret"}),
            scopes=config,
        )

    docs = portal("enterprise")
    server = FuraMCPServer(docs)

    def search(scope: str, **filters: Any) -> Any:
        return server.call_tool("semantic_search", {"query": "needle", "scope": scope, **filters})[
            "structuredContent"
        ]

    for invalid in ("unknown", "", "secret"):
        with pytest.raises(MCPError):
            search(invalid)
    with pytest.raises(MCPError, match="lifecycle"):
        search("field", status="other")
    assert search("field", mount="compute")["results"] == []
    assert search("field", edition="3.1")["results"] == []
    registry.max_search_fanout = 2
    with pytest.raises(MCPError, match="source limit"):
        search("support")
    assert not set(transport.calls) & {_object_url(manifest, "search") for manifest, _ in assets}
    registry.max_search_fanout = 16
    field = search("field")
    assert {r["node_id"] for r in field["results"]} == {
        "robotics:latest:guide",
        "networking:2.8:guide",
    }
    assert _object_url(assets[3][0], "search") not in transport.calls
    support = search("support")
    assert support["count"] == 4
    assert support["coverage"]["complete"] is True
    assert len(support["coverage"]["sources"]) == 4
    assert all(item["fingerprint"] for item in support["coverage"]["sources"])
    current = next(item for item in support["coverage"]["sources"] if item["edition"] == "3.1")
    assert current["products"] == ["compute", "networking"]
    assert "secret" not in json.dumps(support)
    assert search("support", limit=1)["results"] == support["results"][:1]
    assert search("partial")["coverage"]["complete"] is False
    assert search("historic")["results"] == []
    assert _object_url(assets[4][0], "search") not in transport.calls
    retired = search("historic", include_eol=True)["results"][0]
    assert retired["edition"] == "1.0"
    citation = {key: retired[key] for key in ("node_id", "shard_fingerprint")}
    with pytest.raises(MCPError, match="unknown node_id"):
        server.call_tool("retrieve_node", citation)
    fetched = server.call_tool("retrieve_node", {**citation, "include_eol": True})
    assert fetched["structuredContent"]["edition_status"] == "eol"
    assert _object_url(assets[5][0], "search") not in transport.calls

    async def check_reader() -> None:
        async with TestClient(docs.create_app()) as client:
            for path in ("/search", "/search/semantic", "/search.json", "/search/suggest"):
                bad = await client.get(path + "?q=needle&scope=unknown")
                assert bad.status == 400
                response = await client.get(path + "?q=needle&scope=support")
                assert response.status == 200, response.text[:450]
                if path in ("/search/semantic", "/search.json"):
                    data = json.loads(response.text)
                    assert data["coverage"] == support["coverage"]
                    assert [r["node_id"] for r in data["results"]] == [
                        r["node_id"] for r in support["results"]
                    ]
                elif path == "/search":
                    assert 'name="scope" value="support"' in response.text
                    assert "2.8" in response.text and "3.1" in response.text
                    assert "needle-hidden" not in response.text
                else:
                    assert "scope=support" in response.text
            partial = await client.get(
                "/search?q=needle&scope=partial",
                headers={"HX-Request": "true", "HX-Target": "search-results-panel"},
            )
            assert "Partial results" in partial.text
            empty = await client.get("/search.json?scope=field")
            assert json.loads(empty.text)["results"] == []

    asyncio.run(check_reader())
    config["products"]["compute"]["networking"] = "2.8"
    other = FuraMCPServer(portal("rollback"))
    changed = other.call_tool("semantic_search", {"query": "needle", "scope": "compute"})[
        "structuredContent"
    ]
    assert {r["edition"] for r in changed["results"]} == {"latest", "2.8"}
    assert search("field") == field
    assert search("support") == support


async def test_product_scopes_retrieve_the_cited_publication_across_refresh(tmp_path: Path) -> None:
    from chirp.testing import TestClient
    from milo.testing import MCPClient

    from furatena.catalog.mcp import FuraMCPServer, MCPError, build_milo_cli

    product, files = _artifact(tmp_path, "robotics", "robotics")
    pinned, old_files = _artifact(
        tmp_path, "networking", "needle-original", edition="2.8", lifecycle_status="legacy"
    )
    current, current_files = _artifact(tmp_path, "networking", "needle-current", edition="3.1")
    transport = MemoryTransport(files | old_files | current_files)
    _install_hub(transport, _hub([product, pinned, current]))
    registry = _registry(tmp_path, transport, RecordingVerifier())
    registry.refresh()
    docs = _remote_docs_app(
        tmp_path,
        registry,
        "robotics",
        "networking",
        app_name="pilot",
        scopes={"products": {"robotics": {"robotics": "latest", "networking": "2.8"}}},
    )
    server = FuraMCPServer(docs)
    client = MCPClient(build_milo_cli(server))
    client.initialize()
    search = client.call("semantic_search", query="needle", scope="robotics").structured
    [hit] = search["results"]
    assert hit["node_id"] == "networking:2.8:guide"
    assert hit["shard_fingerprint"] == pinned["fingerprint"]
    citation = {key: hit[key] for key in ("node_id", "shard_fingerprint")}

    async with TestClient(docs.create_app()) as http:
        for route in ("/search.json", "/search/semantic"):
            response = await http.get(route + "?scope=robotics&q=needle")
            [result] = json.loads(response.text)["results"]
            assert {key: result[key] for key in citation} == citation

        newer, newer_files = _artifact(tmp_path, "networking", "needle-next", edition="4.0")
        transport.objects.update(newer_files)
        _install_hub(transport, _hub([product, pinned, newer]))
        docs.refresh_remote_shards()
        assert registry.shard("networking").edition == "4.0"
        path = f"/catalog/retrieve?id={hit['node_id']}&shard_fingerprint={hit['shard_fingerprint']}"
        response = await http.get(path)
        assert response.status == 200
        fetched = client.call("retrieve_node", **citation).structured
        assert json.loads(response.text) == fetched
        for key in (
            "node_id",
            "mount",
            "edition",
            "edition_status",
            "url",
            "title",
            "shard_fingerprint",
        ):
            assert fetched[key] == hit[key]
        assert fetched["edition_status"] == "legacy"
        assert [chunk["text"] for chunk in fetched["chunks"]] == ["needle-original"]
        assert fetched["similar"] == []
        assert client.call("retrieve_node", node_id=hit["node_id"]).structured == fetched

        # A warm, valid fingerprint cannot grant access after a policy change.
        restricted = _remote_docs_app(
            tmp_path,
            registry,
            "robotics",
            "networking",
            app_name="restricted",
            private_mounts=frozenset({"networking"}),
        )
        with pytest.raises(MCPError, match="unknown node_id"):
            FuraMCPServer(restricted).call_tool("retrieve_node", citation)
        async with TestClient(restricted.create_app()) as denied:
            assert (await denied.get(path)).status == 404

        # Reusing the same node id for different bytes invalidates the citation.
        replacement, replacements = _artifact(
            tmp_path,
            "networking",
            "needle-republished",
            edition="2.8",
            lifecycle_status="legacy",
        )
        transport.objects.update(replacements)
        _install_hub(transport, _hub([product, replacement, newer]))
        docs.refresh_remote_shards()
        assert registry.shard("networking", "2.8").fingerprint == replacement["fingerprint"]
        assert (await http.get(path)).status == 404
        assert client.call("retrieve_node", **citation).is_error
        with pytest.raises(MCPError, match="unknown node_id"):
            server.call_tool("retrieve_node", citation)
        fresh = client.call("semantic_search", query="needle", scope="robotics").structured
        [updated] = fresh["results"]
        assert updated["node_id"] == hit["node_id"]
        assert updated["shard_fingerprint"] == replacement["fingerprint"]
        updated_citation = {key: updated[key] for key in citation}
        assert (
            client.call("retrieve_node", **updated_citation).structured["title"] == updated["title"]
        )

        # A verified removal must also invalidate a previously warmed result.
        _install_hub(transport, _hub([product]))
        docs.refresh_remote_shards()
        with pytest.raises(MCPError, match="unknown node_id"):
            server.call_tool("retrieve_node", updated_citation)
        partial = client.call("semantic_search", query="needle", scope="robotics").structured
        assert partial["coverage"]["complete"] is False
        assert partial["results"] == []


def test_product_scopes_abstain_when_the_cited_catalog_is_offline(tmp_path: Path) -> None:
    from furatena.catalog.mcp import FuraMCPServer, MCPError

    manifest, objects = _artifact(tmp_path, "networking", "needle")
    transport = MemoryTransport(objects)
    _install_hub(transport, _hub([manifest]))

    def reader(name: str) -> FuraMCPServer:
        registry = _registry(tmp_path / name, transport, RecordingVerifier())
        registry.refresh()
        return FuraMCPServer(
            _remote_docs_app(
                tmp_path,
                registry,
                "networking",
                app_name=name + "-app",
                scopes={"products": {"networking": {"networking": "latest"}}},
            )
        )

    query = {"scope": "networking", "query": "needle"}
    result = reader("first").call_tool("semantic_search", query)["structuredContent"]
    [hit] = result["results"]
    citation = {key: hit[key] for key in ("node_id", "shard_fingerprint")}
    transport.objects.pop(_object_url(manifest, "catalog"))
    cold = reader("cold")
    with pytest.raises(MCPError, match="unknown node_id"):
        cold.call_tool("retrieve_node", citation)
    partial = cold.call_tool("semantic_search", query)["structuredContent"]
    assert partial["coverage"] == {"complete": False, "sources": []}
    assert partial["results"] == []


async def test_remote_only_preview_serves_the_search_link_without_a_local_freeze(
    tmp_path: Path,
) -> None:
    from urllib.parse import urlsplit

    from chirp.testing import TestClient

    from furatena.catalog.docs_app import DocsApp
    from furatena.catalog.runtime import ServeConfig, ServeMode

    current, current_files = _artifact(tmp_path, "library", "needle", edition="1.2.3")
    old, old_files = _artifact(
        tmp_path, "library", "older", edition="1.0", lifecycle_status="legacy"
    )
    transport = MemoryTransport(current_files | old_files)
    _install_hub(transport, _hub([current, old]))
    registry = _registry(tmp_path, transport, RecordingVerifier())
    registry.refresh()
    configured = _remote_docs_app(
        tmp_path,
        registry,
        "library",
        app_name="pilot-reader",
        scopes={"products": {"library": {"library": "1.2.3"}}},
    )
    docs = DocsApp.from_paths(
        configured.config.root / "docs.yaml",
        repo_root=tmp_path,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, None, True, False),
        remote_shards=registry,
    )
    assert not docs.embedding_index.chunks
    assert not (docs.config.root / "frozen").exists()
    assert docs.catalog.edition_lifecycle_for("library", "latest").edition == "1.2.3"
    assert docs.catalog.edition_status_for("library", "1.0") == "legacy"
    with pytest.raises(KeyError):
        docs.catalog.edition_status_for("library", "unknown")

    async with TestClient(docs.create_app()) as http:
        assert (await http.get("/readyz")).status == 503
        search = await http.get("/search/semantic?scope=library&q=needle")
        [hit] = json.loads(search.text)["results"]
        assert hit["edition"] == "1.2.3"
        page = await http.get(urlsplit(hit["url"]).path)
        assert page.status == 200, page.text[:350]
        assert "Guide needle" in page.text
        catalog = await http.get("/catalog.json")
        assert catalog.status == 200
        assert json.loads(catalog.text)["pages"][0]["node_id"] == hit["node_id"]
        assert (await http.get("/readyz")).status == 200

        # A verified withdrawal must take the warm reader out of service.
        other, files = _artifact(tmp_path, "other", "unrelated")
        transport.objects.update(files)
        _install_hub(transport, _hub([other]))
        docs.refresh_remote_shards()
        assert (await http.get("/readyz")).status == 503
        with pytest.raises(KeyError):
            docs.catalog.edition_status_for("library", "1.2.3")


def test_search_materializes_only_winners_across_ranked_shards(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from unittest.mock import patch

    from furatena.catalog import remote_shards
    from furatena.catalog.federated_search import FederatedShardSearchHit

    alpha, alpha_objects = _artifact(tmp_path, "alpha", "needle-alpha")
    beta, beta_objects = _artifact(tmp_path, "beta", "needle-beta")
    transport = MemoryTransport(alpha_objects | beta_objects)
    _install_hub(transport, _hub([beta, alpha]))
    registry = _registry(tmp_path, transport, RecordingVerifier())
    registry.refresh()

    def ranked(shard, query, limit):
        scores = {
            "alpha": [(0.9, 0.3), (0.7, 0.5), (0.5, 0.4)],
            "beta": [(0.9, 0.4), (0.7, 0.5), (0.4, 0.2)],
        }
        return tuple(
            FederatedShardSearchHit(f"{shard.mount}-{i}", "Same", "", score, keyword, 0.1)
            for i, (score, keyword) in enumerate(scores[shard.mount])
        )

    monkeypatch.setattr(registry, "_search_shard", ranked)
    with patch.object(
        remote_shards, "FederatedSearchHit", wraps=remote_shards.FederatedSearchHit
    ) as created:
        result = registry.search("needle", limit=3)
    assert [hit.node_id for hit in result.hits] == ["beta-0", "alpha-0", "alpha-1"]
    assert created.call_count == 3
    assert result.searched_shards == ("alpha:latest", "beta:latest")
