"""Generate the public reader OpenAPI contract from Furatena's Chirp registrars.

Run with --write to refresh the committed spec or --check to detect drift.
No site content, environment settings, credentials or network access are needed.
"""

from __future__ import annotations

import argparse
import ast
import inspect
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from chirp.app import App

from furatena import __version__
from furatena.catalog import route_registrars
from furatena.catalog.content_ir_diff import (
    DEFAULT_CONTENT_IR_DIFF_LIMIT,
    MAX_CONTENT_IR_DIFF_LIMIT,
)
from furatena.catalog.edition_lifecycle import EDITION_STATUSES
from furatena.catalog.graph_schema import EdgeKind
from furatena.catalog.query import DEFAULT_GRAPH_QUERY_LIMIT, MAX_GRAPH_QUERY_LIMIT
from furatena.catalog.route_manifest import route_manifest_entries

OUTPUT = Path(__file__).resolve().parents[1] / "app/reference-data/openapi.json"
NODE_ID = "furatena:latest:docs/get-started/installation"
type Schema = dict[str, Any]


@dataclass(frozen=True)
class Operation:
    operation_id: str
    tag: str
    summary: str
    description: str
    response: str
    errors: tuple[tuple[int, str], ...] = ()


# Only these handlers are public reference material. Never auto-publish a new
# registrar endpoint just because it serves JSON.
OPERATIONS = {
    "search_json_route": Operation(
        "searchDocuments",
        "Search",
        "Search documentation by keyword",
        "Try GET /search.json?q=installation and pass a result's node_id to /catalog/retrieve. "
        "Without a query or scope, this returns the complete search index. On static hosting "
        "the file always contains the index. Ranked requests require a live server.",
        "SearchResponse",
        ((400, "Unknown or invalid search scope."),),
    ),
    "search_semantic": Operation(
        "searchSemantic",
        "Search",
        "Combine keyword and semantic matches",
        "Try GET /search/semantic?q=installation. Each result includes separate keyword and semantic scores. "
        "An empty query returns no matches. This endpoint requires a live server.",
        "SemanticResults",
        ((400, "Invalid search scope or unknown edition for the selected mount."),),
    ),
    "catalog_retrieve": Operation(
        "retrieveDocument",
        "Search",
        "Retrieve a document by its catalog ID",
        f"Try GET /catalog/retrieve?id={NODE_ID}. Supply either id or node_id. "
        "Use the chunks for section text and links, and backlinks to find referring pages.",
        "Document",
        (
            (400, "Supply a node ID in mount:edition:slug form."),
            (404, "The node is missing or unavailable."),
        ),
    ),
    "catalog_api_operations_json": Operation(
        "listApiOperations",
        "Discovery",
        "List published API operations",
        "Find operations by ID, method and path. Groups collect related operations by tag. "
        "An installation without published OpenAPI operations returns an empty inventory.",
        "ApiOperations",
    ),
    "catalog_content_ir_diff": Operation(
        "compareEditions",
        "Catalog",
        "Compare two editions of a mount or page",
        "Choose editions from /versions.json. Try GET /catalog/diff?from=latest&to=latest "
        "for an unchanged comparison. Add slug to compare a single page's sections, headings, "
        "directives and links. Pass next_offset as offset to fetch another batch.",
        "EditionDiff",
        (
            (400, "Missing editions, unknown edition, invalid filters or pagination."),
            (403, "An end-of-life edition requires include_eol=true."),
            (404, "The mount or page is unavailable."),
            (409, "Edition identity, lifecycle metadata or normalized content is unavailable."),
        ),
    ),
    "catalog_query_json": Operation(
        "queryCatalog",
        "Catalog",
        "Filter and paginate the catalog graph",
        "Try GET /catalog/query.json?limit=1 to read a small page of results. "
        "Filter source pages first, then use an edge kind and a source or target to follow links. "
        "Stop when next_offset is null.",
        "GraphResults",
        ((400, "Invalid filters, unknown edition or pagination outside the allowed range."),),
    ),
    "catalog_json": Operation(
        "getCatalog",
        "Catalog",
        "Download the complete public catalog",
        "Read pages, graph edges and edition namespaces in one response. "
        "Use /catalog/query.json on a live server for smaller, filtered results.",
        "Catalog",
    ),
    "structure_json_route": Operation(
        "getStructure",
        "Catalog",
        "Find headings and directives",
        "Use the structure index to locate sections and count directive usage across documents.",
        "Structure",
    ),
    "channels_json_route": Operation(
        "getChannels",
        "Discovery",
        "Inspect publishing channels",
        "Read the active channel, delivery mode and published artifacts for this deployment.",
        "Channels",
    ),
    "versions_json_route": Operation(
        "getVersions",
        "Discovery",
        "List versions by mount",
        "Choose a mount and edition before searching a particular release or comparing editions.",
        "Versions",
    ),
    "tools_json": Operation(
        "getTools",
        "Discovery",
        "Discover documentation tools",
        "Find the catalog and search URLs, public tool definitions and available API operations.",
        "Tools",
    ),
}

