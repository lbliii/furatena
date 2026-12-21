"""Regression tests for catalog ordering, backlinks, section lists, and sidebar fragments."""

from __future__ import annotations

from pathlib import Path

from furatena.catalog.loader import DocCatalog


def test_coerce_weight_treats_zero_as_default() -> None:
    """Zero weights (e.g. YAML weight: 00) map to default 100 like main's weight or 100."""
    assert DocCatalog._coerce_weight(None) == 100
    assert DocCatalog._coerce_weight(0) == 100
    assert DocCatalog._coerce_weight("0") == 100
    assert DocCatalog._coerce_weight("00") == 100
    assert DocCatalog._coerce_weight(0.0) == 100
    assert DocCatalog._coerce_weight(False) == 100
    assert DocCatalog._coerce_weight(True) == 100
    assert DocCatalog._coerce_weight(10) == 10
    assert DocCatalog._coerce_weight("25") == 25
    assert DocCatalog._coerce_weight(12.8) == 12
    assert DocCatalog._coerce_weight(-5) == -5


def test_prev_next_order_with_zero_weight_matches_default(tmp_path: Path) -> None:
    """A section index with weight: 00 sorts at default 100, not ahead of weight 10."""
    content = tmp_path / "content"
    (content / "docs" / "about").mkdir(parents=True)
    (content / "docs" / "architecture").mkdir(parents=True)

    (content / "docs" / "about" / "_index.md").write_text(
        "---\ntitle: About\nweight: 00\n---\nAbout page.\n", encoding="utf-8"
    )
    (content / "docs" / "about" / "ecosystem.md").write_text(
        "---\ntitle: Ecosystem\nweight: 20\n---\nEcosystem page.\n", encoding="utf-8"
    )
    (content / "docs" / "architecture" / "_index.md").write_text(
        "---\ntitle: Architecture\nweight: 10\n---\nArchitecture page.\n", encoding="utf-8"
    )

    catalog = DocCatalog(content)
    about = catalog.get("/docs/about/")
    ecosystem = catalog.get("/docs/about/ecosystem/")
    arch = catalog.get("/docs/architecture/")
    assert about is not None and ecosystem is not None and arch is not None
    assert about.weight == 100

    prev_about, next_about = catalog.prev_next(about)
    assert prev_about is not None and prev_about.url == "/docs/about/ecosystem/"
    assert next_about is not None and next_about.url == "/docs/architecture/"


def test_backlinks_filtered_to_same_locale(tmp_path: Path) -> None:
    """Backlinks for an English page exclude referring pages from other locales."""
    from furatena.catalog.i18n import DocsI18nConfig, DocsLanguage

    content = tmp_path / "content"
    (content / "docs").mkdir(parents=True)
    (content / "_locale" / "ja" / "docs").mkdir(parents=True)

    (content / "docs" / "target.md").write_text(
        "---\ntitle: Target\n---\nTarget doc.\n", encoding="utf-8"
    )
    (content / "docs" / "en-source.md").write_text(
        "---\ntitle: English Source\n---\nSee [Target](/docs/target/).\n", encoding="utf-8"
    )
    (content / "_locale" / "ja" / "docs" / "ja-source.md").write_text(
        "---\ntitle: Japanese Source\n---\nSee [Target](/docs/target/).\n", encoding="utf-8"
    )

    i18n = DocsI18nConfig(
        default_language="en",
        languages=(
            DocsLanguage(code="en", name="English"),
            DocsLanguage(code="ja", name="日本語"),
        ),
    )
    catalog = DocCatalog(content, i18n_config=i18n)
    target = catalog.get("/docs/target/")
    assert target is not None
    backlinks = catalog.backlinks_for(target)
    hrefs = [b["href"] for b in backlinks]
    assert "/docs/en-source/" in hrefs
    assert "/ja/docs/ja-source/" not in hrefs


