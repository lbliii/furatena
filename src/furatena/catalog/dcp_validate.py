"""Validate ``catalog.json`` exports against supported DCP JSON Schemas."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from furatena.catalog.export import catalog_graph
from furatena.catalog.paths import catalog_schema_path, catalog_v3_schema_path, dcp_fixtures_root

SUPPORTED_DCP_VERSIONS = (2, 3)


def load_catalog_v3_schema() -> dict[str, Any]:
    path = catalog_v3_schema_path()
    if not path.is_file():
        raise FileNotFoundError(f"DCP schema missing: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def load_catalog_schema(version: int) -> dict[str, Any]:
    """Load the JSON Schema for a supported DCP catalog version."""
    if version == 3:
        return load_catalog_v3_schema()
    if version not in SUPPORTED_DCP_VERSIONS:
        supported = ", ".join(str(item) for item in SUPPORTED_DCP_VERSIONS)
        raise ValueError(f"Unsupported DCP schema version {version}; supported: {supported}")
    path = catalog_schema_path(version)
    if not path.is_file():
        raise FileNotFoundError(f"DCP schema missing: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def dcp_fixture_paths() -> tuple[Path, ...]:
    """Bundled compatibility sample exports for supported DCP versions."""
    root = dcp_fixtures_root()
    if not root.is_dir():
        return ()
    return tuple(sorted(root.glob("catalog-v*.json")))


def payload_schema_version(payload: dict[str, Any]) -> int:
    """Return the DCP schema version claimed by a catalog payload."""
    raw = payload.get("schema_version", payload.get("version"))
    try:
        return int(raw)
    except TypeError, ValueError:
        return 0


type _Check = Callable[[Any], bool]


class _UnsupportedSchema(Exception):
    """Use the standard validator for any other schema shape."""


def _compile_check(rule: dict[str, Any], definitions: dict[str, Any]) -> _Check:
    """Compile only the exact keyword combinations in the bundled DCP v3 schema."""
    keys = rule.keys()
    kind = rule.get("type")
    if keys == {"$ref"}:
        ref = rule["$ref"]
        name = ref.removeprefix("#/$defs/")
        if name == ref or name not in definitions:
            raise _UnsupportedSchema
        return _compile_check(definitions[name], definitions)

    if keys == {"enum"} and all(type(option) is str for option in rule["enum"]):
        choices = frozenset(rule["enum"])
        return lambda value: type(value) is str and value in choices

    if keys == {"type"}:
        if kind == "string":
            return lambda value: type(value) is str
        if kind == ["string", "null"]:
            return lambda value: value is None or type(value) is str
        if kind == "boolean":
            return lambda value: type(value) is bool
        if kind == "integer":
            return lambda value: type(value) is int

    if kind == "integer" and keys == {"type", "minimum"}:
        minimum = rule["minimum"]
        return lambda value: type(value) is int and value >= minimum
    if kind == "integer" and keys == {"type", "const"} and type(rule["const"]) is int:
        constant = rule["const"]
        return lambda value: type(value) is int and value == constant
    if kind == "string" and keys == {"type", "pattern"}:
        search = re.compile(rule["pattern"]).search
        return lambda value: type(value) is str and search(value) is not None

    if kind == "array" and keys == {"type", "items"}:
        item = _compile_check(rule["items"], definitions)
        return lambda value: type(value) is list and all(map(item, value))

    if (
        kind in ("object", ["object", "null"])
        and keys <= {"type", "properties", "required", "additionalProperties"}
        and rule.get("additionalProperties", True) is True
    ):
        nullable = kind != "object"
        required = frozenset(rule.get("required", ()))
        fields = tuple(
            (name, _compile_check(child, definitions))
            for name, child in rule.get("properties", {}).items()
        )

        def check_object(value: Any) -> bool:
            if value is None:
                return nullable
            if type(value) is not dict or not required.issubset(value):
                return False
            return all(name not in value or check(value[name]) for name, check in fields)

        return check_object
    raise _UnsupportedSchema


def _valid_export(payload: dict[str, Any], schema: dict[str, Any]) -> bool:
    """Fast success path only. A miss always gets full Draft 2020-12 diagnostics."""
    if schema.get("$schema") != "https://json-schema.org/draft/2020-12/schema":
        return False
    root = {
        key: value
        for key, value in schema.items()
        if key not in {"$schema", "$id", "$defs", "title", "description"}
    }
    try:
        check = _compile_check(root, schema.get("$defs", {}))
    except _UnsupportedSchema, RecursionError:
        return False
    return check(payload)


def validate_catalog_payload(
    payload: dict[str, Any],
    *,
    schema: dict[str, Any] | None = None,
    schema_version: int | None = None,
) -> list[str]:
    """Return human-readable schema validation errors (empty when valid)."""
    version = schema_version or payload_schema_version(payload)
    if version not in SUPPORTED_DCP_VERSIONS:
        supported = ", ".join(str(item) for item in SUPPORTED_DCP_VERSIONS)
        return [f"root: unsupported DCP schema_version {version!r} (supported: {supported})"]
    try:
        import jsonschema
    except ImportError:
        return ["jsonschema is required for DCP validation (install docs group)"]

    schema_doc = schema or load_catalog_schema(version)
    if version == 3 and schema is None and _valid_export(payload, schema_doc):
        return []
    validator = jsonschema.Draft202012Validator(schema_doc)
    errors: list[str] = []
    for error in sorted(validator.iter_errors(payload), key=lambda e: list(e.path)):
        location = ".".join(str(part) for part in error.path) or "root"
        errors.append(f"{location}: {error.message}")
    return errors


def validate_catalog_graph(
    catalog,
    *,
    schema_version: int = 3,
) -> list[str]:
    """Validate a live registry/shard export graph."""
    payload = catalog_graph(catalog, schema_version=schema_version)
    return validate_catalog_payload(dict(payload), schema_version=schema_version)


def validate_catalog_json_file(path: Path) -> list[str]:
    """Validate a frozen or exported ``catalog.json`` file on disk."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        return [f"{path}: expected JSON object"]
    return [f"{path}: {error}" for error in validate_catalog_payload(raw)]