PARAMETERS = {
    "q": "Words or a question to search for.",
    "scope": "A named search scope configured on this server.",
    "section": "Restrict results to a documentation section.",
    "lang": "Language code for the requested documents.",
    "channel": "Alias for edition when edition is omitted.",
    "edition": "Edition name from /versions.json.",
    "mount": "Mount ID from /versions.json.",
    "tag": "Require this document tag.",
    "url_prefix": "Only include document URLs starting with this path.",
    "include_preview": "Include preview editions when status is omitted.",
    "include_eol": "Include end-of-life editions.",
    "status": "Select one lifecycle status instead of the default set.",
    "id": "Node ID from a search result, in mount:edition:slug form. Takes precedence over node_id.",
    "node_id": "Alternative to id. Supply one of the two parameters.",
    "shard_fingerprint": "Copy this value from a scoped remote hit to require the cited publication. A mismatch returns 404.",
    "slug": "Page slug within the selected mount. Omit for a mount-wide comparison.",
    "from": "Starting edition.",
    "to": "Ending edition.",
    "limit": "Maximum items to return in this batch.",
    "offset": "Zero-based starting position.",
    "owner": "Filter by owner or team.",
    "team": "Alias for owner.",
    "format": "Content format of the page.",
    "locale": "Language code for the source page.",
    "edge_kind": "Only return relationships of this kind.",
    "edge": "Alias for edge_kind.",
    "kind": "Alias for edge_kind.",
    "link_edge": "Alias for edge_kind.",
    "source": "Source page ID, slug or URL.",
    "linked_from": "Alias for source.",
    "target": "Target node ID, slug or URL.",
    "linked_to": "Alias for target.",
}


def _query_reads(handler: ast.AST) -> set[str]:
    """Collect literal query reads, including the route's boolean helpers."""
    names = set()
    for node in ast.walk(handler):
        key = None
        if isinstance(node, ast.Call):
            function = ast.unparse(node.func)
            if function in {"request.query.get", "params.get"}:
                key = node.args[0]
            elif function in {"_query_bool", "_mapping_bool"}:
                key = node.args[1]
        elif isinstance(node, ast.Subscript) and ast.unparse(node.value) == "request.query":
            key = node.slice
        if isinstance(key, ast.Constant) and isinstance(key.value, str):
            names.add(key.value)
    return names


