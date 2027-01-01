"""Static artifact URL crawler contracts."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from furatena.catalog.artifact_audit import audit_static_artifacts, main

BASE_PATH = "/furatena"
SITE_URL = "https://example.github.io/furatena"


def _write_valid_artifact(root: Path) -> None:
    (root / "docs/guide").mkdir(parents=True)
    (root / "static").mkdir()
    (root / "index.html").write_text(
        """<!doctype html>
<html><head>
<link rel="canonical" href="https://example.github.io/furatena/">
<link rel="stylesheet" href="/furatena/static/app.css">
</head><body><a href="/furatena/docs/guide/" hx-push-url="true">Guide</a></body></html>
""",
        encoding="utf-8",
    )
    (root / "docs/guide/index.html").write_text('<a href="/furatena/">Home</a>\n', encoding="utf-8")
    (root / "static/app.css").write_text("body {}\n", encoding="utf-8")
    (root / "catalog.json").write_text(
        json.dumps(
            {
                "pages": [{"url": "/furatena/docs/guide/"}],
                "links": {"self": "https://example.github.io/furatena/catalog.json"},
                "artifacts": ["index.html", "docs/guide/index.html"],
                "planned": {"status": "planned", "url": "/furatena/pdf/"},
            }
        ),
        encoding="utf-8",
    )
    (root / "sitemap.xml").write_text(
        """<?xml version="1.0"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>https://example.github.io/furatena/docs/guide/</loc></url>
