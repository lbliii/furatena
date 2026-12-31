"""Full, boosted, and targeted response-shape contracts."""

from __future__ import annotations

import asyncio
import hashlib
import html
import json
import os
import re
from pathlib import Path

import pytest
from chirp.testing import (
    RouteSmokeCase,
    TestClient,
    assert_route_smoke,
    transition_coverage,
    transition_observation,
)

import furatena.catalog.route_registrars as route_registrars
from furatena.catalog.docs_app import DocsApp
from furatena.catalog.runtime import ServeConfig, ServeMode
from furatena.cli.main import main

REPO = Path(__file__).resolve().parents[1]
APP_ROOT = REPO / "app"
_DOCUMENT_WRAPPERS = ("<!DOCTYPE", "<html", "<body")


@pytest.fixture(scope="module")
def docs_client() -> TestClient:
    docs = DocsApp.from_paths(
        APP_ROOT / "docs.yaml",
        repo_root=REPO,
        autodoc=False,
    )
    return TestClient(docs.create_app())


@pytest.fixture(scope="module")
def author_docs_client() -> TestClient:
    docs = DocsApp.from_paths(
        APP_ROOT / "docs.yaml",
        repo_root=REPO,
        autodoc=False,
        serve=ServeConfig(ServeMode.AUTHOR, None, False, True),
    )
    return TestClient(docs.create_app())


_DOCUMENT_PATH = "/docs/get-started/installation/"
_SEARCH_PATH = "/search?q=htmx"
_ERROR_SUGGEST_PATH = "/errors/suggest?q=routing"
_AUTHOR_DASHBOARD_PATH = "/docs/_author/dashboard"
_AUTHOR_STATUS_PATH = "/docs/_author/page.json?slug=docs/get-started&validate=1"

_DOCUMENT_ROUTE_ID = "route:GET:%2Fdocs%2F%7Bslug%3Apath%7D"
_SEARCH_ROUTE_ID = "route:GET:%2Fsearch"
_ERROR_SUGGEST_ROUTE_ID = "route:GET:%2Ferrors%2Fsuggest"
_AUTHOR_DASHBOARD_ROUTE_ID = "route:GET:%2Fdocs%2F_author%2Fdashboard"
_AUTHOR_STATUS_ROUTE_ID = "route:GET:%2Fdocs%2F_author%2Fpage.json"

_DOCUMENT_PAGE_ROOT_TRANSITION = (
    "transition:template_block:template%3Aviews%252Fdoc.html:block%3Aviews%252Fdoc.html%3Apage_root"
)
_DOCUMENT_PAGE_CONTENT_TRANSITION = (
    "transition:template_block:template%3Aviews%252Fdoc.html:"
    "block%3Aviews%252Fdoc.html%3Apage_content"
)
_SEARCH_PAGE_ROOT_TRANSITION = (
    "transition:template_block:template%3Asearch.html:block%3Asearch.html%3Apage_root"
)
_SEARCH_ROUTE_TEMPLATE_TRANSITION = (
    "transition:route_template:route%3AGET%3A%252Fsearch:template%3Asearch.html"
)
_ERROR_SUGGEST_TRANSITION = (
    "transition:template_block:template%3Apartials%252Ferror_suggest_panel.html:"
    "block%3Apartials%252Ferror_suggest_panel.html%3Aerror_suggest_panel"
)
_ERROR_SUGGEST_ROUTE_TEMPLATE_TRANSITION = (
    "transition:route_template:route%3AGET%3A%252Ferrors%252Fsuggest:"
    "template%3Apartials%252Ferror_suggest_panel.html"
)
_AUTHOR_DASHBOARD_TRANSITION = (
    "transition:template_block:template%3Aviews%252Fauthor_dashboard.html:"
    "block%3Aviews%252Fauthor_dashboard.html%3Apage_root"
)
_AUTHOR_DASHBOARD_ROUTE_TEMPLATE_TRANSITION = (
    "transition:route_template:route%3AGET%3A%252Fdocs%252F_author%252Fdashboard:"
    "template%3Aviews%252Fauthor_dashboard.html"
)