def test_sidebar_fragments_are_per_locale_per_section_unique_ids(tmp_path: Path) -> None:
    """Per-section sidebar fragments localize per locale, scope to active section, and have unique IDs."""
    import asyncio
    import re
    from collections import Counter

    from chirp.testing import TestClient

    from furatena.catalog.docs_app import DocsApp

    (tmp_path / "docs.yaml").write_text(
        """site:
  name: TestDocs
  url: https://example.com
mounts:
  - id: docs
    label: Docs
    content_root: content
    default: true
i18n:
  default_language: en
  strategy: subdir
  languages:
    - code: en
      name: English
    - code: zh-cn
      name: 中文
""",
        encoding="utf-8",
    )
    content = tmp_path / "content"
    for rel, body in {
        "_index.md": "---\ntitle: Home\n---\nWelcome.\n",
        "docs/concepts/_index.md": "---\ntitle: Concepts\nweight: 10\n---\nConcepts.\n",
        "docs/concepts/overview/_index.md": "---\ntitle: Overview\nweight: 10\n---\nOverview.\n",
        "docs/concepts/overview/what.md": "---\ntitle: What is it\nweight: 10\n---\nDetails.\n",
        "docs/tasks/_index.md": "---\ntitle: Tasks\nweight: 20\n---\nTasks.\n",
        "docs/tasks/install.md": "---\ntitle: Install\nweight: 10\n---\nInstall.\n",
        "_locale/zh-cn/docs/concepts/_index.md": "---\ntitle: 概念\nweight: 10\n---\n概念。\n",
        "_locale/zh-cn/docs/concepts/overview/_index.md": "---\ntitle: 概述\nweight: 10\n---\n概述。\n",
        "_locale/zh-cn/docs/concepts/overview/what.md": "---\ntitle: 这是什么\nweight: 10\n---\n详情。\n",
        "_locale/zh-cn/docs/tasks/_index.md": "---\ntitle: 任务\nweight: 20\n---\n任务。\n",
        "_locale/zh-cn/docs/tasks/install.md": "---\ntitle: 安装\nweight: 10\n---\n安装。\n",
    }.items():
        path = content / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")

    dapp = DocsApp.from_paths(tmp_path / "docs.yaml", repo_root=tmp_path)
    app = dapp.create_app()

    async def check() -> None:
        async with TestClient(app) as client:
            en_frag = await client.get("/_nav/en/docs-concepts/sidebar.html")
            zh_frag = await client.get("/_nav/zh-cn/zh-cn-docs-concepts/sidebar.html")
            assert en_frag.status == 200
            assert zh_frag.status == 200
            assert en_frag.text != zh_frag.text

            # QA-04: Chinese fragment has Chinese titles, not English.
            assert "概念" in zh_frag.text
            assert "概述" in zh_frag.text

            # QA-08: Non-English section card does not hardcode English "Documentation".
            assert "· Documentation" not in zh_frag.text

            # QA-01: Exactly one section card in the fragment (not stacked).
            assert en_frag.text.count("docs-section-card") <= 1

            # QA-02: No duplicate DOM ids inside the fragment.
            ids = re.findall(r'\bid="([^"]+)"', en_frag.text)
            dups = {k: v for k, v in Counter(ids).items() if v > 1}
            assert not dups, f"Duplicate DOM IDs in sidebar fragment: {dups}"

            # QA-03: Active section only (Tasks leaf page is not dumped into Concepts fragment).
            assert "/docs/tasks/install/" not in en_frag.text

            # QA-09: Concepts has a child titled "Overview", so Concepts is not renamed to Overview.
            assert ">Concepts<" in en_frag.text

    asyncio.run(check())


def test_section_index_renders_children_in_default_and_localized_locales(tmp_path: Path) -> None:
    """Section index pages render their direct children in both English and non-English locales."""
    import asyncio

    from chirp.testing import TestClient

    from furatena.catalog.docs_app import DocsApp

    (tmp_path / "docs.yaml").write_text(
        """site:
  name: TestDocs
  url: https://example.com
mounts:
  - id: docs
    label: Docs
    content_root: content
    default: true
i18n:
  default_language: en
  strategy: subdir
  languages:
    - code: en
      name: English
    - code: zh-cn
      name: 中文
""",
        encoding="utf-8",
    )
    content = tmp_path / "content"
    for rel, body in {
        "_index.md": "---\ntitle: Home\n---\nWelcome.\n",
        "docs/concepts/_index.md": "---\ntitle: Concepts\nsection_root: true\n---\nOverview of concepts.\n",
        "docs/concepts/pods.md": "---\ntitle: Pods\ndescription: Smallest deployable units.\n---\nPods.\n",
        "docs/concepts/nodes.md": "---\ntitle: Nodes\ndescription: Worker machines.\n---\nNodes.\n",
        "_locale/zh-cn/docs/concepts/_index.md": "---\ntitle: 概念\nsection_root: true\n---\n概念总览。\n",
        "_locale/zh-cn/docs/concepts/pods.md": "---\ntitle: 容器组\ndescription: 最小部署单元。\n---\n容器组。\n",
    }.items():
        path = content / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")

    dapp = DocsApp.from_paths(tmp_path / "docs.yaml", repo_root=tmp_path)
    app = dapp.create_app()

    async def check() -> None:
        async with TestClient(app) as client:
            en_resp = await client.get("/docs/concepts/")
            assert en_resp.status == 200
            assert "docs-section-children" in en_resp.text
            assert "/docs/concepts/pods/" in en_resp.text
            assert "/docs/concepts/nodes/" in en_resp.text
            assert "2 items" in en_resp.text

            zh_resp = await client.get("/zh-cn/docs/concepts/")
            assert zh_resp.status == 200
            assert "docs-section-children" in zh_resp.text
            assert "/zh-cn/docs/concepts/pods/" in zh_resp.text
            assert "容器组" in zh_resp.text
            assert "1 item" in zh_resp.text

    asyncio.run(check())