</urlset>
""",
        encoding="utf-8",
    )
    (root / "robots.txt").write_text(
        "Sitemap: https://example.github.io/furatena/sitemap.xml\n", encoding="utf-8"
    )


def test_audit_accepts_valid_html_sitemap_json_assets_and_text(tmp_path: Path) -> None:
    _write_valid_artifact(tmp_path)

    report = audit_static_artifacts(tmp_path, base_path=BASE_PATH, site_url=SITE_URL)

    assert report.ok
    assert len(report.references) >= 10


def test_audit_reports_repeated_and_escaped_prefix_with_referrer(tmp_path: Path) -> None:
    _write_valid_artifact(tmp_path)
    (tmp_path / "index.html").write_text(
        '<a href="/furatena/furatena/docs/guide/">Double</a><a href="/docs/guide/">Escape</a>',
        encoding="utf-8",
    )

    report = audit_static_artifacts(tmp_path, base_path=BASE_PATH, site_url=SITE_URL)

    findings = {(item.code, item.source.as_posix(), item.referrer) for item in report.findings}
    assert ("repeated-base-path", "index.html", "/furatena/") in findings
    assert ("escaped-base-path", "index.html", "/furatena/") in findings


def test_audit_reports_wrong_canonical_origin_and_missing_sidecar_target(tmp_path: Path) -> None:
    _write_valid_artifact(tmp_path)
    (tmp_path / "index.html").write_text(
        '<link rel="canonical" href="https://wrong.example/furatena/">', encoding="utf-8"
    )
    (tmp_path / "catalog.json").write_text(
        json.dumps({"links": {"self": "/furatena/missing.json"}}), encoding="utf-8"
    )

    report = audit_static_artifacts(tmp_path, base_path=BASE_PATH, site_url=SITE_URL)

    by_code = {item.code: item for item in report.findings}
    assert by_code["canonical-origin"].source == Path("index.html")
    assert by_code["missing-target"].source == Path("catalog.json")
    assert by_code["missing-target"].target == "/furatena/missing.json"


def test_audit_resolves_relative_links_and_rejects_parent_traversal(tmp_path: Path) -> None:
    _write_valid_artifact(tmp_path)
    (tmp_path / "docs/guide/index.html").write_text(
        '<a href="../../">Home</a><a href="/furatena/../private/">Escape</a>',
        encoding="utf-8",
    )

    report = audit_static_artifacts(tmp_path, base_path=BASE_PATH, site_url=SITE_URL)

    assert [item.code for item in report.findings] == ["malformed-url"]
    assert report.findings[0].source == Path("docs/guide/index.html")


def test_module_cli_fails_with_source_and_referrer(tmp_path: Path, capsys) -> None:
    _write_valid_artifact(tmp_path)
    (tmp_path / "index.html").write_text('<img src="/furatena/static/missing.png">')

    exit_code = main([str(tmp_path), "--base-path", BASE_PATH, "--site-url", SITE_URL])

    assert exit_code == 1
    stderr = capsys.readouterr().err
    assert "index.html (/furatena/)" in stderr
    assert "/furatena/static/missing.png" in stderr


def test_audit_checks_reader_links_in_local_and_sibling_pages(tmp_path: Path) -> None:
    root = tmp_path / "home"
    _write_valid_artifact(root)
    peer = tmp_path / "peer"
    (peer / "v1.2").mkdir(parents=True)
    (peer / "v1.2/index.html").write_text('<h2 id="café">Café</h2>')
    url = "https://example.github.io/peer/v1.2"
    (root / "index.html").write_text(
        '<a href="#later">Local</a><h2 id="later">OK</h2><a href="#missing">Broken</a>'
        '<a href="docs/guide/?q=1#old">Named</a><a href="docs/guide/#gone">Broken</a>'
        f'<a href="{url}?q=1#caf%C3%A9">Valid</a><a href="{url}#bad">Broken</a>'
        f'<a href="{url}/missing/">Missing page</a>'
    )
    (root / "docs/guide/index.html").write_text('<a name="old"></a>')
    report = audit_static_artifacts(
        root, base_path=BASE_PATH, site_url=SITE_URL, sibling_sites={"/peer": peer}
    )
    assert {(i.code, i.target) for i in report.findings} == {
        ("missing-fragment", "#missing"),
        ("missing-fragment", "docs/guide/#gone"),
        ("missing-fragment", url + "#bad"),
        ("missing-target", url + "/missing/"),
    }


def test_sibling_scope_is_explicit_and_navigation_only(tmp_path: Path) -> None:
    root = tmp_path / "home"
    _write_valid_artifact(root)
    peer = tmp_path / "peer"
    peer.mkdir()
    (peer / "index.html").write_text('<h2 id="hello">Hello</h2>')
    url = "https://example.github.io/peer/"
    (root / "index.html").write_text(f'<a href="{url}#hello">Peer</a>')
    assert [
        i.code
        for i in audit_static_artifacts(root, base_path=BASE_PATH, site_url=SITE_URL).findings
    ] == ["escaped-base-path"]
    (root / "index.html").write_text(
        f'<a href="{url}#hello">Peer</a><img src="{url}image.png">'
        f'<link rel="canonical" href="{url}"><link rel="stylesheet" href="{url}style.css">'
        f'<a href="/peer/">Escape</a><a href="{url}peer/">Double</a>'
        f'<a href="{url}%2e%2e/sneak">Traversal</a>'
        '<a href="https://example.github.io/peer-extra/">Unknown</a>'
    )
    (root / "sitemap.xml").write_text(f"<urlset><url><loc>{url}guide/</loc></url></urlset>")
    report = audit_static_artifacts(
        root, base_path=BASE_PATH, site_url=SITE_URL, sibling_sites={"/peer": peer}
    )
    assert {(i.code, i.target) for i in report.findings} == {
        ("escaped-base-path", t)
        for t in (
            url,
            url + "image.png",
            url + "style.css",
            url + "guide/",
            "/peer/",
            "https://example.github.io/peer-extra/",
        )
    } | {("malformed-url", url + "%2e%2e/sneak"), ("repeated-base-path", url + "peer/")}


def test_cli_resolves_catalog_links_and_markdown_against_sibling(tmp_path: Path, capsys) -> None:
    root = tmp_path / "home"
    _write_valid_artifact(root)
    peer = tmp_path / "peer"
    peer.mkdir()
    (peer / "index.html").write_text('<h2 id="hello">Hello</h2>')
    url = "https://example.github.io/peer/#hello"
    (root / "catalog.json").write_text(
        json.dumps(
            {
                "pages": [
                    {
                        "url": "/furatena/docs/guide/",
                        "content": {"links": [{"href": "../../"}, {"href": url}]},
                    }
                ]
            }
        )
    )
    (root / "index.txt").write_text(
        f'[Peer]({url})\n\n        &gt;&gt;&gt; namespace["render"]({{"name": "World"}})\n'
    )
    args = [
        str(root),
        "--base-path",
        BASE_PATH,
        "--site-url",
        SITE_URL,
        "--sibling-site",
        f"/peer={peer}",
    ]
    assert main(args) == 0
    (peer / "index.html").write_text("<p>Moved</p>")
    assert main(args) == 1
    errors = capsys.readouterr().err
    assert "missing-fragment" in errors and "catalog.json" in errors and "index.txt" in errors


@pytest.mark.parametrize(
    "prefix", ["/", "/furatena", "/furatena/child", "/docs/..", "/two//parts", "other"]
)
def test_sibling_roots_cannot_shadow_a_site(tmp_path: Path, prefix: str) -> None:
    with pytest.raises(ValueError):
        audit_static_artifacts(
            tmp_path, base_path=BASE_PATH, site_url=SITE_URL, sibling_sites={prefix: tmp_path}
        )


def test_scheme_relative_urls_do_not_bypass_local_checks(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text(
        '<link rel="canonical" href="//example.github.io/furatena/">'
        '<a href="//example.github.io/furatena/#gone">Same site</a>'
    )
    report = audit_static_artifacts(tmp_path, base_path=BASE_PATH, site_url=SITE_URL)
    assert {item.code for item in report.findings} == {"canonical-origin", "missing-fragment"}


def test_semantic_fragments_on_dotted_pages_and_template_examples(tmp_path: Path) -> None:
    _write_valid_artifact(tmp_path)
    guide = tmp_path / "docs/upgrade-v0.7"
    guide.mkdir()
    (guide / "index.html").write_text('<h2 id="strict_undefinedtrue">Strict</h2>')
    (tmp_path / "semantic.json").write_text(
        json.dumps(
            {
                "chunks": [
                    {"url": "/furatena/docs/upgrade-v0.7#strict_undefinedtrue"},
                    {"url": "/furatena/docs/upgrade-v0.7#strict-undefinedtrue"},
                    {"url": "/furatena/docs/absent-v0.7#missing"},
                ]
            }
        )
    )
    (tmp_path / "examples.txt").write_text(
        '[Guide]({{< ref "intro" >}})\n[Broken](/furatena/missing/)\n'
    )
    report = audit_static_artifacts(tmp_path, base_path=BASE_PATH, site_url=SITE_URL)
    assert {(item.code, item.target) for item in report.findings} == {
        ("missing-fragment", "/furatena/docs/upgrade-v0.7#strict-undefinedtrue"),
        ("missing-target", "/furatena/docs/absent-v0.7#missing"),
        ("missing-target", "/furatena/missing/"),
    }


def test_boosted_links_require_a_fragment_only_when_opted_in(tmp_path: Path) -> None:
    _write_valid_artifact(tmp_path)
    (tmp_path / "index.html").write_text(
        '<main hx-boost="true" hx-select="#fura-page-stage">'
        '<a href="/furatena/docs/guide/">Standalone</a>'
        '<a hx-boost="false" href="/furatena/docs/guide/?full">Full</a>'
        '<div hx-boost="false"><a href="/furatena/docs/guide/?nested">Nested</a></div>'
        '<a target="_blank" href="/furatena/docs/guide/?new">New tab</a>'
        '</main><a href="/furatena/docs/guide/?outside">Outside</a>'
    )
    assert audit_static_artifacts(tmp_path, base_path=BASE_PATH, site_url=SITE_URL).ok
    args = [str(tmp_path), "--base-path", BASE_PATH, "--site-url", SITE_URL, "--check-boost"]
    assert main(args) == 1
    # A named anchor supports a URL fragment but cannot satisfy a CSS ID selector.
    (tmp_path / "docs/guide/index.html").write_text('<a name="fura-page-stage">Guide</a>')
    report = audit_static_artifacts(
        tmp_path, base_path=BASE_PATH, site_url=SITE_URL, check_boost=True
    )
    assert [(item.code, item.target) for item in report.findings] == [
        ("missing-page-root", "/furatena/docs/guide/")
    ]
    assert 'hx-boost="false"' in report.findings[0].message
    (tmp_path / "docs/guide/index.html").write_text('<div id="fura-page-stage">Guide</div>')
    assert main(args) == 0


def test_search_coverage_compares_public_nodes_without_failing_the_audit(
    tmp_path: Path, capsys
) -> None:
    _write_valid_artifact(tmp_path)
    (tmp_path / "catalog.json").write_text(
        json.dumps(
            {
                "pages": [
                    {"node_id": "root", "slug": ""},
                    {"node_id": "one", "slug": "releases/one", "section": "releases"},
                    {"node_id": "two", "slug": "releases/two", "section": "releases"},
                    {"node_id": "three", "slug": "docs/three", "section": "docs"},
                ]
            }
        )
    )
    (tmp_path / "search.json").write_text(json.dumps({"entries": [{"node_id": "three"}]}))
    args = [str(tmp_path), "--base-path", BASE_PATH, "--site-url", SITE_URL]
    assert main(args) == 0
    assert "releases" not in capsys.readouterr().out
    assert main([*args, "--search-coverage"]) == 0
    log = capsys.readouterr().out
    assert "releases (2)" in log and "type: doc" in log
    assert "docs (" not in log and "releases/one" not in log


def test_reference_urls_follow_mount_and_annotations_are_not_links(tmp_path: Path) -> None:
    from furatena.catalog.static_export import _published_asset

    _write_valid_artifact(tmp_path)
    directory = tmp_path / "reference-data"
    directory.mkdir()
    types = {"url": "str | None", "paths": "list[Path]", "redirect_url": "str"}
    symbol = {"url": "/docs/guide/", "annotations": types}
    payloads = {
        "python-reference.json": {
            "url": "/",
            "modules": [{"url": "/docs/guide/", "symbols": [symbol]}],
        },
        "cli-reference.json": {
            "url": "/",
            "guide_url": "/docs/guide/",
            "commands": [{"url": "/docs/guide/"}],
        },
        "openapi.json": {
            "servers": [{"url": "/"}, {"url": "https://api.example.com"}],
            "paths": {"/docs/guide/": {}},
        },
    }
    for name, payload in payloads.items():
        source = directory / name
        source.write_text(json.dumps(payload))
        url = "/reference-data/" + name
        assert _published_asset(url, source, None, "") is None
        text = _published_asset(url, source, None, BASE_PATH)
        assert text
        source.write_text(text)
    spec = json.loads((directory / "openapi.json").read_text())
    assert spec["servers"] == [{"url": "/furatena/"}, {"url": "https://api.example.com"}]
    assert spec["paths"] == {"/docs/guide/": {}}
    assert audit_static_artifacts(tmp_path, base_path=BASE_PATH, site_url=SITE_URL).ok
    path = directory / "python-reference.json"
    data = json.loads(path.read_text())
    record = data["modules"][0]["symbols"][0]
    assert record["annotations"] == types
    assert record["url"] == "/furatena/docs/guide/"
    record["url"] = "/docs/guide/"
    path.write_text(json.dumps(data))
    report = audit_static_artifacts(tmp_path, base_path=BASE_PATH, site_url=SITE_URL)
    assert any(
        f.code == "escaped-base-path" and f.target == "/docs/guide/" for f in report.findings
    )


def test_parallel_artifact_audit_matches_serial_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from furatena.catalog.static_export import StaticExportOptions, export_static_site
    from tests.test_static_social_cards import ORIGIN, _site

    out = tmp_path / "out"
    export_static_site(_site(tmp_path), StaticExportOptions(output_dir=out, site_url=ORIGIN))
    cards = sorted((out / "og").glob("*.jpg"))
    assert cards
    cards[0].write_bytes(b"not an image")
    cards[-1].write_bytes(b"not an image either")

    monkeypatch.setenv("FURA_EXPORT_WORKERS", "1")
    serial = audit_static_artifacts(out, site_url=ORIGIN, base_path="")
    monkeypatch.setenv("FURA_EXPORT_WORKERS", "4")
    parallel = audit_static_artifacts(out, site_url=ORIGIN, base_path="")

    assert any(f.code == "social-image" for f in serial.findings)
    assert parallel.findings == serial.findings
