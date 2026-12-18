"""Exercise opt-in brand governance and private writing standards at their real boundaries."""

from __future__ import annotations

import asyncio
import base64
import json
import re
from dataclasses import replace
from pathlib import Path

import pytest
import yaml
from chirp.testing import TestClient
from milo.testing import MCPClient
from pypdf import PdfReader

from furatena.catalog.access import AccessRole, AccessSubject
from furatena.catalog.brand import initial_brand, resolve_rules, validate_asset
from furatena.catalog.config import default_site_navigation, load_docs_config
from furatena.catalog.docs_app import DocsApp
from furatena.catalog.freeze import FreezeCatalogOptions, freeze_catalog
from furatena.catalog.mcp import FuraMCPServer, MCPAccessPolicy, MCPError, build_milo_cli
from furatena.catalog.pdf_export import PDFExportOptions, export_pdfs
from furatena.catalog.runtime import ServeConfig, ServeMode
from furatena.catalog.settings_store import parse_settings, settings_path
from furatena.catalog.site_settings import operate
from furatena.catalog.standards import INDEX, starter_library
from furatena.catalog.static_export import StaticExportOptions, export_static_site
from tests.support import write_inline_mounts, write_minimal_docs_yaml

URL = "/docs/_author/settings"
RESOURCE = "fura://standards/sites/atlas/how-to"
PRIVATE = "Internal-only-verdant-reference"
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><circle cx="5" cy="5" r="5" fill="#126744"/></svg>'


def make_site(tmp_path: Path, layout="docs"):
    root = tmp_path / "app"
    content = root / "content"
    content.mkdir(parents=True)
    (content / "_index.md").write_text("---\ntitle: Home\nlayout: home\n---\n# Welcome\n")
    (content / "doc.md").write_text("---\ntitle: Guide\nlayout: doc\n---\n# Getting started\n")
    write_minimal_docs_yaml(root / "docs.yaml")
    write_inline_mounts(root / "docs.yaml", content)
    with (root / "docs.yaml").open("a") as f:
        f.write(
            f"\nidentity: {{tenant: org, workspace: field, site: atlas}}\nbrand: brand/brand.yaml\nstandards: .standards/library.yaml\npresentation: {{layout: {layout}}}\n"
        )
    (root / "brand/assets").mkdir(parents=True)
    (root / "brand/assets/icon.svg").write_bytes(SVG)
    (root / "brand/assets/unrelated.txt").write_text(PRIVATE)
    brand = initial_brand("Canopy")
    brand["identity"]["logo"] = "assets/icon.svg"
    (root / "brand/brand.yaml").write_text(yaml.safe_dump(brand))
    library = starter_library()
    library["entries"]["voice"] = {
        "title": "Field terms",
        "kind": "reference",
        "markdown": PRIVATE,
        "team": "field",
        "article_type": "how-to",
        "revision": 1,
    }
    (root / ".standards").mkdir()
    (root / ".standards/library.yaml").write_text(yaml.safe_dump(library))
    return load_docs_config(root / "docs.yaml")


def policy():
    return {
        "rules": {
            "accent": {"allow": ["Forest", "Cobalt"], "value": "Forest"},
            "headings": {"value": "Georgia"},
        },
        "teams": {"field": {}, "trust": {"lock": ["accent"]}},
        "sites": {
            "atlas": {"team": "field", "overrides": {"accent": "Cobalt"}},
            "contract": {"team": "trust"},
        },
    }


def app(config, user=None, mode=ServeMode.AUTHOR, frozen=None):
    return DocsApp(
        config,
        repo_root=config.root.parent,
        autodoc=False,
        author_subject=user,
        serve=ServeConfig(mode, frozen, False, False),
    )


def subject(role="admin", actor="manager", team="field"):
    return AccessSubject.from_values(actor=actor, roles=[role], teams=[team])


def payload(response):
    return json.loads(response.text.split("<script", 1)[0])


async def test_settings_requires_session_and_confirms_a_bound_proposal(tmp_path):
    config = make_site(tmp_path)
    client = TestClient(app(config).create_app())
    page = await client.get(URL)
    assert page.status == 200
    token = re.search(r'name="csrf-token" content="([^"]+)"', page.text).group(1)
    headers = {
        "cookie": dict((k.lower(), v) for k, v in page.headers)["set-cookie"].split(";", 1)[0],
        "X-CSRF-Token": token,
    }
    assert (await client.post(URL, json={"action": "read"})).status == 403

    async def post(action, **kw):
        return await client.post(
            URL, headers=headers, json={"action": action, "kind": "standards", **kw}
        )

    approved = payload(await post("read"))["standards"]
    updated = approved["data"]
    updated["entries"]["voice"]["markdown"] = "New private style"
    rev = approved["revision"]
    proposal = await post("propose", revision=rev, data=updated)
    assert proposal.status == 200, proposal.text
    change = {"id": payload(proposal)["id"], "revision": rev}
    assert (await post("approve", **change)).status == 422
    assert PRIVATE in config.standards_path.read_text()
    review = payload(await post("review", **change))
    assert review["data"]["entries"]["voice"]["revision"] == 2
    assert (await post("approve", confirmed=True, **change)).status == 200
    assert (await post("approve", confirmed=True, **change)).status == 422
    assert "New private style" in config.standards_path.read_text()
    assert (
        payload(await post("history", restore=rev))["data"]["entries"]["voice"]["markdown"]
        == PRIVATE
    )
    assert (await TestClient(app(config, subject("anonymous")).create_app()).get(URL)).status == 403