def test_hugo_skew_shortcode_strips_leading_v() -> None:
    """Hugo skew shortcode emits bare version numbers so v{{< skew ... >}} never becomes vv1.38."""
    from types import SimpleNamespace

    from furatena.catalog.migrate.hugo import ShortcodeStats, transform_hugo_shortcodes

    site = SimpleNamespace(
        source_root=Path("."),
        params={"version": "v1.38", "fullversion": "v1.38.2"},
        i18n_strings={},
    )
    stats = ShortcodeStats()
    out = transform_hugo_shortcodes(
        "Use v{{< skew currentVersion >}}, v{{< skew currentVersionAddMinor -1 >}}, and v{{< skew currentPatchVersion >}}.",
        site=site,
        lang="en",
        page_meta={},
        stats=stats,
        source_path=Path("test.md"),
        rel_dir=Path("."),
    )
    assert "vv1.38" not in out
    assert "v1.38" in out
    assert "v1.37" in out
    assert "v1.38.2" in out


def test_short_labels_in_search_shortcuts_and_sidebar_preserve_article_titles(
    tmp_path: Path,
) -> None:
    from furatena.catalog.config import SiteConfig
    from furatena.catalog.home_landing import resolve_home

    content = tmp_path / "content"
    for rel, header in {
        "_index.md": "title: Demo\nlayout: home",
        "docs/setup/_index.md": "title: Set up a Python project\nnav_title: Setup\nsection_root: true",
        "docs/setup/install.md": "title: Install with pip or uv\nnav_title: Install\nweight: 1",
        "docs/setup/run.md": "title: Run locally\nnav_title: '  '\nweight: 2",
    }.items():
        path = content / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"---\n{header}\n---\nHello.\n", encoding="utf-8")

    catalog = DocCatalog(content)
    home = catalog.get("/")
    assert home is not None
    landing = resolve_home(SiteConfig(name="Demo"), home, catalog.doc_nodes(), None)
    assert landing is not None
    assert ("/docs/setup/", "Setup") in [(link.href, link.label) for link in landing.links]
    section = next(item for item in catalog.nav_tree() if item["href"] == "/docs/setup/")
    assert section["title"] == "Setup"
    assert [child["title"] for child in section["children"]] == ["Install", "Run locally"]
    article = catalog.get("/docs/setup/install/")
    assert article is not None and article.title == "Install with pip or uv"


def test_home_landing_skips_empty_docs_stub_when_docs_sections_exist(tmp_path: Path) -> None:
    """Home quick links do not duplicate /docs/ alongside /docs/home/ when /docs/ is an empty stub."""
    from furatena.catalog.config import SiteConfig
    from furatena.catalog.home_landing import resolve_home

    content = tmp_path / "content"
    for rel, body in {
        "_index.md": "---\ntitle: Kubernetes\nlayout: home\n---\nWelcome.\n",
        "docs/_index.md": "---\ntitle: Documentation\nsection_root: true\n---\n",
        "docs/home/_index.md": "---\ntitle: Kubernetes Documentation\nsection_root: true\nweight: 10\n---\nDocs home.\n",
        "docs/concepts/_index.md": "---\ntitle: Concepts\nsection_root: true\nweight: 20\n---\nConcepts.\n",
    }.items():
        path = content / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")

    catalog = DocCatalog(content)
    home = catalog.get("/")
    assert home is not None
    landing = resolve_home(SiteConfig(name="Kubernetes"), home, catalog.doc_nodes(), None)
    assert landing is not None
    hrefs = [link.href for link in landing.links]
    assert "/docs/home/" in hrefs
    assert "/docs/concepts/" in hrefs
    assert "/docs/" not in hrefs


