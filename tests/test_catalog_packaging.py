"""Unit tests for shared freeze/static packaging policies."""

from __future__ import annotations

from pathlib import Path

import pytest

from furatena.catalog import packaging
from furatena.catalog.static_export import StaticExportLifecycleError


def test_prefix_root_paths_rewrites_html_and_json_once() -> None:
    source = (
        '<a href="/docs/">Docs</a><img src="//cdn.example/image.png">'
        '{"url":"/api/","self":"/furatena/already/"}'
    )

    rewritten = packaging.prefix_root_paths(source, "/furatena")

    assert 'href="/furatena/docs/"' in rewritten
    assert 'src="//cdn.example/image.png"' in rewritten
    assert '"url":"/furatena/api/"' in rewritten
    assert '"self":"/furatena/already/"' in rewritten
    assert packaging.prefix_root_paths(rewritten, "/furatena") == rewritten


def test_large_sidecar_scoping_only_changes_url_fields() -> None:
    source = (
        '{"otherurl":"/unchanged","image_href" : "/image/","next_url":"/docs/",'
        '"nested":{"self":"/","src":"/unchanged","href":"//external","url":"/guide/"}}'
    )
    assert packaging.prefix_root_paths(source, "/manual") == (
        '{"otherurl":"/unchanged","image_href" : "/manual/image/","next_url":"/manual/docs/",'
        '"nested":{"self":"/manual/","src":"/unchanged","href":"//external","url":"/manual/guide/"}}'
    )


def test_prefix_markdown_links_preserves_code() -> None:
    source = "[Docs](/docs/) and `[raw](/raw/)`\n```md\n[example](/example/)\n```\n"

    rewritten = packaging.prefix_markdown_links(source, "furatena/")

    assert "[Docs](/furatena/docs/)" in rewritten
    assert "`[raw](/raw/)`" in rewritten
    assert "[example](/example/)" in rewritten


def test_prune_stale_files_supports_target_filters_and_preserves(tmp_path: Path) -> None:
    kept = tmp_path / "pages" / "keep.html"
    stale = tmp_path / "pages" / "stale.html"
    unrelated = tmp_path / "pages" / "metadata.json"
    preserved = tmp_path / "pages" / "manifest.html"
    for path in (kept, stale, unrelated, preserved):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(path.name, encoding="utf-8")

    removed = packaging.prune_stale_files(
        tmp_path / "pages",
        {kept},
        suffixes=(".html",),
        preserve=frozenset({Path("manifest.html")}),
    )

    assert removed == 1
    assert kept.is_file()
    assert not stale.exists()
    assert unrelated.is_file()
    assert preserved.is_file()


def test_lifecycle_gate_is_shared_and_target_specific(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        packaging,
        "check_lifecycle_sources",
        lambda _catalog: (["docs/bad.md: invalid visibility"], ["docs/warn.md: missing owner"]),
    )

    with pytest.raises(packaging.PackagingLifecycleError) as exc_info:
        packaging.validate_packaging_lifecycle(object(), target="catalog freeze")

    assert exc_info.value.target == "catalog freeze"
    assert exc_info.value.errors == ["docs/bad.md: invalid visibility"]
    assert exc_info.value.warnings == ["docs/warn.md: missing owner"]
    assert str(exc_info.value) == "catalog freeze blocked by lifecycle safety checks"

    assert packaging.validate_packaging_lifecycle(
        object(),
        target="static export",
        allow_errors=True,
    ) == ([], [])


def test_static_lifecycle_error_keeps_legacy_constructor() -> None:
    error = StaticExportLifecycleError(["error"], ["warning"])

    assert error.target == "static export"
    assert error.errors == ["error"]
    assert error.warnings == ["warning"]


def test_prefix_markdown_reference_definitions() -> None:
    source = """[a]: </guide/> "Guide"
[b]: /pages?q=1#intro
[c]: //cdn.example.net
[^4]: /literal/
~~~
[d]: /sample/
~~~
"""
    expected = source.replace("</guide/>", "</manual/guide/>").replace("/pages?", "/manual/pages?")
    assert packaging.prefix_markdown_links(source, "/manual") == expected
    assert packaging.prefix_markdown_links(expected, "/manual") == expected


def test_markdown_download_preserves_nested_example_fences() -> None:
    for marker in ("````", "~~~~"):
        example = (
            f"{marker}markdown\n"
            "1. Run this command\n\n   ```sh\n   echo hello\n\n"
            "[guide]: /guide\n"
            "~~~\n"
            f"{marker}text\n"
            "[Example](/sample)\n"
            f"{marker}{marker[0]}  \n"
        )
        source = example + "[actual]: /actual\n[Read](/read)\n"
        assert packaging.prefix_markdown_links(source, "/manual") == (
            example + "[actual]: /manual/actual\n[Read](/manual/read)\n"
        )


@pytest.mark.parametrize("prefix", ["", "/manual/", "/日本語"])
def test_compact_projection_matches_scoped_response(prefix: str) -> None:
    import json

    source = json.dumps(
        {
            "url": "/manual/",
            "page_url": "/manual/page",
            "otherurl": "/outside",
            "self": "//remote.example.com",
            "href": "/manual?q=test",
            "page_href": "/guide/#first",
            "body": """🦉 <a href='/guide/'>Start</a> <img SRC='/manual/pic'> <b other='/skip'>""",
            "more": ["nested", {"url": "/日本語/"}],
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    routes = frozenset({"/manual/"})
    expected = packaging.prefix_root_paths(source, prefix, routes=routes)
    assert packaging._prefix_compact_json(source.encode(), prefix, routes) == expected.encode()


def test_compact_projection_keeps_responsive_html_and_literal_code() -> None:
    import json

    raw = json.dumps(
        {"url": "/page/", "body": """<img srcset='/a.png 1x, /b.png 2x'> {"url":"/literal"}"""},
        separators=(",", ":"),
    )
    result = packaging._prefix_compact_json(raw.encode(), "/manual", frozenset())
    assert json.loads(result) == {
        "url": "/manual/page/",
        "body": """<img srcset='/manual/a.png 1x, /manual/b.png 2x'> {"url":"/literal"}""",
    }


def test_streamed_corpus_preserves_unicode_breaks_fences_and_inline_code() -> None:
    from io import StringIO

    text = (
        "🚀 [Start](/guide/)\r\n````md\n[Sample](/private/)\n```\n[Still code](/skip/)\n"
        "````\n`[Code](/skip/)` [Page](/日本語/)\u2028[ref]: /guide/\n"
    )
    lines = (part for line in StringIO(text) for part in line.splitlines(keepends=True))
    streamed = "".join(packaging._scoped_markdown_lines(lines, "/manual", frozenset()))
    assert streamed == packaging.prefix_markdown_links(text, "/manual")
    assert streamed == text.replace("/guide/", "/manual/guide/").replace(
        "/日本語/", "/manual/日本語/"
    )
