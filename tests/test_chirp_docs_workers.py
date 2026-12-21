"""Tests for parallel docs catalog workers."""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
APP_ROOT = REPO / "app"

sys.path.insert(0, str(REPO / "src"))

ROOT = APP_ROOT


def test_resolve_workers_explicit():
    from furatena.catalog.workers import resolve_workers

    assert resolve_workers(4) == 4
    assert resolve_workers(0) == 1
    assert resolve_workers(-1) == 1


def test_resolve_workers_env(monkeypatch):
    from furatena.catalog.workers import resolve_workers

    monkeypatch.setenv("FURA_WORKERS", "3")
    assert resolve_workers(None) == 3
    monkeypatch.delenv("FURA_WORKERS", raising=False)
    assert resolve_workers(None) >= 1


def test_parallel_registry_matches_sequential(monkeypatch):
    from furatena.catalog.config import load_docs_config
    from furatena.catalog.registry import CatalogRegistry

    monkeypatch.chdir(ROOT)
    docs_config = load_docs_config(ROOT / "docs.yaml")
    mounts_path = ROOT / "docs.yaml"
    autodoc_config = REPO / "config" / "autodoc.yaml"
    kwargs = {
        "repo_root": REPO,
        "app_root": ROOT,
        "rewrites_path": docs_config.rewrites_path,
        "inventories_path": docs_config.inventories_path,
        "autodoc_config": autodoc_config,
        "autodoc": False,
    }

    sequential = CatalogRegistry.from_config(mounts_path, workers=1, **kwargs)
    parallel = CatalogRegistry.from_config(mounts_path, workers=4, **kwargs)

    seq_urls = sorted(node.url for node in sequential.nodes)
    par_urls = sorted(node.url for node in parallel.nodes)
    assert seq_urls == par_urls
    assert len(sequential.nodes) == len(parallel.nodes)


def test_dcp_schema_validates_live_registry():
    from furatena.catalog.config import load_docs_config
    from furatena.catalog.dcp_validate import validate_catalog_graph
    from furatena.catalog.registry import CatalogRegistry

    docs_config = load_docs_config(ROOT / "docs.yaml")
    registry = CatalogRegistry.from_config(
        ROOT / "docs.yaml",
        repo_root=REPO,
        app_root=ROOT,
        rewrites_path=docs_config.rewrites_path,
        inventories_path=docs_config.inventories_path,
        autodoc=False,
        workers=1,
    )
    errors = validate_catalog_graph(registry)
    assert errors == []


def test_dcp_compatibility_fixtures_validate():
    from furatena.catalog.dcp_validate import dcp_fixture_paths, validate_catalog_json_file

    fixtures = dcp_fixture_paths()
    assert {path.name for path in fixtures} == {"catalog-v2.json", "catalog-v3.json"}
    for path in fixtures:
        assert validate_catalog_json_file(path) == []


def test_dcp_compatibility_fixtures_cover_policy_surfaces():
    from furatena.catalog.dcp_validate import dcp_fixture_paths

    fixtures = {
        path.name: json.loads(path.read_text(encoding="utf-8")) for path in dcp_fixture_paths()
    }
    v2 = fixtures["catalog-v2.json"]
    v3 = fixtures["catalog-v3.json"]

    for payload in (v2, v3):
        assert payload["pages"]
        assert payload["edges"]
        assert payload["namespaces"]
        assert payload["inventories"]
        assert any(page.get("content", {}).get("headings") for page in payload["pages"])
        assert any(page.get("content", {}).get("links") for page in payload["pages"])
        assert any(page.get("content", {}).get("directives") for page in payload["pages"])

    assert v3["graph_nodes"] == [
        {
            "id": "schema:User",
            "kind": "api_schema",
            "label": "User",
            "mount": "chirp",
            "edition": "latest",
        }
    ]
    assert any(
        edge["kind"] == "api_schema" and edge["target"] == "schema:User" for edge in v3["edges"]
    )