def test_locale_fallback_section_index_uses_content_language_sidebar_and_children(
    tmp_path: Path,
) -> None:
    """A locale page that falls back to default-language content keeps that content's section sidebar and children."""
    from furatena.catalog.docs_app import DocsApp
    from furatena.catalog.static_export import StaticExportOptions, export_static_site

    (tmp_path / "docs.yaml").write_text(
        """site:
  name: TestDocs
  url: https://example.com
mounts:
  - id: docs
    label: Docs
    content_root: content
    default: true
i18n:
  default_language: en
  fallback_to_default: true
  strategy: subdir
  languages:
    - code: en
      name: English
    - code: fa
      name: fa
      rtl: true
""",
        encoding="utf-8",
    )
    content = tmp_path / "content"
    for rel, body in {
        "_index.md": "---\ntitle: Home\n---\nWelcome.\n",
        "docs/concepts/_index.md": "---\ntitle: Concepts\nweight: 10\n---\nConcepts.\n",
        "docs/concepts/pods.md": "---\ntitle: Pods\nweight: 10\n---\nPods.\n",
        "docs/concepts/nodes.md": "---\ntitle: Nodes\nweight: 20\n---\nNodes.\n",
        "docs/tasks/_index.md": "---\ntitle: Tasks\nweight: 20\n---\nTasks.\n",
        "docs/tasks/install.md": "---\ntitle: Install\nweight: 10\n---\nInstall.\n",
    }.items():
        path = content / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")

    dapp = DocsApp.from_paths(tmp_path / "docs.yaml", repo_root=tmp_path)
    out = tmp_path / "public"
    export_static_site(dapp, StaticExportOptions(output_dir=out))

    page = (out / "fa" / "docs" / "concepts" / "index.html").read_text(encoding="utf-8")
    # QA-05: fallback section index lists the default-language children.
    assert "docs-section-children" in page
    assert "/docs/concepts/pods/" in page
    assert "/docs/concepts/nodes/" in page
    # QA-04/QA-08: fallback page loads the content language's section fragment.
    assert 'data-fura-nav-src="/_nav/en/docs-concepts/sidebar.html"' in page
    assert (out / "_nav" / "en" / "docs-concepts" / "sidebar.html").is_file()


def test_multilocale_doc_nodes_and_rail_thread_safe_under_parallel_access(
    tmp_path: Path,
) -> None:
    """Concurrent multi-locale reads of doc_nodes and catalog_rail_items must never leak across locales (NEW-1)."""
    from concurrent.futures import ThreadPoolExecutor

    from furatena.catalog.i18n import DocsI18nConfig, DocsLanguage
    from furatena.catalog.loader import DocCatalog

    content = tmp_path / "content"
    files = {
        "docs/reference/_index.md": "---\ntitle: Reference\nlang: en\nweight: 10\n---\nRef.\n",
        "docs/reference/glossary/op.md": "---\ntitle: Operator\nlang: en\nweight: 10\n---\nOp.\n",
        "docs/contrib/tool.md": "---\ntitle: Contrib Tool\nlang: en\nweight: 20\n---\nTool.\n",
        "_locale/ko/docs/reference/_index.md": "---\ntitle: 레퍼런스\nlang: ko\nweight: 10\n---\nRef KO.\n",
        "_locale/ko/docs/reference/glossary/op.md": "---\ntitle: 오퍼레이터\nlang: ko\nweight: 10\n---\nOp KO.\n",
        "_locale/ja/docs/reference/_index.md": "---\ntitle: リファレンス\nlang: ja\nweight: 10\n---\nRef JA.\n",
        "_locale/ja/docs/reference/glossary/op.md": "---\ntitle: オペレーター\nlang: ja\nweight: 10\n---\nOp JA.\n",
    }
    for rel, body in files.items():
        path = content / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")

    i18n = DocsI18nConfig(
        default_language="en",
        fallback_to_default=True,
        strategy="subdir",
        locale_content_dir="_locale",
        languages=(
            DocsLanguage(code="en", name="English", hreflang="en", weight=1),
            DocsLanguage(code="ko", name="한국어", hreflang="ko", weight=2),
            DocsLanguage(code="ja", name="日本語", hreflang="ja", weight=3),
        ),
    )
    catalog = DocCatalog(content, i18n_config=i18n)

    def check_locale(idx: int) -> None:
        lang, url, expected_title = [
            ("en", "/docs/reference/glossary/op/", "Reference"),
            ("ko", "/ko/docs/reference/glossary/op/", "레퍼런스"),
            ("ja", "/ja/docs/reference/glossary/op/", "リファレンス"),
        ][idx % 3]
        nodes = catalog.doc_nodes(lang=lang)
        assert nodes, f"empty doc_nodes for {lang}"
        assert all(n.lang == lang for n in nodes), (
            f"leaked langs for {lang}: {[n.lang for n in nodes]}"
        )
        rail = catalog.catalog_rail_items(active_url=url, lang=lang)
        active = [item for item in rail if item.get("active")]
        assert len(active) == 1 and active[0]["title"] == expected_title, (
            f"wrong active rail for {lang}: {active} (all={rail})"
        )

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(check_locale, range(120)))


