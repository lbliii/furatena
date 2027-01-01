"""Public artifact visibility canary contracts."""

from __future__ import annotations

import gzip
from pathlib import Path

import pytest
from reportlab.pdfgen.canvas import Canvas

from furatena.catalog.exceptions import ExportError
from furatena.catalog.registry import CatalogRegistry, MountConfig
from furatena.catalog.visibility_audit import (
    VisibilityCanary,
    scan_visibility_leaks,
    visibility_canaries,
)


def test_visibility_canaries_cover_draft_private_protected_and_archived(tmp_path: Path) -> None:
    content = tmp_path / "content"
    content.mkdir()
    fixtures = {
        "draft.md": "---\ntitle: Canary Draft\ndraft: true\n---\nCANARY_DRAFT_BODY_7H2K\n",
        "private.md": "---\ntitle: Canary Private\nvisibility: private\n---\nCANARY_PRIVATE_BODY_8M3L\n",
        "protected.md": (
            "---\ntitle: Canary Protected\nvisibility: internal\naccess:\n  teams: [security]\n"
            "---\nCANARY_PROTECTED_BODY_9N4P\n"
        ),
        "archived.md": (
            "---\ntitle: Canary Archived\nvisibility: archived\narchived_at: 2026-07-01\n"
            "---\nCANARY_ARCHIVED_BODY_5Q6R\n"
        ),
        "public.md": "---\ntitle: Public\n---\nPublic body.\n",
    }
    for name, source in fixtures.items():
        (content / name).write_text(source, encoding="utf-8")
    registry = CatalogRegistry(
        (MountConfig(id="docs", label="Docs", content_root=content, default=True),),
        repo_root=tmp_path,
        autodoc=False,
    )

    canaries = visibility_canaries(registry)

    assert {item.boundary for item in canaries} == {"draft", "private", "protected", "archived"}
    assert any("CANARY_DRAFT_BODY_7H2K" in item.tokens for item in canaries)


def test_scanner_names_artifact_and_policy_boundary_across_formats(tmp_path: Path) -> None:
    canaries = (
        VisibilityCanary("draft.md", "draft", ("CANARY_DRAFT_BODY_7H2K",)),
        VisibilityCanary("private.md", "private", ("CANARY_PRIVATE_BODY_8M3L",)),
        VisibilityCanary("protected.md", "protected", ("CANARY_PROTECTED_BODY_9N4P",)),
        VisibilityCanary("archived.md", "archived", ("CANARY_ARCHIVED_BODY_5Q6R",)),
    )
    (tmp_path / "index.html").write_text("CANARY_DRAFT_BODY_7H2K", encoding="utf-8")
    (tmp_path / "search.json").write_text('{"value":"CANARY_PRIVATE_BODY_8M3L"}', encoding="utf-8")
    (tmp_path / "llms.txt").write_text("CANARY_PROTECTED_BODY_9N4P", encoding="utf-8")
    pdf_path = tmp_path / "bundle.pdf"
    canvas = Canvas(str(pdf_path))
    canvas.drawString(72, 720, "CANARY_ARCHIVED_BODY_5Q6R")
    canvas.save()

    report = scan_visibility_leaks(tmp_path, canaries)

    assert not report.ok
    assert {(str(item.artifact), item.boundary) for item in report.findings} == {
        ("index.html", "draft"),
        ("search.json", "private"),
        ("llms.txt", "protected"),
        ("bundle.pdf", "archived"),
    }
    assert "leaked archived content" in next(
        item.format() for item in report.findings if item.boundary == "archived"
    )


def test_scanner_accepts_public_artifacts_without_canaries(tmp_path: Path) -> None:
    (tmp_path / "catalog.json").write_text('{"title":"Public"}', encoding="utf-8")

    report = scan_visibility_leaks(
        tmp_path,
        [VisibilityCanary("private.md", "private", ("CANARY_PRIVATE_BODY_8M3L",))],
    )

    assert report.ok
    assert report.scanned_artifacts == 1


def test_private_slug_is_a_route_identifier_not_a_framework_property(tmp_path: Path) -> None:
    content = tmp_path / "content"
    content.mkdir()
    (content / "visibility.md").write_text(
        "---\ntitle: Internal policy\nvisibility: private\n---\nPRIVATE_PROOF_419\n"
    )
    (content / "guide.md").write_text("# Guide\n\nPublic information.\n")
    registry = CatalogRegistry(
        (MountConfig(id="docs", label="Docs", content_root=content, default=True),),
        repo_root=tmp_path,
        autodoc=False,
    )
    canaries = visibility_canaries(registry)
    public = tmp_path / "public"
    public.mkdir()
    generated = {
        "channels.json": '{"visibility":"public","option":"author_chrome.visibility"}',
        "page.html": "<script>getComputedStyle(link).visibility</script>&quot;visibility&quot;: &quot;public&quot;",
        "theme.css": "body { visibility: hidden; transition: visibility 1s }",
        "bundle.js": 'node.pstyle("visibility"); document.addEventListener("visibilitychange", cb);',
    }
    for filename, body in generated.items():
        (public / filename).write_text(body)
    assert scan_visibility_leaks(public, canaries).ok
    leaks = {
        "link.html": '<a href="visibility#start">Restricted</a>',
        "page.md": "[guide](../visibility?lang=en)",
        "catalog.json": '{"visibility":"public","slug":"visibility"}',
        "id.json": '{"node_id":"docs:latest:visibility"}',
        "file.txt": "visibility.md",
        "encoded.txt": "https%3A%2F%2Fexample.test%2Fvis%69bility%2F",
        "fetch.js": 'fetch("visibility")',
        "quoted.html": '<a href="visibility">Private</a>',
        "body.js": 'const label = "PRIVATE_PROOF_419";',
        "style.css": 'a { background: url("/visibility/") }',
        "title.html": "<h1>Internal policy</h1>",
        "link.js": 'const target = "/visibility";',
    }
    for filename, body in leaks.items():
        (public / filename).write_text(body)
    report = scan_visibility_leaks(public, canaries)
    assert {f.artifact.name for f in report.findings} == set(leaks)
    # Ordinary explicitly supplied tokens must retain strict substring matching.
    raw = VisibilityCanary("custom.md", "private", ("visibility",))
    literal = scan_visibility_leaks(public, [raw])
    assert {f.artifact.name for f in literal.findings}.issuperset(generated)


