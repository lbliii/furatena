"""Wire-level regression proof for the Pounce production boundary."""

from __future__ import annotations

import json
import socket
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from http.client import HTTPConnection
from itertools import pairwise
from typing import Any
from unittest.mock import Mock

import pytest
from pounce import ASGIApp, ServerConfig, supervisor
from pounce.server import Server
from pounce.testing import TestServer


async def _unreachable_app(scope, receive, send) -> None:
    """Fail if Pounce does not intercept its configured readiness endpoint."""
    if scope["type"] == "lifespan":
        while True:
            message = await receive()
            if message["type"] == "lifespan.startup":
                await send({"type": "lifespan.startup.complete"})
            elif message["type"] == "lifespan.shutdown":
                await send({"type": "lifespan.shutdown.complete"})
                return
    if scope["type"].startswith("pounce.worker."):
        return
    raise AssertionError("Pounce built-in readiness did not intercept the request")


@dataclass(frozen=True, slots=True)
class _WireResponse:
    status: int
    headers: dict[str, str]
    body: bytes


def _request(
    server: TestServer | _ThreadWorkerServer,
    method: str,
    path: str,
    *,
    on_sent: Callable[[], None] | None = None,
    timeout: float = 5.0,
) -> _WireResponse:
    with socket.create_connection((server.host, server.port), timeout=timeout) as connection:
        connection.sendall(
            (
                f"{method} {path} HTTP/1.1\r\n"
                f"Host: {server.host}:{server.port}\r\n"
                "Accept: application/json\r\n"
                "Connection: close\r\n\r\n"
            ).encode("ascii")
        )
        if on_sent is not None:
            on_sent()
        chunks: list[bytes] = []
        while chunk := connection.recv(65536):
            chunks.append(chunk)
    head, body = b"".join(chunks).split(b"\r\n\r\n", 1)
    lines = head.decode("latin-1").split("\r\n")
    status = int(lines[0].split(" ", 2)[1])
    headers = {
        name.strip().lower(): value.strip()
        for name, value in (line.split(":", 1) for line in lines[1:])
    }
    return _WireResponse(status, headers, body)


def test_builtin_readiness_head_has_get_metadata_and_zero_body_octets() -> None:
    with TestServer(
        _unreachable_app,
        health_check_path="/readyz",
        compression=False,
    ) as server:
        get = _request(server, "GET", "/readyz")
        head = _request(server, "HEAD", "/readyz")

    assert get.status == head.status == 200
    assert json.loads(get.body)["status"] == "ok"
    assert head.body == b""
    for name in ("content-type", "content-length", "cache-control"):
        assert head.headers[name] == get.headers[name]
    assert int(head.headers["content-length"]) == len(get.body)


