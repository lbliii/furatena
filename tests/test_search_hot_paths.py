"""Regression guards for profiled index and search hot paths."""

from __future__ import annotations

from dataclasses import replace

import pytest

from furatena.catalog import search as search_module
from furatena.catalog.models import DocNode, TocEntry
from furatena.catalog.sources import parse as parse_module


def _node(index: int) -> DocNode:
    return DocNode(
        url=f"/docs/page-{index}/",
        slug=f"docs/page-{index}",
        title=f"Page {index}",
        description="",
        layout="doc",
        weight=index,
        section="docs",
        tags=frozenset(),
        body_md=f"# Page {index}\n\nNeedle body.",
        body_html="",
        toc=(),
        source_path=f"docs/page-{index}.md",
        meta={},
        body_text="Needle body.",
    )


def test_search_builds_snippets_only_for_returned_hits(monkeypatch) -> None:
    nodes = [_node(index) for index in range(30)]
    snippet_calls: list[str] = []

    def snippet(node, *_args, **_kwargs) -> str:
        snippet_calls.append(node.node_id)
        return node.body_text

    monkeypatch.setattr(search_module, "_snippet", snippet)
    monkeypatch.setattr(
        search_module,
        "plain_text",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("body_text ignored")),
    )

    hits = search_module.search_nodes(nodes, "needle", limit=5)

    assert [hit.node.weight for hit in hits] == [0, 1, 2, 3, 4]
    assert len(snippet_calls) == 5


def test_explicit_frontmatter_is_loaded_once(monkeypatch) -> None:
    calls = 0
    load = parse_module.yaml.load

    def counted_safe_load(source: str, Loader):
        nonlocal calls
        calls += 1
        assert Loader in {parse_module.yaml.SafeLoader, parse_module._FAST_SAFE_LOADER}
        return load(source, Loader)

    monkeypatch.setattr(parse_module.yaml, "load", counted_safe_load)
    meta, body = parse_module.parse_source_text(
        "---\ntitle: Fast\nweight: 2\n---\n\n# Body\n",
        content_format="patitas-markdown",
    )

    assert calls == 1
    assert meta == {"title": "Fast", "weight": 2.0}
    assert body == "# Body"


def test_title_word_precedes_substrings_in_module_paths() -> None:
    module = replace(
        _node(0),
        title="project.targets",
        slug="api/project/targets",
        url="/api/project/targets/",
        source_path="project/targets.py",
        description="Deploy targets",
        body_text="Publish to a target",
    )
    guide = replace(_node(1), title="Get Started")
    exact = replace(_node(2), title="Get")
    hits = search_module.search_nodes([module, guide, exact], "GET")
    assert [hit.node for hit in hits] == [exact, guide, module]
    assert search_module.search_nodes([guide, module], "project.targets")[0].node == module


def test_page_names_and_short_words_are_ranked_before_truncation() -> None:
    install = replace(
        _node(1),
        title="Install bengal-pkg with Python",
        url="/docs/get-started/installation/",
        body_text="python -m pip install bengal-pkg",
        toc=(TocEntry("verify", "Verify", 2),),
    )
    other = replace(_node(0), title="Pipeline", url="/installation/desktop/?q=install")
    guide = replace(_node(2), title="Python CLI commands", url="/docs/reference/cli/")
    module = replace(_node(3), title="pkg.cli", url="/api/pkg/cli/")
    tutorial = replace(_node(4), title="Build an install wizard", url="/docs/wizard/")
    verify = replace(_node(5), title="pkg.verify", url="/api/pkg/verify/")
    literal = replace(_node(6), title="Install")
    assert search_module.search_nodes([install, literal], "install", limit=1)[0].node == literal
    for query, expected in (
        ("installation", install),
        ("verify installation", install),
        ("How do I install pkg?", install),
        ("pip", install),
        ("cli", guide),
        ("pkg.cli", module),
        ("install wizard", tutorial),
    ):
        hits = search_module.search_nodes(
            [other, module, tutorial, install, guide, verify], query, limit=1
        )
        assert hits[0].node == expected, query


