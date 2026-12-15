"""Stateless, read-only MCP over HTTP for an enterprise author workspace."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from milo.commands import CLI
from milo.mcp_http import MCPASGIApp

from furatena.catalog.access import AccessRole
from furatena.catalog.audit_store import AuditStore, InMemoryAuditStore
from furatena.catalog.gateway_identity import (
    GatewayIdentityError,
    TrustedGatewayPolicy,
    map_gateway_claims,
)
from furatena.catalog.rate_limit import (
    InMemoryRateLimitStore,
    RateLimitRequest,
    RateLimitStore,
    mcp_rate_limit_rules,
)
from furatena.catalog.standards import INDEX, bounded_guidance

if TYPE_CHECKING:
    from furatena.catalog.docs_app import DocsApp


def standards_http_app(
    docs: DocsApp,
    *,
    verify_bearer: Callable[[str], Mapping[str, Any] | None],
    protected_resource_metadata: Mapping[str, Any],
    gateway_policy: TrustedGatewayPolicy | None = None,
    audit_store: AuditStore | None = None,
    rate_limit_store: RateLimitStore | None = None,
    allowed_origins: tuple[str, ...] = (),
    path: str = "/mcp/standards",
    max_output_chars: int = 200_000,
) -> Callable[..., Any]:
    """Mount independently of the reader app. The host verifies access tokens.

    The verifier returns verified claims or None, never unverified JWT contents.
    Milo runs it in a worker before dispatch. Request-specific registrations
    never cross principals, including on concurrent free-threaded requests.
    """
    config = docs.config
    if not docs._is_author_mode() or not config.standards_path:
        raise ValueError("Enable standards in an author workspace before mounting remote MCP.")
    if not callable(verify_bearer) or not protected_resource_metadata:
        raise ValueError(
            "Configure a bearer verifier and protected resource metadata for standards."
        )
    gateway_policy = gateway_policy or TrustedGatewayPolicy()
    policy = replace(
        gateway_policy,
        required_claims=gateway_policy.required_claims
        | {"actor", "tenant", "workspace", "site", "roles"},
    )
    audit = audit_store or InMemoryAuditStore()
    counters = rate_limit_store or InMemoryRateLimitStore()
    scope_identity = config.identity.to_meta()
    rules = mcp_rate_limit_rules(
        burst=60,
        actor_per_minute=120,
        tenant_per_minute=600,
        sensitive_per_minute=60,
        sensitive=True,
    )

    async def application(scope: dict[str, Any], receive: Any, send: Any) -> None:
        limited = False
        cli = CLI(name="documentation-standards", description="Approved editorial references")

        def record(status: str, actor: str | None = None) -> None:
            audit.append(
                {
                    **scope_identity,
                    "actor": actor or "anonymous",
                    "transport": "remote",
                    "action": "standards_request",
                    "status": status,
                    "timestamp": time.time(),
                }
            )

        def register(uri: str, row: dict[str, Any]) -> None:
            title = (
                "Documentation standards"
                if uri == INDEX
                else (row.get("template") or row["reference"])["title"]
            )

            @cli.resource(
                uri,
                name=title,
                description="Read approved editorial data only.",
                mime_type="application/json",
            )
            def read() -> dict[str, Any]:
                return row

        def authorize(token: str) -> bool:
            nonlocal limited
            claims = verify_bearer(token)
            if not isinstance(claims, Mapping):
                record("denied")
                return False
            try:
                identity = map_gateway_claims(
                    claims, trusted_transport=True, policy=policy, expected_identity=scope_identity
                )
            except GatewayIdentityError:
                record("denied")
                return False
            user = identity.subject
            if not user.has_role_at_least(AccessRole.READER):
                record("denied", user.actor)
                return False
            limit = counters.consume(
                RateLimitRequest(
                    tenant=identity.tenant,
                    actor=user.actor,
                    action="standards_request",
                    sensitive=True,
                ),
                rules,
            )
            if not limit.allowed:
                limited = True
                record("rate_limited", user.actor)
                return False
            for uri, row in bounded_guidance(config, user, max_output_chars).items():
                register(uri, row)
            record("authorized", user.actor)
            return True

        async def private_send(message: dict[str, Any]) -> None:
            if limited:
                if message["type"] == "http.response.start":
                    await send(
                        {
                            "type": "http.response.start",
                            "status": 429,
                            "headers": [(b"cache-control", b"private, no-store")],
                        }
                    )
                elif message["type"] == "http.response.body":
                    await send(
                        {
                            "type": "http.response.body",
                            "body": b"Standards request limit reached. Retry later.",
                        }
                    )
                return
            if message["type"] == "http.response.start":
                headers = [
                    (k, v) for k, v in message.get("headers", ()) if k.lower() != b"cache-control"
                ]
                message = dict(
                    message, headers=[*headers, (b"cache-control", b"private, no-store")]
                )
            await send(message)

        transport = MCPASGIApp(
            cli,
            path=path,
            token_validator=authorize,
            protected_resource_metadata=protected_resource_metadata,
            allowed_origins=allowed_origins,
        )
        await transport(scope, receive, private_send)

    return application