def _parameters(operation: str, handler: ast.AST, scope: ast.AST) -> list[Schema]:
    direct = _query_reads(handler)
    scoped = (
        _query_reads(scope) - direct
        if operation in {"searchDocuments", "searchSemantic"}
        else set()
    )
    names = direct | scoped
    if unknown := names - PARAMETERS.keys():
        raise ValueError(f"Document the new parameters for {operation}: {sorted(unknown)}")
    diff = operation == "compareEditions"
    params = []
    for name, description in PARAMETERS.items():
        if name not in names:
            continue
        schema: Schema = {"type": "string"}
        if name in {"id", "node_id"}:
            schema["pattern"] = "^[^:]+:[^:]+:.+$"
        elif name.startswith("include_"):
            schema = {"type": "boolean", "default": False}
        elif name == "status":
            schema["enum"] = sorted(EDITION_STATUSES)
        elif name == "limit":
            schema = {
                "type": "integer",
                "minimum": 1,
                "maximum": MAX_CONTENT_IR_DIFF_LIMIT if diff else MAX_GRAPH_QUERY_LIMIT,
                "default": DEFAULT_CONTENT_IR_DIFF_LIMIT if diff else DEFAULT_GRAPH_QUERY_LIMIT,
            }
        elif name == "offset":
            schema = {"type": "integer", "minimum": 0, "default": 0}
        elif name in {"edge_kind", "edge", "kind", "link_edge"}:
            schema["enum"] = sorted(edge.value for edge in EdgeKind)
        if operation == "queryCatalog":
            description = {
                "from": "Alias for source.",
                "to": "Alias for target.",
                "lang": "Alias for locale.",
            }.get(name, description)
        if name in scoped and name != "scope":
            description += " Only applies with a named scope."
        param = {
            "name": name,
            "in": "query",
            "description": description,
            "schema": schema,
            "required": diff and name in {"from", "to"},
        }
        if name in {"id", "q"} or param["required"]:
            param["example"] = {"id": NODE_ID, "q": "installation"}.get(name, "latest")
        if name == "q" and operation in {"searchDocuments", "searchSemantic"}:
            schema["examples"] = ["installation", "navigation", "playground"]
        if name == "limit":
            param["example"] = 1
        params.append(param)
    return params


def _ref(name: str) -> Schema:
    return {"$ref": f"#/components/schemas/{name}"}


def _array(items: Schema) -> Schema:
    return {"type": "array", "items": items}


def _record(**fields: Schema) -> Schema:
    return {"type": "object", "required": list(fields), "properties": fields}


def _retrieval_record(**fields: Schema) -> Schema:
    record = _record(**fields)
    record["properties"]["shard_fingerprint"] = {
        "type": "string",
        "description": "Publication fingerprint for a scoped remote hit or a retrieved remote document.",
    }
    return record


def _schemas() -> dict[str, Schema]:
    text = {"type": "string"}
    integer = {"type": "integer"}
    score = {"type": "number"}
    obj = {"type": "object"}
    objects = _array(obj)
    page = _record(node_id=text, title=text, url=text, mount=text, edition=text)
    match = dict(**page["properties"], snippet=text, score=score)
    paging = dict(
        limit=integer, offset=integer, total=integer, next_offset={"type": ["integer", "null"]}
    )
    graph = dict(
        schema_version=integer, page_count=integer, pages=_array(_ref("Page")), edges=objects
    )
    operations = _array(_ref("ApiOperation"))
    return {
        "Page": page,
        "SearchResponse": {"oneOf": [_ref("RankedResults"), _ref("SearchIndex")]},
        "RankedResults": _record(
            version=integer,
            query={**text, "example": "installation"},
            count={**integer, "example": 1},
            results=_array(
                _retrieval_record(
                    **{
                        **match,
                        "node_id": {**text, "example": NODE_ID},
                        "title": {**text, "example": "Installation"},
                        "url": {**text, "example": "/docs/get-started/installation/"},
                        "mount": {**text, "example": "furatena"},
                        "edition": {**text, "example": "latest"},
                    }
                )
            ),
        ),
        "SearchIndex": _record(
            version=integer,
            channel=text,
            page_count=integer,
            facets=obj,
            entries=_array(_ref("Page")),
        ),
        "SemanticResults": _record(
            schema_version=integer,
            query=text,
            count=integer,
            results=_array(
                _retrieval_record(
                    **match,
                    keyword_score=score,
                    semantic_score=score,
                    chunk_id={"type": ["string", "null"]},
                )
            ),
        ),
        "Document": _retrieval_record(
            **page["properties"],
            description=text,
            tags=_array(text),
            backlinks=objects,
            similar=objects,
            chunks=_array(_record(chunk_id=text, heading=text, text=text, url=text)),
        ),
        "ApiOperation": _record(
            operation_id=text, method=text, path=text, node_id=text, url=text, tags=_array(text)
        ),
        "ApiOperations": _record(
            schema_version=integer,
            channel=text,
            operation_count=integer,
            groups=objects,
            operations=operations,
        ),
        "EditionDiff": _record(
            **paging,
            schema_version=integer,
            ok={"const": True},
            mount=text,
            kind={"enum": ["mount", "page"]},
            summary=obj,
            changes=objects,
            pages=objects,
            **{"from": obj, "to": obj},
        ),
        "Catalog": _record(**graph, channel=text, namespaces=objects),
        "GraphResults": _record(**graph, **paging, query=obj, edge_count=integer),
        "Structure": _record(
            schema_version=integer,
            heading_count=integer,
            directive_count=integer,
            headings=objects,
            directives=objects,
        ),
        "Channels": _record(
            schema_version=integer,
            active_channel=text,
            mode=text,
            artifacts=objects,
            channels=objects,
        ),
        "Versions": _record(schema_version=integer, mounts=obj),
        "Tools": _record(
            schema_version=integer,
            name=text,
            catalog_url=text,
            search_url=text,
            tools=objects,
            api_operations=operations,
        ),
        "Error": _record(error=text),
        "DiffError": _record(
            ok={"const": False}, error=_record(code=text, message=text, recovery=text)
        ),
    }