_PUBLIC_ROUTE_SMOKE_CASES = (
    RouteSmokeCase(
        _DOCUMENT_PATH,
        mode="full_page",
        name="document-full",
        template="views/doc.html",
        block="page_root",
    ),
    RouteSmokeCase(
        _DOCUMENT_PATH,
        mode="boosted",
        name="document-boosted",
        template="views/doc.html",
        block="page_root",
        target="page-root",
    ),
    RouteSmokeCase(
        _DOCUMENT_PATH,
        mode="fragment",
        name="document-targeted",
        template="views/doc.html",
        block="page_content",
        target="page-content",
    ),
    RouteSmokeCase(
        _SEARCH_PATH,
        mode="full_page",
        name="search-full",
        template="search.html",
        block="page_root",
    ),
    RouteSmokeCase(
        _SEARCH_PATH,
        mode="boosted",
        name="search-boosted",
        template="search.html",
        block="page_root",
        target="page-root",
    ),
    RouteSmokeCase(
        _SEARCH_PATH,
        mode="fragment",
        name="search-targeted",
        template="search.html",
        block="search_results_panel",
        target="search-results-panel",
    ),
    RouteSmokeCase(
        _ERROR_SUGGEST_PATH,
        mode="fragment",
        name="error-suggestion-targeted",
        template="partials/error_suggest_panel.html",
        block="error_suggest_panel",
        target="error-suggest-panel",
    ),
)

_AUTHOR_ROUTE_SMOKE_CASES = (
    RouteSmokeCase(
        _AUTHOR_DASHBOARD_PATH,
        mode="full_page",
        name="author-dashboard-full",
        template="views/author_dashboard.html",
        block="page_root",
    ),
    RouteSmokeCase(
        _AUTHOR_STATUS_PATH,
        mode="fragment",
        name="author-status-targeted",
        template="partials/author_chrome.html",
        block="author_chrome",
        target="author-page-status",
    ),
)


_RESPONSE_MATRIX = (
    pytest.param(
        "/docs/get-started/installation/",
        {},
        ("<!DOCTYPE html>", "<html", "<body", 'id="page-root"', "chirp-theme-docs-layout__article"),
        ('aria-labelledby="component-button-links"',),
        id="document-full",
    ),
    pytest.param(
        "/docs/reference/components/",
        {},
        (
            'aria-labelledby="component-button-links"',
            'id="component-button-links"',
            "chirp-theme-directive-admonition",
            "<fura-doc-tabs",
        ),
        (),
        id="component-reference-full",
    ),
    pytest.param(
        "/docs/get-started/installation/",
        {"HX-Request": "true", "HX-Boosted": "true"},
        ('id="page-root"', "chirp-theme-docs-layout__article", "hx-swap-oob"),
        _DOCUMENT_WRAPPERS,
        id="document-boosted",
    ),
    pytest.param(
        "/docs/get-started/installation/",
        {"HX-Request": "true", "HX-Target": "page-content"},
        ('id="page-content"', "chirp-theme-docs-layout__article"),
        (*_DOCUMENT_WRAPPERS, 'id="page-root"', "hx-swap-oob"),
        id="document-targeted",
    ),
    pytest.param(
        "/search?q=htmx",
        {},
        ("<!DOCTYPE html>", "<html", "<body", 'id="page-root"', 'id="search-results-panel"'),
        (),
        id="search-full",
    ),
    pytest.param(
        "/search?q=htmx",
        {"HX-Request": "true", "HX-Boosted": "true"},
        ('id="page-root"', "search-workspace__header", 'id="search-results-panel"'),
        _DOCUMENT_WRAPPERS,
        id="search-boosted",
    ),
    pytest.param(
        "/search?q=htmx",
        {"HX-Request": "true", "HX-Target": "search-results-panel"},
        ('id="search-results-panel"', "hx-swap-oob"),
        (*_DOCUMENT_WRAPPERS, 'id="page-root"', "search-workspace__header"),
        id="search-targeted",
    ),
)


@pytest.mark.parametrize(("url", "headers", "required", "forbidden"), _RESPONSE_MATRIX)
def test_response_shape_matrix(
    docs_client: TestClient,
    url: str,
    headers: dict[str, str],
    required: tuple[str, ...],
    forbidden: tuple[str, ...],
) -> None:
    async def _fetch():
        if headers.get("HX-Boosted") == "true":
            return await docs_client.boosted(url, target="page-root")
        return await docs_client.get(url, headers=headers)

    response = asyncio.run(_fetch())
    assert response.status == 200
    for marker in required:
        assert marker in response.text
    for marker in forbidden:
        assert marker not in response.text


