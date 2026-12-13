"""Workspace beta, public API and persisted isolation checks."""

from __future__ import annotations

import asyncio
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest
from chirp.testing import TestClient

from furatena.catalog.docs_app import DocsApp
from furatena.catalog.runtime import ServeConfig, ServeMode
from furatena.catalog.team_store import TeamError, TeamStore

ROOT = Path(__file__).resolve().parents[1]


def signup(store, name="Demo"):
    return store.execute("signup", "", {"name": name, "workspace_name": "Docs"})


def denied(status, store, action, token, **data):
    with pytest.raises(TeamError) as error:
        store.execute(action, token, data)
    assert error.value.status == status


def test_account_sessions_recovery_and_expiry(tmp_path, monkeypatch):
    path = tmp_path / "teams.db"
    store = TeamStore(path)
    account = signup(store)
    session = account["session"]
    key = account["account_key"]
    assert path.stat().st_mode & 0o777 == 0o600
    assert key.encode() not in path.read_bytes()
    assert session.encode() not in path.read_bytes()
    denied(401, store, "me", key)
    denied(401, store, "rotate", session)
    second = TeamStore(path).execute("login", key, {})["session"]
    store.execute("logout", session, {})
    denied(401, store, "me", session)
    assert store.execute("me", second, {})["account_id"] == account["account_id"]
    rotated = store.execute("rotate", key, {})
    denied(401, store, "me", second)
    denied(401, store, "login", key)
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + 86401)
    denied(401, store, "me", rotated["session"])
    assert store.execute("login", rotated["account_key"], {})["account_id"] == account["account_id"]


def test_private_workspace_membership_invites_and_transfer(tmp_path, monkeypatch):
    store = TeamStore(tmp_path / "teams.db")
    owner, guest, other = signup(store), signup(store), signup(store)
    space = {"workspace_id": owner["workspace_id"]}
    a, b, c = owner["session"], guest["session"], other["session"]
    denied(404, store, "members", b, **space)
    denied(400, store, "signup", "", name="X", workspace_name="X", **space)
    denied(400, store, "invite", a, **space, role="owner")

    def invite():
        return store.execute("invite", a, {**space, "role": "reader"})

    first = invite()
    store.execute("cancel", a, {**space, "invitation_id": first["invitation_id"]})
    denied(404, store, "accept", b, invitation=first["invitation"])
    token = invite()["invitation"]
    store.execute("accept", b, {"invitation": token})
    denied(404, store, "accept", c, invitation=token)
    denied(403, store, "create", b, **space, title="Hello", body="No")
    denied(403, store, "invite", b, **space, role="editor")
    denied(403, store, "remove", a, **space, account_id=owner["account_id"])
    pending = invite()
    store.execute("transfer", a, {**space, "account_id": guest["account_id"]})
    denied(404, store, "accept", c, invitation=pending["invitation"])
    denied(403, store, "events", a, **space)
    members = store.execute("members", b, space)["members"]
    assert {m["account_id"]: m["role"] for m in members} == {
        owner["account_id"]: "editor",
        guest["account_id"]: "owner",
    }
    token = store.execute("invite", b, {**space, "role": "reader"})["invitation"]
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + 172801)
    fresh = store.execute("login", other["account_key"], {})["session"]
    denied(404, store, "accept", fresh, invitation=token)


def test_current_approval_is_distinct_durable_and_revocable(tmp_path):
    path = tmp_path / "teams.db"
    store = TeamStore(path)
    alice, bob = signup(store), signup(store)
    a, b = alice["session"], bob["session"]
    w = {"workspace_id": alice["workspace_id"]}
    doc = store.execute("create", a, {**w, "title": "Private", "body": "original"})
    key = {**w, "document_id": doc["document_id"]}
    first = {**key, "revision": 1}
    denied(404, store, "read", b, **key)
    denied(404, store, "read", b, document_id=doc["document_id"], workspace_id=bob["workspace_id"])
    denied(403, store, "approve", a, **first)
    invite = store.execute("invite", a, {**w, "role": "reviewer"})
    store.execute("accept", b, {"invitation": invite["invitation"]})
    denied(409, store, "approve", b, **first)
    denied(403, store, "save", b, **first, title="No", body="No")
    store.execute("submit", a, first)
    assert store.execute("approve", b, first)["approved"]
    store = TeamStore(path)
    assert store.execute("read", a, key)["reviewer"] == bob["account_id"]
    member = {**w, "account_id": bob["account_id"]}
    store.execute("role", a, {**member, "role": "reader"})
    assert store.execute("read", a, key)["reviewer"] is None
    denied(403, store, "approve", b, **first)
    store.execute("role", a, {**member, "role": "reviewer"})
    store.execute("approve", b, first)
    for i, text in enumerate(("changed", "original"), 1):
        store.execute("save", a, {**key, "revision": i, "title": "Private", "body": text})
        head = store.execute("read", b, key)
        assert not head["submitted"] and head["reviewer"] is None
    denied(409, store, "approve", b, **first)
    assert store.execute("version", b, first)["body"] == "original"
    assert [r["revision"] for r in store.execute("history", b, key)["versions"]] == [3, 2, 1]
    store.execute("remove", a, member)
    for action, args in (
        ("read", key),
        ("history", key),
        ("documents", w),
        ("members", w),
        ("version", first),
    ):
        denied(404, store, action, b, **args)
    events = store.execute("events", a, w)["events"]
    assert events[0]["action"] == "remove"
    assert "original" not in json.dumps(events)