def _response(schema: str, description: str) -> Schema:
    return {"description": description, "content": {"application/json": {"schema": _ref(schema)}}}


def generate() -> Schema:
    """Build from the registered GET contracts without loading site content or invoking handlers."""
    app = App()
    route_registrars.register_search_routes(None, app)
    route_registrars.register_catalog_routes(None, app)
    functions = {
        node.name: node
        for node in ast.walk(ast.parse(inspect.getsource(route_registrars)))
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    paths: dict[str, Any] = {}
    seen = set()
    for route in route_manifest_entries(app):
        if route.handler not in OPERATIONS or route.path == "/graph/query.json":
            continue
        if "GET" not in route.methods or route.response_contract != "json" or route.handler in seen:
            raise ValueError(f"Expected a unique JSON GET for {route.handler}")
        seen.add(route.handler)
        op = OPERATIONS[route.handler]
        params = _parameters(op.operation_id, functions[route.handler], functions["_request_scope"])
        responses = {"200": _response(op.response, op.summary)}
        for status, message in op.errors:
            responses[str(status)] = _response(
                "DiffError" if op.response == "EditionDiff" else "Error", message
            )
        paths[route.path] = {
            "get": {
                "operationId": op.operation_id,
                "tags": [op.tag],
                "summary": op.summary,
                "description": op.description,
                "parameters": params,
                "responses": responses,
            }
        }
    if missing := OPERATIONS.keys() - seen:
        raise ValueError(f"Missing public handlers: {sorted(missing)}")
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "Furatena",
            "version": __version__,
            "description": "Public documentation search, retrieval, discovery and catalog reads. "
            "Use a live Furatena server for ranked search, retrieval, graph filters and edition comparisons.",
        },
        "servers": [{"url": "/", "description": "Live Furatena server"}],
        "paths": paths,
        "components": {"schemas": _schemas()},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--write", action="store_true", help="Refresh the committed specification")
    modes.add_argument("--check", action="store_true", help="Fail on missing or stale output")
    options = parser.parse_args(argv)
    expected = (json.dumps(generate(), indent=2, ensure_ascii=False) + "\n").encode()
    if options.write:
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT.write_bytes(expected)
    elif not OUTPUT.is_file() or OUTPUT.read_bytes() != expected:
        print(
            "Stale app/reference-data/openapi.json. Run python scripts/generate_furatena_openapi.py --write",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