def test_non_default_locale_docs_root_does_not_create_bogus_locale_section(
    tmp_path: Path,
) -> None:
    """Localized /<lang>/docs/ landing pages must be excluded like /docs/, not become a 'Zh Cn' section (NEW-2)."""
    from furatena.catalog.i18n import DocsI18nConfig, DocsLanguage
    from furatena.catalog.loader import DocCatalog

    content = tmp_path / "content"
    files = {
        "docs/_index.md": "---\ntitle: Documentation\nlang: en\n---\nDocs.\n",
        "docs/concepts/_index.md": "---\ntitle: Concepts\nlang: en\nweight: 10\n---\nConcepts.\n",
        "docs/concepts/pods.md": "---\ntitle: Pods\nlang: en\nweight: 10\n---\nPods.\n",
        "_locale/zh-cn/docs/_index.md": "---\ntitle: 文档\nlang: zh-cn\n---\n中文文档。\n",
        "_locale/zh-cn/docs/concepts/_index.md": "---\ntitle: 概念\nlang: zh-cn\nweight: 10\n---\n概念。\n",
        "_locale/zh-cn/docs/concepts/pods.md": "---\ntitle: Pod\nlang: zh-cn\nweight: 10\n---\nPod。\n",
    }
    for rel, body in files.items():
        path = content / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")

    i18n = DocsI18nConfig(
        default_language="en",
        fallback_to_default=True,
        strategy="subdir",
        locale_content_dir="_locale",
        languages=(
            DocsLanguage(code="en", name="English", hreflang="en", weight=1),
            DocsLanguage(code="zh-cn", name="中文", hreflang="zh-cn", weight=2),
        ),
    )
    catalog = DocCatalog(content, i18n_config=i18n)

    rail = catalog.catalog_rail_items(active_url="/zh-cn/docs/", lang="zh-cn")
    rail_titles = [item["title"] for item in rail]
    from furatena.catalog.export import search_json

    assert "zh-cn" not in search_json(catalog)["facets"]["section"]
    assert "Zh Cn" not in rail_titles
    assert "概念" in rail_titles

    nav = catalog.docs_section_nav(active_url="/zh-cn/docs/", lang="zh-cn")
    assert len(nav) == 1
    assert nav[0]["title"] == "概念"
    assert [c["title"] for c in nav[0].get("children", ())] == ["Pod"]


def test_docs_landing_and_releases_use_scoped_nav_fragments(tmp_path: Path) -> None:
    """/docs/ and /releases/ must load scoped section fragments, not the whole catalog (QA-03)."""
    from furatena.catalog.docs_app import DocsApp
    from furatena.catalog.static_export import StaticExportOptions, export_static_site

    (tmp_path / "docs.yaml").write_text(
        """site:
  name: TestDocs
  url: https://example.com
mounts:
  - id: docs
    label: Docs
    content_root: content
    default: true
""",
        encoding="utf-8",
    )
    content = tmp_path / "content"
    for rel, body in {
        "_index.md": "---\ntitle: Home\n---\nWelcome.\n",
        "docs/_index.md": "---\ntitle: Documentation\n---\nDocs landing.\n",
        "docs/adopt/_index.md": "---\ntitle: Adopt\nweight: 10\n---\nAdopt.\n",
        "docs/adopt/quickstart.md": "---\ntitle: Quickstart\nweight: 10\n---\nQuickstart.\n",
        "docs/author/_index.md": "---\ntitle: Author\nweight: 20\n---\nAuthor.\n",
        "docs/author/directives.md": "---\ntitle: Directives\nweight: 10\n---\nDirectives.\n",
        "releases/_index.md": "---\ntitle: Releases\ntype: doc\n---\n# Releases\n\nRelease notes.\n",
    }.items():
        path = content / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")

    dapp = DocsApp.from_paths(tmp_path / "docs.yaml", repo_root=tmp_path)
    out = tmp_path / "public"
    export_static_site(dapp, StaticExportOptions(output_dir=out))

    docs_html = (out / "docs" / "index.html").read_text(encoding="utf-8")
    assert 'data-fura-nav-src="/_nav/en/docs-adopt/sidebar.html"' in docs_html
    adopt_frag = (out / "_nav" / "en" / "docs-adopt" / "sidebar.html").read_text(encoding="utf-8")
    assert "/docs/adopt/quickstart/" in adopt_frag
    assert "/docs/author/directives/" not in adopt_frag

    releases_html = (out / "releases" / "index.html").read_text(encoding="utf-8")
    assert 'data-fura-nav-src="/_nav/en/releases/sidebar.html"' in releases_html
    assert releases_html.count('id="toc-panel"') == 1
    assert 'href="#releases"' in releases_html
    assert releases_html.count('id="releases"') == 1
    releases_frag = (out / "_nav" / "en" / "releases" / "sidebar.html").read_text(encoding="utf-8")
    assert "/releases/" in releases_frag
    assert "/docs/author/directives/" not in releases_frag