def test_role_scoped_changes_and_concurrency(tmp_path):
    config = replace(make_site(tmp_path), settings_review=True)
    data = initial_brand("Canopy")
    data["governance"] = policy()
    config.brand_path.write_text(yaml.safe_dump(data))

    def call(user, action, **params):
        return operate(config, user, dict(kind="brand", action=action, **params), managed=False)

    admin = subject()
    author = subject("contributor", "writer")
    editor = subject("publisher", "lead")
    user_view = payload(call(author, "read"))["brand"]
    assert "data" not in user_view
    rev = user_view["revision"]

    def propose(user, **patch):
        return call(user, "propose", data=patch, revision=rev)

    assert propose(subject("contributor", team="trust"), overrides={}).status == 403
    assert propose(author, team_settings={"lock": ["accent"]}).status == 403
    assert propose(author, identity={"name": "Other"}).status == 422
    assert propose(author, overrides={"headings": "Arial"}).status == 422
    assert propose(editor, team_settings={"lock": ["accent"]}).status == 422
    team = propose(editor, team_settings={"lock": ["accent"]}, overrides={})
    assert team.status == 200, team.text
    other = propose(author, overrides={"accent": "Forest"})
    assert other.status == 200
    assert (
        call(author, "approve", revision=rev, id=payload(other)["id"], confirmed=True).status == 403
    )
    assert (
        call(admin, "approve", revision=rev, id=payload(team)["id"], confirmed=True).status == 200
    )
    assert (
        call(admin, "approve", revision=rev, id=payload(other)["id"], confirmed=True).status == 422
    )
    assert (
        resolve_rules(parse_settings(config.brand_path.read_text()), "atlas", "field")["atlas"][
            "accent"
        ]["locked_by"]
        == "field"
    )
    rev = payload(call(admin, "read"))["brand"]["revision"]
    pending = propose(admin, **data)
    assert (
        call(admin, "approve", revision=rev, id=payload(pending)["id"], confirmed=True).status
        == 403
    )


def test_mcp_private_standards_native_and_milo(tmp_path):
    config = make_site(tmp_path)
    docs = app(config)
    policy = MCPAccessPolicy(
        allow_private=False,
        allow_standards=True,
        teams=frozenset({"field"}),
        roles=frozenset({AccessRole.READER}),
    )

    def server(**kw):
        return FuraMCPServer(docs, include_private=True, policy=replace(policy, **kw))

    trusted = server()
    assert INDEX in [item["uri"] for item in trusted.list_resources()]
    resolved = json.loads(trusted.read_resource(RESOURCE)["text"])
    assert not trusted.include_private
    reference = resolved["references"][0]["uri"]
    assert json.loads(trusted.read_resource(reference)["text"])["reference"]["markdown"] == PRIVATE
    assert PRIVATE not in resolved["starter"]
    assert not json.loads(trusted.read_resource(RESOURCE.replace("how-to", "api"))["text"])[
        "references"
    ]
    client = MCPClient(build_milo_cli(trusted))
    assert json.loads(client.read_resource(RESOURCE)["contents"][0]["text"]) == resolved
    for denied in (
        FuraMCPServer(docs),
        server(roles=frozenset()),
        server(allow_standards=False, allow_private=True),
        server(site="other"),
        server(tenant="other"),
        server(transport="remote"),
        server(roles=frozenset({AccessRole.ANONYMOUS})),
    ):
        assert not any(r["uri"].startswith("fura://standards/") for r in denied.list_resources())
        with pytest.raises(MCPError):
            denied.read_resource(RESOURCE)
    with pytest.raises(MCPError):
        server(teams=frozenset({"trust"})).read_resource(reference)
    assert "voice" not in server(teams=frozenset({"trust"})).read_resource(INDEX)["text"]
    assert PRIVATE in client.read_resource(reference)["contents"][0]["text"]
    config.standards_path.write_text(yaml.safe_dump(starter_library()))
    with pytest.raises(MCPError):
        trusted.read_resource(reference)
    assert not json.loads(trusted.read_resource(RESOURCE)["text"])["references"]
    assert PRIVATE not in client.read_resource(RESOURCE)["contents"][0]["text"]


