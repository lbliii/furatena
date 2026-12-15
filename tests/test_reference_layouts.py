"""Section defaults and scoped request embeds across published reader surfaces."""

from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

import pytest

from furatena.catalog.models import DocNode
from furatena.catalog.render_context import RenderContextService
from furatena.cli.main import run_command


def test_reference_sections_and_embeds_on_static_subpaths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    site = tmp_path / "manual"
    run_command(["init", str(site), "--name", "Reader"])
    docs = site / "content/docs"
    section = docs / "tools"
    section.mkdir()
    (section / "_index.md").write_text(
        "---\ntitle: Tools\ncascade:\n  reference_layout: cli\n---\n"
    )
    (section / "commands.md").write_text("---\ntitle: Commands\n---\n\n## Commands\n")
    (section / "guide.md").write_text("""---
title: Guide
reference_layout: article
---

# Guide

## Before.

:::{api-playground} listBooks
:query: q=fiction
:::{/api-playground}

Between.

```api-playground
listBooks?q=science%20fiction
```

:::{api-playground} missing
:::{/api-playground}

:::{api-playground} listBooks
:query: host=example.org
:::{/api-playground}

```markdown
:::{api-playground} listBooks
:::{/api-playground}
```

## After.
""")
    (site / "config").mkdir(exist_ok=True)
    (site / "config/autodoc.yaml").write_text(
        "autodoc:\n  python: {enabled: false}\n  openapi: {enabled: true, output_prefix: rest, specs: [spec.yaml]}\n"
    )
    (site / "spec.yaml").write_text("""openapi: 3.1.0
info: {title: Library, version: 1.0.0}
paths:
  /books:
    get:
      operationId: listBooks
      parameters:
        - in: query
          name: q
          schema: {type: string, examples: [novels, mysteries]}
          example: novels
        - in: query
          name: available
          examples:
            yes: {value: true}
            no: {value: false}
            unsupported: {value: {password: never_render}}
      responses:
        '200':
          description: Success
          content:
            application/json:
              schema:
                oneOf:
                  - title: Books
                    properties:
                      books:
                        type: array
                        items: {$ref: '#/components/schemas/Book'}
                  - title: Summary
                    properties:
                      count: {type: integer}
components:
  schemas:
    Book:
      type: object
      required: [title]
      properties:
        title: {type: string, description: Book name}
        related: {$ref: '#/components/schemas/Book'}
        private_field: {type: string, writeOnly: true}
        extra: {$ref: 'https://example.org/external.json'}
        malformed: null
""")
    gateway = "https://gateway.example.org/_api/try-it"
    monkeypatch.setenv("FURA_PLAYGROUND_URL", gateway)
    args = ["--app-root", str(site), "export", "--base-path", "/manual"]
    run_command([*args, "--fresh"])
    public = site / "public"
    assert 'data-reference-layout="cli"' in (public / "docs/tools/commands/index.html").read_text()
    operation = (public / "rest/library/listbooks/index.html").read_text()
    assert 'data-reference-layout="api"' in operation
    assert operation.count('data-local-example="novels"') == 1
    assert 'data-local-example="mysteries"' in operation
    assert 'data-local-example="true"' in operation and 'data-local-example="false"' in operation
    assert "never_render" not in operation
    assert 'data-variant="Books"' in operation and 'data-variant="Summary"' in operation
    assert "4 nested fields" in operation and "Book name" in operation
    assert "private_field" not in operation and "external.json" not in operation
    guide = public / "docs/tools/guide/index.html"
    html = guide.read_text()
    assert html.count('id="guide"') == 1
    assert html.count("<h1 ") == 1
    assert "data-reference-layout=" not in html
    assert 'data-toc-item="#get-books"' not in html
    assert 'data-toc-item="#before"' in html and 'data-toc-item="#after"' in html
    assert html.count("API example unavailable") == 2
    assert html.count('class="fura-api-embed"') == 2
    assert (
        html.index("Before.")
        < html.index('id="api-embed-1"')
        < html.index("Between.")
        < html.index('id="api-embed-2"')
        < html.index("After.")
    )
    assert 'data-demo-value="science fiction"' in html
    assert 'href="/manual/rest/library/listbooks/#api-runtime"' in html
    assert 'data-operation-id="listBooks"' in html
    assert gateway in html
    assert "listBooks" in guide.with_suffix(".md").read_text()
    monkeypatch.delenv("FURA_PLAYGROUND_URL")
    run_command([*args, "--incremental"])
    assert gateway not in guide.read_text()
    assert 'id="api-embed-1"' in guide.read_text()


def test_guide_requires_one_readable_operation_in_its_own_namespace() -> None:
    node = DocNode(
        url="/guide/",
        slug="guide",
        title="Guide",
        description="",
        layout="doc",
        weight=1,
        section="",
        tags=frozenset(),
        body_md="",
        body_html='<pre><code class="language-api-playground">find?q=books</code></pre>',
        toc=(),
        source_path="guide.md",
    )
    op = replace(
        node,
        slug="operation",
        meta={
            "source": "autodoc",
            "source_provider": "openapi",
            "api_operation": {"operation_id": "find", "query_names": ["q"]},
        },
    )
    service = Mock(spec=RenderContextService)
    service.catalog = Mock(spec=["body_html"])
    service.catalog.body_html.return_value = node.body_html

    def resolved(*pages):
        return RenderContextService.playground_parts(service, node, list(pages))[1]["endpoint"]

    assert resolved(op) is op
    for query in ("q=first&q=second", "q=%ZZ", "q=%FF", "q", "q=one&amp;host=other"):
        service.catalog.body_html.return_value = node.body_html.replace("q=books", query)
        assert resolved(op) is None
    service.catalog.body_html.return_value = node.body_html
    assert resolved(op, replace(op, slug="copy")) is None
    for kwargs in ({"lang": "de"}, {"mount": "other"}, {"edition": "old"}):
        assert resolved(replace(op, **kwargs)) is None
    for state in ("private", "draft", "archived", "internal", "unlisted"):
        assert resolved(replace(op, meta={**op.meta, "visibility": state})) is None