def test_header_fast_path_preserves_yaml_types_and_fallback(monkeypatch) -> None:
    header = "title: Guía rápida\nweight: 02\nsection_root: true\ndate: 2026-12-20\naliases:\n- /start/\n"
    expected = parse_module.yaml.safe_load(header)
    assert parse_module._load_header(header) == expected
    monkeypatch.setattr(parse_module, "_FAST_SAFE_LOADER", None)
    assert parse_module._load_header(header) == expected


def test_complex_header_uses_portable_loader(monkeypatch) -> None:
    monkeypatch.setattr(parse_module, "_FAST_SAFE_LOADER", object())
    for header in (
        'title: "One: two"',
        "nested:\n  key: value",
        "title: |\n  Keep me",
        "tags: [a, b]",
        "description:\n  nested: value",
        'tags:\n- "custom tag"',
        "tags:\n- &name Hello\n- *name",
        "title: First\n    deeper",
    ):
        assert parse_module._load_header(header) == parse_module.yaml.safe_load(header)


def test_wrapped_description_and_simple_tags_use_safe_accelerator(monkeypatch) -> None:
    header = (
        "description: View Datadog metrics,\n  logs and traces in one place.\n"
        "tags:\n- log collection\n- core-object\n- false\naliases:\n- /old-path/\n"
    )
    expected = parse_module.yaml.safe_load(header)
    loader = parse_module._FAST_SAFE_LOADER or parse_module.yaml.SafeLoader

    def unexpected_fallback(text: str) -> None:
        raise AssertionError(text)

    monkeypatch.setattr(parse_module, "_FAST_SAFE_LOADER", loader)
    monkeypatch.setattr(parse_module.yaml, "safe_load", unexpected_fallback)
    assert parse_module._load_header(header) == expected


def test_indexed_snippets_never_reopen_documents(monkeypatch) -> None:
    def unexpected_read(*args, **kwargs):
        raise AssertionError("Search reopened the indexed document")

    monkeypatch.setattr(search_module, "plain_text", unexpected_read)
    monkeypatch.setattr(search_module, "excerpt_text", unexpected_read)
    early = replace(_node(0), body_text="Intro\nNeedle in the indexed text.")
    late = replace(_node(1), body_text="prefix " * 60 + "Needle near the end.")
    described = replace(_node(2), description="Needle in the summary.")
    first, second, third = search_module.search_nodes([early, late, described], "needle")
    assert first.snippet == described.description
    assert second.snippet == "Intro Needle in the indexed text."
    assert third.snippet.startswith("…")
    assert third.snippet.endswith("Needle near the end.")
    assert len(third.snippet) <= 240


def test_search_without_indexed_text_still_extracts_markdown() -> None:
    node = replace(_node(0), body_text="", body_md="# Guide\n\nThe **needle** is here.")
    (hit,) = search_module.search_nodes([node], "needle")
    assert "needle" in hit.snippet and "**" not in hit.snippet


def test_search_fields_follow_page_revisions_and_live_metadata() -> None:
    from patitas import parse

    node = replace(_node(0), body_text="firstrevision")
    assert search_module.search_nodes([node], "firstrevision")
    updated = replace(node, body_text="secondrevision")
    assert not search_module.search_nodes([updated], "firstrevision")
    assert search_module.search_nodes([updated], "secondrevision")
    aliased = replace(node, meta={"aliases": ["movedalias"]})
    assert search_module.search_nodes([aliased], "movedalias")
    cleared = replace(aliased, meta={})
    assert not search_module.search_nodes([cleared], "movedalias")
    with pytest.raises(TypeError, match="immutable"):
        node.meta["aliases"] = ["movedalias"]
    fallback = replace(node, body_text="", body_md="")
    assert search_module.search_nodes(
        [fallback], "changing", documents={fallback.node_id: parse("changing")}
    )
    assert not search_module.search_nodes(
        [fallback], "changing", documents={fallback.node_id: parse("different")}
    )