@pytest.mark.parametrize("layout", ["docs", "vanilla"])
async def test_brand_delivery_and_standards_isolation(tmp_path, layout):
    config = make_site(tmp_path, layout)
    if layout == "docs":
        path = config.root / "docs.yaml"
        raw = yaml.safe_load(path.read_text())
        raw["presentation"].update(skin="vanilla", trusted_capabilities=["scripts"])
        path.write_text(yaml.safe_dump(raw))
        config = load_docs_config(path)
    docs = app(config)
    client = TestClient(docs.create_app())
    page = await client.get("/")
    assert page.status == 200 and "Canopy" in page.text
    assert config.brand.favicon in page.text
    assert "/docs-theme/kit/brand.css" in page.text
    css = await client.get("/docs-theme/kit/brand.css")
    assert "#14634B" in css.text and "#87DCB4" in css.text
    assert (await client.get(config.brand.logo)).status == 200
    assert (await client.get("/favicon.ico")).status == 200
    frozen = tmp_path / "frozen"
    freeze_catalog(
        FreezeCatalogOptions(
            config.root / "docs.yaml", config.root, tmp_path, frozen, workers=1, autodoc=False
        )
    )
    config.brand_path.write_text(yaml.safe_dump(initial_brand("New draft")))
    changed = load_docs_config(config.root / "docs.yaml")
    reader = app(changed, mode=ServeMode.PREVIEW, frozen=frozen)
    assert reader.config.site == config.site
    assert reader.config.brand.logo == config.brand.logo
    live = TestClient(reader.create_app())
    assert (await live.get(URL)).status in (404, 405)
    assert "/docs-theme/kit/brand.css" in (await live.get("/doc/")).text
    assert not any(
        r["uri"] == INDEX for r in FuraMCPServer(reader, include_private=True).list_resources()
    )
    output = tmp_path / "public"
    await asyncio.to_thread(
        export_static_site, reader, StaticExportOptions(output_dir=output, base_path="/manual")
    )
    assert (
        "/manual/docs-theme/kit/brand.css"
        in (output / "tenants/org/workspaces/field/sites/atlas/doc/index.html").read_text()
    )
    if layout == "docs":
        guide = (output / "tenants/org/workspaces/field/sites/atlas/doc/index.html").read_text()
        assert 'class="fura-navbar__brand"' in guide
        assert '<span class="brand-mark" aria-hidden="true"></span>' in guide
        assert '<span class="brand-word">Canopy</span>' in guide
    assert (output / "docs-theme/kit/brand.css").is_file()
    pdf = export_pdfs(reader.catalog, config=config, options=PDFExportOptions(output_dir=output))
    assert "Canopy" in PdfReader(str(pdf.paths[0])).metadata.title
    for folder in (output, frozen):
        for f in folder.rglob("*"):
            if f.is_file():
                assert PRIVATE.encode() not in f.read_bytes(), f


def test_brand_name_resolves_before_navigation_and_home_defaults(tmp_path):
    config = make_site(tmp_path)
    assert config.site.navigation == default_site_navigation("Canopy")
    assert config.site.description == "Canopy"
    assert "Canopy" in config.site.home.visual.aria_label

    source = config.root / "docs.yaml"
    with source.open("a") as stream:
        stream.write(
            "site:\n  name: Former name\n  description: Read the guide\n"
            "  navigation:\n    documentation:\n      overview: {title: Field trips}\n"
        )
    configured = load_docs_config(source).site
    assert configured.name == "Canopy"
    assert configured.description == "Read the guide"
    assert configured.navigation.documentation.overview_title == "Field trips"


def test_asset_boundary_and_yaml(tmp_path):
    config = make_site(tmp_path)
    for content in [
        b'<svg xmlns="http://www.w3.org/2000/svg"><script/></svg>',
        SVG.replace(b"<circle", b'<circle onclick="bad()"'),
        SVG.replace(b"#126744", b"url(http://invalid)"),
    ]:
        with pytest.raises(ValueError):
            validate_asset("test.svg", content, font=False)
    with pytest.raises(ValueError):
        settings_path(tmp_path, "../other.yaml", "brand")
    for raw in ("version: 1\nversion: 1", "version: true", "version: 1\na: &ref {}\nb: *ref"):
        with pytest.raises(ValueError):
            parse_settings(raw)
    result = operate(
        config,
        subject(),
        {
            "kind": "brand",
            "action": "upload",
            "bytes": base64.b64encode(SVG).decode(),
            "name": "../../evil.svg",
        },
        managed=False,
    )
    path = payload(result)["path"]
    assert path.startswith("assets/") and ".." not in path
    assert (config.brand_path.parent / path).read_bytes() == SVG