def test_dcp_validator_rejects_unsupported_version(tmp_path: Path):
    from furatena.catalog.dcp_validate import validate_catalog_json_file

    sample = tmp_path / "catalog.json"
    sample.write_text(
        '{"schema_version": 99, "channel": "latest", "page_count": 0, '
        '"pages": [], "edges": [], "namespaces": []}',
        encoding="utf-8",
    )

    errors = validate_catalog_json_file(sample)
    assert errors
    assert "unsupported DCP schema_version" in errors[0]


def test_html_format_bridge_indexed():
    from furatena.catalog.config import load_docs_config
    from furatena.catalog.registry import CatalogRegistry

    docs_config = load_docs_config(ROOT / "docs.yaml")
    registry = CatalogRegistry.from_config(
        ROOT / "docs.yaml",
        repo_root=REPO,
        app_root=ROOT,
        rewrites_path=docs_config.rewrites_path,
        inventories_path=docs_config.inventories_path,
        autodoc=False,
        workers=1,
    )
    node = registry.get_by_slug("formats/html-bridge", mount="shared")
    assert node is not None
    assert node.content_format == "html"
    assert "HTML format bridge" in node.title or "html" in node.slug


def test_compiled_dcp_checks_agree_with_draft_2020_12() -> None:
    from copy import deepcopy

    from furatena.catalog import dcp_validate as dcp

    schema = dcp.load_catalog_v3_schema()
    sample = next(path for path in dcp.dcp_fixture_paths() if path.name == "catalog-v3.json")
    payload = json.loads(sample.read_bytes())
    assert dcp._valid_export(payload, schema)
    assert dcp.validate_catalog_payload(payload, schema=schema) == []

    # A supplied schema always takes the reference path. Require identical
    # diagnostic paths and messages for invalid nested exports.
    for path, bad in (
        (("pages", 0, "node_id"), "not-an-id"),
        (("pages", 0, "source_kind"), "unknown"),
        (("pages", 0, "provenance", "site"), 0),
        (("pages", 0, "content", "headings", 0, "line"), 0),
        (("pages", 0, "toc", 0, "depth"), True),
        (("pages", 0, "content", "links", 0, "href"), None),
        (("pages", 0, "api_operation"), {"external_docs": [{}]}),
        (("pages", 0, "api_try_it"), {"modes": [{"id": "bad"}]}),
        (("edges", 0, "kind"), []),
        (("namespaces", 0, "page_count"), -1),
        (("page_count",), False),
        (("graph_nodes",), {}),
        (("inventories",), [{}]),
        (("structure_index",), {"schema_version": 1}),
    ):
        changed = deepcopy(payload)
        target = changed
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = bad
        expected = dcp.validate_catalog_payload(changed, schema=schema)
        assert expected, path
        assert not dcp._valid_export(changed, schema), path
        assert dcp.validate_catalog_payload(changed) == expected, path


def test_dcp_delegates_custom_and_unrecognized_schema_rules(monkeypatch) -> None:
    from furatena.catalog import dcp_validate as dcp

    sample = next(path for path in dcp.dcp_fixture_paths() if path.name == "catalog-v3.json")
    payload = json.loads(sample.read_bytes())
    schema = dcp.load_catalog_v3_schema()
    # Draft 2020-12 accepts an integral float. The conservative fast path
    # delegates to the reference validator when unsure.
    payload["page_count"] = float(payload["page_count"])
    assert not dcp._valid_export(payload, schema)
    assert dcp.validate_catalog_payload(payload) == []
    payload["page_count"] = int(payload["page_count"])
    schema["$defs"]["page"]["properties"]["title"]["minLength"] = 500
    assert not dcp._valid_export(payload, schema)
    expected = dcp.validate_catalog_payload(payload, schema=schema)
    assert expected
    monkeypatch.setattr(dcp, "load_catalog_schema", lambda version: schema)
    assert dcp.validate_catalog_payload(payload) == expected
