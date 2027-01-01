"""Python autodoc must preserve examples and publish portable source identities."""

from __future__ import annotations

import json
import shutil
from html.parser import HTMLParser
from pathlib import Path

from furatena.catalog.autodoc import generate_autodoc_nodes
from furatena.catalog.export import page_markdown
from furatena.cli.main import run_command

_PROMPT = ">>> cache = LRUCache[str, Template](maxsize=100)"
_SIGNATURE = "def load(cache: LRUCache[str, Template]) -> list[Template]"
_SOURCE = '''"""Cache examples.

Example:
    >>> cache = LRUCache[str, Template](maxsize=100)
    >>> if len(cache) < 3:
    ...     print("[text](wrong)")
    [text](wrong)
Result[str](literal)

See [the guide](/docs/get-started/).

~~~~markdown
>>> "[text](inside)"
~~~
~~~~
"""

def load(cache: LRUCache[str, Template]) -> list[Template]:
    """Load templates.

    Example:
        cache = LRUCache[str, Template](maxsize=99)
    """
'''


class _Article(HTMLParser):
    def __init__(self, body: str) -> None:
        super().__init__()
        self.links: list[str | None] = []
        self.code: list[str] = []
        self._literal = False
        self.feed(body)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            self.links.append(dict(attrs).get("href"))
        if tag == "code":
            self.code.append("")
            self._literal = True

    def handle_data(self, data: str) -> None:
        if self._literal:
            self.code[-1] += data

    def handle_endtag(self, tag: str) -> None:
        if tag == "code":
            self._literal = False


def _fixture(repo: Path) -> Path:
    src = repo / "src" / "sample"
    src.mkdir(parents=True)
    (src / "cache.py").write_text(_SOURCE)
    (src / "__init__.py").write_text('"""Public API."""')
    site = repo / "site"
    run_command(["init", str(site), "--name", "Portable"])
    (site / "config").mkdir(exist_ok=True)
    (site / "config" / "autodoc.yaml").write_text(
        "autodoc:\n  github_repo: org/sample\n  github_branch: trunk\n"
        "  python:\n    enabled: true\n    source_dirs: [../src/sample]\n"
    )
    return site


def test_typed_doctests_and_signatures_stay_literal(tmp_path: Path) -> None:
    site = _fixture(tmp_path)
    nodes = generate_autodoc_nodes(site / "config/autodoc.yaml", repo_root=site, workers=2)
    module = next(n for n in nodes if n.slug == "api/sample/cache")
    article = _Article(module.body_html)
    assert article.links == ["/docs/get-started/"]
    assert any(_PROMPT in code and "len(cache) < 3" in code for code in article.code)
    assert any('>>> "[text](inside)"' in code and "~~~" in code for code in article.code)
    assert any("LRUCache[str, Template](maxsize=99)" in code for code in article.code)
    assert _SIGNATURE in "".join(article.code)
    assert any("Result[str](literal)" in code for code in article.code)
    assert _PROMPT in module.body_md
    assert "&gt;&gt;&gt;" not in module.body_md


def test_docstring_fields_preserve_continuations_and_literal_examples(tmp_path: Path) -> None:
    site = _fixture(tmp_path)
    (tmp_path / "src/sample/cache.py").write_text(
        '''class Settings:
    """Options.

    Attributes:
        loader: Lookup provider
            with a fallback.
        enabled (bool): Set when ready.

    ```text
    Attributes:
        untouched: value
    ```
    """
'''
    )
    nodes = generate_autodoc_nodes(site / "config/autodoc.yaml", repo_root=site, workers=1)
    module = next(n for n in nodes if n.slug == "api/sample/cache")
    body = " ".join(module.body_html.split())
    assert "<li><code>loader</code>: Lookup provider with a fallback.</li>" in body
    assert "<li><code>enabled</code> (bool): Set when ready.</li>" in body
    assert any("    untouched: value" in code for code in _Article(body=module.body_html).code)