def test_kit_download_and_asset_review_binding(tmp_path):
    from io import BytesIO
    from zipfile import ZipFile

    config = make_site(tmp_path)

    def call(action, **params):
        return operate(
            config, subject(), {"kind": "brand", "action": action, **params}, managed=False
        )

    kit = payload(call("read"))["brand"]
    args = {"data": kit["data"], "revision": kit["revision"]}
    archive = payload(call("download", **args))["archive"]
    assert archive == payload(call("download", **args))["archive"]
    with ZipFile(BytesIO(base64.b64decode(archive))) as files:
        assert set(files.namelist()) == {"brand/brand.yaml", "brand/assets/icon.svg"}
        assert files.read("brand/assets/icon.svg") == SVG
        assert parse_settings(files.read("brand/brand.yaml").decode()) == args["data"]
    proposal = payload(call("propose", **args))
    (config.brand_path.parent / "assets/icon.svg").write_bytes(SVG.replace(b"126744", b"000000"))
    assert (
        call("approve", revision=kit["revision"], id=proposal["id"], confirmed=True).status == 422
    )


def test_guidance_does_not_grant_library_or_source_access(tmp_path):
    config = make_site(tmp_path)
    for role in ["reader", "contributor", "publisher"]:
        user = subject(role, team="trust")
        result = operate(config, user, {"action": "read"}, managed=False)
        assert result.status == 200
        assert PRIVATE not in result.text
        assert "standards" not in payload(result)
        assert "brand" not in payload(result)
        assert (
            operate(config, user, {"action": "propose", "kind": "standards"}, managed=False).status
            == 403
        )
    assert (
        operate(config, subject(), {"action": "propose", "kind": "standards"}, managed=True).status
        == 403
    )


def test_without_woff2_browser_keeps_font_and_pdf_explains_embedding(tmp_path, monkeypatch):
    from importlib.resources import files

    from fontTools.ttLib import woff2

    from furatena.catalog import seo_theme

    config = make_site(tmp_path)
    src = Path(__file__).parents[1] / "app/theme/site/assets/fonts/inter-400.woff2"
    kit = initial_brand("Canopy")
    kit["fonts"] = {"headings": "Custom", "body": "Custom"}
    kit["font_files"] = {"Custom": "assets/reading.woff2"}
    (config.brand_path.parent / "assets/reading.woff2").write_bytes(src.read_bytes())
    config.brand_path.write_text(yaml.safe_dump(kit))
    config = load_docs_config(config.root / "docs.yaml")
    monkeypatch.setattr(woff2, "haveBrotli", False)
    # Simulate a fresh interpreter without reusing or populating the decoder cache.
    monkeypatch.setattr(seo_theme, "_web_font", seo_theme._web_font.__wrapped__)
    with pytest.warns(UserWarning, match=r"furatena\[woff2\]"):
        docs = app(config)
    card = docs.render_context.card_theme
    assert card.display == card.sans == files("reportlab").joinpath("fonts/VeraBd.ttf").read_bytes()
    out = tmp_path / "public"
    export_static_site(docs, StaticExportOptions(output_dir=out, site_url="https://example.org"))
    assert any(font.read_bytes() == src.read_bytes() for font in out.rglob("*.woff2"))
    pdf = tmp_path / "pdf"
    with pytest.raises(ValueError, match=r"cannot embed Custom.*furatena\[woff2\]"):
        export_pdfs(docs.catalog, config=config, options=PDFExportOptions(output_dir=pdf))
    assert not list(pdf.glob("*.pdf"))


def test_selected_woff2_faces_are_embedded_in_frozen_pdf(tmp_path):
    import shutil

    config = make_site(tmp_path)
    root = config.root
    assets = Path(__file__).parents[1] / "app/theme/site/assets/fonts"
    kit = initial_brand("Canopy")
    kit["fonts"] = {"headings": "Display", "body": "Reading"}
    kit["font_files"] = {"Display": "assets/outfit-700.woff2", "Reading": "assets/inter-400.woff2"}
    for rel in kit["font_files"].values():
        shutil.copyfile(assets / Path(rel).name, config.brand_path.parent / rel)
    config.brand_path.write_text(yaml.safe_dump(kit))
    (root / "content/doc.md").write_text(
        "---\ntitle: Field notes\nlayout: doc\n---\n# Getting started\n\nPlant **early** in spring.\n"
    )
    frozen = tmp_path / "frozen"
    freeze_catalog(
        FreezeCatalogOptions(root / "docs.yaml", root, tmp_path, frozen, workers=1, autodoc=False)
    )
    # The source now selects different faces. Published pages must still use the snapshot.
    config.brand_path.write_text(yaml.safe_dump(initial_brand("Later")))
    reader = app(load_docs_config(root / "docs.yaml"), mode=ServeMode.PREVIEW, frozen=frozen)
    for gray in (True, False):
        pdf = export_pdfs(
            reader.catalog,
            config=reader.config,
            options=PDFExportOptions(output_dir=tmp_path / "pdf", page="doc", grayscale=gray),
        )
        page = PdfReader(pdf.paths[0]).pages[0]
        runs = {}

        def collect(text, _cm, _tm, font, _size, runs=runs):
            if font and text.strip():
                runs[text.strip()] = font["/BaseFont"]

        text = page.extract_text(visitor_text=collect)
        assert "Plant early in spring" in text
        assert "Outfit" in runs["Canopy"]
        assert "Outfit" in runs["Field notes"]
        assert "Inter" in runs["Plant"]
        assert "Inter" in runs["early"]
        for ref in page["/Resources"]["/Font"].values():
            font = ref.get_object()
            if font["/BaseFont"] in runs.values():
                assert font["/FontDescriptor"]["/FontFile2"].get_data()
                assert "/ToUnicode" in font


