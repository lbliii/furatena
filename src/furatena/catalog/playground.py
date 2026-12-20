"""Opt-in API playground shared by frozen docs and a standalone Pounce process."""

from __future__ import annotations

import argparse
import hmac
import json
import os
import secrets
import threading
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from chirp.app import App
from chirp.config import AppConfig
from chirp.http.request import Request
from chirp.http.response import Response

from furatena.catalog.playground_live import LiveError, execute_live, valid_headers
from furatena.catalog.playground_oauth import OAuth
from furatena.catalog.playground_policy import ROUTE, Operation, Policy, valid_segment
from furatena.catalog.playground_sandbox import SandboxError, SandboxStore

_MAX_REQUEST = 32768
_COMMON = {"action", "node_id", "operation_id"}


def _json(data: bytes) -> dict[str, Any]:
    value = json.loads(data.decode())
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object.")
    json.dumps(value, allow_nan=False, ensure_ascii=False).encode()
    return value


def _target(op: Operation, params: Any, query: Any) -> tuple[str, str | None]:
    if (
        not isinstance(params, dict)
        or set(params) != set(op.params)
        or not all(valid_segment(s) for s in params.values())
        or not isinstance(query, dict)
        or not query.keys() <= set(op.query)
        or not all(isinstance(s, str) and len(s) <= 512 for s in query.values())
    ):
        raise SandboxError(400, "Check the path values and allowed query parameters.")
    target = op.path
    for key, value in params.items():
        target = target.replace("{" + key + "}", value)
    if query:
        target += "?" + urlencode(query)
    if len(target) > 4096:
        raise SandboxError(400, "Shorten the request path or query.")
    return target, params[op.params[0]] if op.params else None


def _response(origin: str, status: int, payload: dict[str, Any]) -> Response:
    response = (
        Response(
            json.dumps(payload) if status != 204 else "",
            status=status,
            content_type="application/json",
        )
        .with_header("Cache-Control", "no-store")
        .with_header("Vary", "Origin")
        .with_header("X-Content-Type-Options", "nosniff")
    )
    if origin:
        response = response.with_header("Access-Control-Allow-Origin", origin)
    return response