def test_declared_constructor_inputs_reach_static_reference(tmp_path: Path) -> None:
    site = _fixture(tmp_path)
    (tmp_path / "src/sample/cache.py").write_text(
        """from dataclasses import dataclass, field

@dataclass(kw_only=True)
class Settings:
    name: str
    enabled: bool = True
    keys: list = field(default_factory=list)
    state: str = field(init=False)

class Client:
    def __init__(self, key: str, /, *, enabled: bool = True):
        raise RuntimeError("never import")
"""
    )
    run_command(["--app-root", str(site), "build", "--full"])
    module = site / "public/api/sample/cache"
    code = "".join(_Article((module / "index.html").read_text()).code)
    markdown = (module / "index.md").read_text()
    for signature in (
        "Settings(*, name, enabled=True, keys=...)",
        "Client(key: str, /, *, enabled: bool = True)",
    ):
        assert signature in code
        assert signature in markdown
    assert "never import" not in code


def test_parameter_boundaries_reach_reader_and_agent_signatures(tmp_path: Path) -> None:
    site = _fixture(tmp_path)
    signatures = [
        "def get(key: str, fallback = None, /, count = 1, *, strict: bool = True)",
        "async def save(value, /, *items, target, **options) -> None",
        "def send(*, address: str)",
    ]
    (tmp_path / "src/sample/cache.py").write_text(
        "".join(f"{signature}: ...\n" for signature in signatures)
    )
    run_command(["--app-root", str(site), "build", "--full"])
    module = site / "public/api/sample/cache"
    code = "".join(_Article((module / "index.html").read_text()).code)
    markdown = (module / "index.md").read_text()
    for signature in signatures:
        assert signature in code
        assert signature in markdown


def test_public_and_frozen_autodoc_are_portable(tmp_path: Path) -> None:
    snapshots = []
    first = tmp_path / "first"
    second = tmp_path / "other/checkout"
    _fixture(first)
    (first / "src/sample/_private.py").write_text('"""Private module sentinel."""')
    # Keep file mtimes identical. They are published for authored Markdown.
    shutil.copytree(first, second)
    for repo in (first, second):
        site = repo / "site"
        run_command(["--app-root", str(site), "build", "--full", "--base-path", "/manual"])
        snapshot = {}
        for folder in (site / "public", site / "frozen"):
            shards = sorted((folder / "catalog/mounts").glob("*.json"))
            assert shards
            for path in (
                folder / "catalog.json",
                folder / "meta.json",
                folder / "search.json",
                *shards,
                *(folder / "mounts").glob("*/catalog.json"),
            ):
                data = path.read_text()
                assert str(repo) not in data
                assert "Private module sentinel" not in data
                assert "api/sample/_private" not in data
                snapshot[path.relative_to(site)] = json.loads(data)
            pages = snapshot[folder.relative_to(site) / "catalog.json"]["pages"]
            page = next(p for p in pages if p["slug"] == "api/sample/cache")
            assert page["source_path"] == page["provenance"]["path"] == "src/sample/cache.py"
            assert page["provenance"]["repo"] == "org/sample"
            assert page["provenance"]["ref"] == "trunk"
            assert _PROMPT in page["body_md"]
            prefix = "/manual" if folder.name == "public" else ""
            assert [link["href"] for link in page["content"]["links"]] == [
                f"{prefix}/docs/get-started/"
            ]
        page_dir = site / "public/api/sample/cache"
        article = _Article((page_dir / "index.html").read_text())
        assert "/manual/docs/get-started/" in article.links
        assert "maxsize=100" not in article.links
        assert any(_PROMPT in code for code in article.code)
        for ext in ("md", "txt"):
            assert _PROMPT in (page_dir / f"index.{ext}").read_text()
        snapshots.append(snapshot)
    assert snapshots[0] == snapshots[1]