def test_nojs_sidebar_fallback_is_scoped_to_active_section(tmp_path: Path) -> None:
    """With JS disabled, the <noscript> sidebar must list only the active section, not the full catalog (QA-15)."""
    import re

    from furatena.catalog.docs_app import DocsApp
    from furatena.catalog.static_export import StaticExportOptions, export_static_site

    (tmp_path / "docs.yaml").write_text(
        """site:
  name: TestDocs
  url: https://example.com
mounts:
  - id: docs
    label: Docs
    content_root: content
    default: true
""",
        encoding="utf-8",
    )
    content = tmp_path / "content"
    for rel, body in {
        "_index.md": "---\ntitle: Home\n---\nWelcome.\n",
        "docs/adopt/_index.md": "---\ntitle: Adopt\nweight: 10\n---\nAdopt.\n",
        "docs/adopt/quickstart.md": "---\ntitle: Quickstart\nweight: 10\n---\nQuickstart.\n",
        "docs/author/_index.md": "---\ntitle: Author\nweight: 20\n---\nAuthor.\n",
        "docs/author/directives.md": "---\ntitle: Directives\nweight: 10\n---\nDirectives.\n",
        "docs/operate/_index.md": "---\ntitle: Operate\nweight: 30\n---\nOperate.\n",
        "docs/operate/deploy.md": "---\ntitle: Deploy\nweight: 10\n---\nDeploy.\n",
    }.items():
        path = content / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")

    dapp = DocsApp.from_paths(tmp_path / "docs.yaml", repo_root=tmp_path)
    out = tmp_path / "public"
    export_static_site(dapp, StaticExportOptions(output_dir=out))

    html = (out / "docs" / "adopt" / "quickstart" / "index.html").read_text(encoding="utf-8")
    aside = re.search(r'<aside class="chirp-theme-docs-layout__sidebar".*?</aside>', html, re.S)
    assert aside is not None
    noscript = re.search(r"<noscript>(.*?)</noscript>", aside.group(0), re.S)
    assert noscript is not None
    body = noscript.group(1)
    assert "/docs/adopt/" in body
    assert "/docs/adopt/quickstart/" in body
    assert "/docs/author/" not in body
    assert "/docs/operate/" not in body


def test_hugo_synthetic_home_puts_summary_in_description_not_left_aligned_body(
    tmp_path: Path,
) -> None:
    """Synthetic Hugo root _index.md uses frontmatter description so the search home stays centered (QA-23)."""
    from furatena.catalog.migrate.hugo import import_hugo_site

    src = tmp_path / "hugo-site"
    (src / "hugo.toml").parent.mkdir(parents=True, exist_ok=True)
    (src / "hugo.toml").write_text(
        'title = "Kubernetes"\ndefaultContentLanguage = "en"\n', encoding="utf-8"
    )
    (src / "content" / "en" / "docs" / "concepts").mkdir(parents=True, exist_ok=True)
    (src / "content" / "en" / "docs" / "concepts" / "_index.md").write_text(
        "---\ntitle: Concepts\n---\nConcepts overview.\n", encoding="utf-8"
    )

    out = tmp_path / "fura-site"
    import_hugo_site(src, out, section="docs")

    root_md = (out / "content" / "_index.md").read_text(encoding="utf-8")
    assert "description: Documentation for Kubernetes." in root_md
    # Body after closing frontmatter fence must be empty so .landing-copy does not render left-aligned.
    _, _, body = root_md.split("---", 2)
    assert body.strip() == ""


def test_section_index_skips_auto_child_cards_when_body_already_lists_children(
    tmp_path: Path,
) -> None:
    """A section index that already links its children in authored prose must not duplicate them with child cards (NEW-3)."""
    from furatena.catalog.docs_app import DocsApp
    from furatena.catalog.static_export import StaticExportOptions, export_static_site

    (tmp_path / "docs.yaml").write_text(
        """site:
  name: TestDocs
  url: https://example.com
mounts:
  - id: docs
    label: Docs
    content_root: content
    default: true
""",
        encoding="utf-8",
    )
    content = tmp_path / "content"
    for rel, body in {
        "_index.md": "---\ntitle: Home\n---\nWelcome.\n",
        "docs/concepts/_index.md": (
            "---\ntitle: Concepts\n---\n\n## Topics\n\n"
            "- [[docs/concepts/graph|Graph]]\n"
            "- [[docs/concepts/views|Views]]\n"
        ),
        "docs/concepts/graph.md": "---\ntitle: Graph\n---\nGraph.\n",
        "docs/concepts/views.md": "---\ntitle: Views\n---\nViews.\n",
        "docs/guides/_index.md": "---\ntitle: Guides\n---\nOverview only.\n",
        "docs/guides/start.md": "---\ntitle: Start\n---\nStart.\n",
        "docs/guides/deploy.md": "---\ntitle: Deploy\n---\nDeploy.\n",
    }.items():
        path = content / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")

    dapp = DocsApp.from_paths(tmp_path / "docs.yaml", repo_root=tmp_path)
    out = tmp_path / "public"
    export_static_site(dapp, StaticExportOptions(output_dir=out))

    concepts_html = (out / "docs" / "concepts" / "index.html").read_text(encoding="utf-8")
    assert "docs-section-children" not in concepts_html
    assert "/docs/concepts/graph/" in concepts_html

    guides_html = (out / "docs" / "guides" / "index.html").read_text(encoding="utf-8")
    assert "docs-section-children" in guides_html
    assert "/docs/guides/start/" in guides_html


