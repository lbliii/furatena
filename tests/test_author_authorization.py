"""Cross-transport author role and lifecycle authorization matrix."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import json
import re
from pathlib import Path

import pytest
from chirp.testing import TestClient
from PIL import Image, PngImagePlugin

from furatena.catalog.access import AccessRole, AccessSubject
from furatena.catalog.authoring import (
    author_apply_edit,
    author_new,
    author_read_source,
    author_save_source,
    author_transition,
)
from furatena.catalog.docs_app import DocsApp
from furatena.catalog.mcp import FuraMCPServer, MCPAccessPolicy
from furatena.catalog.registry import load_mounts
from furatena.catalog.runtime import ServeConfig, ServeMode
from furatena.cli.main import main

_EXPECTED = {
    AccessRole.ANONYMOUS: frozenset(),
    AccessRole.READER: frozenset(),
    AccessRole.CONTRIBUTOR: frozenset({"draft", "edit", "create"}),
    AccessRole.PUBLISHER: frozenset({"draft", "publish", "unpublish", "edit", "create"}),
    AccessRole.ADMIN: frozenset({"draft", "publish", "unpublish", "archive", "edit", "create"}),
}
_OPERATIONS = ("draft", "publish", "unpublish", "archive", "edit", "create")


def _subject(role: AccessRole) -> AccessSubject:
    return AccessSubject.from_values(actor=f"test-{role.value}", roles=[role])


def _csrf_context(response) -> tuple[str, str]:
    match = re.search(r'<meta name="csrf-token" content="([^"]+)">', response.text)
    assert match is not None
    headers = {str(key).lower(): str(value) for key, value in response.headers}
    return match.group(1), headers["set-cookie"].split(";", 1)[0]


def _source_revision_context(response) -> str:
    match = re.search(r'name="source_revision" value="([^"]+)"', response.text)
    assert match is not None
    return match.group(1)


def _source_revision(path: Path) -> str:
    return f"sha256:{hashlib.sha256(path.read_bytes()).hexdigest()}"


def test_cli_author_engine_enforces_role_operation_matrix(tmp_path: Path) -> None:
    app_root = tmp_path / "docs-site"
    main(["init", str(app_root), "--name", "Authorization Matrix"])
    mounts = load_mounts(app_root / "docs.yaml", repo_root=app_root)
    target = app_root / "content" / "docs" / "get-started.md"
    source = target.read_text(encoding="utf-8")

    for role, allowed in _EXPECTED.items():
        subject = _subject(role)
        for operation in _OPERATIONS:
            if operation == "create":
                result = author_new(
                    f"docs/{role.value}-draft",
                    mounts=mounts,
                    subject=subject,
                    dry_run=True,
                )
            elif operation == "edit":
                result = author_apply_edit(
                    "docs/get-started",
                    mounts=mounts,
                    subject=subject,
                    old_text="# Get started",
                    new_text="# Get started safely",
                    dry_run=True,
                )
            else:
                result = author_transition(
                    operation,
                    "docs/get-started",
                    mounts=mounts,
                    subject=subject,
                    dry_run=True,
                )
            assert result.ok is (operation in allowed), (role, operation, result.to_dict())
            if not result.ok:
                assert result.diagnostics[0].rule_id == "fura.author.authorization"

    assert target.read_text(encoding="utf-8") == source


def test_browser_enforces_same_matrix_for_htmx_and_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app_root = tmp_path / "docs-site"
    main(["init", str(app_root), "--name", "Authorization Matrix"])
    monkeypatch.setenv("CHIRP_SKIP_CONTRACT_CHECKS", "1")

    for role, allowed in _EXPECTED.items():
        docs = DocsApp.from_paths(
            app_root / "docs.yaml",
            repo_root=app_root,
            autodoc=False,
            serve=ServeConfig(ServeMode.AUTHOR, None, False, True),
            author_subject=_subject(role),
        )
        client = TestClient(docs.create_app())
        page = asyncio.run(client.get("/docs/get-started/"))
        token, cookie = _csrf_context(page)
        source_revision = _source_revision_context(page) if "edit" in allowed else None
        base_headers = {"Cookie": cookie, "X-CSRF-Token": token}

        assert ('aria-label="Edit page" title="Edit page"' in page.text) is ("edit" in allowed)
        assert ('href="/docs/_author/dashboard" aria-label="Pages"' in page.text) is (
            "edit" in allowed
        )
        preview_path = "/docs/_author/studio/save"
        organize = {"mode": "organize", "action": "load", "slug": "docs/get-started"}
        assert asyncio.run(client.post(preview_path, data=organize)).status == 403
        result = asyncio.run(client.post(preview_path, headers=base_headers, data=organize))
        assert result.status == (200 if "edit" in allowed else 403)
        draft = {
            "mode": "preview",
            "slug": "docs/get-started",
            "source_revision": source_revision or "",
            "source": "## Unpublished\n\n<script>unsafe()</script>",
        }
        visual = {**draft, "projection": "visual"}
        assert asyncio.run(client.post(preview_path, data=visual)).status == 403
        model = asyncio.run(client.post(preview_path, headers=base_headers, data=visual))
        assert model.status == (200 if "edit" in allowed else 403)
        if "edit" in allowed:
            assert "no-store" in dict(model.headers).get("cache-control", "")
            data = json.loads(model.text)
            assert data["blocks"][0]["model"]["type"] == "heading"
            assert "html" not in data
        assert asyncio.run(client.post(preview_path, data=draft)).status == 403
        copy = {
            **draft,
            "mode": "recovery",
            "recovery": "put",
            "copy": "a" * 32,
            "actor": "forged-admin",
        }
        assert asyncio.run(client.post(preview_path, data=copy)).status == 403
        saved = asyncio.run(client.post(preview_path, headers=base_headers, data=copy))
        assert saved.status == (200 if "edit" in allowed else 403)
        if "edit" in allowed:

            def recover(
                operation: str,
                client=client,
                preview_path=preview_path,
                base_headers=base_headers,
                copy=copy,
            ):
                return asyncio.run(
                    client.post(
                        preview_path, headers=base_headers, data={**copy, "recovery": operation}
                    )
                )

            assert "no-store" in dict(saved.headers).get("cache-control", "")
            assert "Unpublished" not in recover("list").text
            assert json.loads(recover("read").text)["source"] == draft["source"]
            assert recover("discard").status == 200
            assert recover("put").status == 409
            assert json.loads(recover("list").text)["copies"] == []
        preview = asyncio.run(client.post(preview_path, headers=base_headers, data=draft))
        assert preview.status == (200 if "edit" in allowed else 403)
        if "edit" in allowed:
            assert "no-store" in dict(preview.headers).get("cache-control", "")
            rendered = json.loads(preview.text)["html"]
            assert "Unpublished" in rendered and "<script" not in rendered
            refreshed = asyncio.run(client.get("/docs/get-started/"))
            assert _source_revision_context(refreshed) == source_revision

        for operation in ("draft", "publish", "unpublish", "archive"):
            data = {
                "slug": "docs/get-started",
                "operation": operation,
                "dry_run": "1",
                "confirmed": "0",
                "actor": "forged-admin",
                "roles": "admin",
            }
            fallback = asyncio.run(
                client.post("/docs/_author/transition", headers=base_headers, data=data)
            )
            htmx = asyncio.run(
                client.post(
                    "/docs/_author/transition",
                    headers={**base_headers, "HX-Request": "true"},
                    data=data,
                )
            )
            expected_allowed = operation in allowed
            assert fallback.status == (303 if expected_allowed else 403), (role, operation)
            assert htmx.status == (200 if expected_allowed else 403), (role, operation)

        source = (app_root / "content" / "docs" / "get-started.md").read_text(encoding="utf-8")
        edit = asyncio.run(
            client.post(
                "/docs/_author/studio/save",
                headers=base_headers,
                data={
                    "slug": "docs/get-started",
                    "mode": "edit",
                    "title": "Get started",
                    "source": source,
                    "source_revision": source_revision or "",
                },
            )
        )
        assert edit.status == (200 if "edit" in allowed else 403), role

        create_slug = f"docs/browser-{role.value}"
        create = asyncio.run(
            client.post(
                "/docs/_author/studio/save",
                headers=base_headers,
                data={
                    "slug": create_slug,
                    "mode": "create",
                    "title": role.value.title(),
                    "source": f"# {role.value.title()}\n",
                },
            )
        )
        assert create.status == (200 if "create" in allowed else 403), role
        assert (app_root / "content" / "docs" / f"browser-{role.value}.md").exists() is (
            "create" in allowed
        )


def test_mcp_enforces_same_trusted_policy_matrix(tmp_path: Path) -> None:
    app_root = tmp_path / "docs-site"
    main(["init", str(app_root), "--name", "Authorization Matrix"])
    docs = DocsApp.from_paths(
        app_root / "docs.yaml",
        repo_root=app_root,
        autodoc=False,
        serve=ServeConfig(ServeMode.AUTHOR, None, False, False),
    )

    calls = {
        "create": (
            "author_create_draft",
            {"slug": "docs/mcp-matrix", "title": "Matrix"},
        ),
        "edit": (
            "author_apply_edit",
            {
                "target": "docs/get-started",
                "old_text": "# Get started",
                "new_text": "# Get started safely",
            },
        ),
        "publish": ("author_publish", {"target": "docs/get-started"}),
        "unpublish": ("author_unpublish", {"target": "docs/get-started"}),
        "archive": ("author_archive", {"target": "docs/get-started"}),
    }

    for role, allowed in _EXPECTED.items():
        policy = MCPAccessPolicy(
            transport="remote",
            actor=f"mcp-{role.value}",
            allow_private=True,
            roles=frozenset({role}),
            privileged_tokens=frozenset({"trusted"}),
        )
        server = FuraMCPServer(docs, include_private=True, policy=policy)
        for operation, (tool, arguments) in calls.items():
            response = server.call_tool(
                tool,
                {
                    **arguments,
                    "actor": "forged-admin",
                    "roles": ["admin"],
                    "privileged_token": "trusted",
                },
            )
            assert response["isError"] is (operation not in allowed), (
                role,
                operation,
                response,
            )
            if operation not in allowed:
                assert response["structuredContent"]["diagnostics"][0]["rule_id"] == (
                    "fura.author.authorization"
                )
            assert response["structuredContent"]["audit"]["actor"] == f"mcp-{role.value}"


def test_remote_author_serve_fails_closed_without_identity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app_root = tmp_path / "docs-site"
    main(["init", str(app_root), "--name", "Authorization Matrix"])
    monkeypatch.setenv("FURA_MODE", "preview")

    with pytest.raises(SystemExit, match="loopback host"):
        main(
            [
                "--app-root",
                str(app_root),
                "serve",
                "--no-autodoc",
                "--host",
                "0.0.0.0",
            ]
        )


def test_author_source_revision_rejects_unrelated_concurrent_change(tmp_path: Path) -> None:
    app_root = tmp_path / "docs-site"
    main(["init", str(app_root), "--name", "Revision Preconditions"])
    mounts = load_mounts(app_root / "docs.yaml", repo_root=app_root)
    subject = _subject(AccessRole.ADMIN)
    target = app_root / "content" / "docs" / "get-started.md"

    read, snapshot = author_read_source(
        "docs/get-started",
        mounts=mounts,
        subject=subject,
    )
    assert read.ok and snapshot is not None and read.source_revision
    concurrent = f"{snapshot}\nConcurrent unrelated note.\n"
    target.write_text(concurrent, encoding="utf-8")

    stale = author_save_source(
        "docs/get-started",
        mounts=mounts,
        subject=subject,
        source_text=snapshot.replace("Change this sentence and save.", "Edited stale snapshot:"),
        expected_revision=read.source_revision,
        confirmed=True,
    )
    assert stale.ok is False
    assert stale.diagnostics[0].rule_id == "fura.author.conflict"
    assert stale.current_revision == _source_revision(target)
    assert "Reread" in stale.next_actions[0]
    assert target.read_text(encoding="utf-8") == concurrent

    missing = author_save_source(
        "docs/get-started",
        mounts=mounts,
        subject=subject,
        source_text=concurrent,
        confirmed=True,
    )
    assert missing.ok is False
    assert missing.diagnostics[0].rule_id == "fura.author.conflict"
    assert missing.current_revision == _source_revision(target)

    merged = concurrent.replace("Change this sentence and save.", "Merged author edit:")
    saved = author_save_source(
        "docs/get-started",
        mounts=mounts,
        subject=subject,
        source_text=merged,
        expected_revision=stale.current_revision,
        confirmed=True,
    )
    assert saved.ok is True
    assert saved.source_revision == _source_revision(target)
    assert target.read_text(encoding="utf-8") == merged


def test_browser_conflict_preserves_newer_source_and_returns_recovery(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app_root = tmp_path / "docs-site"
    main(["init", str(app_root), "--name", "Revision Preconditions"])
    monkeypatch.setenv("CHIRP_SKIP_CONTRACT_CHECKS", "1")
    docs = DocsApp.from_paths(
        app_root / "docs.yaml",
        repo_root=app_root,
        autodoc=False,
        serve=ServeConfig(ServeMode.AUTHOR, None, False, True),
        author_subject=_subject(AccessRole.ADMIN),
    )
    client = TestClient(docs.create_app())
    studio = asyncio.run(client.get("/docs/_author/studio?slug=docs/get-started"))
    token, cookie = _csrf_context(studio)
    revision = _source_revision_context(studio)
    target = app_root / "content" / "docs" / "get-started.md"
    snapshot = target.read_text(encoding="utf-8")
    concurrent = f"{snapshot}\nConcurrent browser note.\n"
    target.write_text(concurrent, encoding="utf-8")
    headers = {"Cookie": cookie, "X-CSRF-Token": token}

    conflict = asyncio.run(
        client.post(
            "/docs/_author/studio/save",
            headers={**headers, "HX-Request": "true"},
            data={
                "slug": "docs/get-started",
                "mode": "edit",
                "title": "Get started",
                "source": snapshot.replace("Get started", "Stale browser edit", 1),
                "source_revision": revision,
            },
        )
    )
    assert conflict.status == 409
    assert "source changed after it was read" in conflict.text
    assert _source_revision_context(conflict) == revision
    assert "Reread the current source" in conflict.text
    refreshed = asyncio.run(client.get("/docs/_author/studio?slug=docs/get-started"))
    assert _source_revision_context(refreshed) == _source_revision(target)
    assert "Concurrent browser note." in refreshed.text
    assert target.read_text(encoding="utf-8") == concurrent

    missing = asyncio.run(
        client.post(
            "/docs/_author/studio/save",
            headers=headers,
            data={
                "slug": "docs/get-started",
                "mode": "edit",
                "title": "Get started",
                "source": concurrent,
            },
        )
    )
    assert missing.status == 409
    payload = json.loads(missing.text.split("<script", 1)[0])
    assert payload["data"]["current_revision"] == _source_revision(target)
    assert target.read_text(encoding="utf-8") == concurrent


def test_mcp_revision_rejects_change_to_edited_span(tmp_path: Path) -> None:
    app_root = tmp_path / "docs-site"
    main(["init", str(app_root), "--name", "Revision Preconditions"])
    docs = DocsApp.from_paths(
        app_root / "docs.yaml",
        repo_root=app_root,
        autodoc=False,
        serve=ServeConfig(ServeMode.AUTHOR, None, False, False),
    )
    server = FuraMCPServer(
        docs,
        include_private=True,
        policy=MCPAccessPolicy(actor="mcp-admin", allow_private=True),
    )
    read = server.call_tool("author_read_source", {"target": "docs/get-started"})
    revision = read["structuredContent"]["source_revision"]
    target = app_root / "content" / "docs" / "get-started.md"
    concurrent = target.read_text(encoding="utf-8").replace(
        "Change this sentence and save.",
        "Changed by another MCP client:",
    )
    target.write_text(concurrent, encoding="utf-8")

    conflict = server.call_tool(
        "author_apply_edit",
        {
            "target": "docs/get-started",
            "old_text": "Change this sentence and save.",
            "new_text": "Stale MCP edit:",
            "source_revision": revision,
            "dry_run": False,
            "confirmed": True,
        },
    )
    assert conflict["isError"] is True
    payload = conflict["structuredContent"]
    assert payload["diagnostics"][0]["rule_id"] == "fura.author.conflict"
    assert payload["current_revision"] == _source_revision(target)
    assert target.read_text(encoding="utf-8") == concurrent


def test_studio_gateway_recovery_is_private_versioned_and_expires(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from furatena.catalog._studio_recovery import recovery
    from furatena.catalog.gateway_identity import map_gateway_claims

    root = tmp_path / "site"
    main(["init", str(root), "--name", "Recovery"])
    docs = DocsApp.from_paths(
        root / "docs.yaml",
        repo_root=root,
        autodoc=False,
        serve=ServeConfig(ServeMode.AUTHOR, None, False, True),
    )
    docs._ensure_catalog()
    session = {}

    def sign_in(actor: str, role: str = "contributor") -> None:
        session.clear()
        session["fura_author_subject"] = map_gateway_claims(
            {**docs.config.identity.to_meta(), "sub": actor, "roles": [role]},
            trusted_transport=True,
        ).to_session()

    monkeypatch.setattr("furatena.catalog.docs_app.get_session", lambda: session)
    monkeypatch.setattr("furatena.catalog._studio_recovery.get_session", lambda: session)
    source = root / "content/docs/get-started.md"
    original = _source_revision(source)
    fields = {"slug": "docs/get-started", "source_revision": original, "copy": "a" * 32}

    def run(operation: str, **extra: str):
        return recovery(docs, {**fields, "recovery": operation, **extra})

    sign_in("writer")
    first, status = run("put", source="first", version="0")
    assert run("put", source="first", version="0") == (first, 200)
    assert status == 200
    version = str(first["version"])
    assert version == str(run("list")[0]["copies"][0]["modified"])
    updated, status = run("put", source="newer", version=version)
    assert status == 200
    assert run("put", source="newer", version=version) == (updated, 200)
    assert run("put", source="delayed", version="0")[1] == 412
    assert run("put", source="stale", version=version)[1] == 409
    assert run("discard", version=version)[1] == 409
    assert run("put", copy="b" * 32, source="parallel")[1] == 200
    sign_in("another-writer")
    assert run("list")[0]["copies"] == []
    assert run("read")[1] == 404
    sign_in("writer", "reader")
    assert run("read")[1] == 403
    assert run("list")[0]["copies"] == []
    sign_in("writer")
    assert run("read")[0]["source"] == "newer"
    assert run("read", copy="b" * 32)[0]["source"] == "parallel"
    assert run("put", source="a" * (512 * 1024 + 1))[1] == 413
    monkeypatch.setattr("furatena.catalog._studio_recovery._TTL", 0)
    assert run("list")[0]["copies"] == []
    assert run("read")[1] == 404
    assert _source_revision(source) == original


def test_public_image_import_is_authorized_and_content_addressed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "site"
    main(["init", str(root), "--name", "Image library"])
    monkeypatch.setenv("CHIRP_SKIP_CONTRACT_CHECKS", "1")
    folder = root / "theme/assets/imported-images"
    pixels = io.BytesIO()
    info = PngImagePlugin.PngInfo()
    info.add_text("Comment", "PRIVATE-METADATA")
    Image.new("RGB", (8, 4), "red").save(pixels, format="PNG", pnginfo=info)
    data = {
        "mode": "import-image",
        "visibility": "public",
        "image": base64.b64encode(pixels.getvalue()).decode(),
        "filename": "../../outside.png",
    }
    endpoint = "/docs/_author/studio/save"
    for role in (AccessRole.CONTRIBUTOR, AccessRole.PUBLISHER):
        docs = DocsApp.from_paths(
            root / "docs.yaml",
            repo_root=root,
            autodoc=False,
            serve=ServeConfig(ServeMode.AUTHOR, None, False, True),
            author_subject=_subject(role),
        )
        client = TestClient(docs.create_app())
        token, cookie = _csrf_context(asyncio.run(client.get("/docs/_author/dashboard")))
        headers = {"Cookie": cookie, "X-CSRF-Token": token}
        assert asyncio.run(client.post(endpoint, data=data)).status == 403
        if role == AccessRole.CONTRIBUTOR:
            assert asyncio.run(client.post(endpoint, headers=headers, data=data)).status == 403
            assert not folder.exists()

    def send(**changes):
        return asyncio.run(client.post(endpoint, headers=headers, data={**data, **changes}))

    assert send(visibility="draft").status == 403
    assert send(image=base64.b64encode(b"<svg/>").decode()).status == 422
    assert send(image="not a png").status == 422
    assert not folder.exists()
    folder.symlink_to(tmp_path, target_is_directory=True)
    assert send().status == 409
    assert not list(tmp_path.glob("*.png"))
    folder.unlink()
    response = send()
    assert response.status == 200
    url = json.loads(response.text)["url"]
    assert json.loads(send().text)["url"] == url
    (image,) = folder.iterdir()
    assert (
        url == f"/docs-theme/imported-images/{hashlib.sha256(image.read_bytes()).hexdigest()}.png"
    )
    assert b"PRIVATE-METADATA" not in image.read_bytes()
    assert not (root / "theme/outside.png").exists()
    assert asyncio.run(client.get(url)).status == 200
    image.write_bytes(b"changed")
    assert send().status == 409
    assert image.read_bytes() == b"changed"


def test_organizer_paths_and_concurrent_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "site"
    main(["init", str(root), "--name", "Pages"])
    monkeypatch.setenv("CHIRP_SKIP_CONTRACT_CHECKS", "1")
    folder = root / "content/docs"
    (folder / "another.md").write_text("---\ntitle: Another\n---\nText.\n")
    (folder / "outside").symlink_to(tmp_path, target_is_directory=True)
    docs = DocsApp.from_paths(
        root / "docs.yaml",
        repo_root=root,
        autodoc=False,
        serve=ServeConfig(ServeMode.AUTHOR, None, False, True),
        author_subject=_subject(AccessRole.CONTRIBUTOR),
    )
    client = TestClient(docs.create_app())
    token, cookie = _csrf_context(asyncio.run(client.get("/docs/_author/dashboard")))

    def send(action, slug="docs/get-started", **fields):
        return asyncio.run(
            client.post(
                "/docs/_author/studio/save",
                headers={"Cookie": cookie, "X-CSRF-Token": token},
                data={"mode": "organize", "action": action, "slug": slug, **fields},
            )
        )

    state = send("load")
    assert state.status == 200, state.text
    revision = json.loads(state.text)["revision"]
    for url in (
        "//etc",
        "https://example.com",
        "/docs/_author/settings",
        "/docs/../escape",
        "/docs/another/",
        "/docs/outside/file/",
        "/docs/get-started/",
    ):
        assert send("move", destination=url, revision=revision).status == 422, url
        assert send("redirects", values=json.dumps([url]), revision=revision).status == 422, url

    target = folder / "get-started.md"
    target.write_text(target.read_text() + "\nMore.\n")
    target.chmod(0o600)
    assert send("move", destination="docs/new", revision=revision).status == 409
    revision = json.loads(send("load").text)["revision"]
    saved = send("move", destination="docs/first", revision=revision)
    assert saved.status == 200, saved.text
    assert not target.exists()
    assert "More." in (folder / "first.md").read_text()
    assert (folder / "first.md").stat().st_mode & 0o777 == 0o600
    revision = json.loads(send("load", "docs/first").text)["revision"]
    assert send("move", "docs/first", destination="docs/second", revision=revision).status == 200
    for path in ("get-started", "first"):
        response = asyncio.run(client.get(f"/docs/{path}/?a=1"))
        assert response.status == 307
        assert dict(response.headers)["location"] == "/docs/second/?a=1"


def test_studio_feedback_is_revision_scoped_and_requires_independent_approval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from furatena.catalog._studio_feedback import feedback
    from furatena.catalog.gateway_identity import map_gateway_claims

    root = tmp_path / "site"
    main(["init", str(root), "--name", "Feedback"])
    docs = DocsApp.from_paths(
        root / "docs.yaml",
        repo_root=root,
        autodoc=False,
        serve=ServeConfig(ServeMode.AUTHOR, None, False, True),
    )
    docs._ensure_catalog()
    session = {}

    def sign_in(actor: str, role: str = "contributor") -> None:
        session.clear()
        session["fura_author_subject"] = map_gateway_claims(
            {**docs.config.identity.to_meta(), "sub": actor, "roles": [role]},
            trusted_transport=True,
        ).to_session()

    monkeypatch.setattr("furatena.catalog.docs_app.get_session", lambda: session)
    monkeypatch.setattr("furatena.catalog._studio_recovery.get_session", lambda: session)
    page = root / "content/docs/get-started.md"
    original = _source_revision(page)
    fields = {"slug": "docs/get-started", "source_revision": original}
    source = "Work in progress."

    def run(action: str, **extra: str):
        return feedback(docs, {**fields, "action": action, **extra})

    sign_in("writer", "publisher")
    assert run("mine")[0] == {"thread": ""}
    share, status = run("share", source=source)
    assert status == 200
    fields.update(thread=share["thread"], version="1")
    assert run("approve")[1] == 403
    sign_in("viewer", "reader")
    assert run("read")[1] == 403
    sign_in("reviewer")
    assert run("mine")[0] == {"thread": ""}
    assert run("read")[0]["source"] == source
    assert run("approve")[1] == 403
    assert run("revoke")[1] == 403
    sign_in("reviewer", "publisher")
    assert run("approve")[0]["approved"] == "reviewer"
    assert run("post", text="stale")[1] == 409
    fields["version"] = "2"
    assert run("post", quote="missing", replacement="fix")[1] == 422
    updated, status = run("post", text="Try this", quote="Work", replacement="Draft")
    assert status == 200 and not updated["approved"]
    assert updated["notes"][0]["author"] == "You"
    assert "creator" not in updated["notes"][0]
    note = updated["notes"][0]["id"]
    fields["version"] = "3"
    assert run("approve")[1] == 409
    assert run("accept", note=note, source=source)[1] == 403
    sign_in("writer")
    assert run("accept", note=note, source="other text")[1] == 409
    accepted, status = run("accept", note=note, source=source)
    assert status == 200 and accepted["proposed"] == "Draft in progress."
    assert accepted["notes"][0]["author"] == "reviewer"
    assert _source_revision(page) == original
    fields["version"] = "4"
    next_share, status = run("share", source=accepted["proposed"])
    assert status == 200 and next_share["thread"] != share["thread"]
    assert run("read")[1] == 404
    fields.update(thread=next_share["thread"], version="1")
    assert run("read")[0]["notes"] == []
    page.write_text("Changed outside Studio.")
    assert run("read")[1] == 409
    assert run("post", text="outdated")[1] == 409
    assert run("read", source_revision=_source_revision(page))[1] == 404
