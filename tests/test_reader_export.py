"""A reader snapshot never upgrades the public freeze or exposes excluded sources."""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from furatena.catalog.access import AccessPolicy
from furatena.cli.main import main, run_command


@pytest.fixture
def site(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in ("FURA_OUTPUT_ROOT", "FURA_FROZEN_DIR", "FURA_BASE_PATH", "FURA_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    root = tmp_path / "guide"
    docs = root / "content/docs"
    docs.mkdir(parents=True)
    (root / "docs.yaml").write_text("site:\n  name: Field Guide\nmounts: mounts.yaml\n")
    (root / "mounts.yaml").write_text(
        "mounts:\n  - id: docs\n    content_root: content\n    default: true\n"
        "  - id: restricted-lab\n    content_root: lab\n    url_prefix: /lab/\n"
        "    access: {teams: [lab]}\n"
    )
    (root / "lab").mkdir()
    (root / "lab/secret-lab.md").write_text(
        "---\ntitle: Secret laboratory\n---\n\nmount-sentinel\n"
    )
    for slug, policy in {
        "_index": "visibility: public",
        "terrain": "visibility: private",
        "field": "visibility: internal",
        "future-guide": "visibility: draft\naccess: {visibility: public}",
        "old-guide": "visibility: archived",
        "denied-team": "access: {teams: [alpha]}",
        "denied-admin": "admin_only: true",
    }.items():
        (docs / f"{slug}.md").write_text(
            f"---\ntitle: Chapter {slug}\n{policy}\n---\n\n## Details\n\n{slug}-sentinel\n"
        )
    return root


def _export(site):
    main(
        [
            "--app-root",
            str(site),
            "export",
            "--audience",
            "reader",
            "--fresh",
            "--base-url",
            "https://example.test",
            "--base-path",
            "",
        ]
    )
    return site / "protected"


def test_reader_export_isolated_across_surfaces(site):
    original = (site / "content/docs/terrain.md").read_bytes()
    output = _export(site)
    assert original == (site / "content/docs/terrain.md").read_bytes()
    assert not (site / "frozen").exists() and not (site / "public").exists()
    assert not (output / "export.manifest.json").exists()
    manifest = json.loads((output / "reader-manifest.json").read_text())
    assert manifest["requires_authentication"] and manifest["audience"] == "reader"
    urls = {"/docs/": "public", "/docs/terrain/": "private", "/docs/field/": "internal"}
    assert {page["url"]: page["visibility"] for page in manifest["pages"]} == urls
    for name, field in [("catalog.json", "pages"), ("search.json", "entries")]:
        assert {
            urlsplit(page["url"]).path for page in json.loads((output / name).read_text())[field]
        } == set(urls)
    for name in ["llms.txt", "llms/docs.txt"]:
        assert "](/docs/terrain.md)" in (output / name).read_text()
    for name in [
        "docs/terrain.md",
        "docs/terrain/index.md",
        "docs/terrain/index.txt",
        "docs/terrain/index.html",
        "docs/terrain/index.fragment.html",
        "llms-full.txt",
    ]:
        assert "terrain-sentinel" in (output / name).read_text()
    files = "".join(f.read_text() for f in output.rglob("*") if f.is_file())
    for hidden in (
        "future-guide",
        "old-guide",
        "denied-team",
        "denied-admin",
        "restricted-lab",
        "mount-sentinel",
    ):
        assert hidden not in files


def test_rebuild_removes_stale_files_and_failed_build_preserves_last_good(site):
    output = _export(site)
    source = site / "content/docs/terrain.md"
    source.write_text("---\naccess: {roles: [bad-role]}\n---\n")
    with pytest.raises(SystemExit):
        _export(site)
    assert (output / "docs/terrain.md").exists()
    source.write_text("---\nvisibility: draft\n---\n\nterrain-sentinel")
    _export(site)
    assert not (output / "docs/terrain.md").exists()
    assert "terrain-sentinel" not in (output / "catalog.json").read_text()


def test_public_workflows_refuse_reader_files(site):
    output = _export(site)
    for action in [
        ["export", str(output)],
        ["export", str(output / "docs")],
        ["export", str(site)],
        ["export", "--frozen", str(output)],
        ["freeze", str(output)],
    ]:
        result = run_command(["--app-root", str(site), *action])
        assert result and not result.ok and "protected reader" in result.summary
    output.rename(site / "public")
    result = run_command(["--app-root", str(site), "check", "--deploy", "--content-only"])
    assert result and not result.ok and "protected reader" in result.summary


@pytest.mark.parametrize(
    "extra",
    [["public/snap"], ["--incremental"], ["--frozen", "frozen"], ["--allow-lifecycle-errors"]],
)
def test_reader_cannot_reuse_public_workflow(site, extra):
    result = run_command(["--app-root", str(site), "export", "--audience", "reader", *extra])
    assert result and not result.ok
    assert not (site / "protected").exists()


def test_reader_rejects_unmarked_directory_and_symlink(site):
    output = site / "protected"
    output.mkdir()
    with pytest.raises(SystemExit):
        _export(site)
    output.rename(site / "public")
    output.symlink_to(site / "public")
    with pytest.raises(SystemExit):
        _export(site)
    assert not list((site / "public").iterdir())


@pytest.mark.parametrize("parse", [AccessPolicy.from_mount_dict, AccessPolicy.from_page_meta])
@pytest.mark.parametrize(
    "declared,nested,expected",
    [
        ("private", "public", "private"),
        ("public", "private", "private"),
        ("draft", "private", "draft"),
        ("archived", "public", "archived"),
        ("unexpected", "public", "unexpected"),
    ],
)
def test_access_cannot_lower_lifecycle(parse, declared, nested, expected):
    assert parse({"visibility": declared, "access": {"visibility": nested}}).visibility == expected
    assert parse({"draft": True, "access": {"visibility": "internal"}}).visibility == "draft"


def test_invalid_visibility_and_excluded_links_do_not_promote(site):
    page = site / "content/docs/terrain.md"
    for text in (
        "---\nvisibility: invalid\n---\n",
        "---\nvisibility: private\n---\n\n[Forbidden](/docs/denied-team/)",
    ):
        page.write_text(text)
        with pytest.raises(SystemExit):
            _export(site)
        assert not (site / "protected").exists()


@pytest.mark.parametrize("contents", ["", "garbage", "{}", "[]", "symlink"])
def test_invalid_marker_cannot_authorize_replacement(site, contents):
    target = site / "protected"
    target.mkdir()
    keep = target / "unrelated"
    keep.write_text("preserve")
    marker = target / "reader-manifest.json"
    if contents == "symlink":
        source = site / "marker.json"
        source.write_text(
            json.dumps({"schema_version": 1, "audience": "reader", "requires_authentication": True})
        )
        marker.symlink_to(source)
    else:
        marker.write_text(contents)
    with pytest.raises(SystemExit):
        _export(site)
    assert keep.read_text() == "preserve"


def test_symlink_to_external_document_fails_before_reading(site):
    secret = site.parent / "external.md"
    secret.write_text("external document")
    (site / "content/docs/copied.md").symlink_to(secret)
    result = run_command(["--app-root", str(site), "export", "--audience", "reader"])
    assert result and not result.ok and "symlink" in result.summary
    assert not (site / "protected").exists()


def _edition(site, *teams):
    main(
        [
            "--app-root",
            str(site),
            "export",
            "--audience",
            "reader",
            "--base-path",
            "",
            "--base-url",
            "https://example.test",
            *(arg for name in teams for arg in ("--team", name)),
        ]
    )
    return site / ("protected-" + "+".join(sorted(teams)) if teams else "protected")


def test_exact_teams_filter_sources_mounts_and_graph(site):
    docs = site / "content/docs"
    (docs / "denied-team.md").write_text(
        "---\ntitle: Team field notes\nvisibility: private\naccess: {teams: [alpha]}\n---\n"
        "\nalpha-marker [Home](/docs/)\n"
    )
    (docs / "editorial.md").write_text(
        "---\ntitle: Reviewer comments\naccess: {teams: [alpha], roles: [admin]}\n---\n"
        "\neditorial-marker\n"
    )
    (site / "lab/joint.md").write_text(
        "---\ntitle: Joint research\nvisibility: internal\naccess: {teams: [alpha]}\n---\n"
        "\njoint-marker\n"
    )
    (site / "lab/confidential.md").write_text(
        "---\ntitle: Administration only\naccess: {teams: [lab], admin_only: true}\n---\n"
        "\nconfidential-marker\n"
    )
    for teams in ((), ("alpha",), ("lab",), ("lab", "alpha")):
        root = _edition(site, *teams)
        manifest = json.loads((root / "reader-manifest.json").read_text())
        assert manifest["schema_version"] == (2 if teams else 1)
        assert manifest.get("teams", []) == sorted(teams)
        assert ("restricted-lab" in manifest["mounts"]) == ("lab" in teams)
        assert (root / "llms/restricted-lab.txt").exists() == ("lab" in teams)
        graph = json.loads((root / "catalog.json").read_text())
        routes = {page["url"] for page in manifest["pages"]}
        assert {p["url"] for p in graph["pages"]} == routes
        search = json.loads((root / "search.json").read_text())
        assert {urlsplit(p["url"]).path for p in search["entries"]} == routes
        nodes = {p["node_id"] for p in graph["pages"]}
        extra = {p["id"] for p in graph["graph_nodes"]}
        assert all(e["source"] in nodes and e["target"] in nodes | extra for e in graph["edges"])
        home = next(p for p in graph["pages"] if p["url"] == "/docs/")
        assert any(b["href"] == "/docs/denied-team/" for b in home["backlinks"]) == (
            "alpha" in teams
        )
        assert {n["mount"] for n in graph["namespaces"]} == set(manifest["mounts"])
        text = "".join(p.read_text() for p in root.rglob("*") if p.is_file())
        for marker, expected in [
            ("denied-team", "alpha" in teams),
            ("alpha-marker", "alpha" in teams),
            ("mount-sentinel", "lab" in teams),
            ("restricted-lab", "lab" in teams),
            ("joint-marker", len(teams) == 2),
            ("future-guide", False),
            ("old-guide", False),
            ("editorial-marker", False),
            ("denied-admin", False),
            ("confidential-marker", False),
        ]:
            assert (marker in text) == expected, (marker, teams)
    assert _edition(site, "alpha", "lab") == site / "protected-alpha+lab"
    assert "joint-marker" not in (site / "protected-lab/llms-full.txt").read_text()
    assert "alpha-marker" not in (site / "protected/llms-full.txt").read_text()


def test_team_destinations_and_flags_fail_closed(site):
    root = _edition(site, "alpha")
    marker = root / "reader-manifest.json"
    original = marker.read_bytes()
    for changes in (
        {"teams": []},
        {"teams": ["beta"]},
        {"schema_version": 1},
        {"teams": ["alpha", "lab"]},
    ):
        marker.write_text(json.dumps(json.loads(original) | changes))
        before = marker.read_bytes()
        with pytest.raises(SystemExit):
            _edition(site, "alpha")
        assert marker.read_bytes() == before
    marker.write_bytes(original)
    with pytest.raises(SystemExit):
        main(["--app-root", str(site), "export", str(root)])
    assert marker.read_bytes() == original
    for bad in (("alpha", "alpha"), ("../lab",), ("A",), ("",), ("alpha+lab",), ("alpha,lab",)):
        with pytest.raises(SystemExit):
            _edition(site, *bad)
    result = run_command(["--app-root", str(site), "export", "--team", "lab"])
    assert result and not result.ok
    assert not (site / "public").exists()


@pytest.mark.parametrize("alias", [".md", "/index.html", "/index.fragment.html", "/index.txt"])
def test_team_links_cannot_reach_another_edition(site, alias):
    (site / "content/docs/terrain.md").write_text(
        "---\ntitle: Field survey\naccess: {teams: [lab]}\n---\n\n[Cross](/docs/denied-team"
        + alias
        + ")\n"
    )
    with pytest.raises(SystemExit):
        _edition(site, "lab")
    assert not (site / "protected-lab").exists()
    assert (_edition(site, "lab", "alpha") / "docs/denied-team.md").is_file()
