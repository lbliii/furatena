"""RBAC model tests for mounts and catalog pages."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(REPO / "src"))

from furatena.catalog.access import (
    AccessEvaluationService,
    AccessPermission,
    AccessPolicy,
    AccessRole,
    AccessSubject,
    can_access,
    evaluate_access,
    required_role_for,
)
from furatena.catalog.export import catalog_graph, search_json
from furatena.catalog.mcp import FuraMCPServer
from furatena.catalog.registry import CatalogRegistry
from furatena.catalog.search_experience import build_search_catalog_snapshot
from furatena.catalog.static_export import StaticExportOptions, _collect_routes
from furatena.catalog.structure_index import build_structure_index
from tests.support import write_inline_mounts


def _write_permission_output_fixture(
    tmp_path: Path, *, include_private: bool = True
) -> CatalogRegistry:
    app_root = tmp_path / "app"
    public_content = app_root / "content" / "public"
    team_content = app_root / "content" / "team"
    public_content.mkdir(parents=True)
    team_content.mkdir(parents=True)
    app_root.mkdir(exist_ok=True)
    (public_content / "_index.md").write_text("---\ntitle: Home\n---\n# Home\n", encoding="utf-8")
    (public_content / "public.md").write_text(
        "---\ntitle: Public\n---\n# Public\n\nVisible body.\n",
        encoding="utf-8",
    )
    (public_content / "private.md").write_text(
        "---\ntitle: Private\nvisibility: private\n---\n# Private\n\nHidden body.\n",
        encoding="utf-8",
    )
    (team_content / "_index.md").write_text(
        "---\ntitle: Team Home\n---\n# Team Home\n",
        encoding="utf-8",
    )
    (team_content / "runbook.md").write_text(
        "---\ntitle: Team Runbook\n---\n# Team Runbook\n\nTeam-only body.\n",
        encoding="utf-8",
    )
    (app_root / "docs.yaml").write_text(
        f"""
mounts:
  - id: docs
    label: Docs
    content_root: {public_content.relative_to(app_root).as_posix()}
    default: true
  - id: team
    label: Team
    content_root: {team_content.relative_to(app_root).as_posix()}
    url_prefix: /team
    access:
      teams: [platform]
