"""Content profiles share one editorial contract from draft to exported search."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from furatena.catalog.content_profiles import assess, parse_profiles, starters, studio_guidance
from furatena.catalog.docs_app import DocsApp
from furatena.catalog.exceptions import CatalogConfigError
from furatena.catalog.export import search_json, search_json_for_query
from furatena.catalog.freeze import FreezeCatalogOptions, freeze_catalog
from furatena.catalog.packaging import PackagingLifecycleError
from furatena.catalog.runtime import ServeConfig, ServeMode
from furatena.catalog.search_experience import search_hit_heading, search_hit_url
from furatena.catalog.semantic import hybrid_search
from furatena.catalog.static_export import StaticExportOptions, export_static_site
from furatena.cli.main import main, run_command
from tests.support import copy_app_theme, write_inline_mounts, write_minimal_docs_yaml

_TEAM = """
profiles:
  lab:
    severity: error
    sections:
      - role: prerequisites
        title: Before you begin
        aliases: [Setup, Required tools]
        required: true
      - role: procedure
        repeatable: true
      - role: verification
        title: Test it
        required: true
  reference: false
"""
_PAGE = """---
title: Deploy Chirp
profile: lab
---
# Deploy Chirp

## Setup

Install Python.

## Deploy

Run the service.

## Test it

Open the home page.
"""


@pytest.fixture
def site(tmp_path: Path) -> Path:
    app = tmp_path / "app"
    copy_app_theme(app, Path(__file__).parents[1] / "app")
    config = app / "docs.yaml"
    write_minimal_docs_yaml(config)
    config.write_text(config.read_text() + _TEAM)
    content = app / "content"
    content.mkdir()
    (content / "deploy.md").write_text(_PAGE)
    (content / "other.md").write_text("---\ntitle: Other\n---\n# Other\n\n## Setup\n\nElsewhere.")
    write_inline_mounts(app / "docs.yaml", content, mount_id="docs")
    return app


@pytest.mark.parametrize("name", list(starters()))
def test_starter_outlines_round_trip(name: str) -> None:
    profile = starters()[name]
    body = "\n".join(f"## {s.label}\n\nContent.\n" for s in profile.sections)
    result = assess(starters(), name, body)
    assert not result.findings
    assert [m.role for m in result.matches] == [s.role for s in profile.sections]
    assert any(f.code == "empty" for f in assess(starters(), name, profile.outline()).findings)


@pytest.mark.parametrize(
    "spec",
    [
        {"extends": "absent"},
        {"sections": []},
        {"sections": [{"role": "page", "title": "Page", "required": "false"}]},
        {"sections": [{"role": "page", "title": "Page\n## Other"}]},
        {"sections": [{"role": "page", "title": "Page"}, {"role": "page", "title": "Words"}]},
        {
            "sections": [
                {"role": "one", "title": "Setup"},
                {"role": "two", "title": "Check", "aliases": [" SETUP "]},
            ]
        },
        {"sections": [{"role": "one", "repeatable": True}, {"role": "two", "repeatable": True}]},
        {"sections": [{"role": "one", "titel": "Setup"}]},
    ],
)
def test_ambiguous_config_is_rejected(spec) -> None:
    with pytest.raises(CatalogConfigError):
        parse_profiles({"team": spec})


def test_heading_meaning_ignores_markup_and_examples() -> None:
    profiles = parse_profiles(
        {
            "guide": {
                "extends": "tutorial",
                "sections": [
                    {"role": "outcome", "required": False},
                    {"role": "verification", "title": "Prove it", "aliases": ["Check it"]},
                ],
            }
        }
    )
    body = """~~~markdown
## Prove it
~~~

> ## Check it

### Prove it

## **Before you begin**

Install.

## Create

Write.

## Launch

Run.

## REQUIREMENTS