def test_pdf_rejects_restricted_or_corrupt_font_before_writing(tmp_path):
    from io import BytesIO

    from fontTools.ttLib import TTFont

    config = make_site(tmp_path)
    docs = app(config)
    src = Path(__file__).parents[1] / "app/theme/site/assets/fonts/inter-400.woff2"
    output = tmp_path / "pdf"
    with TTFont(src) as face:
        face["OS/2"].fsType = 2
        buf = BytesIO()
        face.save(buf)
    for data in (buf.getvalue(), src.read_bytes()[:48] + bytes(src.stat().st_size - 48)):
        brand = replace(
            config.brand,
            body="Custom",
            fonts=(("Custom", "/docs-theme/kit/body.woff2"),),
            assets=(("body.woff2", data),),
        )
        with pytest.raises(ValueError, match=r"PDF export cannot .*Custom"):
            export_pdfs(
                docs.catalog,
                config=replace(config, brand=brand),
                options=PDFExportOptions(output_dir=output),
            )
        assert not list(output.glob("*.pdf"))


def test_remote_standards_tool_never_grants_private_catalog_or_uses_request_claims(tmp_path):
    config = make_site(tmp_path)
    docs = app(config)
    policy = MCPAccessPolicy(
        transport="remote",
        actor="editor",
        tenant="org",
        workspace="field",
        site="atlas",
        roles=frozenset({AccessRole.READER}),
        teams=frozenset({"field"}),
        allow_standards=True,
        standards_token="reader-key",
        privileged_tokens=frozenset({"author-key"}),
    )
    server = FuraMCPServer(docs, policy=policy)
    name = "read_documentation_standards"
    args = {"token": "reader-key", "uri": RESOURCE}
    assert name in [tool["name"] for tool in server.list_tools()]
    assert not server.include_private
    assert not any(r["uri"].startswith("fura://standards/") for r in server.list_resources())
    with pytest.raises(MCPError):
        server.read_resource(INDEX)
    for bad in (
        {},
        {"token": "author-key"},
        {**args, "role": "admin"},
        {**args, "team": "field"},
        {**args, "uri": "fura://catalog/nodes"},
    ):
        assert server.call_tool(name, bad)["isError"]
    result = server.call_tool(name, args)["structuredContent"]
    ref = result["references"][0]["uri"]
    client = MCPClient(build_milo_cli(server))
    assert PRIVATE in str(client.call(name, token="reader-key", uri=ref))
    limited = FuraMCPServer(docs, policy=replace(policy, sensitive_rate_limit_per_minute=1))
    assert not limited.call_tool(name, args)["isError"]
    with pytest.raises(MCPError, match="rate limit"):
        limited.call_tool(name, args)
    assert "reader-key" not in str(server.audit_log)
    assert PRIVATE not in str(server.audit_log) and ref not in str(server.audit_log)
    assert "reader-key" not in str(server.policy.to_dict())
    for changes in (
        {"tenant": "other"},
        {"workspace": "other"},
        {"site": "other"},
        {"actor": ""},
        {"allow_standards": False},
        {"roles": frozenset()},
        {"roles": frozenset({AccessRole.ANONYMOUS})},
        {"teams": frozenset({"other"})},
        {"standards_token": "author-key"},
    ):
        other = FuraMCPServer(docs, policy=replace(policy, **changes))
        assert other.call_tool(name, {**args, "uri": ref})["isError"]
    config.standards_path.write_text(yaml.safe_dump(starter_library()))
    assert PRIVATE not in str(client.call(name, token="reader-key", uri=ref))


