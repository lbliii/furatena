"""Bind operator-approved routes to a public OpenAPI export at startup."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from furatena.catalog.playground_live import PUBLIC_HEADERS, auth_header, validate_base_url
from furatena.catalog.playground_oauth import Provider

ROUTE = "/_api/try-it"
_SEGMENT = re.compile(r"[\w.~\-]{1,200}", re.ASCII)
_PARAMETER = re.compile(r"\{([\w.-]+)\}", re.ASCII)


def _origin(value: str) -> str:
    url = urlsplit(value)
    if (
        not url.hostname
        or not re.fullmatch(r"[A-Za-z0-9.-]+(?::[0-9]+)?", url.netloc)
        or value != f"{url.scheme}://{url.netloc}"
        or url.port == 0
        or not (
            url.scheme == "https"
            or (url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1"))
        )
    ):
        raise ValueError("Set an exact HTTPS origin without a path, wildcard or trailing slash.")
    return value


def public_endpoint(value: str) -> str:
    """The publisher controls the destination, never the spec or an API response."""
    if not value or value == ROUTE:
        return value
    if not value.endswith(ROUTE):
        raise ValueError(f"Set FURA_PLAYGROUND_URL to a service URL ending in {ROUTE}.")
    return _origin(value.removesuffix(ROUTE)) + ROUTE


def valid_segment(value: object) -> bool:
    return isinstance(value, str) and bool(_SEGMENT.fullmatch(value)) and value not in {".", ".."}


@dataclass(frozen=True, slots=True)
class Live:
    base_url: str
    header: str
    scheme: str
    cookie_name: str
    token: str = field(repr=False)
    credential: str | None = field(repr=False)
    provider: Provider | None = None


@dataclass(frozen=True, slots=True)
class Operation:
    node_id: str
    method: str
    path: str
    params: tuple[str, ...]
    collection: str | None
    live: bool
    query: tuple[str, ...]
    example: dict[str, object] | None
    demo_base_url: str | None
    query_defaults: dict[str, str]
    required_query: tuple[str, ...]
    headers: tuple[str, ...]


def _live(config: dict[str, Any], env: Mapping[str, str]) -> Live | None:
    if config.get("enabled") is not True:
        return None
    scheme = config.get("scheme", "api_key" if config.get("header") == "X-API-Key" else "bearer")
    header = config.get(
        "header", {"api_key": "X-API-Key", "cookie": "Cookie"}.get(scheme, "Authorization")
    )
    cookie = config.get("cookie_name", "")
    if not isinstance(cookie, str) or (cookie and scheme != "cookie"):
        raise ValueError("Set cookie_name only for cookie authentication.")
    token = env.get(config.get("access_token_env", ""), "")
    credential = env.get(config["credential_env"], "") if "credential_env" in config else None
    if (
        not re.fullmatch(r"[!-~]{32,512}", token)
        or credential == token
        or (credential is not None and not re.fullmatch(r"[!-~]+", credential))
    ):
        raise ValueError(
            "Configure a distinct 32+ character access token and valid upstream authentication."
        )
    provider = None
    if "oauth2" in config:
        if scheme != "oauth2" or credential is not None or not isinstance(config["oauth2"], dict):
            raise ValueError("Use scheme oauth2 and omit credential_env for managed OAuth.")
        provider = Provider.load(config["oauth2"], env, token)
    if not provider and not credential and ("scheme" in config or header != "Authorization"):
        raise ValueError("Set credential_env for the configured authentication scheme.")
    _, secrets = auth_header(header, scheme, cookie, credential or "unused")
    if token in secrets:
        raise ValueError("Keep the playground token separate from upstream authentication.")
    return Live(
        validate_base_url(config["base_url"]), header, scheme, cookie, token, credential, provider
    )


def _operation(
    row: dict[str, Any], rule: dict[str, Any], live: Live | None, demo_url: str | None
) -> Operation:
    method, path = row["method"], row["path"]
    if (
        not row["node_id"]
        or method not in {"GET", "POST", "PUT", "PATCH", "DELETE"}
        or rule["method"] != method
        or rule["path"] != path
        or not path.startswith("/")
        or "//" in path
    ):
        raise ValueError("Pin each allowed method and path to the matching published operation.")
    params = []
    for part in path.strip("/").split("/") if path != "/" else ():
        if match := _PARAMETER.fullmatch(part):
            params.append(match[1])
        elif not valid_segment(part):
            raise ValueError("Use literal path segments or whole {parameter} segments.")
    collection = rule.get("collection")
    if collection is not None and (
        len(params) > 1
        or (method == "POST" and params)
        or (method in {"PUT", "PATCH", "DELETE"} and not params)
    ):
        raise ValueError("Map sandbox writes to a POST collection or a single item route.")
    query = rule.get("query", [])
    example = rule.get("example")
    if not isinstance(query, list) or not all(valid_segment(key) for key in query):
        raise ValueError("Allow individual query parameter names.")
    if example is not None and not isinstance(example, dict):
        raise ValueError("Use a JSON object for the example request.")
    demo = demo_url if rule.get("demo") is True else None
    defaults = rule.get("query_defaults", {})
    required = rule.get("required_query", [])
    if demo and (
        method != "GET"
        or row.get("auth")
        or rule.get("live")
        or rule.keys()
        - {"method", "path", "demo", "collection", "query", "query_defaults", "required_query"}
    ):
        raise ValueError("Choose only public GET operations without authentication for a demo.")
    if (
        not isinstance(defaults, dict)
        or not defaults.keys() <= set(query)
        or not all(isinstance(v, str) and v.strip() and len(v) <= 512 for v in defaults.values())
        or not isinstance(required, list)
        or not all(key in query for key in required)
    ):
        raise ValueError("Use allowed query names and short, nonempty string defaults.")
    headers = rule.get("headers", [])
    if (
        not isinstance(headers, list)
        or not all(isinstance(h, str) and h in PUBLIC_HEADERS for h in headers)
        or len(set(headers)) != len(headers)
        or (headers and rule.get("live") is not True)
    ):
        raise ValueError("Allow only distinct public request headers on live operations.")
    enabled = live is not None and rule.get("live") is True
    if enabled and live is not None:
        modes = row.get("try_it", {}).get("modes", [])
        if not any(
            m.get("id") == "live" and m.get("available") is True and m.get("proxy_path") == ROUTE
            for m in modes
        ):
            raise ValueError(
                f"Enable the OpenAPI live proxy at {ROUTE} before allowing live access."
            )
        if row.get("auth") and not (live.credential or live.provider):
            raise ValueError("Set credential_env for authenticated upstream operations.")
    return Operation(
        row["node_id"],
        method,
        path,
        tuple(params),
        collection,
        enabled,
        tuple(query),
        example,
        demo,
        defaults,
        tuple(required),
        tuple(headers),
    )


@dataclass(frozen=True, slots=True)
class Policy:
    origins: frozenset[str]
    operations: dict[str, Operation]
    live: Live | None

    @classmethod
    def bind(
        cls, config: dict[str, Any], manifest: dict[str, Any], env: Mapping[str, str]
    ) -> Policy:
        """One service owns one tenant, site, mount and edition."""
        origins = frozenset(_origin(origin) for origin in config["origins"])
        rules = config["operations"]
        if not origins or not rules or manifest["schema_version"] != 1:
            raise ValueError("Provide allowed origins, operation rules and a v1 API export.")
        live = _live(config.get("live", {}), env)
        demo = config.get("demo", {})
        if not isinstance(demo, dict) or demo.keys() - {"enabled", "base_url"}:
            raise ValueError("Configure only enabled and base_url for the public demo.")
        demo_url = (
            validate_base_url(demo.get("base_url", "")) if demo.get("enabled") is True else None
        )
        scope = {k: config[k] for k in ("tenant", "site", "mount", "edition")}
        operations: dict[str, Operation] = {}
        for row in manifest["operations"]:
            key = row.get("operation_id")
            provenance = row["provenance"]
            if (
                key not in rules
                or provenance.get("provider") != "openapi"
                or any(provenance.get(k) != v for k, v in scope.items())
            ):
                continue
            if key in operations:
                raise ValueError("Operation IDs must be unique in the selected scope.")
            op = _operation(row, rules[key], live, demo_url)
            if op.collection is not None and op.collection not in config.get("seed", {}):
                raise ValueError("Provide seed data or an empty list for every sandbox collection.")
            operations[key] = op
        if operations.keys() != rules.keys():
            raise ValueError("An approved operation is missing from this public OpenAPI scope.")
        return cls(origins, operations, live)
