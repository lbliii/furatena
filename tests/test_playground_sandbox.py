"""State, privacy and concurrency contracts for the in-memory API playground."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest

from furatena.catalog.playground_sandbox import SandboxError, SandboxStore

_ORIGIN = "https://docs.example"
_OTHER = "https://other.example"


def _request(
    store: SandboxStore,
    session: str,
    method: str = "GET",
    item: str | None = None,
    body: Any = None,
    *,
    origin: str = _ORIGIN,
    collection: str = "pets",
) -> tuple[int, Any]:
    return store.execute(
        origin=origin,
        session=session,
        collection=collection,
        method=method,
        item_id=item,
        body=body,
    )


def test_nested_state_is_private_and_reset_replaces_the_capability() -> None:
    tags = ["seed"]
    store = SandboxStore(seed={"pets": [{"id": "a", "tags": tags}], "toys": []}, max_sessions=2)
    tags.clear()
    first, second = store.create(_ORIGIN), store.create(_ORIGIN)
    assert first != second
    seed = {"id": "a", "tags": ["seed"]}
    assert _request(store, first) == (200, [seed])
    _, row = _request(store, first, "GET", "a")
    row["tags"].append("outside")
    assert _request(store, first, "GET", "a") == (200, seed)
    changes = {"nested": {"value": 42}}
    status, updated = _request(store, first, "PATCH", "a", changes)
    assert (status, updated) == (200, seed | changes)
    changes["nested"].clear()
    updated["nested"]["value"] = 7
    assert _request(store, first, "GET", "a") == (200, seed | {"nested": {"value": 42}})
    assert _request(store, second) == (200, [seed])
    assert _request(store, first, collection="toys") == (200, [])
    assert _request(store, first, "PUT", "a", {"new": True}) == (200, {"id": "a", "new": True})
    assert _request(store, first, "DELETE", "a") == (204, None)
    assert _request(store, first) == (200, [])
    replacement = store.reset(_ORIGIN, first)
    assert replacement not in (first, second)
    assert _request(store, replacement) == (200, [seed])
    with pytest.raises(SandboxError) as expired:
        _request(store, first)
    assert expired.value.status == 410


def test_new_ids_belong_to_one_collection_and_reset_starts_a_fresh_lifetime() -> None:
    now = [0.0]
    store = SandboxStore(seed={"pets": [], "toys": []}, ttl_seconds=5, clock=lambda: now[0])
    first = store.create(_ORIGIN)
    status, pet = _request(store, first, "POST", body={"id": "client", "name": "Poppy"})
    assert status == 201
    assert isinstance(pet["id"], str) and pet["id"] != "client"
    assert _request(store, first, "GET", pet["id"]) == (200, pet)
    with pytest.raises(SandboxError) as missing:
        _request(store, first, "GET", pet["id"], collection="toys")
    assert missing.value.status == 404
    now[0] = 4.0
    fresh = store.reset(_ORIGIN, first)
    now[0] = 5.0
    assert _request(store, fresh) == (200, [])
    now[0] = 9.0
    with pytest.raises(SandboxError) as expired:
        store.reset(_ORIGIN, fresh)
    assert expired.value.status == 410


def test_invalid_origin_closed_expired_and_unknown_sessions_are_indistinguishable() -> None:
    now = [0.0]
    store = SandboxStore(seed={"pets": []}, max_sessions=1, ttl_seconds=5, clock=lambda: now[0])
    first = store.create(_ORIGIN)
    with pytest.raises(SandboxError) as full:
        store.create(_OTHER)
    assert full.value.status == 429
    another_store = SandboxStore(seed={"pets": []})
    messages = set()
    for operation in (
        lambda: _request(store, first, origin=_OTHER),
        lambda: store.reset(_OTHER, first),
        lambda: store.close(_OTHER, first),
        lambda: _request(another_store, first),
        lambda: _request(store, "unknown-capability"),
    ):
        with pytest.raises(SandboxError) as denied:
            operation()
        assert denied.value.status == 410
        messages.add(str(denied.value))
    now[0] = 4.0
    assert _request(store, first) == (200, [])
    now[0] = 5.0
    second = store.create(_OTHER)
    store.close(_OTHER, second)
    for origin, session in ((_ORIGIN, first), (_OTHER, second)):
        with pytest.raises(SandboxError) as denied:
            _request(store, session, origin=origin)
        assert denied.value.status == 410
        messages.add(str(denied.value))
    assert len(messages) == 1
    message = next(iter(messages))
    for value in (_ORIGIN, _OTHER, first, second, "unknown-capability"):
        assert value not in message


@pytest.mark.parametrize(
    "seed",
    [
        {},
        {"pets": {}},
        {"../escape": []},
        {"pets": [None]},
        {"pets": [{"id": ""}]},
        {"pets": [{"id": 1}]},
        {"pets": [{"id": "../unsafe"}]},
        {"pets": [{"id": "a"}, {"id": "a"}]},
        {"pets": [{"id": "a", "nested": {7: "bad key"}}]},
        {"pets": [{"id": "a", "value": float("nan")}]},
        {"pets": [{"id": "a", "value": "x" * 262144}]},
        {"pets": [{"id": str(i)} for i in range(257)]},
    ],
)
def test_seed_must_be_bounded_json_with_unique_ids(seed: Any) -> None:
    with pytest.raises(ValueError):
        SandboxStore(seed=seed)


def test_invalid_limits_and_requests_fail_without_mutating_or_echoing_input() -> None:
    with pytest.raises(ValueError):
        SandboxStore(seed={"pets": []}, max_sessions=0)
    with pytest.raises(ValueError):
        SandboxStore(seed={"pets": []}, ttl_seconds=-1)
    store = SandboxStore(seed={"pets": [{"id": "a"}]})
    session = store.create(_ORIGIN)
    for method, item, body, status in (
        ("POST", "a", {}, 405),
        ("PATCH", None, {}, 405),
        ("DELETE", "unknown", None, 404),
        ("PUT", "a", {"id": "secret"}, 400),
        ("POST", None, ["secret"], 400),
        ("PATCH", "a", {"nested": [float("inf")]}, 400),
        ("POST", None, {"data": "secret" * 50000}, 413),
        ("GET", None, {}, 400),
    ):
        with pytest.raises(SandboxError) as failed:
            _request(store, session, method, item, body)
        assert failed.value.status == status
        assert "secret" not in str(failed.value)
    with pytest.raises(SandboxError) as missing:
        _request(store, session, collection="secret")
    assert missing.value.status == 404
    assert "secret" not in str(missing.value)
    assert _request(store, session) == (200, [{"id": "a"}])


def test_concurrent_creates_and_resets_are_atomic() -> None:
    store = SandboxStore(seed={"pets": [{"id": str(i)} for i in range(240)]})
    session = store.create(_ORIGIN)

    def post(_: int) -> str | int:
        try:
            status, row = _request(store, session, "POST", body={"id": "0"})
            assert status == 201
            return row["id"]
        except SandboxError as exc:
            return exc.status

    def reset(_: int) -> str | int:
        try:
            return store.reset(_ORIGIN, session)
        except SandboxError as exc:
            return exc.status

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(post, range(24)))
        assert results.count(429) == 8
        assert len(set(results)) == 17
        _, rows = _request(store, session)
        assert len({row["id"] for row in rows}) == 256
        replacements = list(pool.map(reset, range(8)))
        assert replacements.count(410) == 7
        fresh = next(token for token in replacements if isinstance(token, str))
        assert len(_request(store, fresh)[1]) == 240