def test_boosted_oob_targets_exist_in_the_persistent_shell(docs_client: TestClient) -> None:
    """htmx logs oobErrorNoTarget when a boosted fragment names a missing id."""

    async def _fetch() -> tuple[str, str]:
        full = await docs_client.get(_DOCUMENT_PATH)
        boosted = await docs_client.boosted(_DOCUMENT_PATH, target="page-root")
        return full.text, boosted.text

    full, boosted = asyncio.run(_fetch())
    assert 'id="chirp-shell-actions"' in full
    assert 'id="head_meta_oob"' in full
    assert 'id="error_meta_oob"' in full
    assert full.index('id="chirp-shell-actions"') > full.index('id="main"')
    assert 'class="fura-card__header-content"' in full
    assert "fura-search-runtime.js" in full
    search_runtime = (
        REPO / "src/furatena/catalog/browser_assets/js/fura-search-runtime.js"
    ).read_text(encoding="utf-8")
    assert 'event.key === "/"' in search_runtime
    for tag in re.findall(r"<[^>]*\shx-swap-oob[^>]*>", boosted):
        match = re.search(r'\sid="([^"]+)"', tag)
        assert match, tag
        assert f'id="{match.group(1)}"' in full, match.group(1)


def test_public_route_smoke_reports_compiled_transition_evidence(
    docs_client: TestClient,
) -> None:
    responses = asyncio.run(assert_route_smoke(docs_client, _PUBLIC_ROUTE_SMOKE_CASES))

    document_full = transition_observation(responses[(_DOCUMENT_PATH, "full_page")])
    document_boosted = transition_observation(responses[(_DOCUMENT_PATH, "boosted")])
    document_targeted = transition_observation(responses[(_DOCUMENT_PATH, "fragment")])
    search_full = transition_observation(responses[(_SEARCH_PATH, "full_page")])
    search_boosted = transition_observation(responses[(_SEARCH_PATH, "boosted")])
    search_targeted = transition_observation(responses[(_SEARCH_PATH, "fragment")])
    error_targeted = transition_observation(responses[(_ERROR_SUGGEST_PATH, "fragment")])

    assert document_full.route_id == _DOCUMENT_ROUTE_ID
    assert document_full.compiled_transition_ids == (_DOCUMENT_PAGE_ROOT_TRANSITION,)
    assert document_boosted.route_id == _DOCUMENT_ROUTE_ID
    assert document_boosted.request_mode == "boosted"
    assert document_boosted.mode_tags == ("boosted", "oob")
    assert document_targeted.route_id == _DOCUMENT_ROUTE_ID
    assert document_targeted.compiled_transition_ids == (_DOCUMENT_PAGE_CONTENT_TRANSITION,)

    assert search_full.route_id == _SEARCH_ROUTE_ID
    assert search_full.compiled_transition_ids == (
        _SEARCH_ROUTE_TEMPLATE_TRANSITION,
        _SEARCH_PAGE_ROOT_TRANSITION,
    )
    assert search_boosted.route_id == _SEARCH_ROUTE_ID
    assert search_boosted.request_mode == "boosted"
    assert search_targeted.route_id == _SEARCH_ROUTE_ID
    assert search_targeted.mode_tags == ("targeted", "oob")

    assert error_targeted.route_id == _ERROR_SUGGEST_ROUTE_ID
    assert error_targeted.compiled_transition_ids == (
        _ERROR_SUGGEST_ROUTE_TEMPLATE_TRANSITION,
        _ERROR_SUGGEST_TRANSITION,
    )

    coverage = transition_coverage(
        responses,
        expected_modes=("normal", "boosted", "targeted", "oob"),
        expected_transition_ids=(
            _DOCUMENT_PAGE_ROOT_TRANSITION,
            _DOCUMENT_PAGE_CONTENT_TRANSITION,
            _SEARCH_PAGE_ROOT_TRANSITION,
            _ERROR_SUGGEST_TRANSITION,
        ),
    )
    assert coverage.complete, coverage.summary()