async def test_remote_standards_http_per_request_isolation(tmp_path):
    import httpx
    from milo.jsonrpc import MCP_PROTOCOL_VERSION_META_KEY, MCP_VERSION

    from furatena.catalog.audit_store import InMemoryAuditStore
    from furatena.catalog.mcp_standards import standards_http_app

    config = make_site(tmp_path)
    claims = {**config.identity.to_meta(), "sub": "reader", "roles": ["reader"], "teams": ["field"]}
    identities = {
        "allowed": claims,
        "other": {**claims, "teams": ["trust"]},
        "wrong-site": {**claims, "site": "external"},
        "wrong-workspace": {**claims, "workspace": "external"},
        "anonymous": {**claims, "roles": ["anonymous"]},
        "wrong-tenant": {**claims, "tenant": "external"},
    }
    audit = InMemoryAuditStore()
    options = dict(
        verify_bearer=identities.get,
        protected_resource_metadata={
            "resource": "https://docs.example.org/mcp/standards",
            "authorization_servers": ["https://sso.example.org"],
        },
        audit_store=audit,
    )
    service = standards_http_app(app(config), **options)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=service), base_url="https://docs.example.org"
    ) as client:

        async def request(token, uri=None, method="resources/list"):
            headers = {
                "accept": "application/json, text/event-stream",
                "mcp-protocol-version": MCP_VERSION,
                "mcp-method": method,
                "x-team": "field",
            }
            params = {
                "_meta": {
                    MCP_PROTOCOL_VERSION_META_KEY: MCP_VERSION,
                    "io.modelcontextprotocol/clientCapabilities": {},
                    "io.modelcontextprotocol/clientInfo": {"name": "standards", "version": "1"},
                }
            }
            if token:
                headers["authorization"] = "Bearer " + token
            if uri:
                method = "resources/read"
                headers.update({"mcp-name": uri, "mcp-method": method})
                params["uri"] = uri
            return await client.post(
                "/mcp/standards",
                headers=headers,
                json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
            )

        for token in ("", "invalid", "wrong-tenant", "wrong-workspace", "wrong-site", "anonymous"):
            assert (await request(token)).status_code == 401
        tools = await request("allowed", method="tools/list")
        assert tools.status_code == 200, tools.text
        assert not tools.json()["result"]["tools"]
        ref = "fura://standards/sites/atlas/references/voice"
        for token in ("allowed", "other"):
            listed = await request(token)
            assert (ref in listed.text) == (token == "allowed")
            assert "fura://catalog/" not in listed.text
        responses = await asyncio.gather(*(request(t, ref) for t in ["allowed", "other"] * 3))
        for i, response in enumerate(responses):
            assert "no-store" in response.headers["cache-control"]
            assert (PRIVATE in response.text) == (i % 2 == 0)
        assert "error" in (await request("other", ref)).json()
        assert (await request("invalid", ref)).status_code == 401
        identities["other"] = {**claims, "roles": ["admin"], "teams": []}
        assert PRIVATE in (await request("other", ref)).text
        del identities["other"]
        assert (await request("other", ref)).status_code == 401
        config.standards_path.write_text(yaml.safe_dump(starter_library()))
        assert "error" in (await request("allowed", ref)).json()
        assert PRIVATE not in str(audit.query())
        assert "Bearer" not in str(audit.query())


def test_pdf_woff2_with_cubic_opentype_outlines():
    """Construct a tiny CFF font with a cubic curve to exercise the conversion."""
    from io import BytesIO

    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.t2CharStringPen import T2CharStringPen

    from furatena.catalog.pdf_fonts import _face

    font = FontBuilder(1000, isTTF=False)
    font.setupGlyphOrder([".notdef", "a", "space"])
    font.setupCharacterMap({97: "a", 32: "space"})
    font.setupHorizontalMetrics({n: (500, 0) for n in font.font.getGlyphOrder()})
    font.setupHorizontalHeader(ascent=800, descent=-200)
    font.setupNameTable(
        dict(familyName="Test", styleName="Regular", psName="Test-Regular", fullName="Test Regular")
    )
    font.setupOS2(sTypoAscender=800, sTypoDescender=-200, usWinAscent=800, usWinDescent=200)
    font.setupPost()
    outlines = {}
    for g in font.font.getGlyphOrder():
        p = T2CharStringPen(500, None)
        if g == "a":
            p.moveTo((40, 0))
            p.curveTo((20, 500), (400, 500), (420, 0))
            p.closePath()
        outlines[g] = p.getCharString()
    font.setupCFF("Test-Regular", {}, outlines, {})
    font.font.flavor = "woff2"
    out = BytesIO()
    font.save(out)
    face = _face("Test", out.getvalue(), 400)
    assert face.face.name.startswith(b"Test-Regular-")
    assert face.stringWidth("a", 10) == 5