def test_locale_overlay_node_order_is_stable_across_hash_seeds(tmp_path: Path) -> None:
    """Locale overlay pages are scanned in configured order, not frozenset hash order, so catalog order and fingerprints do not change between builds."""
    import os
    import subprocess
    import sys

    from furatena.catalog.i18n import DocsI18nConfig, DocsLanguage
    from furatena.catalog.loader import DocCatalog

    content = tmp_path / "content"
    files = {
        "docs/_index.md": "---\ntitle: Documentation\nlang: en\n---\nDocs.\n",
        "docs/concepts/_index.md": "---\ntitle: Concepts\nlang: en\nweight: 10\n---\nConcepts.\n",
    }
    for lang in ("zh-cn", "ja", "ko", "fa"):
        files[f"_locale/{lang}/docs/_index.md"] = (
            f"---\ntitle: Docs {lang}\nlang: {lang}\n---\nDocs.\n"
        )
        files[f"_locale/{lang}/docs/concepts/_index.md"] = (
            f"---\ntitle: Concepts {lang}\nlang: {lang}\nweight: 10\n---\nConcepts.\n"
        )
    for rel, body in files.items():
        path = content / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")

    i18n = DocsI18nConfig(
        default_language="en",
        fallback_to_default=True,
        strategy="subdir",
        locale_content_dir="_locale",
        languages=(
            DocsLanguage(code="en", name="English", hreflang="en", weight=1),
            DocsLanguage(code="zh-cn", name="Chinese", hreflang="zh-cn", weight=3),
            DocsLanguage(code="ja", name="Japanese", hreflang="ja", weight=9),
            DocsLanguage(code="ko", name="Korean", hreflang="ko", weight=10),
            DocsLanguage(code="fa", name="Persian", hreflang="fa", rtl=True, weight=11),
        ),
    )
    expected = ["en", "zh-cn", "ja", "ko", "fa"]

    def locale_blocks(nodes: list) -> list[str]:
        blocks: list[str] = []
        for node in nodes:
            if not blocks or blocks[-1] != node.lang:
                blocks.append(node.lang)
        return blocks

    catalog = DocCatalog(content, i18n_config=i18n)
    assert locale_blocks(list(catalog.nodes)) == expected

    script = (
        "import sys\n"
        "from pathlib import Path\n"
        "from furatena.catalog.i18n import DocsI18nConfig, DocsLanguage\n"
        "from furatena.catalog.loader import DocCatalog\n"
        "langs = [('en', 1), ('zh-cn', 3), ('ja', 9), ('ko', 10), ('fa', 11)]\n"
        "i18n = DocsI18nConfig(default_language='en', fallback_to_default=True, strategy='subdir',\n"
        "    locale_content_dir='_locale',\n"
        "    languages=tuple(DocsLanguage(code=c, name=c, hreflang=c, weight=w) for c, w in langs))\n"
        "catalog = DocCatalog(Path(sys.argv[1]), i18n_config=i18n)\n"
        "blocks = []\n"
        "for node in catalog.nodes:\n"
        "    if not blocks or blocks[-1] != node.lang:\n"
        "        blocks.append(node.lang)\n"
        "print(','.join(blocks))\n"
    )
    for seed in ("1", "2", "3", "4", "5"):
        env = {**os.environ, "PYTHONHASHSEED": seed, "PYTHON_GIL": "0"}
        proc = subprocess.run(
            [sys.executable, "-c", script, str(content)],
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        assert proc.stdout.strip() == ",".join(expected), (seed, proc.stdout, proc.stderr[-500:])


def test_locale_docs_root_scopes_to_home_when_section_index_untranslated(tmp_path: Path) -> None:
    """A locale missing a section _index (fa concepts) must not promote a deep descendant to the section href (NEW-2, fa)."""
    from furatena.catalog.i18n import DocsI18nConfig, DocsLanguage

    content = tmp_path / "content"
    files = {
        "docs/_index.md": "---\ntitle: Documentation\nlang: en\n---\nDocs.\n",
        "docs/home/_index.md": "---\ntitle: Kubernetes Documentation\nlang: en\nweight: 10\n---\nHome.\n",
        "docs/concepts/_index.md": "---\ntitle: Concepts\nlang: en\nweight: 40\n---\nConcepts.\n",
        "docs/concepts/pods.md": "---\ntitle: Pods\nlang: en\nweight: 10\n---\nPods.\n",
        "docs/concepts/workloads/_index.md": "---\ntitle: Workloads\nlang: en\nweight: 20\n---\nWorkloads.\n",
        "docs/concepts/workloads/deployment.md": "---\ntitle: Deployments\nlang: en\nweight: 10\n---\nDeployments.\n",
        "_locale/fa/docs/_index.md": "---\ntitle: مستندات\nlang: fa\n---\n",
        "_locale/fa/docs/home/_index.md": "---\ntitle: مستندات کوبرنتیز\nlang: fa\nweight: 10\n---\n",
        "_locale/fa/docs/concepts/workloads/deployment.md": "---\ntitle: استقرارها\nlang: fa\nweight: 10\n---\n",
    }
    for rel, body in files.items():
        path = content / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")

    i18n = DocsI18nConfig(
        default_language="en",
        fallback_to_default=True,
        strategy="subdir",
        locale_content_dir="_locale",
        languages=(
            DocsLanguage(code="en", name="English", hreflang="en", weight=1),
            DocsLanguage(code="fa", name="فارسی", hreflang="fa", weight=2),
        ),
    )
    catalog = DocCatalog(content, i18n_config=i18n)

    tree = catalog.nav_tree(active_url=None, lang="fa")
    hrefs = [item["href"] for item in tree]
    assert "/fa/docs/concepts/workloads/deployment/" not in hrefs
    assert hrefs[0] == "/fa/docs/home/"
    assert "/fa/docs/concepts/" in hrefs

    rail_hrefs = [
        item["href"] for item in catalog.catalog_rail_items(active_url="/fa/docs/", lang="fa")
    ]
    assert "/fa/docs/concepts/" in rail_hrefs
    assert "/fa/docs/concepts/workloads/deployment/" not in rail_hrefs

    nav = catalog.docs_section_nav(active_url="/fa/docs/", lang="fa")
    assert len(nav) == 1
    assert nav[0]["href"] == "/fa/docs/home/"


def test_small_section_sidebar_is_inline_for_nojs_visitors(tmp_path: Path) -> None:
    """Sections with <= 40 links ship the real sidebar inline for no-JS visitors (QA-15)."""
    from furatena.catalog.docs_app import DocsApp
    from furatena.catalog.static_export import StaticExportOptions, export_static_site

    (tmp_path / "docs.yaml").write_text(
        """site:
  name: TestDocs
  url: https://example.com
mounts:
  - id: docs
    label: Docs
    content_root: content
    default: true
""",
        encoding="utf-8",
    )
    content = tmp_path / "content"
    files = {
        "_index.md": "---\ntitle: Home\n---\nWelcome.\n",
        "docs/_index.md": "---\ntitle: Documentation\n---\nDocs landing.\n",
        "docs/adopt/_index.md": "---\ntitle: Adopt\nweight: 10\n---\nAdopt.\n",
        "docs/adopt/start/_index.md": "---\ntitle: Start\nweight: 10\n---\nStart.\n",
        "docs/adopt/start/quickstart.md": "---\ntitle: Quickstart\nweight: 10\n---\nQuickstart.\n",
        "docs/big/_index.md": "---\ntitle: Big\nweight: 20\n---\nBig.\n",
    }
    for i in range(45):
        files[f"docs/big/page-{i:02d}.md"] = f"---\ntitle: Page {i}\nweight: {i + 1}\n---\nBody.\n"
    for rel, body in files.items():
        path = content / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")

    dapp = DocsApp.from_paths(tmp_path / "docs.yaml", repo_root=tmp_path)
    out = tmp_path / "public"
    export_static_site(dapp, StaticExportOptions(output_dir=out))

    small = (out / "docs" / "adopt" / "start" / "quickstart" / "index.html").read_text(
        encoding="utf-8"
    )
    assert 'data-fura-nav-src="/_nav/en/docs-adopt/sidebar.html"' in small
    assert "data-fura-nav-nojs" in small
    assert "chirp-theme-docs-nav__toggle" in small
    assert 'data-chirp-theme-doc-nav="catalog-nojs"' in small

    big = (out / "docs" / "big" / "page-00" / "index.html").read_text(encoding="utf-8")
    assert 'data-fura-nav-src="/_nav/en/docs-big/sidebar.html"' in big
    assert "data-fura-nav-nojs" not in big
    assert "fura-sidebar--fallback" in big
