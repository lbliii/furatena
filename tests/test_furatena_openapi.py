"""Verify the reader OpenAPI contract against the actual anonymous application."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import pytest
from chirp.testing import TestClient
from jsonschema import Draft202012Validator

from furatena.catalog.docs_app import DocsApp
from furatena.catalog.playground import Playground
from furatena.catalog.runtime import ServeConfig, ServeMode

ROOT = Path(__file__).resolve().parents[1]
SPEC = json.loads((ROOT / "app/reference-data/openapi.json").read_text())
NODE_ID = "furatena:latest:docs/get-started/installation"
SAMPLES = {
    "/search.json": {"q": "installation"},
    "/search/semantic": {"q": "installation"},
    "/catalog/retrieve": {"id": NODE_ID},
    "/catalog/diff": {"from": "latest", "to": "latest", "limit": 1},
    "/catalog/query.json": {"limit": 1},
    "/catalog/api-operations.json": {},
    "/channels.json": {},
    "/versions.json": {},
    "/tools.json": {},
    "/catalog.json": {},
    "/structure.json": {},
}


def test_generation_is_stable_and_check_does_not_write(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.syspath_prepend(str(ROOT))
    from scripts import generate_furatena_openapi as generator

    assert generator.main(["--check"]) == 0
    output = tmp_path / "spec.json"
    monkeypatch.setattr(generator, "OUTPUT", output)
    assert generator.main(["--check"]) == 1
    assert not output.exists()
    assert generator.main(["--write"]) == 0
    assert json.loads(output.read_text()) == SPEC
    output.write_text("{}")
    assert generator.main(["--check"]) == 1
    assert output.read_text() == "{}"


def test_scope_is_an_explicit_public_get_allowlist() -> None:
    assert SPEC["openapi"] == "3.1.0"
    assert SPEC["info"]["title"] == "Furatena"
    assert SPEC["paths"].keys() == SAMPLES.keys()
    ids = []
    for path, item in SPEC["paths"].items():
        assert item.keys() == {"get"}
        operation = item["get"]
        ids.append(operation["operationId"])
        parameters = {p["name"]: p for p in operation["parameters"]}
        assert len(parameters) == len(operation["parameters"])
        assert "include_private" not in parameters
        assert {k: p["example"] for k, p in parameters.items() if "example" in p} == SAMPLES[path]
        for key, value in SAMPLES[path].items():
            Draft202012Validator(parameters[key]["schema"]).validate(value)
    assert len(ids) == len(set(ids))
    for schema in SPEC["components"]["schemas"].values():
        Draft202012Validator.check_schema(schema)


@pytest.fixture(scope="module")
def client() -> TestClient:
    docs = DocsApp.from_paths(
        ROOT / "app/docs.yaml",
        repo_root=ROOT,
        autodoc_config=ROOT / "config/autodoc.yaml",
        autodoc=True,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )
    return TestClient(docs.create_app())


async def _get(client: TestClient, path: str, query: dict[str, Any], status: int = 200):
    response = await client.get(path + ("?" + urlencode(query) if query else ""))
    assert response.status == status, path
    assert response.content_type.startswith("application/json")
    body = json.loads(response.text)
    contract = SPEC["paths"][path]["get"]["responses"][str(status)]
    schema = contract["content"]["application/json"]["schema"]
    Draft202012Validator({"components": SPEC["components"], **schema}).validate(body)
    return body


async def test_live_manifest_and_success_payloads(client: TestClient) -> None:
    response = await client.get("/routes.json")
    routes = json.loads(response.text)["routes"]
    public = {
        route["path"]
        for route in routes
        if "GET" in route["methods"] and route["response_contract"] == "json"
    }
    assert SAMPLES.keys() <= public
    for path, params in SAMPLES.items():
        data = await _get(client, path, params)
        if path in {"/search.json", "/search/semantic"}:
            assert data["results"][0]["node_id"] == NODE_ID
        elif path == "/catalog/retrieve":
            assert data["node_id"] == NODE_ID and data["chunks"]
        elif path == "/catalog/diff":
            assert data["summary"]["changed"] == 0
        elif path == "/catalog/api-operations.json":
            assert all(
                item["source_spec"] == "app/reference-data/openapi.json"
                for item in data["operations"]
            )
            gateway = Playground.load(ROOT / "config/playground-demo.json", data)
            for operation in gateway.policy.operations.values():
                assert operation.demo_base_url and operation.method == "GET"
                assert not operation.live and not operation.collection
                assert operation.query_defaults == SAMPLES[operation.path]
            assert {item["operation_id"] for item in data["operations"]} >= {
                item["get"]["operationId"] for item in SPEC["paths"].values()
            }


async def test_alternate_response_shapes(client: TestClient) -> None:
    index = await _get(client, "/search.json", {})
    assert index["entries"] and "results" not in index
    empty = await _get(client, "/search/semantic", {})
    assert not empty["results"]
    doc = await _get(client, "/catalog/retrieve", {"node_id": NODE_ID})
    assert doc["node_id"] == NODE_ID
    page = await _get(
        client,
        "/catalog/diff",
        {**SAMPLES["/catalog/diff"], "slug": "docs/get-started/installation"},
    )
    assert page["kind"] == "page"


@pytest.mark.parametrize(
    ("path", "query", "status"),
    [
        ("/search.json", {"q": "install", "scope": "missing-scope"}, 400),
        ("/search/semantic", {"edition": "missing-edition"}, 400),
        ("/catalog/query.json", {"limit": 0}, 400),
        ("/catalog/retrieve", {}, 400),
        ("/catalog/retrieve", {"id": "unknown"}, 400),
        ("/catalog/retrieve", {"node_id": "furatena::slug"}, 400),
        ("/catalog/retrieve", {"id": "furatena:latest:missing-page"}, 404),
        ("/catalog/diff", {"from": "latest"}, 400),
        ("/catalog/diff", {"from": "latest", "to": "latest", "slug": "missing-page"}, 404),
    ],
)
async def test_public_error_contracts(
    client: TestClient, path: str, query: dict, status: int
) -> None:
    assert (await _get(client, path, query, status))["error"]