async def _runtime_probe_app(scope: dict[str, Any], receive: Any, send: Any) -> None:
    if scope["type"] == "lifespan":
        while True:
            message = await receive()
            if message["type"] == "lifespan.startup":
                await send({"type": "lifespan.startup.complete"})
            elif message["type"] == "lifespan.shutdown":
                await send({"type": "lifespan.shutdown.complete"})
                return
    if scope["type"].startswith("pounce.worker."):
        return
    if scope["type"] != "http":
        return
    await receive()
    worker = scope.get("extensions", {}).get("pounce.worker", {})
    body = json.dumps(
        {"status": "ok", "generation": worker.get("generation", 0)},
        separators=(",", ":"),
    ).encode()
    await send(
        {
            "type": "http.response.start",
            "status": 200,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("ascii")),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


class _ThreadWorkerServer:
    def __init__(self, app: ASGIApp = _runtime_probe_app) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind(("127.0.0.1", 0))
            self.host, self.port = probe.getsockname()
        config = ServerConfig(
            host=self.host,
            port=self.port,
            workers=2,
            worker_mode="sync",
            health_check_path="/readyz",
            access_log=False,
            compression=False,
            reload_timeout=3.0,
            shutdown_timeout=2.0,
        )
        self.server = Server(config, app)
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def __enter__(self) -> _ThreadWorkerServer:
        self.thread.start()
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and self.thread.is_alive():
            try:
                status, _ = self.get("/readyz")
                if status == 200:
                    return self
            except ConnectionError, OSError:
                pass
            time.sleep(0.01)
        self.server.shutdown()
        self.thread.join(timeout=5.0)
        raise RuntimeError("Pounce thread-worker server did not become ready")

    def __exit__(self, *exc: object) -> None:
        self.server.shutdown()
        self.thread.join(timeout=5.0)
        assert not self.thread.is_alive()

    @property
    def address(self) -> tuple[str, int]:
        return self.host, self.port

    def get(self, path: str) -> tuple[int, bytes]:
        connection = HTTPConnection(*self.address, timeout=3.0)
        try:
            connection.request("GET", path, headers={"connection": "close"})
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()


def test_thread_worker_reload_hands_off_listener_without_failed_requests() -> None:
    observations: list[tuple[int, int, int]] = []
    failures: list[str] = []
    stop = threading.Event()

    with _ThreadWorkerServer() as runtime:
        status, body = runtime.get("/probe")
        initial_generation = int(json.loads(body)["generation"])
        assert status == 200

        def sample() -> None:
            while not stop.is_set():
                try:
                    sampled_status, sampled_body = runtime.get("/probe")
                    generation = int(json.loads(sampled_body)["generation"])
                    observations.append((time.time_ns(), sampled_status, generation))
                except Exception as exc:
                    failures.append(f"{type(exc).__name__}: {exc}")
                stop.wait(0.01)

        sampler = threading.Thread(target=sample, daemon=True)
        sampler.start()
        time.sleep(0.1)
        supervisor = runtime.server._supervisor
        assert supervisor is not None
        supervisor.graceful_reload()
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            if any(generation > initial_generation for _, _, generation in observations):
                break
            time.sleep(0.02)
        stop.set()
        sampler.join(timeout=2.0)

    assert not failures
    assert len(observations) >= 5
    assert all(status == 200 for _, status, _ in observations)
    assert all(earlier < later for (earlier, _, _), (later, _, _) in pairwise(observations))
    assert any(generation > initial_generation for _, _, generation in observations)


def test_thread_worker_shutdown_returns_bounded_draining_503(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A late health check gets a draining 503 while previously admitted work finishes."""
    slow_started = threading.Event()
    release_slow = threading.Event()
    arm_accept = threading.Event()
    accept_waiting = threading.Event()
    release_accept = threading.Event()
    distributor_draining: threading.Event | None = None

    async def controlled_app(scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("path") == "/slow":
            slow_started.set()
            if not release_slow.wait(2.0):
                raise RuntimeError("in-flight fixture deadline")
        await _runtime_probe_app(scope, receive, send)

    original_distributor = supervisor.AcceptDistributor

    def observing_distributor(
        listener: socket.socket, *args: Any, drain_event: threading.Event, **kwargs: Any
    ) -> supervisor.AcceptDistributor:
        nonlocal distributor_draining
        distributor_draining = drain_event
        wrapped = Mock(wraps=listener)

        def accept() -> Any:
            if arm_accept.is_set():
                arm_accept.clear()
                accept_waiting.set()
                if not release_accept.wait(2.0):
                    raise RuntimeError("test listener handoff timed out")
            return listener.accept()

        wrapped.accept.side_effect = accept
        return original_distributor(wrapped, *args, drain_event=drain_event, **kwargs)

    # Pounce may close the listener between accepts. Park one real accept in that
    # window and observe its actual drain signal; the socket and both responses stay real.
    monkeypatch.setattr(supervisor, "AcceptDistributor", observing_distributor)
    with _ThreadWorkerServer(controlled_app) as runtime, ThreadPoolExecutor(max_workers=1) as pool:
        slow = pool.submit(runtime.get, "/slow")
        try:
            assert slow_started.wait(2.0)
            held_status, held_body = runtime.get("/readyz")
            held = json.loads(held_body)
            assert held_status == 200
            assert held["status"] == "ok"
            assert held["active_connections"] == 1  # The other worker counts its own health socket.

            arm_accept.set()
            assert accept_waiting.wait(1.0)
            deadline = time.monotonic() + 2.0
            runtime.server.shutdown()
            assert distributor_draining is not None and distributor_draining.wait(1.0)
            # Queue the request before releasing accept. The wire reader also requires EOF.
            response = _request(runtime, "GET", "/readyz", on_sent=release_accept.set, timeout=2.0)
            assert response.status == 503
            assert response.headers["connection"].lower() == "close"
            drained = json.loads(response.body)
            assert drained["status"] == "draining"
            assert drained["worker_id"] == 0
            assert drained["active_connections"] == 0

            assert not slow.done()
            release_slow.set()
            assert slow.result(timeout=2.0)[0] == 200
            runtime.thread.join(max(0.0, deadline - time.monotonic()))
            assert not runtime.thread.is_alive()
            assert time.monotonic() <= deadline
            with pytest.raises(ConnectionRefusedError):
                runtime.get("/readyz")
        finally:
            release_slow.set()
            release_accept.set()