def test_author_route_smoke_reports_compiled_transition_evidence(
    author_docs_client: TestClient,
) -> None:
    responses = asyncio.run(assert_route_smoke(author_docs_client, _AUTHOR_ROUTE_SMOKE_CASES))

    dashboard = transition_observation(responses[(_AUTHOR_DASHBOARD_PATH, "full_page")])
    status = transition_observation(responses[(_AUTHOR_STATUS_PATH, "fragment")])

    assert dashboard.route_id == _AUTHOR_DASHBOARD_ROUTE_ID
    assert dashboard.compiled_transition_ids == (
        _AUTHOR_DASHBOARD_ROUTE_TEMPLATE_TRANSITION,
        _AUTHOR_DASHBOARD_TRANSITION,
    )
    assert status.route_id == _AUTHOR_STATUS_ROUTE_ID
    assert status.request_mode == "targeted"

    coverage = transition_coverage(
        responses,
        expected_modes=("normal", "targeted"),
        expected_transition_ids=(_AUTHOR_DASHBOARD_TRANSITION,),
    )
    assert coverage.complete, coverage.summary()


def test_route_smoke_failure_names_render_context(docs_client: TestClient) -> None:
    class FullDocumentLeak:
        async def fragment(self, path: str, **_kwargs: object):
            return await docs_client.get(path)

    case = RouteSmokeCase(
        _DOCUMENT_PATH,
        mode="fragment",
        name="document-targeted",
        template="views/doc.html",
        block="page_content",
        target="page-content",
    )

    with pytest.raises(AssertionError) as caught:
        asyncio.run(assert_route_smoke(FullDocumentLeak(), (case,)))

    failure = str(caught.value)
    for detail in (
        f"path={_DOCUMENT_PATH!r}",
        "intent=fragment",
        "name='document-targeted'",
        "template='views/doc.html'",
        "block='page_content'",
        "target='page-content'",
        "observed_shape='full_document'",
    ):
        assert detail in failure


def test_content_route_head_matches_get_metadata(
    docs_client: TestClient,
) -> None:
    async def _fetch():
        get_response = await docs_client.get("/docs/get-started/installation/")
        head_response = await docs_client.request("HEAD", "/docs/get-started/installation/")
        return get_response, head_response

    get_response, head_response = asyncio.run(_fetch())
    assert head_response.status == get_response.status == 200
    assert head_response.content_type == get_response.content_type
    assert head_response.header("Last-Modified") == get_response.header("Last-Modified")


@pytest.mark.parametrize(
    ("url", "heading"),
    (
        (
            "/index.md",
            "# The docs platform your agent runs end to end.",
        ),
        ("/product.md", "# Draft, publish, test, and fix your docs."),
        ("/product/testing.md", "# Test your docs with real questions."),
        ("/use-cases/release-checks.md", "# Catch a search regression before release."),
        ("/use-cases.md", "# Where do readers get stuck?"),
        ("/docs.md", "# Furatena documentation"),
        ("/docs/get-started/installation.md", "# Installation"),
        ("/docs/get-started/installation/index.md", "# Installation"),
    ),
)
def test_content_pages_expose_markdown_aliases(
    docs_client: TestClient,
    url: str,
    heading: str,
) -> None:
    async def _fetch():
        return await docs_client.get(url)

    response = asyncio.run(_fetch())
    assert response.status == 200
    assert response.content_type.startswith("text/markdown")
    assert heading in response.text
    assert "<!DOCTYPE html>" not in response.text


@pytest.mark.parametrize(
    ("accept", "content_type"),
    (
        ("text/markdown", "text/markdown"),
        ("text/markdown, text/html;q=0.5", "text/markdown"),
        ("text/html, text/markdown;q=0.5", "text/html"),
        ("text/markdown;q=0", "text/html"),
        ("text/*", "text/html"),
        ("*/*", "text/html"),
    ),
)
def test_content_pages_negotiate_markdown_when_explicitly_preferred(
    docs_client: TestClient,
    accept: str,
    content_type: str,
) -> None:
    async def _fetch():
        return await docs_client.get(
            "/docs/get-started/installation/",
            headers={"Accept": accept},
        )

    response = asyncio.run(_fetch())
    assert response.status == 200
    assert response.content_type.startswith(content_type)
    if content_type == "text/markdown":
        assert response.header("Vary") == "Accept"
        assert response.text.startswith("# Installation")
        assert "<!DOCTYPE html>" not in response.text
    else:
        assert "<!DOCTYPE html>" in response.text