def test_optional_button_fill_round_trip_and_validation(tmp_path):
    from furatena.catalog.brand import brand_from_data, public_kit

    kit = initial_brand("Canopy")

    def resolve():
        return brand_from_data(tmp_path / "brand.yaml", kit, site="atlas", team="field")

    assert "button" not in public_kit(resolve())["colors"]["light"]
    kit["colors"]["light"]["button"] = "#fFe31a"
    brand = resolve()
    assert brand.light.on_button == "#000000"
    assert brand.light.button_edge == brand.light.text
    assert brand.dark.button_edge == "transparent"
    assert public_kit(brand)["colors"]["light"]["button"] == "#FFE31A"
    assert (
        brand_from_data(tmp_path / "brand.yaml", public_kit(brand), site="atlas", team="field")
        == brand
    )
    for bad in ("red", "#12345678", "url(x)", "", False):
        kit["colors"]["light"]["button"] = bad
        with pytest.raises(ValueError, match=r"light\.button"):
            resolve()
    kit["colors"]["light"].update(accent="#FFE31A", button="#000000")
    with pytest.raises(ValueError, match=r"light\.accent"):
        resolve()


async def test_artwork_approval_cli_freeze_and_export(tmp_path, capsys):
    from furatena.cli.main import main
    from tests.support import write_artwork_pack

    root = make_site(tmp_path).root
    manifest = write_artwork_pack(root)
    config = load_docs_config(root / "docs.yaml")

    def call(action, **params):
        return operate(
            config, subject(), {"kind": "brand", "action": action, **params}, managed=False
        )

    state = payload(call("read"))["brand"]
    assert state["slots"]["studio.cover"]["width"] == 1200
    main(["--app-root", str(root), "theme", "inspect", "--json"])
    assert json.loads(capsys.readouterr().out)["data"]["artwork"] == state["slots"]
    main(["--app-root", str(root), "theme", "inspect"])
    assert "studio.cover (required, alt text required, 1200 x 600)" in capsys.readouterr().out
    kit = state["data"]
    revision = state["revision"]

    def submit():
        return call("propose", revision=revision, data=kit)

    assert "required artwork" in submit().text
    with pytest.raises(ValueError, match="required artwork"):
        app(config, mode=ServeMode.PREVIEW)
    file = root / "brand/assets/cover.svg"
    file.write_bytes(SVG.replace(b"126744", b"993377"))
    image = {"src": "assets/cover.svg", "alt": ""}
    kit["artwork"] = {"studio.cover": image}
    assert "alt text" in submit().text
    image["alt"] = "Garden & sky"
    for bad in ("studio.mark", "studio.poster", "unused.cover"):
        kit["artwork"][bad] = image.copy()
        assert submit().status == 422
        del kit["artwork"][bad]
    for bad in ("assets/../private.svg", "other.svg"):
        image["src"] = bad
        assert submit().status == 422
    image["src"] = "assets/cover.svg"

    def approve(proposal):
        return call("approve", revision=revision, id=proposal["id"], confirmed=True)

    proposal = payload(submit())
    original = manifest.read_text()
    manifest.write_text(original.replace("centered", "on the right"))
    assert approve(proposal).status == 422
    manifest.write_text(original)
    file.write_bytes(SVG)
    assert approve(proposal).status == 422
    assert approve(payload(submit())).status == 200
    config = load_docs_config(root / "docs.yaml")
    url = config.brand.images["studio.cover"].src
    client = TestClient(app(config).create_app())
    assert 'alt="Garden &amp; sky"' in (await client.get("/")).text
    assert (await client.get(url)).status == 200
    frozen = tmp_path / "frozen"
    freeze_catalog(
        FreezeCatalogOptions(root / "docs.yaml", root, tmp_path, frozen, workers=1, autodoc=False)
    )
    config.brand_path.write_text(yaml.safe_dump(initial_brand("New preview")))
    reader = app(load_docs_config(root / "docs.yaml"), mode=ServeMode.PREVIEW, frozen=frozen)
    assert reader.config.brand.images == config.brand.images
    output = tmp_path / "manual"
    await asyncio.to_thread(
        export_static_site, reader, StaticExportOptions(output_dir=output, base_path="/manual")
    )
    assert (output / url.lstrip("/")).read_bytes() == SVG
    assert any("/manual" + url in f.read_text() for f in output.rglob("index.html"))