Again.
"""
    result = assess(profiles, "guide", body)
    assert [m.role for m in result.matches] == [
        "prerequisites",
        "procedure",
        "procedure",
        "prerequisites",
    ]
    assert [(f.code, f.role) for f in result.findings] == [
        ("duplicate", "prerequisites"),
        ("missing", "verification"),
    ]
    assert (
        assess(profiles, "tutorial", "## Next steps\n\n## Requirements\n\nRead.").findings[0].code
        == "order"
    )
    assert studio_guidance(profiles, "---\ntitle: Ordinary\n---\n## Stuff") is None


def test_author_draft_preview_check_and_report(site: Path, capsys) -> None:
    args = ["--app-root", str(site)]
    new = [*args, "author", "new", "demo", "--profile", "lab"]
    target = site / "content/demo.md"
    main([*new, "--dry-run"])
    assert "+## Before you begin" in capsys.readouterr().out
    assert not target.exists()
    main([*new, "--yes"])
    assert "profile: lab" in target.read_text() and "visibility: draft" in target.read_text()
    capsys.readouterr()
    report = run_command([*args, "author", "profiles"])
    assert report and report.command == "author profiles"
    assert not capsys.readouterr().out
    main([*args, "author", "profiles", "--json"])
    data = json.loads(capsys.readouterr().out)["data"]
    assert data["profiled"] == 2 and data["conforming"] == 1
    assert "reference" not in data["profiles"]
    draft = next(p for p in data["pages"] if p["source"] == "demo.md")
    line = draft["findings"][0]["line"]
    assert target.read_text().splitlines()[line - 1] == "## Before you begin"
    result = run_command([*args, "check", "--content-only"])
    assert result and not result.ok
    assert any(d.rule_id == "fura.profile.empty" and d.line == line for d in result.diagnostics)
    with pytest.raises(SystemExit):
        main([*args, "author", "new", "nope", "--profile", "reference", "--yes"])
    assert not (site / "content/nope.md").exists()


def test_strict_public_versus_advisory_and_unprofiled(site: Path) -> None:
    target = site / "content/deploy.md"
    target.write_text(_PAGE.replace("## Test it", "## Other"))
    config = site / "docs.yaml"
    options = FreezeCatalogOptions(config, site, site.parent, site.parent / "frozen", autodoc=False)
    with pytest.raises(PackagingLifecycleError) as blocked:
        freeze_catalog(options)
    assert any("[profile.missing]" in message for message in blocked.value.errors)
    config.write_text(config.read_text().replace("severity: error", "severity: warning"))
    check = ["--app-root", str(site), "check", "--content-only"]
    result = run_command(check)
    assert result and result.ok
    assert any(
        d.rule_id == "fura.profile.missing" and d.severity == "warning" for d in result.diagnostics
    )
    strict = run_command([*check, "--warnings-as-errors"])
    assert strict and not strict.ok
    target.write_text(_PAGE.replace("profile: lab", "profile: reference"))
    invalid = run_command(check)
    assert (
        invalid
        and not invalid.ok
        and any(d.rule_id == "fura.profile.unknown" for d in invalid.diagnostics)
    )


def test_role_survives_freeze_export_and_config_only_change(site: Path) -> None:
    config = site / "docs.yaml"
    frozen = site.parent / "frozen"
    options = FreezeCatalogOptions(config, site, site.parent, frozen, autodoc=False)
    (site / "content/private.md").write_text(
        "---\ntitle: Unpublished lab\nprofile: lab\nvisibility: private\n---\nSECRET_STAGE_2099\n"
    )
    freeze_catalog(options)
    before = (frozen / "search.json").read_bytes()
    freeze_catalog(options)
    assert before == (frozen / "search.json").read_bytes()
    config.write_text(config.read_text().replace("Required tools", "Toolchain"))
    freeze_catalog(options)
    data = (frozen / "search.json").read_text()
    assert "Toolchain" in data and "Required tools" not in data
    docs = DocsApp.from_paths(
        config,
        repo_root=site.parent,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, frozen, True, False),
    )
    out = site.parent / "public"
    export_static_site(docs, StaticExportOptions(output_dir=out, frozen_dir=frozen))
    # Copying a reader theme must not republish its original site's references.
    assert not (out / "reference-data").exists()
    for payload in [
        json.loads(data),
        search_json(docs.catalog),
        json.loads((out / "search.json").read_text()),
    ]:
        entries = {e["title"]: e for e in payload["entries"]}
        assert set(entries) == {"Deploy Chirp", "Other"}
        assert "profile" not in entries["Other"]
        page = entries["Deploy Chirp"]
        assert page["profile"] == "lab"
        setup = next(s for s in page["sections"] if s.get("role") == "prerequisites")
        assert setup["anchor"] == "setup" and "Toolchain" in setup["role_terms"]
    assert not any(
        b"SECRET_STAGE_2099" in path.read_bytes() for path in out.rglob("*") if path.is_file()
    )
    for query in ("prerequisites for Chirp", "Toolchain"):
        result = search_json_for_query(docs.catalog, query)
        assert result["results"][0]["url"].endswith("/deploy/#setup")
        hit = hybrid_search(docs.catalog, docs.embedding_index, query).hits[0]
        assert search_hit_heading(hit, docs.embedding_index) == "Setup"
        assert search_hit_url(hit, docs.embedding_index).endswith("/deploy/#setup")
