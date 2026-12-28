"""Keep one HTTP listener while replacing a verified, frozen reader.

Only the managed single-worker server installs this dispatcher. The content
lease serializes writers. App construction runs in the publishing thread,
while Chirp startup, requests and shutdown run on the serving event loop.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from typing import Any

from chirp.app import App
from chirp.app.lifecycle import single_worker_lifespan

from furatena.catalog.content_deployment import (
    ContentDeploymentError,
    GenerationSelection,
    live_reader,
    served_generation,
)


@dataclass(eq=False)
class _Reader:
    generation: str
    app: App
    stop: asyncio.Event
    task: asyncio.Task[None] | None = None
    requests: int = 0


class ManagedReader(App):
    """Dispatch each complete ASGI request, including streams, to one generation."""

    def __init__(
        self, generation: str, initial: App, build: Callable[[GenerationSelection], App]
    ) -> None:
        super().__init__(replace(initial.config, workers=1, worker_mode="async"))
        self.build = build
        self.lock = threading.Lock()
        self.readiness = asyncio.Lock()
        self.current = _Reader(generation, initial, asyncio.Event())
        self.readers: set[_Reader] = set()
        self.loop: asyncio.AbstractEventLoop | None = None
        self.on_worker_startup(self.start)
        self.on_worker_shutdown(self.close)

    async def start(self) -> None:
        self.loop = asyncio.get_running_loop()
        await self._start_reader(self.current)

    async def _start_reader(self, reader: _Reader) -> None:
        ready = asyncio.get_running_loop().create_future()

        async def serve() -> None:
            try:
                with served_generation.set(reader.generation):
                    async with single_worker_lifespan(reader.app):
                        ready.set_result(None)
                        await reader.stop.wait()
            except Exception, SystemExit:
                if not ready.done():
                    ready.set_exception(ContentDeploymentError("Reader startup failed."))
                else:
                    logging.getLogger(__name__).error("Retired reader shutdown failed.")
            finally:
                with self.lock:
                    self.readers.discard(reader)

        with self.lock:
            if self.loop is None:
                raise ContentDeploymentError("The reader is shutting down. Retry when it is ready.")
            self.readers.add(reader)
        reader.task = asyncio.create_task(serve())
        try:
            async with asyncio.timeout(30):
                await ready
                # Compare each readiness probe to its own generation. Other
                # requests keep flowing while the disk selector changes.
                if reader is not self.current:
                    await self.readiness.acquire()
        except BaseException:
            reader.task.cancel()
            raise

    async def close(self) -> None:
        with self.lock:
            self.loop = None
            readers = list(self.readers)
        for reader in readers:
            reader.stop.set()
        await asyncio.gather(*(r.task for r in readers if r.task))

    def pinned(self) -> set[str]:
        with self.lock:
            return {r.generation for r in self.readers}

    @contextmanager
    def prepare(self, selection: GenerationSelection) -> Iterator[None]:
        """Start before mutating selectors. Retire only after the last response."""
        loop = self.loop
        if loop is None:
            raise ContentDeploymentError("The reader is shutting down. Retry when it is ready.")
        try:
            app = self.build(selection)
            app.freeze()
            candidate = _Reader(selection.generation, app, asyncio.Event())
            startup = asyncio.run_coroutine_threadsafe(self._start_reader(candidate), loop)
            startup.result()
        except (Exception, SystemExit) as exc:
            raise ContentDeploymentError(
                "Could not start the selected reader. The previous revision remains active."
            ) from exc
        try:
            yield
        except BaseException:
            loop.call_soon_threadsafe(candidate.stop.set)
            raise
        else:
            with self.lock:
                previous, self.current = self.current, candidate
                if not previous.requests:
                    loop.call_soon_threadsafe(previous.stop.set)
        finally:
            loop.call_soon_threadsafe(self.readiness.release)

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] not in {"http", "websocket"}:
            await super().__call__(scope, receive, send)
            return
        if scope.get("path") == "/readyz":
            async with self.readiness:
                await self._dispatch(scope, receive, send)
        else:
            await self._dispatch(scope, receive, send)

    async def _dispatch(self, scope: Any, receive: Any, send: Any) -> None:
        with self.lock:
            reader = self.current
            reader.requests += 1
        try:
            with live_reader.set(self), served_generation.set(reader.generation):
                await reader.app(scope, receive, send)
        finally:
            with self.lock:
                reader.requests -= 1
                if reader is not self.current and not reader.requests:
                    reader.stop.set()