@pytest.mark.parametrize("layout", ["docs", "vanilla"])
async def test_system_pages_keep_the_theme_and_public_recovery_links(tmp_path, layout):
    from io import BytesIO
    from zipfile import ZipFile

    from furatena.catalog.brand import SYSTEM_PAGES

    original = make_site(tmp_path, layout)
    root = original.root
    source = root / "docs.yaml"
    settings = yaml.safe_load(source.read_text())
    settings.update(brand=True, site={"name": "Orchard"})
    del settings["identity"]
    source.write_text(yaml.safe_dump(settings))
    approved = original.brand_path
    approved.rename(tmp_path / "previous.yaml")
    pages = {key: {"headline": "Orchard " + key} for key in SYSTEM_PAGES}
    pages["404"].update(
        src="assets/icon.svg", alt="Tree & fruit", action="Read guide", href="/doc/"
    )
    for key in ("403", "empty", "archived"):
        pages[key].update(action="Hidden action", href="/canary-sable-42/")
    starter = approved.with_name("starter.yaml")
    starter.write_text(yaml.safe_dump({"version": 1, "system_pages": pages}))
    for slug, fields in {
        "canary-sable-42": "visibility: private",
        "canary-flint-71": "draft: true",
        "canary-jade-38": "visibility: internal\naccess: {teams: [field]}",
        "canary-ember-19": "visibility: archived\narchived_at: 2026-07-01",
    }.items():
        (root / f"content/{slug}.md").write_text(
            f"---\ntitle: Canary {slug}\n{fields}\n---\n{PRIVATE}_{slug}\n[Public guide](/doc/)\n"
        )
    config = load_docs_config(source)
    assert config.brand is not None
    assert config.site.name == "Orchard" and config.brand.inherit_theme
    assert not approved.exists()

    def call(action, **params):
        return operate(
            config, subject(), {"kind": "brand", "action": action, **params}, managed=False
        )

    state = payload(call("read"))["brand"]
    assert state["data"]["system_pages"] == pages
    assert state["system_pages"] == SYSTEM_PAGES
    args = {"data": state["data"], "revision": state["revision"]}
    with ZipFile(BytesIO(base64.b64decode(payload(call("download", **args))["archive"]))) as files:
        assert set(files.namelist()) == {"brand/brand.yaml", "brand/assets/icon.svg"}
    proposal = payload(call("propose", **args))
    starter.write_text(starter.read_text() + "\n# changed\n")
    assert (
        call("approve", revision=state["revision"], id=proposal["id"], confirmed=True).status == 422
    )
    assert not approved.exists()
    live = TestClient(app(config, mode=ServeMode.PREVIEW).create_app())
    missing = await live.get("/old/doc/")
    assert missing.status == 404 and "Orchard 404" in missing.text
    assert "Orchard empty" in (await live.get("/search?q=zzzznomatch")).text
    frozen = tmp_path / "frozen"
    freeze_catalog(FreezeCatalogOptions(source, root, tmp_path, frozen, workers=1, autodoc=False))
    approved.write_text(yaml.safe_dump(initial_brand("Different")))
    reader = app(load_docs_config(source), mode=ServeMode.PREVIEW, frozen=frozen)
    assert reader.config.brand is not None
    assert reader.config.brand.system_pages == config.brand.system_pages
    output = tmp_path / "web"
    options = StaticExportOptions(output_dir=output, base_path="/patitas")
    await asyncio.to_thread(export_static_site, reader, options)
    for name in SYSTEM_PAGES.keys() - {"empty"}:
        html = (output / f"{name}.html").read_text()
        assert f"Orchard {name}" in html
        assert 'name="robots" content="noindex' in html
        assert "Hidden action" not in html and "/errors/suggest" not in html
        assert f"{name}.html" not in (output / "sitemap.xml").read_text()
        assert ("data-static-recovery" in html) == (name == "404")
    html = (output / "404.html").read_text()
    assert 'href="/patitas/doc/"' in html and "Read guide" in html
    assert "data-graph=" in html and "canary-sable-42" not in html
    assert 'alt="Tree &amp; fruit"' in html
    page = config.brand.system_page("404")
    assert page is not None
    url = page.src
    assert "/patitas" + url in html and (output / url.lstrip("/")).read_bytes() == SVG
    search = (output / "search/index.html").read_text()
    assert "Orchard empty" in search and "Hidden action" not in search
    for path in output.rglob("*"):
        if path.is_file():
            assert PRIVATE.encode() not in path.read_bytes()
    changed = state["data"]
    changed["system_pages"]["empty"]["headline"] = "Another search"
    del changed["system_pages"]["offline"]
    approved.write_text(yaml.safe_dump(changed))
    updated = app(load_docs_config(source), mode=ServeMode.PREVIEW)
    await asyncio.to_thread(export_static_site, updated, replace(options, incremental=True))
    assert "Another search" in (output / "search/index.html").read_text()
    assert not (output / "offline.html").exists()


@pytest.mark.parametrize(
    "entry",
    [
        {"action": "Go", "href": "//example.org/"},
        {"action": "Go", "href": "/../private"},
        {"action": "Go", "href": "javascript:alert(1)"},
        {"action": "Go"},
        {"href": "/doc/"},
        {"alt": "Tree"},
        {"src": "../private.svg"},
        {"headline": "A" * 121},
        {"html": "<b>test</b>"},
    ],
)
def test_system_pages_reject_unsafe_or_incomplete_fields(tmp_path, entry):
    config = make_site(tmp_path)
    kit = initial_brand("Orchard")
    kit["system_pages"] = {"404": entry}
    config.brand_path.write_text(yaml.safe_dump(kit))
    with pytest.raises(ValueError):
        load_docs_config(config.root / "docs.yaml")