class Playground:
    """One process owns the session store, rate budget and live request slots."""

    def __init__(self, config: dict[str, Any], manifest: dict[str, Any], env: Mapping[str, str]):
        self.policy = Policy.bind(config, manifest, env)
        live = self.policy.live
        self.oauth = OAuth(live.provider) if live and live.provider else None
        self.ttl = config.get("ttl_seconds", 900)
        self.store = (
            SandboxStore(
                seed=config["seed"],
                ttl_seconds=self.ttl,
                max_sessions=config.get("max_sessions", 100),
            )
            if any(op.collection for op in self.policy.operations.values())
            else None
        )
        self._slots = threading.BoundedSemaphore(8)
        self._lock = threading.Lock()
        self._window = time.monotonic()
        self._remaining = 60

    @classmethod
    def load(cls, path: Path, manifest: dict[str, Any]) -> Playground:
        try:
            return cls(_json(path.read_bytes()), manifest, os.environ)
        except (KeyError, AttributeError, TypeError, RecursionError) as exc:
            raise ValueError(
                "Check the playground policy keys and public operation export."
            ) from exc

    def _acquire(self) -> None:
        with self._lock:
            now = time.monotonic()
            if now - self._window >= 60:
                self._remaining = 60
                self._window = now
            if self._remaining <= 0 or not self._slots.acquire(blocking=False):
                raise SandboxError(429, "Live request limit reached. Try again in a minute.")
            self._remaining -= 1

    async def _run(self, data: dict[str, Any], origin: str, auth: str) -> dict[str, Any]:
        key = data.get("operation_id")
        op = self.policy.operations.get(key) if isinstance(key, str) else None
        if op is None or op.node_id != data.get("node_id"):
            raise SandboxError(403, "This operation is unavailable in the playground.")
        action = data.get("action")
        extra = data.keys() - _COMMON
        live = self.policy.live
        if action == "describe" and not extra:
            return {
                "sandbox": bool(op.collection),
                "live": op.live,
                "live_auth": live.scheme
                if op.live and live and (live.credential or live.provider)
                else "",
                "oauth": self.oauth.provider.describe() if op.live and self.oauth else None,
                "cookie_name": live.cookie_name if op.live and live else "",
                "headers": op.headers if op.live else (),
                "live_base_url": live.base_url if live and op.live else None,
                "ttl_seconds": self.ttl,
                "demo": bool(op.demo_base_url),
                "demo_base_url": op.demo_base_url,
                "query": op.query if op.live or op.demo_base_url else (),
                "query_defaults": op.query_defaults if op.live or op.demo_base_url else {},
                "required_query": op.required_query if op.live or op.demo_base_url else (),
                "example": op.example,
            }
        if (
            isinstance(action, str)
            and action.startswith("oauth_")
            and self.oauth
            and op.live
            and live
        ):
            if not hmac.compare_digest(auth.encode(), ("Bearer " + live.token).encode()):
                raise SandboxError(401, "Enter a valid playground access token.")
            self._acquire()
            try:
                return await self.oauth.run(origin, op.node_id, action, {k: data[k] for k in extra})
            finally:
                self._slots.release()
        session = data.get("session", "")
        if not isinstance(session, str):
            raise SandboxError(410, "Start a new sandbox session.")
        if self.store and op.collection:
            if action == "create" and not extra:
                return {"session": self.store.create(origin), "ttl_seconds": self.ttl}
            if action == "reset" and extra == {"session"}:
                return {"session": self.store.reset(origin, session), "ttl_seconds": self.ttl}
            if action == "close" and extra == {"session"}:
                self.store.close(origin, session)
                return {"closed": True}
        mode = data.get("mode")
        allowed = {"mode", "path_params", "body", "session" if mode == "sandbox" else "query"}
        options: dict[str, Any] = {}
        if mode == "live" and live and op.live:
            if self.oauth:
                allowed.add("connection")
            if live.scheme not in {"bearer", "api_key"}:
                options.update(scheme=live.scheme, cookie_name=live.cookie_name)
            if op.headers:
                allowed.add("headers")
                if not valid_headers(data.get("headers", {}), op.headers):
                    raise SandboxError(400, "Choose approved headers with short printable values.")
                if data.get("headers"):
                    options["headers"] = data["headers"]
        if action != "execute" or not extra <= allowed:
            raise SandboxError(400, "Choose an available action and remove unexpected fields.")
        body = data.get("body")
        if body is not None and (not isinstance(body, dict) or op.method in {"GET", "DELETE"}):
            raise SandboxError(
                400, "Use a JSON object for writes and omit the body for reads and deletes."
            )
        target, item_id = _target(op, data.get("path_params", {}), data.get("query", {}))
        if mode == "sandbox" and self.store and op.collection:
            status, result = self.store.execute(
                origin=origin,
                session=session,
                collection=op.collection,
                method=op.method,
                item_id=item_id,
                body=body,
            )
        else:
            credential = None
            header = "Authorization"
            if mode == "live" and live and op.live:
                if not hmac.compare_digest(auth.encode(), ("Bearer " + live.token).encode()):
                    raise SandboxError(401, "Enter a valid playground access token.")
                base_url, credential, header = live.base_url, live.credential, live.header
                if self.oauth:
                    credential = self.oauth.credential(origin, op.node_id, data.get("connection"))
            elif mode == "demo" and op.demo_base_url and not auth:
                base_url = op.demo_base_url
            else:
                raise SandboxError(403, "Choose an enabled execution mode.")
            if any(not data.get("query", {}).get(name, "").strip() for name in op.required_query):
                raise SandboxError(400, "Fill in the required query parameters.")
            self._acquire()
            try:
                status, result = await execute_live(
                    base_url=base_url,
                    method=op.method,
                    target=target,
                    body=body,
                    credential=credential,
                    header=header,
                    **options,
                )
            finally:
                self._slots.release()
        return {"status": status, "body": result}

    async def handle(self, request: Request) -> Response:
        origin = request.headers.get("origin", "")
        if origin not in self.policy.origins:
            return _response("", 403, {"error": "Use an approved documentation origin."})
        if request.method == "OPTIONS":
            return (
                _response(origin, 204, {})
                .with_header("Access-Control-Allow-Methods", "POST")
                .with_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
            )
        try:
            if (
                request.headers.get("content-type", "").partition(";")[0].strip().lower()
                != "application/json"
            ):
                raise SandboxError(415, "Use application/json.")
            buf = bytearray()
            async for chunk in request.stream():
                if len(buf) + len(chunk) > _MAX_REQUEST:
                    raise SandboxError(413, "Limit the request to 32 KiB.")
                buf.extend(chunk)
            data = _json(bytes(buf))
            payload = await self._run(data, origin, request.headers.get("authorization", ""))
            return _response(origin, 200, payload)
        except ValueError, RecursionError:
            return _response(origin, 400, {"error": "Send a valid JSON object."})
        except (SandboxError, LiveError) as exc:
            return _response(origin, exc.status, {"error": str(exc)})

    def register(self, app: App) -> None:
        @app.route(ROUTE, methods=["POST", "OPTIONS"], referenced=True)
        async def try_it(request: Request) -> Response:
            return await self.handle(request)


def standalone(service: Playground) -> App:
    # No browser cookies or cross-process state. Rotate the framework key
    # with the in-memory service, independently of either live credential.
    app = App(
        AppConfig(workers=1, debug=False, env="production", secret_key=secrets.token_urlsafe(32))
    )
    service.register(app)

    @app.route("/healthz", referenced=True)
    def health() -> Response:
        return _response("", 200, {"ok": True})

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("policy", type=Path)
    parser.add_argument("operations", type=Path)
    args = parser.parse_args()
    service = Playground.load(args.policy, _json(args.operations.read_bytes()))
    standalone(service).run(
        host=os.environ.get("FURA_PLAYGROUND_HOST", "0.0.0.0"),
        port=int(os.environ.get("PORT", "8000")),
    )


if __name__ == "__main__":
    main()
