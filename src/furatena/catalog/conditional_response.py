"""Conditional request validators for dynamic documentation responses."""

from __future__ import annotations

import hashlib
import os
from collections import OrderedDict
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import replace
from datetime import UTC, datetime
from email.utils import format_datetime
from threading import Lock
from typing import TYPE_CHECKING

from chirp.http.request import Request
from chirp.http.response import FileResponse, Response
from chirp.middleware.protocol import AnyResponse, Next
from chirp.server.conditional import evaluate_conditional_response
from chirp.server.devtools import DEVTOOLS_BOOT_SNIPPET

from furatena.catalog.access import AccessSubject
from furatena.catalog.assets import RELEASE_PATH, AssetRelease
from furatena.catalog.page_assets import PAGE_ASSET_MANIFEST_URL

if TYPE_CHECKING:
    from furatena.catalog.registry import CatalogRegistry


class LiveArtifactCache:
    """Reuse encoded public exports within one local catalog generation.

    Cache only the immutable representation. Conditional requests, cookies and
    other request-specific headers are handled outside this cache.
    """

    def __init__(self, catalog: CatalogRegistry, *, max_bytes: int = 32 * 1024 * 1024) -> None:
        self._catalog = catalog
        self._budget = max_bytes
        self._retained = 0
        self._generation = -1
        self._entries: OrderedDict[tuple[object, ...], Response] = OrderedDict()
        self._pending: dict[tuple[object, ...], Future[Response]] = {}
        self._lock = Lock()

    def response(
        self,
        name: str,
        subject: AccessSubject,
        render: Callable[[], str],
        *,
        vary: tuple[object, ...] = (),
        content_type: str = "application/json; charset=utf-8",
    ) -> Response:
        catalog = self._catalog
        # Remote coverage can change independently of a local publication.
        if subject != AccessSubject.anonymous() or catalog.remote_shards is not None:
            return Response(render(), content_type=content_type)
        generation = catalog.generation
        # A host can replace the mount policies without changing page sources.
        policies = tuple((mount.id, mount.access) for mount in catalog.mounts)
        key = (name, catalog.active_channel, policies, content_type, *vary)
        # Bound request-controlled keys as well as the encoded bodies.
        if sum(len(item) for item in key if isinstance(item, str)) > 4096:
            return Response(render(), content_type=content_type)
        with self._lock:
            if generation > self._generation:
                self._entries.clear()
                self._retained = 0
                self._generation = generation
            if generation == self._generation and (cached := self._entries.get(key)) is not None:
                self._entries.move_to_end(key)
                return cached

            # Concurrent misses for the same export share one render. A new
            # publication never waits for work on a previous generation.
            pending_key = (generation, *key)
            flight = self._pending.get(pending_key)
            owner = flight is None
            if flight is None:
                flight = Future()
                self._pending[pending_key] = flight
        if not owner:
            return flight.result()

        try:
            body = render().encode("utf-8")
            response = Response(body, content_type=content_type)
            etag = _response_etag(response)
            if etag is not None:
                response = response.with_header("ETag", etag)
            if len(body) <= self._budget and catalog.generation == generation:
                with self._lock:
                    if generation == self._generation:
                        while (
                            len(self._entries) >= 128 or self._retained + len(body) > self._budget
                        ):
                            _, evicted = self._entries.popitem(last=False)
                            self._retained -= len(evicted.body)
                        self._entries[key] = response
                        self._retained += len(body)
            flight.set_result(response)
            return response
        except BaseException as exc:
            flight.set_exception(exc)
            raise
        finally:
            with self._lock:
                del self._pending[pending_key]


LastModifiedResolver = Callable[[Request], float | None]