def test_multilingual_plain_prose_keeps_safe_header_semantics(monkeypatch) -> None:
    header = (
        "title: Kubernetes\u3001\u30ed\u30b0\u3068\u30e1\u30c8\u30ea\u30af\u30b9\u3002\n"
        "description: Une vue d\u2019ensemble \u2014 services et logs !\n"
        "  Analytics \u201cmetrics\u201d\nweight: 04\n"
    )
    expected = parse_module.yaml.safe_load(header)
    loader = parse_module._FAST_SAFE_LOADER or parse_module.yaml.SafeLoader

    def fail_fallback(text: str) -> None:
        raise AssertionError(text)

    monkeypatch.setattr(parse_module, "_FAST_SAFE_LOADER", loader)
    monkeypatch.setattr(parse_module.yaml, "safe_load", fail_fallback)
    assert parse_module._load_header(header) == expected


def test_search_fallback_excerpt_is_computed_once_per_page(monkeypatch) -> None:
    from furatena.catalog import export

    node = replace(
        _node(1),
        body_text="",
        toc=(TocEntry("one", "One", 2), TocEntry("two", "Two", 2), TocEntry("three", "Three", 2)),
    )
    calls: list[str] = []
    original = export.excerpt_text

    def spy(*args, **kwargs):
        calls.append(args[0].slug)
        return original(*args, **kwargs)

    monkeypatch.setattr(export, "excerpt_text", spy)
    entry = export._search_entry(None, node, None, "", {})

    sections = entry["sections"]
    assert [section["anchor"] for section in sections] == ["one", "two", "three"]
    assert len({section["body"] for section in sections}) == 1
    assert sections[0]["body"]
    assert calls == [node.slug]


def test_parsed_bodies_are_reused_for_repeated_text_extraction(monkeypatch) -> None:
    from furatena.catalog import node_text
    from furatena.catalog.render import DocsRenderer

    node_text._PARSED_BODIES.clear()
    calls: list[str] = []
    original = DocsRenderer.parse

    def spy(self, body):
        calls.append(body)
        return original(self, body)

    monkeypatch.setattr(DocsRenderer, "parse", spy)
    body = "# Cached\n\nRepeated body.\n"
    first = node_text._document_and_source(_uncached_node(body), None, "")[0]
    second = node_text._document_and_source(_uncached_node(body), None, "")[0]
    third = node_text._document_and_source(_uncached_node(body), None, "")[0]

    assert first is second is third
    assert calls == [body]
    node_text._PARSED_BODIES.clear()


def test_parsed_body_cache_evicts_least_recently_used_entry(monkeypatch) -> None:
    from furatena.catalog import node_text

    node_text._PARSED_BODIES.clear()
    monkeypatch.setattr(node_text, "_PARSED_BODIES_LIMIT", 2)
    a, b, c = "# A\n", "# B\n", "# C\n"
    node_text._parse_body(a)
    node_text._parse_body(b)
    node_text._parse_body(a)
    node_text._parse_body(c)

    assert list(node_text._PARSED_BODIES) == [a, c]
    node_text._PARSED_BODIES.clear()


def test_parsed_body_cache_stays_bounded_under_concurrent_readers(monkeypatch) -> None:
    import threading

    from furatena.catalog import node_text

    node_text._PARSED_BODIES.clear()
    monkeypatch.setattr(node_text, "_PARSED_BODIES_LIMIT", 8)
    bodies = [f"# Body {index}\n\nText {index}.\n" for index in range(40)]
    expected = {body: node_text.DocsRenderer().parse(body)[0] for body in bodies}
    barrier = threading.Barrier(24)
    errors: list[BaseException] = []

    def worker(offset: int) -> None:
        try:
            barrier.wait()
            for step in range(200):
                body = bodies[(offset * 7 + step) % len(bodies)]
                assert node_text._parse_body(body) == expected[body]
                assert len(node_text._PARSED_BODIES) <= 8
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(24)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    assert len(node_text._PARSED_BODIES) <= 8
    node_text._PARSED_BODIES.clear()


def _uncached_node(body: str):
    from furatena.catalog.models import DocNode

    return DocNode(
        url="/docs/cached/",
        slug="docs/cached",
        title="Cached",
        description="",
        layout="doc",
        weight=1,
        section="docs",
        tags=frozenset(),
        body_md=body,
        body_html="",
        toc=(),
        source_path="docs/cached.md",
        meta={},
    )