def test_private_slug_does_not_match_generated_prose_or_state_selectors(tmp_path: Path) -> None:
    import json

    content = tmp_path / "content"
    content.mkdir()
    (content / "private.md").write_text(
        "---\ntitle: Unpublished lab\nvisibility: private\n---\nSECRET_STAGE_2099\n"
    )
    (content / "guide.md").write_text("# Guide\n\nStart here.\n")
    registry = CatalogRegistry(
        (MountConfig(id="docs", label="Docs", content_root=content, default=True),),
        repo_root=tmp_path,
        autodoc=False,
    )
    canaries = visibility_canaries(registry)
    assert len(canaries) == 1 and canaries[0].route_slug == "private"
    output = tmp_path / "public"
    output.mkdir()
    copy = "Multi-team docs platforms with private content and governance requirements."
    comment = "<script>/* Storage is optional in private and sandboxed frames. */</script>"
    styles = "[data-author-state=\"private\"], [data-author-visibility='private'] { color: red }"
    ordinary = {
        "deployment-profiles.json": json.dumps({"audience": copy}),
        "preview.html": comment + "<pre>" + copy + "</pre>",
        "theme.css": styles,
    }
    for name, text in ordinary.items():
        (output / name).write_text(text)
    assert scan_visibility_leaks(output, canaries).ok

    # The exact same artifacts must still fail when they contain real references.
    leaks = {
        "deployment-profiles.json": json.dumps({"audience": copy, "slug": "private"}),
        "preview.html": comment + '<a href="private">Restricted</a>',
        "theme.css": styles + 'a[href="private"] {color: teal}',
        "asset.css": styles + 'a {background: url("private")}',
        "link.html": comment + '<a href="/private/">Restricted</a>',
        "padded.html": comment + '<a href=" private ">Restricted</a>',
        "download.html": comment + '<a href="private.md">Download</a>',
        "catalog.json": json.dumps({"audience": copy, "node_id": "docs:latest:private"}),
        "encoded.json": json.dumps({"audience": copy, "url": "%2Fpr%69vate%2F"}),
        "related.json": json.dumps({"audience": copy, "related": ["private"]}),
        "body.html": comment + "<p>SECRET_STAGE_2099</p>",
        "title.html": comment + "<h2>Unpublished lab</h2>",
        "app.js": 'fetch("private")',
        "tip.md": "[Read](private#tips)",
        "plain.txt": "private",
    }
    for name, text in leaks.items():
        (output / name).write_text(text)
    report = scan_visibility_leaks(output, canaries)
    assert {f.artifact.name for f in report.findings} == set(leaks)
    literal = VisibilityCanary("custom.md", "private", ("private",))
    for name, text in ordinary.items():
        (output / name).write_text(text)
    assert {f.artifact.name for f in scan_visibility_leaks(output, [literal]).findings} >= set(
        ordinary
    )


def test_visibility_scans_compressed_reader_projections(tmp_path: Path, monkeypatch) -> None:
    directory = tmp_path / "_search"
    directory.mkdir()
    private = VisibilityCanary("hidden.md", "private", ("PRIVATE_EXCERPT_42",))
    chunk = directory / "part.bin"
    chunk.write_bytes(gzip.compress(b'["PRIVATE_EXCERPT_42"]'))
    report = scan_visibility_leaks(tmp_path, [private])
    assert [finding.artifact for finding in report.findings] == [Path("_search/part.bin")]
    chunk.write_bytes(gzip.compress(b'["public"]'))
    assert scan_visibility_leaks(tmp_path, [private]).ok
    for bad in (b"not gzip", gzip.compress(b"x" * (1024 * 1024 + 1))):
        chunk.write_bytes(bad)
        with pytest.raises(ExportError, match="Cannot inspect compressed search"):
            scan_visibility_leaks(tmp_path, [private])

    def unexpected_read(*args, **kwargs):
        pytest.fail("No protected source tokens to compare")

    monkeypatch.setattr(gzip, "open", unexpected_read)
    assert scan_visibility_leaks(tmp_path, []).scanned_artifacts == 1


@pytest.mark.parametrize(
    "text",
    [
        "plain text",
        "progress 100% done",
        "half %2 done",
        "bad %GG escape",
        "/docs/%2Fhidden/",
        "/docs/%2fhidden/",
        "/%E2%9C%93/check",
        "/%C3%28/mixed",
        "/%FF/invalid-utf8",
        "literal+plus",
        "%252F",
        "\ud800",
        "\ud800%41",
        "",
    ],
)
def test_route_decoding_matches_urllib_unquote(text: str) -> None:
    from urllib.parse import unquote

    from furatena.catalog.visibility_audit import _decode_routes

    assert _decode_routes(text) == unquote(text)