""".strip()
        + "\n",
        encoding="utf-8",
    )
    return CatalogRegistry.from_config(
        app_root / "docs.yaml",
        repo_root=tmp_path,
        app_root=app_root,
        autodoc=False,
        include_private=include_private,
    )


def test_access_policy_covers_public_private_team_and_admin_surfaces() -> None:
    anonymous = AccessSubject.anonymous()
    reader = AccessSubject.from_values(actor="reader", roles=["reader"])
    docs_reader = AccessSubject.from_values(actor="docs", roles=["reader"], teams=["docs"])
    publisher = AccessSubject.from_values(actor="publisher", roles=["publisher"])
    admin = AccessSubject.from_values(actor="admin", roles=["admin"])

    assert can_access(
        AccessPolicy(visibility="public"), anonymous, permission=AccessPermission.READ
    )
    assert not can_access(AccessPolicy(visibility="private"), anonymous)
    assert can_access(AccessPolicy(visibility="private"), reader)
    assert not can_access(AccessPolicy.from_page_meta({"draft": True}), anonymous)
    assert can_access(AccessPolicy.from_page_meta({"draft": True}), publisher)

    team_policy = AccessPolicy(visibility="internal", teams=frozenset({"docs"}))
    assert not can_access(team_policy, reader)
    assert can_access(team_policy, docs_reader)

    admin_policy = AccessPolicy.from_mapping({"access": {"admin_only": True}})
    assert not can_access(admin_policy, publisher, permission=AccessPermission.ADMINISTER)
    assert can_access(admin_policy, admin, permission=AccessPermission.ADMINISTER)
    assert required_role_for(admin_policy, AccessPermission.ADMINISTER) == AccessRole.ADMIN


@pytest.mark.parametrize(
    ("visibility", "denied_role", "allowed_role"),
    (
        ("public", None, AccessRole.ANONYMOUS),
        ("unlisted", AccessRole.ANONYMOUS, AccessRole.READER),
        ("internal", AccessRole.ANONYMOUS, AccessRole.READER),
        ("private", AccessRole.ANONYMOUS, AccessRole.READER),
        ("draft", AccessRole.READER, AccessRole.CONTRIBUTOR),
        ("archived", AccessRole.PUBLISHER, AccessRole.ADMIN),
        ("unknown", AccessRole.PUBLISHER, AccessRole.ADMIN),
    ),
)
def test_visibility_access_has_explicit_denial_boundaries(
    visibility: str,
    denied_role: AccessRole | None,
    allowed_role: AccessRole,
) -> None:
    policy = AccessPolicy(visibility=visibility)
    if denied_role is not None:
        denied = evaluate_access(
            policy,
            AccessSubject.from_values(roles=[denied_role]),
            permission=AccessPermission.READ,
        )
        assert denied.allowed is False
        assert denied.reason == f"requires role {denied.required_role.value}"

    allowed = evaluate_access(
        policy,
        AccessSubject.from_values(roles=[allowed_role]),
        permission=AccessPermission.READ,
    )
    assert allowed.allowed is True


@pytest.mark.parametrize(
    ("permission", "denied_role", "required_role"),
    (
        (AccessPermission.AUTHOR, AccessRole.READER, AccessRole.CONTRIBUTOR),
        (AccessPermission.PUBLISH, AccessRole.CONTRIBUTOR, AccessRole.PUBLISHER),
        (AccessPermission.CONFIGURE, AccessRole.PUBLISHER, AccessRole.ADMIN),
        (AccessPermission.ADMINISTER, AccessRole.PUBLISHER, AccessRole.ADMIN),
    ),
)
def test_privileged_permissions_deny_the_role_below_threshold(
    permission: AccessPermission,
    denied_role: AccessRole,
    required_role: AccessRole,
) -> None:
    decision = evaluate_access(
        AccessPolicy(),
        AccessSubject.from_values(roles=[denied_role]),
        permission=permission,
    )

    assert decision.allowed is False
    assert decision.required_role is required_role
    assert decision.reason == f"requires role {required_role.value}"


def test_explicit_role_team_admin_and_missing_mount_denials() -> None:
    contributor = AccessSubject.from_values(roles=[AccessRole.CONTRIBUTOR])
    role_decision = evaluate_access(
        AccessPolicy(roles=frozenset({AccessRole.PUBLISHER})),
        contributor,
    )
    assert role_decision.allowed is False
    assert role_decision.reason == "requires one of roles: publisher"

    team_decision = evaluate_access(
        AccessPolicy(teams=frozenset({"platform"})),
        AccessSubject.from_values(roles=[AccessRole.READER], teams=["docs"]),
    )
    assert team_decision.allowed is False
    assert team_decision.reason == "requires matching team"

    admin_decision = evaluate_access(
        AccessPolicy(admin_only=True),
        AccessSubject.from_values(roles=[AccessRole.PUBLISHER]),
    )
    assert admin_decision.allowed is False
    assert admin_decision.reason == "admin-only surface"

    missing_mount = AccessEvaluationService().mount_decision(
        SimpleNamespace(mount_access_policy=lambda _mount: None),
        "missing",
    )
    assert missing_mount.allowed is False
    assert missing_mount.reason == "mount not found"


def test_registry_evaluates_mount_and_page_access(tmp_path: Path) -> None:
    app_root = tmp_path / "app"
    content = app_root / "content"
    docs = content / "docs"
    docs.mkdir(parents=True)
    app_root.mkdir(exist_ok=True)
    (content / "_index.md").write_text("---\ntitle: Home\n---\n# Home\n", encoding="utf-8")
    (docs / "public.md").write_text("---\ntitle: Public\n---\n# Public\n", encoding="utf-8")
    (docs / "private.md").write_text(
        "---\ntitle: Private\nvisibility: private\n---\n# Private\n",
        encoding="utf-8",
    )
    (docs / "team.md").write_text(
        "---\ntitle: Team\nvisibility: internal\naccess:\n  teams: [docs]\n---\n# Team\n",
        encoding="utf-8",
    )
    (docs / "admin.md").write_text(
        "---\ntitle: Admin\naccess:\n  admin_only: true\n---\n# Admin\n",
        encoding="utf-8",
    )
    write_inline_mounts(app_root / "docs.yaml", content, mount_id="docs")

    registry = CatalogRegistry.from_config(
        app_root / "docs.yaml",
        repo_root=tmp_path,
        app_root=app_root,
        autodoc=False,
        include_private=True,
    )
    anonymous = AccessSubject.anonymous()
    reader = AccessSubject.from_values(actor="reader", roles=["reader"])
    docs_reader = AccessSubject.from_values(actor="docs", roles=["reader"], teams=["docs"])
    admin = AccessSubject.from_values(actor="admin", roles=["admin"])

    public = registry.get_by_slug("docs/public", mount="docs")
    private = registry.get_by_slug("docs/private", mount="docs")
    team = registry.get_by_slug("docs/team", mount="docs")
    admin_page = registry.get_by_slug("docs/admin", mount="docs")
    assert public is not None
    assert private is not None
    assert team is not None
    assert admin_page is not None

    assert registry.can_access_node(public, anonymous)
    assert not registry.can_access_node(private, anonymous)
    assert registry.can_access_node(private, reader)
    assert not registry.can_access_node(team, reader)
    assert registry.can_access_node(team, docs_reader)
    assert not registry.can_access_node(admin_page, docs_reader)
    assert registry.can_access_node(admin_page, admin, permission=AccessPermission.ADMINISTER)

    service = AccessEvaluationService()
    assert service.node_decision(registry, public, anonymous).allowed
    assert not service.node_decision(registry, private, anonymous).allowed
    assert service.filter_nodes(registry, [public, private], subject=anonymous) == [public]


def test_mount_access_restricts_every_page_in_mount(tmp_path: Path) -> None:
    app_root = tmp_path / "app"
    content = app_root / "content"
    content.mkdir(parents=True)
    app_root.mkdir(exist_ok=True)
    (content / "_index.md").write_text("---\ntitle: Home\n---\n# Home\n", encoding="utf-8")
    write_inline_mounts(app_root / "docs.yaml", content, mount_id="docs")
    with (app_root / "docs.yaml").open("a", encoding="utf-8") as handle:
        handle.write("  access:\n    teams: [platform]\n")

    registry = CatalogRegistry.from_config(
        app_root / "docs.yaml",
        repo_root=tmp_path,
        app_root=app_root,
        autodoc=False,
    )
    home = registry.get_by_slug("", mount="docs")
    anonymous = AccessSubject.anonymous()
    platform_reader = AccessSubject.from_values(
        actor="platform-reader",
        roles=["reader"],
        teams=["platform"],
    )
    assert home is not None
    assert not registry.can_access_mount("docs", anonymous)
    assert not registry.can_access_node(home, anonymous)
    assert registry.can_access_mount("docs", platform_reader)
    assert registry.can_access_node(home, platform_reader)


def test_public_outputs_filter_page_and_mount_access(tmp_path: Path) -> None:
    registry = _write_permission_output_fixture(tmp_path)

    search_payload = search_json(registry)
    search_titles = {entry["title"] for entry in search_payload["entries"]}
    assert {"Home", "Public"} <= search_titles
    assert "Private" not in search_titles
    assert "Team Runbook" not in search_titles

    private_search_payload = search_json(registry, include_private=True)
    private_titles = {entry["title"] for entry in private_search_payload["entries"]}
    assert {"Private", "Team Runbook"} <= private_titles

    graph_titles = {page["title"] for page in catalog_graph(registry)["pages"]}
    assert "Public" in graph_titles
    assert "Private" not in graph_titles
    assert "Team Runbook" not in graph_titles

    structure = build_structure_index(registry)
    heading_titles = {heading["title"] for heading in structure["headings"]}
    assert "Public" in heading_titles
    assert "Private" not in heading_titles
    assert "Team Runbook" not in heading_titles


def test_public_search_snapshot_and_static_routes_filter_access(tmp_path: Path) -> None:
    registry = _write_permission_output_fixture(tmp_path)
    public_registry = _write_permission_output_fixture(
        tmp_path / "public-registry", include_private=False
    )

    snapshot = build_search_catalog_snapshot(public_registry)
    snapshot_titles = {node.title for node in snapshot.nodes}
    assert "Public" in snapshot_titles
    assert "Private" not in snapshot_titles
    assert "Team Runbook" not in snapshot_titles

    docs_app = SimpleNamespace(
        catalog=registry,
        config=SimpleNamespace(i18n=SimpleNamespace(enabled=False)),
    )
    routes = set(
        _collect_routes(
            docs_app,
            StaticExportOptions(
                output_dir=tmp_path / "public", include_portal=False, include_search=False
            ),
        )
    )
    assert "/public/" in routes
    assert "/private/" not in routes
    assert "/team/runbook/" not in routes


def _write_public_export_site(tmp_path: Path) -> Path:
    from tests.support import write_minimal_docs_yaml

    app_root = tmp_path / "app"
    content = app_root / "content"
    team = app_root / "team"
    content.mkdir(parents=True)
    team.mkdir()
    (app_root / "docs.yaml").write_text(
        "mounts:\n  - {id: docs, label: Docs, content_root: content, default: true}\n"
        "  - {id: team, label: Team, content_root: team, url_prefix: /team, access: {teams: [staff]}}\n"
    )
    (content / "_index.md").write_text("---\ntitle: Home\n---\nWelcome.\n")
    (content / "public.md").write_text("---\ntitle: Public\n---\nPublic sample.\n")
    (team / "guide.md").write_text("---\ntitle: Sample team guide\n---\nTeam material.\n")
    config = app_root / "docs.yaml"
    write_minimal_docs_yaml(config)
    with config.open("a", encoding="utf-8") as stream:
        stream.write("inventories: inventories.yaml\n")
    (app_root / "inventories.yaml").write_text(
        "inventories:\n  - {id: docs, format: dcp-catalog}\n"
        "  - {id: team-only, format: dcp-catalog, mount: team}\n"
    )
    for visibility in ("private", "draft", "archived"):
        (content / f"sample-{visibility}-guide.md").write_text(
            f"---\ntitle: Sample {visibility} guide\nvisibility: {visibility}\n---\nSample {visibility} paragraph.\n"
        )
    return config


def test_public_reference_inventories_use_the_export_audience(tmp_path: Path) -> None:
    import asyncio

    from chirp.testing import TestClient

    from furatena.catalog.docs_app import DocsApp
    from furatena.catalog.freeze import FreezeCatalogOptions, freeze_catalog
    from furatena.catalog.inventories.sphinx import parse_objects_inv_bytes, write_objects_inv_bytes
    from furatena.catalog.runtime import ServeConfig, ServeMode
    from furatena.catalog.static_export import export_static_site

    config = _write_public_export_site(tmp_path)
    app_root = config.parent
    app = DocsApp.from_paths(
        config,
        repo_root=tmp_path,
        autodoc=False,
        serve=ServeConfig(ServeMode.AUTHOR, None, False, False),
    )
    store = app.catalog.inventory_store
    assert store is not None and store.lookup("doc", "sample-private-guide") is not None

    def titles(raw: bytes) -> set[str]:
        return {entry.display_name for entry in parse_objects_inv_bytes(raw)}

    async def check_routes() -> None:
        async with TestClient(app.create_app()) as client:
            for path in ("/objects.inv", "/inventories/docs/objects.inv"):
                response = await client.get(path)
                assert response.status == 200 and titles(response.body) == {"Home", "Public"}
            response = await client.get("/inventories/team-only/objects.inv")
            assert response.status == 200 and titles(response.body) == set()

    asyncio.run(check_routes())
    frozen = tmp_path / "frozen"
    freeze_catalog(FreezeCatalogOptions(config, app_root, tmp_path, frozen, autodoc=False))
    assert titles((frozen / "inventories/docs.inv").read_bytes()) == {"Home", "Public"}
    assert titles((frozen / "objects.inv").read_bytes()) == {"Home", "Public"}
    # Model an older frozen inventory whose local records predate audience-aware serialization.
    previous_inventory = write_objects_inv_bytes(tuple(store.entries.values()))
    (frozen / "inventories/docs.inv").write_bytes(previous_inventory)
    (frozen / "objects.inv").write_bytes(previous_inventory)
    public = tmp_path / "public"
    preview = DocsApp.from_paths(
        config,
        repo_root=tmp_path,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, frozen, True, False),
    )
    export_static_site(preview, StaticExportOptions(public, frozen_dir=frozen))
    for path in [public / "objects.inv", public / "inventories/docs/objects.inv"]:
        assert titles(path.read_bytes()) == {"Home", "Public"}
    assert titles((frozen / "inventories/team-only.inv").read_bytes()) == set()
    assert titles((public / "inventories/team-only/objects.inv").read_bytes()) == set()

    # Reuse a frozen tree after an inventory is retired, with all source pages unchanged.
    (app_root / "inventories.yaml").write_text(
        "inventories:\n  - {id: team-only, format: dcp-catalog, mount: team}\n"
    )
    freeze_catalog(FreezeCatalogOptions(config, app_root, tmp_path, frozen, autodoc=False))
    assert not (frozen / "inventories/docs.inv").exists()
    assert titles((frozen / "objects.inv").read_bytes()) == set()


def test_public_fragments_previews_and_pdf_use_the_export_audience(tmp_path: Path) -> None:
    import asyncio

    from chirp.testing import TestClient
    from pypdf import PdfReader

    from furatena.catalog.develop_exports import DEVELOP_EXPORTS
    from furatena.catalog.docs_app import DocsApp
    from furatena.catalog.pdf_export import PDFExportOptions, export_pdfs
    from furatena.catalog.runtime import ServeConfig, ServeMode

    config = _write_public_export_site(tmp_path)
    preview = DocsApp.from_paths(
        config,
        repo_root=tmp_path,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )
    hidden = (
        "Sample private guide",
        "Sample draft guide",
        "Sample archived guide",
        "Sample team guide",
    )

    async def check_fragments() -> None:
        headers = {"HX-Request": "true", "HX-Target": "page-content"}
        async with TestClient(preview.create_app()) as client:
            response = await client.get("/public/", headers=headers)
            assert response.status == 200 and "Public sample." in response.text
            assert "<!doctype" not in response.text.lower()
            for path in (
                "/sample-private-guide/",
                "/sample-draft-guide/",
                "/sample-archived-guide/",
                "/team/guide/",
            ):
                response = await client.get(path, headers=headers)
                assert response.status in (403, 404)
                assert all(title not in response.text for title in hidden)

            for item in DEVELOP_EXPORTS:
                response = await client.get(item.preview_href)
                assert response.status == 200 and item.label in response.text, item.id
                assert all(title not in response.text for title in hidden), item.id
            suggestions = await client.get("/errors/suggest?q=sample")
            assert suggestions.status == 200
            assert all(title not in suggestions.text for title in hidden)

    asyncio.run(check_fragments())
    author = DocsApp.from_paths(
        config,
        repo_root=tmp_path,
        autodoc=False,
        serve=ServeConfig(ServeMode.AUTHOR, None, False, False),
    )
    pdf = export_pdfs(
        author.catalog, config=author.config, options=PDFExportOptions(tmp_path / "pdf")
    )
    reader = PdfReader(pdf.paths[0])
    text = "\n".join(page.extract_text() for page in reader.pages)
    assert "Public sample." in text
    assert all(title not in text for title in hidden)


def test_public_mcp_resources_filter_access(tmp_path: Path) -> None:
    registry = _write_permission_output_fixture(tmp_path)
    server = FuraMCPServer(SimpleNamespace(catalog=registry, embedding_index=None))

    resources = server.list_resources()
    resource_names = {resource["name"] for resource in resources}
    assert "Public" in resource_names
    assert "Private" not in resource_names
    assert "Team Runbook" not in resource_names

    nodes_payload = server.read_resource("fura://catalog/nodes")
    assert '"Public"' in nodes_payload["text"]
    assert '"Private"' not in nodes_payload["text"]
    assert '"Team Runbook"' not in nodes_payload["text"]


def test_batch_permissions_match_individual_decisions(tmp_path: Path) -> None:
    registry = _write_permission_output_fixture(tmp_path)
    service = AccessEvaluationService()
    nodes = list(registry.nodes) * 2
    for actor in (
        AccessSubject.anonymous(),
        AccessSubject.from_values(roles=["reader"]),
        AccessSubject.from_values(roles=["reader"], teams=["platform"]),
        AccessSubject.from_values(roles=["admin"]),
    ):
        for permission in AccessPermission:
            expected = [
                node
                for node in nodes
                if service.node_decision(registry, node, actor, permission=permission).allowed
            ]
            assert (
                service.filter_nodes(registry, nodes, subject=actor, permission=permission)
                == expected
            )
