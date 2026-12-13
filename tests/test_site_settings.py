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
from furatena.catalog.config import load_docs_config
from furatena.catalog.docs_app import DocsApp
from furatena.catalog.freeze import FreezeCatalogOptions, freeze_catalog
from furatena.catalog.mcp import FuraMCPServer, MCPAccessPolicy, MCPError, build_milo_cli
from furatena.catalog.pdf_export import PDFExportOptions, export_pdfs
from furatena.catalog.runtime import ServeConfig, ServeMode
from furatena.catalog.settings_store import parse_settings, settings_path
from furatena.catalog.site_settings import operate
from furatena.catalog.standards import INDEX, starter_library
from furatena.catalog.static_export import StaticExportOptions, export_static_site
from tests.support import write_minimal_docs_yaml, write_mounts_yaml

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
    write_mounts_yaml(root / "mounts.yaml", content)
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
    assert reader.config.site.name == "Canopy" and reader.config.brand.logo == config.brand.logo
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
    assert (output / "docs-theme/kit/brand.css").is_file()
    pdf = export_pdfs(reader.catalog, config=config, options=PDFExportOptions(output_dir=output))
    assert "Canopy" in PdfReader(str(pdf.paths[0])).metadata.title
    for folder in (output, frozen):
        for f in folder.rglob("*"):
            if f.is_file():
                assert PRIVATE.encode() not in f.read_bytes(), f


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