def test_home_page_supports_markdown_content_negotiation(docs_client: TestClient) -> None:
    async def _fetch():
        return await docs_client.get("/", headers={"Accept": "text/markdown"})

    response = asyncio.run(_fetch())
    assert response.status == 200
    assert response.content_type.startswith("text/markdown")
    assert response.header("Vary") == "Accept"
    assert response.text.startswith("# The docs platform your agent runs end to end.")


def test_home_markdown_carries_the_rendered_guide_and_search_examples(
    docs_client: TestClient,
) -> None:
    async def _fetch() -> tuple[str, str]:
        page = await docs_client.get("/")
        markdown = await docs_client.get("/index.md")
        assert page.status == markdown.status == 200
        return page.text, markdown.text

    page, markdown = asyncio.run(_fetch())
    article = page.split('<article class="gilded"', 1)[1].split("</article>", 1)[0]
    # Compare the actual cards and recorded answers, including the inactive tabs.
    text = re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", markdown).replace("`", "")
    text = " ".join(text.split())
    for tag in ("h2", "h3", "p", "code", "summary"):
        blocks = re.findall(rf"<{tag}\b[^>]*>(.*?)</{tag}>", article, re.S)
        assert blocks, tag
        for block in blocks:
            value = html.unescape(re.sub(r"<[^>]+>", "", block.replace("<br>", " "))).replace(
                "`", ""
            )
            assert " ".join(value.split()) in text
    cases = re.findall(r'<section id="answer-[^"]+".*?</section>', article, re.S)
    assert cases
    for case in cases:
        question = html.unescape(case.split("<h3 ", 1)[1].split(">", 1)[1].split("</h3>", 1)[0])
        heading = f"### {question}\n"
        assert heading in markdown
        answer = markdown.split(heading, 1)[1].split("\n#", 1)[0].replace("**", "")
        ranks = re.findall(r'<div class="micro">(.*?)</div>', case, re.S)
        assert len(ranks) == 2, question
        for rank in ranks:
            label = " ".join(re.sub(r"<[^>]+>", "", rank).split())
            assert label in answer, (question, label)
    for href in re.findall(r'<a [^>]*href="(/[^"]*)"', article):
        assert f"]({href})" in markdown


def test_content_pages_advertise_agent_discovery_resources(docs_client: TestClient) -> None:
    async def _fetch():
        return await docs_client.get("/docs/get-started/installation/")

    response = asyncio.run(_fetch())
    assert response.status == 200
    assert 'id="fura-llms-index"' in response.text
    assert 'href="/llms.txt"' in response.text
    assert 'id="fura-page-markdown"' in response.text
    assert response.text.index("data-reader-article") < response.text.index('id="search-modal"')
    before_nav = response.text.split('id="gilded-links"', 1)[0]
    summary = before_nav.partition('<aside id="fura-agent-discovery" hidden>')[2].partition(
        "</aside>"
    )[0]
    description = re.search(
        r'id="fura-doc-description" name="description" content="([^"]+)"', response.text
    )
    assert description and description[1] in summary
    assert "/docs/get-started/installation.md" in summary
    assert "For AI agents: a complete documentation index" in summary


def test_markdown_pages_include_agent_discovery_directive(docs_client: TestClient) -> None:
    async def _fetch():
        return await docs_client.get("/docs/get-started/installation.md")

    response = asyncio.run(_fetch())
    assert response.status == 200
    assert response.content_type.startswith("text/markdown")
    assert "complete documentation index is available at [llms.txt](/llms.txt)" in response.text