def test_absolute_source_directory_and_doctest_first_line(tmp_path: Path) -> None:
    site = _fixture(tmp_path)
    module = tmp_path / "src/sample/cache.py"
    module.write_text(f'"""{_PROMPT}\n\nSee [help](/help/)."""')
    config = site / "config/autodoc.yaml"
    config.write_text(f'autodoc:\n  python:\n    source_dirs: ["{module.parent}"]\n')
    nodes = generate_autodoc_nodes(config, repo_root=tmp_path)
    assert all(str(tmp_path) not in node.body_md for node in nodes)
    page = next(n for n in nodes if n.slug == "api/sample/cache")
    assert page.source_path == "src/sample/cache.py"
    assert _PROMPT not in page.description
    assert _Article(page.body_html).links == ["/help/"]


def test_installed_package_uses_package_path(tmp_path: Path, monkeypatch) -> None:
    site = _fixture(tmp_path)
    package = tmp_path / ".venv/lib/site-packages/sample_external"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text('raise RuntimeError("must not be imported")')
    (package / "api.py").write_text(_SOURCE)
    monkeypatch.syspath_prepend(str(package.parent))
    config = site / "config/autodoc.yaml"
    config.write_text('autodoc:\n  python:\n    source_dirs: ["@sample_external"]\n')
    nodes = generate_autodoc_nodes(config, repo_root=tmp_path)
    page = next(n for n in nodes if n.slug == "api/sample_external/api")
    assert page.source_path == "sample_external/api.py"
    assert "@sample_external" in nodes[0].body_md


def test_rst_underline_and_unclosed_fence_do_not_hide_following_members(tmp_path: Path) -> None:
    site = _fixture(tmp_path)
    module = tmp_path / "src/sample/cache.py"
    module.write_text(
        '"""Public API.\n\nDetails\n~~~~~~~\n\nSee [guide](/guide/).\n\n'
        '~~~~python\n>>> Cache[str](literal)\n"""\n\ndef use() -> None: ...\n'
    )
    nodes = generate_autodoc_nodes(site / "config/autodoc.yaml", repo_root=site)
    page = next(n for n in nodes if n.slug == "api/sample/cache")
    article = _Article(page.body_html)
    assert article.links == ["/guide/"]
    assert any(">>> Cache[str](literal)" in code for code in article.code)
    assert "def use() -> None" in "".join(article.code)
    assert len(page.toc) == 2


def test_module_visibility_applies_to_entire_package_paths(tmp_path: Path) -> None:
    site = _fixture(tmp_path)
    config = site / "config/autodoc.yaml"
    source = tmp_path / "src/sample"
    for relative in (
        "_internal.py",
        "_hidden/__init__.py",
        "_hidden/api.py",
        "nested/__init__.py",
        "nested/_helper.py",
        "__main__.py",
        "__hidden.py",
    ):
        path = source / relative
        path.parent.mkdir(exist_ok=True)
        path.write_text('"""Module."""')
    original = config.read_text()
    public = {"api/sample", "api/sample/cache", "api/sample/nested"}
    private = {
        "api/sample/_internal",
        "api/sample/_hidden",
        "api/sample/_hidden/api",
        "api/sample/nested/_helper",
        "api/sample/__hidden",
    }
    special = {"api/sample/__main__"}
    for allow_private in (False, True):
        for allow_special in (False, True):
            config.write_text(
                original + f"    include_private: {allow_private}\n"
                f"    include_special: {allow_special}\n"
            )
            nodes = generate_autodoc_nodes(config, repo_root=site, workers=2)
            expected = public.copy()
            if allow_private:
                expected.update(private)
            if allow_special:
                expected.update(special)
            assert {node.slug for node in nodes} == {"api", *expected}
            index = next(node for node in nodes if node.slug == "api")
            for slug in public | private | special:
                assert (f"/{slug}/" in index.body_md) == (slug in expected)
                assert (f"/{slug}/" in index.body_html) == (slug in expected)