class ConditionalResponseMiddleware:
    """Attach validators and answer conditional GETs for dynamic responses."""

    __slots__ = ("_last_modified",)

    def __init__(self, last_modified: LastModifiedResolver) -> None:
        self._last_modified = last_modified

    async def __call__(self, request: Request, next: Next):
        response = await next(request)
        if request.path == "/docs/_author/studio/review":
            # Review receipts include a credential for a single preview.
            return response.with_header("Cache-Control", "private, no-store")
        if request.method not in {"GET", "HEAD"} or not isinstance(response, Response):
            return response
        if response.status != 200:
            return response

        etag = response.header("ETag") or _response_etag(response)
        if etag is None:
            # HTML contains a per-request CSP nonce, so its rendered bytes are
            # not stable and must never advertise a reusable validator.
            return response

        if response.header("ETag") is None:
            response = response.with_header("ETag", etag)
        last_modified_epoch = self._last_modified(request)
        if response.header("Last-Modified") is None and last_modified_epoch is not None:
            last_modified = format_datetime(
                datetime.fromtimestamp(last_modified_epoch, tz=UTC).replace(microsecond=0),
                usegmt=True,
            )
            response = response.with_header("Last-Modified", last_modified)

        return evaluate_conditional_response(request, response)


def _response_etag(response: Response) -> str | None:
    content_type = response.content_type.partition(";")[0].strip().lower()
    if content_type != "text/markdown" and not (
        content_type == "application/json" or content_type.endswith("+json")
    ):
        return None
    body = response.body.encode("utf-8") if isinstance(response.body, str) else response.body
    digest = hashlib.sha256(body).hexdigest()
    return f'"{digest}"'


class AssetResponseMiddleware:
    """Use the same release for browser references, asset bytes and validators."""

    def __init__(
        self,
        current: Callable[[str], AssetRelease],
        *,
        page_manifest: Callable[[], str] | None = None,
    ) -> None:
        self._current = current
        self._page_manifest = page_manifest

    async def __call__(self, request: Request, next: Next) -> AnyResponse:
        path = request.path
        release = self._current(path)
        if path == RELEASE_PATH and request.method in {"GET", "HEAD"}:
            return Response(body=release.marker, content_type="application/json").with_header(
                "Cache-Control", "no-store"
            )
        if (
            path == PAGE_ASSET_MANIFEST_URL
            and self._page_manifest is not None
            and request.method in {"GET", "HEAD"}
        ):
            return Response(
                body=self._page_manifest(), content_type="application/json"
            ).with_header("Cache-Control", "no-store")
        response = await next(request)
        if isinstance(response, FileResponse) and path in release.versions:
            digest = release.versions[path]
            version = request.query.get("v")
            pinned = release.is_pinned(path, version)
            policy = "public, max-age=31536000, immutable" if pinned else "public, no-cache"
            headers = tuple((k, v) for k, v in response.headers if k.lower() != "cache-control")
            headers = (*headers, ("Cache-Control", policy))
            prepared = release.transformed.get(path)
            if prepared is None:
                return replace(response, headers=headers)
            body = Response(
                body=prepared, content_type=response.resolved_content_type, headers=headers
            ).with_header("ETag", f'"{digest}"')
            return evaluate_conditional_response(request, body)
        if not isinstance(response, Response) or not response.content_type.startswith("text/html"):
            return response
        if response.header("Content-Encoding"):
            return response
        source = response.body
        text = source.decode("utf-8") if isinstance(source, bytes) else source
        rendered = release.html(text)
        # Chirp debug mode also powers live reload. Its separate developer
        # overlay needs inline styles blocked by the reader CSP. Keep the
        # reload client intact and reserve the overlay for explicit debugging.
        if DEVTOOLS_BOOT_SNIPPET in rendered and os.getenv("CHIRP_DEBUG", "").lower() not in {
            "1",
            "true",
            "yes",
            "on",
        }:
            rendered = rendered.replace(DEVTOOLS_BOOT_SNIPPET, "")
        if rendered != text:
            response = replace(
                response,
                body=rendered,
                headers=tuple(
                    (k, v)
                    for k, v in response.headers
                    if k.lower() not in {"content-length", "etag"}
                ),
            )
        if not response.header("Cache-Control"):
            response = response.with_header("Cache-Control", "private, no-cache")
        return response.with_header("X-Furatena-Release", release.identity)
