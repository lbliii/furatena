"""Tenant, role, and team isolation across browser, export, and MCP."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from chirp.errors import NotFound
from chirp.testing import TestClient

from furatena.catalog.access import AccessPolicy, AccessRole, AccessSubject
from furatena.catalog.docs_app import DocsApp
from furatena.catalog.exceptions import AccessPolicyError
from furatena.catalog.export import catalog_graph, search_json
from furatena.catalog.gateway_identity import GatewayIdentityError, map_gateway_claims
from furatena.catalog.mcp import FuraMCPServer, MCPAccessPolicy
from furatena.catalog.models import DocNode
from furatena.catalog.runtime import ServeConfig, ServeMode
from furatena.catalog.semantic import semantic_index_json
from furatena.cli.main import main

_TEAM_CANARY = "alpha-orchid-team-canary"
_PROTECTED_CANARY = "cobalt-gate-protected-canary"
_ADMIN_CANARY = "velvet-cipher-admin-canary"


@pytest.mark.parametrize("parse", [AccessPolicy.from_mount_dict, AccessPolicy.from_page_meta])
@pytest.mark.parametrize(
    ("raw", "field"),
    [
        ([], "source mapping"),
        ({"access": None}, "access"),
        ({"access": []}, "access"),
        ({"access": "reader"}, "access"),
        ({"access": {"rolse": ["reader"]}}, "rolse"),
        ({"access": {"visibility": []}}, "visibility"),
        ({"access": {"visibility": ""}}, "visibility"),
        ({"access": {"roles": None}}, "roles"),
        ({"access": {"roles": "administrator"}}, "roles"),
        ({"access": {"roles": ["reader", "mistyped"]}}, "roles"),
        ({"access": {"roles": [1]}}, "roles"),
        ({"access": {"roles": "reader,"}}, "roles"),
        ({"access": {"teams": {"alpha": True}}}, "teams"),
        ({"access": {"teams": ["alpha", " "]}}, "teams"),
        ({"access": {"admin_only": "sometimes"}}, "admin_only"),
        ({"admin_only": []}, "admin_only"),
    ],
)
def test_malformed_declared_access_requires_an_actionable_correction(parse, raw, field):
    with pytest.raises(AccessPolicyError, match=field):
        parse(raw)


@pytest.mark.parametrize("parse", [AccessPolicy.from_mount_dict, AccessPolicy.from_page_meta])
def test_valid_policy_defaults_roles_and_teams_are_preserved(parse):
    assert (
        parse({})
        == parse({"access": {"roles": [], "teams": [], "admin_only": False}})
        == AccessPolicy()
    )
    policy = parse(
        {"visibility": "private", "access": {"roles": "Reader, ADMIN", "teams": ["Staff"]}}
    )
    assert policy == AccessPolicy(
        "private", frozenset({AccessRole.READER, AccessRole.ADMIN}), frozenset({"staff"})
    )
    assert parse({"access": {"admin_only": "yes"}}).admin_only
    assert parse({"access": {"admin_only": "0"}}) == AccessPolicy()
    assert parse({"visibility": "protected"}).visibility == "protected"


def test_unknown_incoming_subject_roles_continue_to_be_ignored():
    assert AccessSubject.from_values(roles=["reader", "external-role"]).roles == {AccessRole.READER}
    assert AccessSubject.from_values(roles=["external-role"]).roles == {AccessRole.ANONYMOUS}


@pytest.fixture()
def isolated_app(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    app_root = tmp_path / "docs-site"
    main(["init", str(app_root), "--name", "Isolation Docs"])
    capsys.readouterr()
    docs = app_root / "content" / "docs"
    (docs / "public.md").write_text(
        "---\ntitle: Public guide\n---\n\nPublic content.\n",
        encoding="utf-8",
    )
    (docs / "team-alpha.md").write_text(
        "---\n"
        "title: Team Alpha runbook\n"
        "visibility: private\n"
        "access:\n"
        "  teams: [alpha]\n"
        "---\n\n"
        f"{_TEAM_CANARY}\n",
        encoding="utf-8",
    )
    (docs / "protected-alpha.md").write_text(
        "---\n"
        "title: Protected Alpha handbook\n"
        "visibility: internal\n"
        "access:\n"
        "  teams: [alpha]\n"
        "---\n\n"
        f"{_PROTECTED_CANARY}\n",
        encoding="utf-8",
    )
    (docs / "admin.md").write_text(
        "---\n"
        "title: Admin runbook\n"
        "visibility: private\n"
        "access:\n"
        "  roles: [admin]\n"
        "---\n\n"
        f"{_ADMIN_CANARY}\n",
        encoding="utf-8",
    )
    return app_root


def _subject(role: str, *, team: str | None = None) -> AccessSubject:
    return AccessSubject.from_values(
        actor=f"{role}-{team or 'none'}",
        roles=[role],
        teams=[team] if team else [],
    )


def _docs(app_root: Path, subject: AccessSubject) -> DocsApp:
    return DocsApp.from_paths(
        app_root / "docs.yaml",
        repo_root=app_root,
        autodoc=False,
        serve=ServeConfig(ServeMode.AUTHOR, None, False, False),
        author_subject=subject,
    )


async def _fetch_browser_surfaces(
    client: TestClient,
    *,
    fetch_direct: bool,
) -> tuple[int | None, str, str]:
    direct = await client.get("/docs/team-alpha/") if fetch_direct else None
    graph = await client.get("/catalog.json?include_private=1")
    search = await client.get("/search.json?q=canary&include_private=1&roles=admin&teams=alpha")
    return direct.status if direct is not None else None, graph.text, search.text


def _surface_texts(docs: DocsApp, subject: AccessSubject) -> dict[str, str]:
    graph = json.dumps(catalog_graph(docs.catalog, subject=subject), sort_keys=True)
    search = json.dumps(search_json(docs.catalog, subject=subject), sort_keys=True)
    semantic = json.dumps(
        semantic_index_json(docs.catalog, docs.embedding_index, subject=subject),
        sort_keys=True,
    )
    policy = MCPAccessPolicy(
        actor=subject.actor,
        tenant="default",
        site="default",
        allow_private=True,
        roles=subject.roles,
        teams=subject.teams,
    )
    server = FuraMCPServer(docs, include_private=True, policy=policy)
    mcp_graph = server.read_resource("fura://catalog/graph")["text"]
    mcp_search = json.dumps(
        server.call_tool("semantic_search", {"query": "canary"})["structuredContent"],
        sort_keys=True,
    )
    return {
        "catalog": graph,
        "search": search,
        "semantic": semantic,
        "mcp_graph": mcp_graph,
        "mcp_search": mcp_search,
    }


def test_search_snapshot_uses_request_subject_without_registry_private_bypass(
    isolated_app: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from furatena.catalog.search_experience import build_search_catalog_snapshot

    alpha = _subject("reader", team="alpha")
    docs = _docs(isolated_app, _subject("admin"))
    observed: list[tuple[AccessSubject | None, bool]] = []

    def remote_counts(
        *, subject: AccessSubject | None = None, include_private: bool = False
    ) -> dict[str, int]:
        observed.append((subject, include_private))
        return {"remote-protected": 1} if subject == alpha and not include_private else {}

    monkeypatch.setattr(docs.catalog, "_remote_search_mount_counts", remote_counts)
    assert docs.catalog.include_private is True

    authorized = build_search_catalog_snapshot(
        docs.catalog,
        subject=alpha,
        include_private=False,
    )
    authorized_titles = {node.title for node in authorized.nodes}

    assert "Protected Alpha handbook" in authorized_titles
    assert "Team Alpha runbook" in authorized_titles
    assert "Admin runbook" not in authorized_titles
    assert authorized.remote_mount_counts == {"remote-protected": 1}
    assert observed == [(alpha, False)]

    anonymous = build_search_catalog_snapshot(
        docs.catalog,
        subject=AccessSubject.anonymous(),
        include_private=False,
    )
    anonymous_titles = {node.title for node in anonymous.nodes}

    assert "Protected Alpha handbook" not in anonymous_titles
    assert "Team Alpha runbook" not in anonymous_titles
    assert "Admin runbook" not in anonymous_titles
    assert anonymous.remote_mount_counts == {}


def test_role_and_team_canaries_are_isolated_across_export_and_mcp(
    isolated_app: Path,
) -> None:
    alpha = _subject("reader", team="alpha")
    beta = _subject("reader", team="beta")
    admin = _subject("admin")
    anonymous = AccessSubject.anonymous()
    docs = _docs(isolated_app, admin)

    alpha_outputs = _surface_texts(docs, alpha)
    beta_outputs = _surface_texts(docs, beta)
    admin_outputs = _surface_texts(docs, admin)
    anonymous_outputs = _surface_texts(docs, anonymous)

    for payload in alpha_outputs.values():
        assert _TEAM_CANARY in payload
        assert _ADMIN_CANARY not in payload
    for payload in beta_outputs.values():
        assert _TEAM_CANARY not in payload
        assert _ADMIN_CANARY not in payload
    for payload in anonymous_outputs.values():
        assert _TEAM_CANARY not in payload
        assert _ADMIN_CANARY not in payload
    for payload in admin_outputs.values():
        assert _TEAM_CANARY in payload
        assert _ADMIN_CANARY in payload


def test_browser_direct_and_json_routes_use_signed_session_subject(
    isolated_app: Path,
) -> None:
    cases = (
        (_subject("reader", team="alpha"), 200, True, False),
        (_subject("reader", team="beta"), None, False, False),
        (_subject("admin"), 200, True, True),
        (AccessSubject.anonymous(), None, False, False),
    )

    for subject, direct_status, has_team, has_admin in cases:
        client = TestClient(_docs(isolated_app, subject).create_app())
        status, graph_text, search_text = asyncio.run(
            _fetch_browser_surfaces(client, fetch_direct=direct_status == 200)
        )
        combined = f"{graph_text}\n{search_text}"
        assert status == direct_status
        assert (_TEAM_CANARY in combined) is has_team
        assert (_ADMIN_CANARY in combined) is has_admin


def test_browser_direct_page_fails_closed_before_rendering(
    isolated_app: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    docs = _docs(isolated_app, _subject("reader", team="beta"))
    monkeypatch.setattr("furatena.catalog.docs_app.get_session", lambda: {})

    with pytest.raises(NotFound, match="Page not found"):
        docs._render_catalog_page(SimpleNamespace(path="/docs/team-alpha/"))


def test_spoofed_mcp_arguments_do_not_escalate_policy_subject(
    isolated_app: Path,
) -> None:
    beta = _subject("reader", team="beta")
    docs = _docs(isolated_app, beta)
    server = FuraMCPServer(
        docs,
        include_private=True,
        policy=MCPAccessPolicy(
            actor=beta.actor,
            allow_private=True,
            roles=beta.roles,
            teams=beta.teams,
        ),
    )
    result = server.call_tool(
        "semantic_search",
        {
            "query": "canary",
            "roles": ["admin"],
            "teams": ["alpha"],
            "tenant": "other",
        },
    )
    payload = json.dumps(result["structuredContent"], sort_keys=True)
    assert _TEAM_CANARY not in payload
    assert _ADMIN_CANARY not in payload


def test_cross_tenant_or_missing_gateway_context_fails_before_surface_access() -> None:
    claims = {
        "sub": "reader",
        "roles": ["reader"],
        "teams": ["alpha"],
        "tenant": "other",
        "workspace": "platform",
        "site": "docs",
    }
    with pytest.raises(GatewayIdentityError) as cross_tenant:
        map_gateway_claims(
            claims,
            trusted_transport=True,
            expected_identity={
                "tenant": "acme",
                "workspace": "platform",
                "site": "docs",
            },
        )
    assert cross_tenant.value.code == "identity_conflict"

    with pytest.raises(GatewayIdentityError) as unavailable:
        map_gateway_claims(claims, trusted_transport=False)
    assert unavailable.value.code == "untrusted_transport"


@pytest.mark.parametrize(("team", "expected"), [("alpha", 200), ("beta", 404)])
async def test_backlinks_fragment_respects_page_access(
    isolated_app: Path, team: str, expected: int
) -> None:
    client = TestClient(_docs(isolated_app, _subject("reader", team=team)).create_app())
    response = await client.get("/_backlinks/en/docs/team-alpha/index.html")
    assert response.status == expected
    assert ("Team Alpha runbook" in response.text) is (expected == 200)


async def test_author_navigation_keeps_team_titles_out_of_other_sessions(
    isolated_app: Path,
) -> None:
    with (isolated_app / "content/docs/team-alpha.md").open("a") as page:
        page.write("\n[Public guide](/docs/public/)\n")
    for team in ("beta", "alpha"):
        async with TestClient(
            _docs(isolated_app, _subject("reader", team=team)).create_app()
        ) as client:
            for path in (
                "/docs/public/",
                "/docs/",
                "/_nav/en/sidebar.html",
                "/search",
                "/_backlinks/en/docs/public/index.html",
            ):
                response = await client.get(path)
                assert response.status == 200
                assert ("Team Alpha runbook" in response.text) is (team == "alpha"), path
                assert "Admin runbook" not in response.text
                if team == "beta":
                    assert "/docs/team-alpha/" not in response.text
                    assert "Protected Alpha handbook" not in response.text
            missing = await client.get("/does-not-exist/")
            assert missing.status == 404
            assert "Team Alpha runbook" not in missing.text
            assert "/docs/team-alpha/" not in missing.text


@pytest.mark.parametrize("path", ["/search", "/search/suggest"])
async def test_question_passages_obey_the_browser_subject(isolated_app: Path, path: str) -> None:
    for subject, allowed in (
        (_subject("reader", team="alpha"), True),
        (_subject("reader", team="beta"), False),
        (_subject("admin"), True),
    ):
        client = TestClient(_docs(isolated_app, subject).create_app())
        question = path + "?q=What+is+the+alpha+orchid+runbook%3F"
        public = await client.get(question)
        assert _TEAM_CANARY not in public.text
        result = await client.get(question + "&include_private=1&roles=admin&teams=alpha")
        assert result.status == 200
        if allowed:
            passage = result.text.split('class="search-answer__passage">', 1)[1].split(
                "</span>", 1
            )[0]
            assert _TEAM_CANARY in passage
        else:
            assert _TEAM_CANARY not in result.text
            assert 'class="search-answer-gap"' in result.text


def test_public_policy_reuse_rechecks_each_declaration_and_subject() -> None:
    from furatena.catalog.access import ACCESS_EVALUATOR, AccessPermission

    meta: dict[str, object] = {"title": "Search"}
    default = AccessPolicy.from_page_meta(meta)
    assert default is AccessPolicy.from_page_meta({"lang": "fr"})
    for change in (
        {"visibility": "private"},
        {"admin_only": True},
        {"draft": True},
        {"archived_at": "2026-12-30"},
        {"access": {"teams": ["alpha"]}},
    ):
        # Metadata can change in place between author requests.
        meta.update(change)
        assert AccessPolicy.from_page_meta(meta) == AccessPolicy.from_mapping(meta)
        assert AccessPolicy.from_page_meta(meta) != default
        meta.clear()
    node = SimpleNamespace(mount="docs", meta=meta)
    catalog = SimpleNamespace(
        node_access_policy=lambda page: AccessPolicy.from_page_meta(page.meta),
        mount_access_policy=lambda mount: AccessPolicy(),
    )

    def visible() -> list:
        return ACCESS_EVALUATOR.filter_nodes(catalog, [node], permission=AccessPermission.SEARCH)

    assert visible() == [node]
    assert not ACCESS_EVALUATOR.filter_nodes(
        catalog, [node], permission=AccessPermission.ADMINISTER
    )
    meta["access"] = {"admin_only": True}
    assert not visible()
    meta.clear()
    assert visible() == [node]
    catalog.mount_access_policy = lambda mount: AccessPolicy(admin_only=True)
    assert not visible()


def _page(meta: dict[str, object]) -> DocNode:
    return DocNode(
        url="/docs/search/",
        slug="docs/search",
        title="Search",
        description="",
        layout="doc",
        weight=1,
        section="docs",
        tags=frozenset(),
        body_md="Search",
        body_html="",
        toc=(),
        source_path="docs/search.md",
        meta=meta,
        body_text="Search",
    )


def test_frozen_page_metadata_reuses_the_default_search_policy() -> None:
    from furatena.catalog.access import ACCESS_EVALUATOR, AccessPermission

    public = _page({"title": "Search"})
    private = _page({"title": "Secret", "visibility": "private"})
    default = AccessPolicy.from_page_meta({"lang": "fr"})

    assert AccessPolicy.from_page_meta(public.meta) is default
    assert AccessPolicy.from_page_meta(private.meta) == AccessPolicy.from_mapping(private.meta)
    assert AccessPolicy.from_page_meta(private.meta) != default

    class CustomMeta(dict):
        pass

    custom = CustomMeta({"title": "Search"})
    assert AccessPolicy.from_page_meta(custom) == AccessPolicy()
    assert AccessPolicy.from_page_meta(custom) is not default

    catalog = SimpleNamespace(
        node_access_policy=lambda page: AccessPolicy.from_page_meta(page.meta),
        mount_access_policy=lambda mount: AccessPolicy(),
    )
    visible = ACCESS_EVALUATOR.filter_nodes(
        catalog, [public, private], permission=AccessPermission.SEARCH
    )
    assert visible == [public]