def test_content_pages_support_http_conditional_requests(docs_client: TestClient) -> None:
    async def _fetch():
        html = await docs_client.get("/docs/get-started/installation/")
        markdown = await docs_client.get("/docs/get-started/installation.md")
        html_cached = await docs_client.get(
            "/docs/get-started/installation/",
            headers={"If-Modified-Since": "Thu, 09 Jul 2099 00:00:00 GMT"},
        )
        markdown_cached = await docs_client.get(
            "/docs/get-started/installation.md",
            headers={"If-None-Match": markdown.header("ETag") or ""},
        )
        return html, markdown, html_cached, markdown_cached

    html, markdown, html_cached, markdown_cached = asyncio.run(_fetch())
    assert html.status == 200
    assert html.header("Last-Modified") is None
    assert html.header("ETag") is None
    assert markdown.header("Last-Modified")
    assert markdown.header("ETag")
    assert html_cached.status == 200
    assert html_cached.header("Last-Modified") is None
    assert html_cached.header("ETag") is None

    initial_csp_nonce = re.search(r"'nonce-([^']+)'", html.header("Content-Security-Policy") or "")
    refreshed_csp_nonce = re.search(
        r"'nonce-([^']+)'", html_cached.header("Content-Security-Policy") or ""
    )
    assert initial_csp_nonce is not None
    assert refreshed_csp_nonce is not None
    assert initial_csp_nonce.group(1) != refreshed_csp_nonce.group(1)
    inline_nonces = re.findall(r'<script[^>]+\bnonce="([^"]+)"', html_cached.text)
    assert inline_nonces
    assert set(inline_nonces) == {refreshed_csp_nonce.group(1)}

    assert markdown_cached.status == 304
    assert not markdown_cached.body


def test_json_sidecars_support_etag_revalidation(docs_client: TestClient) -> None:
    async def _fetch():
        response = await docs_client.get("/catalog.json")
        cached = await docs_client.get(
            "/catalog.json",
            headers={"If-None-Match": response.header("ETag") or ""},
        )
        return response, cached

    response, cached = asyncio.run(_fetch())
    assert response.status == 200
    assert response.header("ETag")
    assert cached.status == 304
    assert not cached.body


def test_preview_public_reads_are_stateless_and_share_cacheable(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    app_root = tmp_path / "docs-site"
    main(["init", str(app_root), "--name", "Public Cache"])
    capsys.readouterr()
    main(["--app-root", str(app_root), "build", "--catalog-only", "--json"])
    assert json.loads(capsys.readouterr().out)["ok"] is True

    frozen = app_root / "frozen"
    docs = DocsApp.from_paths(
        app_root / "docs.yaml",
        repo_root=app_root,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, frozen, True, False),
    )
    first_client = TestClient(docs.create_app())
    second_client = TestClient(docs.create_app())

    async def _fetch():
        first_catalog = await first_client.get("/catalog.json")
        second_page = await second_client.get("/docs/get-started/")
        second_catalog = await second_client.get("/catalog.json")
        return first_catalog, second_page, second_catalog

    first_catalog, second_page, second_catalog = asyncio.run(_fetch())

    assert first_catalog.status == second_catalog.status == 200
    assert second_page.status == 200
    for response in (first_catalog, second_page, second_catalog):
        assert response.header("Set-Cookie") is None

    assert first_catalog.header("Cache-Control") == "public, max-age=0, must-revalidate"
    assert first_catalog.header("ETag")
    assert second_catalog.body == first_catalog.body
    assert second_catalog.header("ETag") == first_catalog.header("ETag")