def test_literal_angles_in_generated_examples(tmp_path: Path) -> None:
    site = _fixture(tmp_path)
    (tmp_path / "src/sample/cache.py").write_text(
        '''"""Angle examples.

Use `<sup>1</sup>` or `` <tag>`text`</tag> `` alongside <b>prose</b>.
Keep `&lt;literal&gt;` literal.

Diagnostic::

    >42 | <h1>{{ user }}</h1>

An unmatched ` leaves <script>inert()</script> as prose.
"""'''
    )
    run_command(["--app-root", str(site), "build", "--full", "--base-path", "/manual"])
    folder = site / "public/api/sample/cache"
    md = (folder / "index.md").read_text()
    html = (folder / "index.html").read_text()
    for example in (
        "<sup>1</sup>",
        "<tag>`text`</tag>",
        "&lt;literal&gt;",
        ">42 | <h1>{{ user }}</h1>",
    ):
        assert example in md
        assert any(example in code for code in _Article(html).code)
    for raw in ("<b>prose</b>", "<script>inert()</script>"):
        assert raw not in md and raw not in html
    assert "<sup>1</sup>" not in html


def test_openapi_external_spec_never_publishes_local_path(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    private = tmp_path / "machine-private"
    private.mkdir()
    spec = private / "external.json"
    spec.write_text(
        json.dumps(
            {
                "openapi": "3.1.0",
                "info": {"title": "Example"},
                "paths": {"/items": {"get": {"operationId": "listItems", "responses": {}}}},
            }
        )
    )
    config = repo / "autodoc.yaml"
    external = repo / ".." / "machine-private" / spec.name
    config.write_text(
        json.dumps(
            {
                "autodoc": {
                    "python": {"enabled": False},
                    "openapi": {"enabled": True, "specs": [str(external)]},
                }
            }
        )
    )
    nodes = generate_autodoc_nodes(config, repo_root=repo)
    operation = next(n for n in nodes if n.meta.get("api_operation"))
    assert operation.source_path == spec.name
    assert operation.meta["api_operation"]["source_spec"] == spec.name
    assert operation.meta["api_try_it"]["boundaries"]["source_spec"] == spec.name
    assert "machine-private" not in json.dumps(dict(operation.meta))


def test_legacy_api_fragments_target_public_owners_without_hidden_prose(tmp_path: Path) -> None:
    source = tmp_path / "src/example"
    source.mkdir(parents=True)
    (source / "public.py").write_text(
        'def __getattr__(key): """Special member sentinel."""\n'
        'def __unlisted__(): """Other special sentinel."""\n'
        "class Public:\n    __slots__ = ('secret_field',)\n"
    )
    config = tmp_path / "autodoc.yaml"
    config.write_text("autodoc:\n  python:\n    source_dirs: [src/example]\n")
    for enabled in (False, True):
        if enabled:
            config.write_text(config.read_text() + "    include_special: true\n")
        pages = generate_autodoc_nodes(config, repo_root=tmp_path)
        page = next(node for node in pages if node.slug == "api/example/public")
        for fragment in ("examplepublic__getattr__", "examplepublicpublic__slots__"):
            assert page.body_html.count(f'id="{fragment}"') == 1
        assert ("Special member sentinel" in page.body_html) == enabled
        assert ("__unlisted__" in page.body_html) == enabled
        assert ("__getattr__" in page.body_md) == enabled
        assert "secret_field" not in page.body_html


def test_public_fields_defaults_and_types_survive_without_browser_code(tmp_path: Path) -> None:
    site = _fixture(tmp_path)
    (tmp_path / "src/sample/cache.py").write_text(
        """raise RuntimeError("autodoc must not import this file")

@dataclass(frozen=True)
class Options:
    path: str
    mode: str | None = None
    text: str = "<img>|[not a link](wrong)"
    _private: str = "not-for-readers"

def load(options: Options, *, strict: bool = True) -> list[Options]: ...
"""
    )
    nodes = generate_autodoc_nodes(site / "config/autodoc.yaml", repo_root=site)
    module = next(n for n in nodes if n.slug == "api/sample/cache")
    assert "<th>Field</th>" in module.body_html
    assert "<th>Parameter</th>" in module.body_html
    assert "<td>str | None</td>" in module.body_html
    assert "<td>True</td>" in module.body_html
    assert "<td>required</td>" in module.body_html
    assert "<strong>Returns</strong> list[Options]" in module.body_html
    assert "&lt;img&gt;|[not a link](wrong)" in module.body_html
    assert "<img>" not in module.body_html
    assert not _Article(module.body_html).links
    for node in nodes:
        assert "not-for-readers" not in node.body_md + node.body_html + node.body_text
        assert "_private" not in node.body_html
    directory = nodes[0]
    assert module.toc[-1].anchor in directory.body_html
    assert "src/sample/cache.py" in module.body_html
    assert "org/sample/blob/trunk/" in module.body_html
    assert str(tmp_path) not in module.body_html


def test_package_markdown_links_direct_submodules(tmp_path: Path) -> None:
    """Package Markdown downloads list their direct submodules."""
    site = _fixture(tmp_path)
    nested = tmp_path / "src" / "sample" / "nested"
    nested.mkdir()
    (nested / "__init__.py").write_text('"""Nested package."""')
    (nested / "leaf.py").write_text('"""Leaf module."""')
    nodes = generate_autodoc_nodes(site / "config/autodoc.yaml", repo_root=site)
    catalog = type("Catalog", (), {"nodes": nodes})()
    package = next(node for node in nodes if node.slug == "api/sample")
    nested_package = next(node for node in nodes if node.slug == "api/sample/nested")
    leaf = next(node for node in nodes if node.slug == "api/sample/nested/leaf")

    markdown = page_markdown(package, catalog)
    assert "[sample.cache](/api/sample/cache/)" in markdown
    assert "[sample.nested](/api/sample/nested/)" in markdown
    assert "[sample.nested.leaf](/api/sample/nested/leaf/)" not in markdown
    assert "[sample.nested.leaf](/api/sample/nested/leaf/)" in page_markdown(
        nested_package, catalog
    )
    assert "## Modules" not in page_markdown(leaf, catalog)
    assert "## Modules" not in package.body_md

    run_command(["--app-root", str(site), "build", "--full"])
    exported = (site / "public/api/sample/index.md").read_text()
    assert "[sample.cache](/api/sample/cache/)" in exported
    assert "[sample.nested](/api/sample/nested/)" in exported
    assert "[sample.nested.leaf](/api/sample/nested/leaf/)" not in exported


def test_package_markdown_reads_only_its_own_mount(tmp_path: Path) -> None:
    """A package Markdown download lists submodules without loading other mounts."""
    site = _fixture(tmp_path)
    nodes = generate_autodoc_nodes(site / "config/autodoc.yaml", repo_root=site)
    package = next(node for node in nodes if node.slug == "api/sample")
    mount_nodes = tuple(nodes)
    seen: list[str] = []

    class Shard:
        nodes = mount_nodes

    class Catalog:
        def _active_shard(self, mount: str) -> Shard:
            seen.append(mount)
            return Shard()

        @property
        def nodes(self) -> tuple[object, ...]:
            raise AssertionError("Markdown download loaded every mount")

    markdown = page_markdown(package, Catalog())
    assert seen == [package.mount]
    assert "[sample.cache](/api/sample/cache/)" in markdown


def test_catalog_reference_markdown_links_catalog_submodules() -> None:
    """The catalog package Markdown download includes its submodule links."""
    repo = Path(__file__).resolve().parents[1]
    nodes = generate_autodoc_nodes(repo / "config/autodoc.yaml", repo_root=repo)
    catalog = type("Catalog", (), {"nodes": nodes})()
    package = next(node for node in nodes if node.slug == "api/furatena/catalog")
    markdown = page_markdown(package, catalog)
    assert "[furatena.catalog.search](/api/furatena/catalog/search/)" in markdown
    assert "[furatena.catalog.export](/api/furatena/catalog/export/)" in markdown
    assert (
        "[furatena.catalog.autodoc.elements](/api/furatena/catalog/autodoc/elements/)"
        not in markdown
    )