def test_two_connections_cannot_redeem_or_save_twice(tmp_path):
    path = tmp_path / "team.db"
    stores = [TeamStore(path), TeamStore(path)]
    owner = signup(stores[0])
    guests = [signup(s) for s in stores]
    space = {"workspace_id": owner["workspace_id"]}
    session = owner["session"]
    invitation = stores[0].execute("invite", session, {**space, "role": "editor"})
    doc = stores[0].execute("create", session, {**space, "title": "one", "body": "body"})
    for action, expected in [("accept", 404), ("save", 409)]:
        gate = Barrier(2)

        def attempt(i, action=action, gate=gate):
            token = guests[i]["session"] if action == "accept" else session
            data = (
                {"invitation": invitation["invitation"]}
                if action == "accept"
                else {**space, **doc, "title": "edit", "body": str(i)}
            )
            gate.wait(timeout=5)
            try:
                stores[i].execute(action, token, data)
            except TeamError as error:
                return error.status
            return 200

        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(attempt, [0, 1])) == [200, expected]


def test_public_team_route_requires_opt_in_and_separate_credentials(tmp_path, monkeypatch):
    def app():
        docs = DocsApp.from_paths(
            ROOT / "app/docs.yaml",
            repo_root=ROOT,
            autodoc=False,
            serve=ServeConfig(ServeMode.PREVIEW, ROOT / "app/frozen", True, False),
        )
        return TestClient(docs.create_app())

    async def check():
        endpoint = "/_fura/v1/team/"
        monkeypatch.delenv("FURA_TEAM_DB", raising=False)
        disabled = app()
        assert (await disabled.post(endpoint + "signup", json={})).status in {404, 405}
        monkeypatch.setenv("FURA_TEAM_DB", str(tmp_path / "api.db"))
        client = app()
        response = await client.post(
            endpoint + "signup", json={"name": "One", "workspace_name": "Docs"}
        )
        assert response.status == 200, response.text[:200]
        assert "no-store" in dict(response.headers)["cache-control"]
        token = json.loads(response.text)["data"]["session"]
        headers = {"Authorization": "Bearer " + token}
        assert (await client.post(endpoint + "me", json={}, headers=headers)).status == 200
        assert (await client.post(endpoint + "me", json={})).status == 401
        assert (await client.post(endpoint + "signup", body=b"{}")).status == 415
        assert (await client.post(endpoint + "signup", json={"name": "x" * 140000})).status == 413
        assert (await client.post(endpoint + "signup", json={"role": "owner"})).status == 400
        assert (
            await client.post("/docs/_author/studio/save", headers=headers, json={})
        ).status == 404

    asyncio.run(check())


def test_storage_access_fails_closed_and_admission_is_shared(tmp_path, monkeypatch):
    path = tmp_path / "db"
    path.touch(mode=0o644)
    path.chmod(0o644)
    with pytest.raises(ValueError, match="Restrict"):
        TeamStore(path)
    path.chmod(0o600)
    monkeypatch.setattr(time, "time", lambda: 100000)
    store = TeamStore(path)
    for _ in range(100):
        denied(400, store, "signup", "", name="", workspace_name="Demo")
    denied(429, TeamStore(path), "signup", "", name="A", workspace_name="Demo")
    monkeypatch.setattr(time, "time", lambda: 104000)
    assert signup(store)["workspace_id"]