def test_frozen_bulk_sidecars_serve_exact_bytes_in_preview_and_hybrid(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app_root = tmp_path / "docs-site"
    main(["init", str(app_root), "--name", "Frozen Bytes"])
    capsys.readouterr()
    main(["--app-root", str(app_root), "build", "--catalog-only", "--json"])
    assert json.loads(capsys.readouterr().out)["ok"] is True

    frozen = app_root / "frozen"
    sidecars = {
        "/catalog.json": "catalog.json",
        "/catalog/api-operations.json": "catalog/api-operations.json",
        "/search.json": "search.json",
        "/semantic.json": "semantic.json",
        "/structure.json": "structure.json",
        "/tools.json": "tools.json",
        "/llms.txt": "llms.txt",
        "/llms-full.txt": "llms-full.txt",
    }
    catalog_bytes = (frozen / "catalog.json").read_bytes()
    assert b'\n  "' not in catalog_bytes

    def _unexpected_serialization(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("frozen sidecar route rebuilt its payload")

    for name in (
        "api_operations_json",
        "build_structure_index",
        "catalog_graph",
        "llms_full_txt",
        "llms_index_txt",
        "search_json",
        "semantic_index_json",
        "tools_manifest",
    ):
        monkeypatch.setattr(route_registrars, name, _unexpected_serialization)

    async def _fetch(client: TestClient):
        responses = {url: await client.get(url) for url in sidecars}
        catalog = responses["/catalog.json"]
        cached = await client.get(
            "/catalog.json",
            headers={"If-None-Match": catalog.header("ETag") or ""},
        )
        filtered = await client.get("/search.json?q=absentfixtureword")
        return responses, cached, filtered

    docs = DocsApp.from_paths(
        app_root / "docs.yaml",
        repo_root=app_root,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, frozen, True, False),
    )
    responses, cached, filtered = asyncio.run(_fetch(TestClient(docs.create_app())))

    for url, relative_path in sidecars.items():
        expected = (frozen / relative_path).read_bytes()
        response = responses[url]
        assert response.status == 200
        assert response.body == expected
        assert response.header("ETag") == f'"{hashlib.sha256(expected).hexdigest()}"'
        assert response.header("Last-Modified")
        assert response.header("Cache-Control") == "public, max-age=0, must-revalidate"

    assert cached.status == 304
    assert not cached.body
    assert filtered.status == 200
    assert filtered.body != (frozen / "search.json").read_bytes()
    assert json.loads(filtered.text)["count"] == 0

    monkeypatch.undo()
    # Author and preview now use the same serialization. Change the actual
    # source to distinguish a live response from the previous snapshot.
    (app_root / "content/docs/after-freeze.md").write_text(
        "---\ntitle: Published after freeze\n---\n\nLive changes.\n"
    )
    author = DocsApp.from_paths(
        app_root / "docs.yaml",
        repo_root=app_root,
        autodoc=False,
        serve=ServeConfig(ServeMode.AUTHOR, None, False, False),
    )
    author_catalog = asyncio.run(TestClient(author.create_app()).get("/catalog.json"))
    assert author_catalog.status == 200
    assert b"Published after freeze" not in catalog_bytes
    assert "Published after freeze" in {
        row["title"] for row in json.loads(author_catalog.body)["pages"]
    }
    assert author_catalog.header("Cache-Control") is None


def test_meta_reports_deployed_build_identity(
    docs_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FURA_BUILD_GIT_SHA", "f9fd2413b7327d10f7b3f79b38ff1fc850f8cf0d")
    monkeypatch.setenv("FURA_DISTRIBUTION", "private-image")
    monkeypatch.setenv("FURA_IMAGE_CHANNEL", "stable")
    monkeypatch.setenv("FURA_IMAGE_DIGEST", f"sha256:{'a' * 64}")
    monkeypatch.setenv("FURA_IMAGE_VERSION", "1.2.3")

    async def _fetch():
        return await docs_client.get("/meta.json")

    response = asyncio.run(_fetch())
    payload = json.loads(response.text)
    build = payload["build"]
    assert build["distribution"] == "private-image"
    assert build["git_sha"] == "f9fd2413b7327d10f7b3f79b38ff1fc850f8cf0d"
    assert build["image"] == {
        "channel": "stable",
        "digest": f"sha256:{'a' * 64}",
        "version": "1.2.3",
    }
    assert build["packages"]["bengal-chirp"]
    assert build["packages"]["bengal-pounce"]
    assert build["freeze_fingerprint"]


@pytest.mark.parametrize(
    "headers",
    (
        {},
        {"HX-Request": "true", "HX-Boosted": "true"},
    ),
)
def test_catalog_responses_front_load_content_before_navigation(
    docs_client: TestClient,
    headers: dict[str, str],
) -> None:
    async def _fetch():
        return await docs_client.get(
            "/docs/get-started/installation/",
            headers=headers,
        )

    response = asyncio.run(_fetch())
    article = response.text.index("chirp-theme-docs-layout__article")
    sidebar = response.text.index('id="docs-sidebar"')
    toc = response.text.index('id="toc-panel"')
    assert article < sidebar < toc
    assert article / len(response.text) < 0.2


def test_publishing_example_agrees_with_published_quickstart(docs_client: TestClient) -> None:
    async def _read(path: str) -> str:
        response = await docs_client.get(path)
        assert response.status == 200
        return response.text

    home = asyncio.run(_read("/"))
    assert 'href="/platform/"' in home
    page = asyncio.run(_read("/platform/"))
    markdown = asyncio.run(_read("/docs/get-started/quickstart.md"))
    index = asyncio.run(_read("/llms/furatena.txt"))
    panels = re.findall(r'<section class="fura-tab-panel">(.*?)</section>', page, re.S)
    assert len(panels) == 3
    web, source, catalog = panels
    excerpt = re.search(r"<pre[^>]*><code[^>]*>(.*?)</code>", source, re.S)
    assert excerpt is not None
    snippet = html.unescape(re.sub(r"<[^>]+>", "", excerpt.group(1))).strip()
    assert snippet.startswith("## Start the server")
    assert "uv run fura serve" in snippet and "uv run fura serve" in web
    assert snippet in markdown
    prefix = "- [Furatena Quickstart for live Markdown preview]("
    entry = next(line for line in index.splitlines() if line.startswith(prefix))
    target, summary = entry.removeprefix(prefix).split("): ", 1)
    assert f'href="{target}" hx-boost="false"' in source
    assert f"<p>{summary}</p>" in catalog


def test_railway_git_build_receipt_is_independent_of_runtime_variables(
    docs_client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from furatena.catalog import build_identity

    receipt = tmp_path / "railway-build"
    monkeypatch.setattr(build_identity, "_RAILWAY_BUILD", receipt)
    monkeypatch.setenv("FURA_CONTENT_STATE_ROOT", str(tmp_path))
    monkeypatch.delenv("FURA_CONTENT_REPOSITORY", raising=False)
    monkeypatch.delenv("FURA_ACTIVE_CONTENT_GENERATION", raising=False)
    monkeypatch.setenv("FURA_BUILD_GIT_SHA", "b" * 40)
    monkeypatch.setenv("RAILWAY_GIT_COMMIT_SHA", "c" * 40)
    monkeypatch.setenv("FURA_DISTRIBUTION", "private-image")
    receipt.write_text("b" * 40 + "\n" + "d" * 64 + "  /app/app/frozen/catalog.json\n")

    async def fetch():
        return json.loads((await docs_client.get("/meta.json")).text)["build"]

    build = asyncio.run(fetch())
    assert build["distribution"] == "source"
    assert build["railway"] == {"build_commit": "b" * 40, "deployment_commit": "c" * 40}
    assert build["content"] == {
        "status": "embedded",
        "generation": None,
        "resolved_ref": "b" * 40,
        "catalog_sha256": "d" * 64,
    }
    monkeypatch.setenv("FURA_CONTENT_REPOSITORY", "https://example.org/docs.git")
    assert asyncio.run(fetch())["content"]["status"] == "unknown"
    receipt.write_text("broken")
    assert "railway" not in asyncio.run(fetch())


def test_frozen_sidecar_cache_observes_atomic_swaps_and_bounds_memory(tmp_path: Path) -> None:
    from furatena.catalog.frozen_artifacts import FrozenArtifactStore

    root = tmp_path / "frozen"
    root.mkdir()
    store = FrozenArtifactStore(root, max_cache_bytes=6)

    def read(name: str) -> bytes:
        response = store.response(name, content_type="text/plain")
        assert response is not None and isinstance(response.body, bytes)
        return response.body

    path = root / "a"
    path.write_bytes(b"old")
    original = path.stat()
    assert read("a") == b"old"
    replacement = root / "replacement"
    replacement.write_bytes(b"new")
    os.utime(replacement, ns=(original.st_atime_ns, original.st_mtime_ns))
    replacement.replace(path)
    assert read("a") == b"new"
    for key in ("b", "c", "large"):
        (root / key).write_bytes(key.encode() * 3)
    assert read("b") == b"bbb"
    assert read("a") == b"new"
    assert read("c") == b"ccc"
    assert read("large") == b"largelargelarge"
    assert list(store._cache) == ["a", "c"]
    outside = tmp_path / "outside"
    outside.write_bytes(b"private")
    (root / "escape").symlink_to(outside)
    assert store.response("escape", content_type="text/plain") is None


def test_frozen_mount_alias_and_copy_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from furatena.catalog.freeze import _write_catalog_shard_route_alias

    source = tmp_path / "mounts/docs/catalog.json"
    target = tmp_path / "catalog/mounts/docs.json"
    source.parent.mkdir(parents=True)
    source.write_bytes(b'{"pages":[]}')
    _write_catalog_shard_route_alias(tmp_path, "docs")
    assert target.samefile(source)

    def unavailable(*args: object) -> None:
        raise OSError("No hard links on this filesystem")

    monkeypatch.setattr(os, "link", unavailable)
    _write_catalog_shard_route_alias(tmp_path, "docs")
    assert not target.samefile(source)
    assert target.read_bytes() == source.read_bytes()
