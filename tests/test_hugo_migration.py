"""Tests for the Hugo documentation importer and migration dry-run report.

Fixture excerpts adapted from Kubernetes documentation (https://kubernetes.io/docs/),
licensed under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from furatena.catalog.migrate.hugo import (
    ShortcodeStats,
    build_hugo_dry_run_report,
    import_hugo_site,
    parse_hugo_frontmatter,
    parse_hugo_site_config,
    render_hugo_dry_run_markdown,
    run_hugo_build,
    transform_hugo_shortcodes,
    write_hugo_dry_run_report,
)


def _create_k8s_fixture(root: Path) -> Path:
    """Create a tiny multi-locale Hugo + Docsy fixture (CC BY 4.0 Kubernetes attribution)."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "hugo.toml").write_text(
        """
title = "Kubernetes"
baseURL = "https://kubernetes.io/"
defaultContentLanguage = "en"
theme = ["docsy"]

[params]
version = "v1.32"

[languages.en]
languageName = "English"
weight = 1
contentDir = "content/en"
languagedirection = "ltr"

[languages.zh-cn]
languageName = "中文"
weight = 2
contentDir = "content/zh-cn"
languagedirection = "ltr"

[languages.fa]
languageName = "ف\u0627رسی"
weight = 3
contentDir = "content/fa"
languagedirection = "rtl"
""".strip()
        + "\n",
        encoding="utf-8",
    )

    (root / "i18n").mkdir(parents=True)
    (root / "i18n" / "en.toml").write_text(
        '[main_prerequisites]\nother = "Before you begin"\n',
        encoding="utf-8",
    )
    (root / "i18n" / "zh-cn.toml").write_text(
        '[main_prerequisites]\nother = "准备开始"\n',
        encoding="utf-8",
    )

    (root / "content" / "en" / "examples").mkdir(parents=True)
    (root / "content" / "en" / "examples" / "pod.yaml").write_text(
        "apiVersion: v1\nkind: Pod\nmetadata:\n  name: demo\n",
        encoding="utf-8",
    )

    en_docs = root / "content" / "en" / "docs"
    (en_docs / "concepts").mkdir(parents=True)
    (en_docs / "_index.md").write_text(
        "---\ntitle: Documentation\nweight: 10\n---\n\nWelcome to Kubernetes {{< skew currentVersion >}}.\n",
        encoding="utf-8",
    )
    (en_docs / "concepts" / "pods.md").write_text(
        """---
title: Pods
linkTitle: Pods Overview
description: Smallest deployable units of computing in Kubernetes.
weight: 20
aliases:
  - /docs/user-guide/pods/
---

{{% heading "prerequisites" %}}

{{< feature-state for_k8s_version="v1.0" state="stable" >}}

{{< note >}}
A {{< glossary_tooltip text="Pod" term_id="pod" >}} runs one or more containers.
See [Docs]({{< ref "/docs/_index.md" >}}).
{{< /note >}}

{{< tabs name="pod_examples" >}}
{{< tab name="YAML" codelang="yaml" >}}
apiVersion: v1
kind: Pod
{{< /tab >}}
<!-- translator comment between tabs -->
{{< tab name="Sample" >}}
{{< code_sample file="pod.yaml" >}}
{{< /tab >}}
{{< /tabs >}}

{{< custom-widget foo="bar" >}}
""",
        encoding="utf-8",
    )
    (en_docs / "concepts" / "only-en.md").write_text(
        "---\ntitle: English Only Concept\nweight: 30\n---\n\nNot yet translated.\n",
        encoding="utf-8",
    )

    zh_docs = root / "content" / "zh-cn" / "docs" / "concepts"
    zh_docs.mkdir(parents=True)
    (zh_docs / "pods.md").write_text(
        '---\ntitle: Pod 概念\nweight: 20\n---\n\n{{% heading "prerequisites" %}}\n\nPod 是最小单元。\n',
        encoding="utf-8",
    )

    fa_docs = root / "content" / "fa" / "docs" / "concepts"
    fa_docs.mkdir(parents=True)
    (fa_docs / "pods.md").write_text(
        "---\ntitle: Pods FA\nweight: 20\n---\n\nPersian RTL docs.\n",
        encoding="utf-8",
    )
    return root


class TestHugoParserAndShortcodes:
    def test_parses_yaml_and_toml_frontmatter(self) -> None:
        meta, body, err = parse_hugo_frontmatter('+++\ntitle = "Hello"\nweight = 5\n+++\n\nBody.\n')
        assert err is None
        assert meta["title"] == "Hello"
        assert meta["weight"] == 5
        assert body.strip() == "Body."

    def test_parses_hugo_site_config_and_rtl(self, tmp_path: Path) -> None:
        src = _create_k8s_fixture(tmp_path / "k8s")
        site = parse_hugo_site_config(src)
        assert site.title == "Kubernetes"
        assert site.default_language == "en"
        assert site.layout_style == "content_dir"
        assert [lang.code for lang in site.languages] == ["en", "zh-cn", "fa"]
        fa = next(lang for lang in site.languages if lang.code == "fa")
        assert fa.rtl is True
        assert fa.direction == "rtl"

    def test_transforms_shortcodes_and_tracks_unsupported(self, tmp_path: Path) -> None:
        src = _create_k8s_fixture(tmp_path / "k8s")
        site = parse_hugo_site_config(src)
        stats = ShortcodeStats()
        pod_file = src / "content" / "en" / "docs" / "concepts" / "pods.md"
        meta, body, _ = parse_hugo_frontmatter(pod_file.read_text(encoding="utf-8"))
        out = transform_hugo_shortcodes(
            body,
            site=site,
            lang="en",
            source_path=pod_file,
            rel_dir=Path("docs/concepts"),
            page_meta=meta,
            stats=stats,
        )
        assert "## Before you begin" in out
        assert ":::{note}" in out
        assert ":::::{tabs}" in out
        assert "::::{tab-item} YAML" in out
        assert "```yaml" in out
        assert "apiVersion: v1" in out
        assert "<!-- unsupported-hugo-shortcode: custom-widget -->" in out
        assert stats.unsupported["custom-widget"] == 1
        assert stats.converted["note"] == 1
        assert stats.converted["tabs"] == 1


class TestHugoImportAndDryRunReport:
    def test_end_to_end_import_build_and_report(self, tmp_path: Path) -> None:
        src = _create_k8s_fixture(tmp_path / "k8s")
        project_dir = tmp_path / "furatena-proj"
        build_dir = project_dir / "public"

        result = import_hugo_site(src, project_dir, section="docs")
        assert result.selected_locales == ("en", "zh-cn", "fa")
        assert ("/docs/user-guide/pods/", "/docs/concepts/pods/") in result.aliases
        assert result.unsupported_shortcodes == {"custom-widget": 1}

        build_metrics = run_hugo_build(project_dir, build_dir)
        assert build_metrics["catalog_node_count"] >= 5
        assert build_metrics["exported_pages"] > 0

        report = build_hugo_dry_run_report(
            result,
            build_metrics=build_metrics,
            build_output_dir=build_dir,
        )
        assert report["agent_outputs"]["all_valid"] is True
        assert report["size_breakdown"]["html_page_size_kb"]["count"] > 0
        assert (build_dir / "zh-cn" / "catalog.json").is_file()
        assert (build_dir / "fa" / "search.json").is_file()
        assert (build_dir / "fa" / "docs" / "concepts" / "only-en" / "index.html").is_file()

        md_path, json_path = write_hugo_dry_run_report(report, project_dir)
        assert md_path.is_file()
        assert json_path.is_file()
        md_text = render_hugo_dry_run_markdown(report)
        assert "Output Size Breakdown" in md_text
        assert "custom-widget" in md_text
        parsed = json.loads(json_path.read_text(encoding="utf-8"))
        assert parsed["kind"] == "hugo_migration_dry_run"


def test_dry_run_resolves_only_source_backed_links_and_retains_examples(tmp_path: Path) -> None:
    src = _create_k8s_fixture(tmp_path / "k8s")
    static = src / "static"
    (static / "generated/api").mkdir(parents=True)
    (static / "generated/api/index.html").write_text("API")
    (static / "_redirects.base").write_text(
        "/old/ /moved/ 301\n/moved/ /docs/concepts/pods/ 301\n"
        "/loop/ /cycle/ 301\n/cycle/ /loop/ 301\n/other/* /docs/:splat 301\n"
        "/docs/reference/kubernetes-api/legacy/pod-v1/ /docs/reference/kubernetes-api/core/pod-v1/ 301\n"
    )
    api = src / "content/en/docs/reference/kubernetes-api/core/pod-v1.md"
    api.parent.mkdir(parents=True)
    api.write_text("---\ntitle: Pod API\napi_metadata:\n  kind: Pod\n---\n## Spec\n")
    page = src / "content/en/docs/example.md"
    page.write_text("""---
title: Example
---
[Moved](/old?q=1#spec) [Hosted](/generated/api/#pods) [Loop](/loop/)
[Missing](/other/missing/) [Alias](/docs/user-guide/pods/)
`[Example](/old/)`
```md
[Unchanged](/old/) [Not a link](/oops/)
```
<!-- [Ignored](/comment/) -->
{{< api-reference page="legacy/pod-v1" >}}
{{< api-reference page="core/pod-v1" anchor="spec" text="Pod spec" >}}
{{< tutorials/modules >}}
{{< tutorials/module title="Learn" path="/docs/concepts/pods/" >}}
{{< /tutorials/modules >}}
{{< not-implemented >}}
""")
    out = tmp_path / "export"
    dry = import_hugo_site(src, out, section="docs", dry_run=True)
    assert not out.exists()
    assert dry.unsupported_samples["not-implemented"] == ("content/en/docs/example.md:16",)
    result = import_hugo_site(src, out, section="docs")
    assert (
        build_hugo_dry_run_report(dry)["broken_links"]
        == build_hugo_dry_run_report(result)["broken_links"]
    )
    assert result.link_audit["source_hosted_count"] == 1
    assert result.link_audit["redirected_count"] == 2
    broken = {item["target"] for item in result.link_audit["top_broken"]}
    assert {"/loop/", "/other/missing/"} <= broken
    assert not broken.intersection({"/oops/", "/comment/", "/generated/api/", "/old/"})
    body = (out / "content/docs/example.md").read_text()
    assert "[Moved](/docs/concepts/pods/?q=1#spec)" in body
    assert "[Hosted](https://kubernetes.io/generated/api/#pods)" in body
    assert "[Unchanged](/old/)" in body and "[Example](/old/)" in body
    assert "[Pod](/docs/reference/kubernetes-api/core/pod-v1/)" in body
    assert "[Pod spec](/docs/reference/kubernetes-api/core/pod-v1/#spec)" in body
    assert "- [Learn](/docs/concepts/pods/)" in body


def test_link_audit_respects_fallback_configuration_and_prior_output(tmp_path: Path) -> None:
    src = _create_k8s_fixture(tmp_path / "k8s")
    (src / "content/en/docs/check.md").write_text("[Translated](/fa/docs/concepts/only-en/)")
    stale = tmp_path / "out/content/_locale/fa/docs/concepts/only-en.md"
    stale.parent.mkdir(parents=True)
    stale.write_text("Stale")
    for enabled in (True, False):
        result = import_hugo_site(
            src, tmp_path / "out", section="docs", dry_run=True, fallback_to_default=enabled
        )
        missing = {row["target"] for row in result.link_audit["top_broken"]}
        assert ("/fa/docs/concepts/only-en/" in missing) is not enabled
    assert stale.read_text() == "Stale"


def test_hugo_resources_follow_configured_roots_and_report_missing_inputs(tmp_path: Path) -> None:
    src = _create_k8s_fixture(tmp_path / "k8s")
    config = src / "hugo.toml"
    config.write_text(
        'contentDir = "content/en"\n'
        + config.read_text().replace(
            "[params]",
            '[params]\ngithubWebsiteRaw = "raw.githubusercontent.com/kubernetes/website"',
        )
    )
    includes = src / "content/en/includes"
    includes.mkdir()
    (includes / "prereqs.md").write_text(
        "---\ntitle: Requirements\n---\n{{< note >}}Check versions.{{< /note >}}"
    )
    (includes / "cycle.md").write_text('{{< include "cycle.md" >}}')
    translated = src / "content/zh-cn"
    (translated / "examples").mkdir()
    (translated / "examples/pod.yaml").write_text("name: local-copy\n")
    article = translated / "docs/check.md"
    article.write_text("""---
title: Check
---
{{< include "prereqs.md" >}}
{{< code_sample file="pod.yaml" >}}
{{< example file="pod.yaml" >}}Example{{< /example >}}
{{< include "cycle.md" >}}
{{< code_sample file="missing.yaml" >}}
{{< tabs >}}{{< tab name="Prerequisites" include="prereqs" />}}{{< /tabs >}}
""")
    out = tmp_path / "project"
    result = import_hugo_site(src, out, section="docs")
    body = (out / "content/_locale/zh-cn/docs/check.md").read_text()
    assert "name: local-copy" in body
    assert (
        "https://raw.githubusercontent.com/kubernetes/website/main/content/zh-cn/examples/pod.yaml"
        in body
    )
    assert body.count("Check versions.") == 2 and "{{< note" not in body
    assert "name: demo" in (out / "content/docs/concepts/pods.md").read_text()
    assert result.unsupported_samples["include"] == ("content/en/includes/cycle.md:1",)
    assert result.unsupported_samples["code_sample"] == ("content/zh-cn/docs/check.md:8",)


def test_nested_hugo_locales_keep_authored_heading_depth(tmp_path: Path) -> None:
    src = _create_k8s_fixture(tmp_path / "k8s")
    translations = src / "i18n/zh-cn"
    translations.mkdir()
    (translations / "tasks.toml").write_text('[objectives_heading]\nother = "教程目标"\n')
    page = src / "content/zh-cn/docs/lesson.md"
    page.write_text('#### {{% heading "objectives" %}}\n\n## {{% heading "prerequisites" %}}\n')
    out = tmp_path / "project"
    import_hugo_site(src, out, section="docs")
    body = (out / "content/_locale/zh-cn/docs/lesson.md").read_text()
    assert "#### 教程目标" in body
    assert "## 准备开始" in body
    assert "## \n" not in body


def test_non_rendering_resources_populate_hugo_bundle_without_extra_pages(tmp_path: Path) -> None:
    src = _create_k8s_fixture(tmp_path / "k8s")
    ref = Path("docs/reference/command-line-tools-reference")
    gates = src / "content/en" / ref / "feature-gates"
    gates.mkdir(parents=True)
    (gates / "index.md").write_text(
        "<!-- {{< missing >}} -->\n"
        '{{< feature-gate-table include="alpha,beta" >}}\n'
        '{{< feature-gate-table include="ga,deprecated" >}}\n'
        '{{< feature-gate-list include="alpha,beta,ga,deprecated" >}}'
    )
    (gates.parent / "removed.md").write_text(
        '{{< feature-gate-table show-removed="true" >}}\n'
        '{{< feature-gate-list show-removed="true" >}}'
    )
    for title, extra in (
        ("Preview", ""),
        ("Graduated", "  - stage: stable\n    defaultValue: true\n"),
        ("Retired", "removed: true\n"),
        ("Draft", "draft: true\n"),
    ):
        (gates / f"{title}.md").write_text(
            f"---\ntitle: {title}\ncontent_type: feature_gate\n_build:\n  render: false\n"
            f"stages:\n  - stage: alpha\n    defaultValue: false\n    fromVersion: '1.20'\n{extra}"
            "---\nDescription {{< param version >}}."
        )
    (gates.parent / "hidden.md").write_text("---\nbuild:\n  render: false\n---\nInvisible")
    out = tmp_path / "out"
    dry = import_hugo_site(src, out, section="docs", dry_run=True)
    actual = import_hugo_site(src, out, section="docs")
    assert dry.locale_metrics == actual.locale_metrics
    assert dry.locale_metrics == import_hugo_site(src, out, section="docs").locale_metrics
    directory = out / "content" / ref
    assert not (directory / "hidden.md").exists()
    assert [p.name for p in (directory / "feature-gates").iterdir()] == ["_index.md"]
    body = (directory / "feature-gates/_index.md").read_text()
    assert body.count("](#Graduated)") == 2
    assert body.count("](#Preview)") == 1
    assert 'id="Graduated"' in body and "Description v1.32." in body
    assert "false | Alpha | 1.20" in body and "true | Stable" in body
    assert "Draft" not in body and "Retired" not in body
    assert "missing" not in actual.unsupported_samples
    removed = (directory / "removed.md").read_text()
    assert "From | To" in removed and "Retired" in removed and "Preview" not in removed


def test_partial_import_preserves_redirect_fragments_and_excluded_pages(tmp_path: Path) -> None:
    src = _create_k8s_fixture(tmp_path / "k8s")
    static = src / "static"
    static.mkdir()
    (static / "_redirects").write_text(
        "/legacy/ /docs/concepts/pods/#status 301\n/previous/ /news/ 302\n"
    )
    (src / "content/en/news.md").write_text("---\ntitle: News\n---\nUpdates")
    (src / "content/en/draft.md").write_text("---\ndraft: true\n---\nDraft")
    (src / "content/en/docs/check.md").write_text(
        "[Status](/legacy/?v=3) [Own](/legacy/#mine) [News](/previous/#post) [Draft](/draft/)"
    )
    out = tmp_path / "out"
    result = import_hugo_site(src, out, section="docs")
    body = (out / "content/docs/check.md").read_text()
    assert "[Status](/docs/concepts/pods/?v=3#status)" in body
    assert "[Own](/docs/concepts/pods/#mine)" in body
    assert "[News](https://kubernetes.io/news/#post)" in body
    assert "[Draft](/draft/)" in body
    assert any(
        row["target"] == "/draft/" and row["sources"] == ["content/en/docs/check.md"]
        for row in result.link_audit["unresolved"]
    )


def test_imported_glossary_tutorial_and_image_assets(tmp_path: Path) -> None:
    src = _create_k8s_fixture(tmp_path / "source")
    docs = src / "content/en/docs"
    terms = docs / "reference/glossary"
    terms.mkdir(parents=True)
    (terms / "pod.md").write_text(
        "---\ntitle: Pod\nshort_description: A workload.\n---\nA single workload.\n"
    )
    diagram = docs / "pods.svg"
    diagram.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 40"><rect width="80" height="40"/></svg>'
    )
    (docs / "guide.md").write_text("""---
title: Guide
---
`{{< glossary_tooltip term_id="pod" >}}`
{{< glossary_definition term_id="pod" length="short" >}}
{{< tutorials/carousel >}}
{{< tutorials/carousel-item image="/docs/pods.svg" >}}
{{< /tutorials/carousel >}}
![Example with [nested link](/docs/) in its caption](/docs/pods.svg)
![Missing](not-found.png)
```text
{{</* tabs >}}
{{< tab name="Example" >}}sample{{< /tab >}}
{{< /tabs */>}}
![Literal](example.png)
```
""")
    output = tmp_path / "out"
    dry = import_hugo_site(src, output, dry_run=True, section="docs")
    assert not output.exists()
    actual = import_hugo_site(src, output, section="docs")
    assert (
        dry.image_audit
        == actual.image_audit
        == {"resolved": 1, "missing": {"not-found.png": "content/en/docs/guide.md"}}
    )
    body = (output / "content/docs/guide.md").read_text()
    assert actual.shortcode_substitutions["tutorials/carousel-item"] == 1
    assert "[`pod`](/docs/reference/glossary/pod/)" in body and "A single workload." in body
    assert "::::{tab-item}" not in body and "{{< tab" in body
    (asset,) = (output / "theme/assets/imported-images").iterdir()
    assert body.count(f"/docs-theme/imported-images/{asset.name}") == 2
    assert "data:image/svg+xml;base64," in asset.read_text()
    run_hugo_build(output, output / "public")
    report = build_hugo_dry_run_report(actual, build_output_dir=output / "public")
    rendered = report["rendered_links"]
    assert any(row["target"] == "/docs/guide/not-found.png" for row in rendered["unresolved"])
    assert "Published article links" in render_hugo_dry_run_markdown(report)
    assert "查找页面" in (output / "public/zh-cn/index.html").read_text()
    chinese = (output / "public/zh-cn/docs/concepts/pods/index.html").read_text()
    assert "专注模式" in chinese and 'href="/zh-cn/"' in chinese
    assert 'aria-label="搜索文档"' in chinese
    assert (
        output / "public/docs-theme/imported-images" / asset.name
    ).read_bytes() == asset.read_bytes()


def test_localized_hugo_redirects_and_prior_public_site(tmp_path: Path) -> None:
    src = _create_k8s_fixture(tmp_path / "source")
    (src / "static").mkdir()
    (src / "static/_redirects").write_text("/previous/ /docs/concepts/pods/ 301")
    previous = tmp_path / "prior"
    (previous / "blog/2025/launch").mkdir(parents=True)
    (previous / "blog/2025/launch/index.html").write_text("public")
    (previous / "pod.yaml").write_text("kind: Pod")
    (src / "content/zh-cn/docs/local-only.md").write_text(
        "---\nmain_menu: false\n---\nTranslation only"
    )
    (src / "content/zh-cn/docs/guide.md").write_text(
        "[`spec.containers[*]`](/previous/) [example\nfile](/pod.yaml) "
        "[Pods](/zh-cn/previous/#pods) [Caps](/zh-cn//docs/concepts/Pods.md) "
        "[Release](/blog/2025/launch/?view=short#features) [Missing](/unknown/)"
        '<a class="doc" href="/docs/local-only/?x=1#detail">Local</a>'
        '<!-- <a href="/ignored/"> --> `<a href="/example/">`'
    )
    output = tmp_path / "out"
    report = import_hugo_site(src, output, hugo_public=previous, section="docs")
    body = (output / "content/_locale/zh-cn/docs/guide.md").read_text()
    assert "main_menu: false" in (output / "content/_locale/zh-cn/docs/local-only.md").read_text()
    assert body.count("](/zh-cn/docs/concepts/pods/") == 2
    assert "[`spec.containers[*]`](/docs/concepts/pods/)" in body
    assert "[example\nfile](https://kubernetes.io/pod.yaml)" in body
    assert "[Release](https://kubernetes.io/blog/2025/launch/?view=short#features)" in body
    assert 'href="/zh-cn/docs/local-only/?x=1#detail"' in body
    assert not any(
        item["target"] in {"/example/", "/ignored/"} for item in report.link_audit["unresolved"]
    )
    assert any(item["target"] == "/unknown/" for item in report.link_audit["unresolved"])


def test_rendered_article_audit_resolves_subpaths_without_fetching_links(tmp_path: Path) -> None:
    from furatena.catalog.migrate.hugo_links import audit_rendered_articles

    (tmp_path / "export.manifest.json").write_text('{"base_path":"/manual"}')
    (tmp_path / "diagram.svg").touch()
    guide = tmp_path / "guide"
    guide.mkdir()
    (guide / "index.html").write_text("""
        <nav><a href="/outside">Menu</a></nav>
        <article><div class="docs-content prose">
        <a href="/manual/guide?lang=en#chapter">Article</a>
        <img src="../diagram.svg">
        <a name="旧"></a>
        <h2 id="hello">Hello</h2>
        <a href="#%E6%97%A7">Legacy target</a>
        <a href="#hello">Same article</a>
        <a href="#missing">Missing heading</a>
        <!-- <a href="comment">Example</a> -->
        <a href="https://example.org/">External</a>
        <a href="other">Missing</a>
        </div></article>
        <aside>
            <a href="#hello" data-toc-item="#hello">Hello</a>
            <a href="#lost" data-toc-item="#lost">Truncated section</a>
        </aside>
        """)
    result = audit_rendered_articles(tmp_path)
    assert result["checked"] == 3
    assert result["fragments"]["checked"] == 6
    assert result["fragments"]["toc_checked"] == 2
    assert result["fragments"]["broken_count"] == 3
    assert {item["target"] for item in result["fragments"]["unresolved"]} == {
        "/manual/guide/#chapter",
        "/manual/guide/#lost",
        "/manual/guide/#missing",
    }
    assert result["unresolved"] == [
        {"target": "/manual/guide/other", "count": 1, "sources": ["/manual/guide/"]}
    ]


def test_reviewed_links_are_last_resort_and_code_is_literal(tmp_path: Path) -> None:
    source = _create_k8s_fixture(tmp_path / "src")
    output = tmp_path / "out"
    example = """    ```md
    * [Old](/truncated* [Old](/retired/)
    <!-- [Literal](/comment/) -->
    [Heading](\uff03translated)
    ```"""
    (source / "content/en/docs/page.md").write_text(
        "---\ntitle: Sample\n---\n"
        "[Relative](../retired/?key=value#old) [External](/upstream/)\n"
        "[Current](/docs/concepts/pods/) [Invalid](/unknown/)\n"
        "<!-- Hidden\n\n[Comment](/comment/) -->\n"
        "* [Old](/truncated* [Old](/retired/)\n"
        "[Heading](\uff03translated)\n" + example + "\n"
    )
    mapping = tmp_path / "links.json"
    mapping.write_text(
        json.dumps(
            {
                "/docs/retired": "/docs/concepts/pods/#new",
                "/retired/": "/docs/concepts/pods/",
                "/upstream/": "https://docs.example.org/v1/",
                "/docs/concepts/pods/": "/unknown/",
                "/unknown/": "/still-missing/",
            }
        )
    )
    dry = import_hugo_site(source, output, section="docs", hugo_link_map=mapping, dry_run=True)
    assert not output.exists()
    result = import_hugo_site(source, output, section="docs", hugo_link_map=mapping)
    audit = result.link_audit
    assert audit == dry.link_audit
    assert audit["reviewed_count"] == 3 and audit["external_count"] == 1
    assert audit["unused_link_map"] == ["/docs/concepts/pods/", "/unknown/"]
    assert "/unknown/" in {row["target"] for row in audit["unresolved"]}
    body = (output / "content/docs/page.md").read_text()
    assert "[Relative](/docs/concepts/pods/?key=value#new)" in body
    assert "[Current](/docs/concepts/pods/)" in body
    assert "[External](https://docs.example.org/v1/)" in body
    assert "[Heading](#translated)" in body
    assert "* [Old](/docs/concepts/pods/)" in body
    assert "Hidden" not in body and example in body


@pytest.mark.parametrize(
    "url", ["//evil.example", "/../escape", "javascript:bad", "https://user@host/path"]
)
def test_hugo_rejects_invalid_link_map_before_scaffolding(tmp_path: Path, url: str) -> None:
    source = _create_k8s_fixture(tmp_path / "src")
    mapping = tmp_path / "links.json"
    mapping.write_text(json.dumps({"/old/": url}))
    with pytest.raises(ValueError, match="link map"):
        import_hugo_site(source, tmp_path / "out", hugo_link_map=mapping)
    assert not (tmp_path / "out").exists()


def test_hugo_api_types_and_command_tables_keep_deep_links(tmp_path: Path) -> None:
    source = _create_k8s_fixture(tmp_path / "src")
    (source / "content/en/docs/example.md").write_text("""---
title: Example
api_metadata:
  kind: Widget
---
[Type](#Widget) [Command](#apply)

[Translated](/docs/example/#Widget\uff09\uff0c

<table>
    <tr><td>
    <!-- Translator note -->
    [Reference](/docs/example/#Widget)

:::{note} Feature state
Version 1 [stable]
:::
    </td></tr>
    <tr><td><tt>type(<object>)<tt> and <tt>name<T><tt></td></tr>
    <tr><td><code>[Literal](/docs/example/#Widget)</code></td></tr>
</table>

<div>
![A figure](/sample.png)
</div>

~~~html
<table>
    <tr><td>[Sample](/docs/example/#Widget)</td></tr>
</table>
~~~

Command | Usage
------- | -----
`apply` | `tool apply file`
`other` | `tool unrelated`

```
`ignore` | `tool ignore`
```
""")
    output = tmp_path / "export"
    result = import_hugo_site(source, output, section="docs")
    body = (output / "content/docs/example.md").read_text()
    assert '<a name="Widget"></a>' in body and '<a name="apply"></a>' in body
    assert 'name="ignore"' not in body and 'name="other"' not in body
    run_hugo_build(output, output / "public")
    report = build_hugo_dry_run_report(result, build_output_dir=output / "public")
    fragments = report["rendered_links"]["fragments"]
    assert "[Translated](/docs/example/#Widget)\uff0c" in body
    assert '<a href="/docs/example/#Widget">Reference</a>' in body
    assert "<strong>Feature state</strong> Version 1 [stable]" in body
    assert "<code>[Literal](/docs/example/#Widget)</code>" in body
    assert "<td>[Sample](/docs/example/#Widget)</td>" in body
    assert "<div>" not in body
    published = (output / "public/docs/example/index.html").read_text()
    assert "<tt>type(&lt;object&gt;)</tt>" in body
    assert "type(&lt;object&gt;)" in published
    assert 'alt="A figure"' in published
    assert "&lt;/td&gt;" not in published.split("</table>", 1)[0]
    assert fragments["checked"] >= 4
    assert not any(row["target"].startswith("/docs/example/#") for row in fragments["unresolved"])
    assert (
        '<td><a name="apply"></a><code>apply</code></td>'
        in (output / "public/docs/example/index.html").read_text()
    )


def test_section_repair_respects_live_targets_locale_and_code(tmp_path: Path) -> None:
    src = _create_k8s_fixture(tmp_path / "source")
    (src / "content/en/docs/types.md").write_text("""---
title: Types
---
## A feature {#FeatureFlag}
## Another feature {#feature-flag}
## Example.io/Name
## Ready {#Ready}
## Safe {#a-b}
## Other {#ab}
## Node {#NodeStatus}

[Here](#example-io-name)
```md
<a name="obsolete"></a>
[Here](#example-io-name)
```
""")
    (src / "content/en/docs/example.md").write_text("""---
title: Example
---
[Working](/docs/types/#Ready)
[Exact](/docs/types/#featureFlag)
[Typo](../types/?q=1#example-io-name "title")
[Ambiguous](/docs/types/#A_B)
[Reviewed](/docs/types/#obsolete)
[No target](/docs/types/#unknown)
[NodeStatus](/docs/types/#status-1)
""")
    zh = src / "content/zh-cn/docs"
    (zh / "types.md").write_text("---\ntitle: Types\n---\n## 端口 {#ports-zh}\n## 本地 {#ab}\n")
    (zh / "example.md").write_text(
        "---\ntitle: Example\n---\n[中文](/docs/types/#ports-zh)\n[English](/zh-cn/docs/types/#Ready)\n"
        "[Default](/zh-cn/docs/types/#obsolete)\n[Local](/zh-cn/docs/types/#old/)\n"
        "[Keep](/zh-cn/docs/types/#ab)\n[Peer](/zh-cn/docs/types/#featureFlag)\n"
    )
    rules = tmp_path / "rules.json"
    rules.write_text(
        json.dumps(
            {
                "/docs/types/#Ready": "/docs/types/#ab",
                "/docs/types/#old/": "/docs/types/#ab",
                "/docs/types/#ab": "/docs/types/#Ready",
                "/docs/types/#obsolete": "/docs/types/#Ready",
                "/docs/types/#unknown": "/docs/types/#absent",
            }
        )
    )
    out = tmp_path / "site"
    dry = import_hugo_site(src, out, section="docs", hugo_link_map=rules, dry_run=True)
    assert not out.exists()
    actual = import_hugo_site(src, out, section="docs", hugo_link_map=rules)
    assert actual.link_audit == dry.link_audit
    assert actual.link_audit["unused_link_map"] == [
        "/docs/types/#Ready",
        "/docs/types/#ab",
        "/docs/types/#unknown",
    ]
    body = (out / "content/docs/example.md").read_text()
    summary = render_hugo_dry_run_markdown(build_hugo_dry_run_report(dry))
    assert "Could not verify 2 section links" in summary
    assert actual.link_audit["unresolved_fragment_count"] == 2
    assert {r["target"] for r in actual.link_audit["unresolved_fragments"]} == {
        "/docs/types/#A_B",
        "/docs/types/#unknown",
    }
    assert "[Exact](/docs/types/#FeatureFlag)" in body
    assert "[Working](/docs/types/#Ready)" in body
    assert '[Typo](/docs/types/?q=1#exampleioname "title")' in body
    assert "[Reviewed](/docs/types/#Ready)" in body
    assert "[No target](/docs/types/#unknown)" in body
    assert "[Ambiguous](/docs/types/#A_B)" in body
    assert "[NodeStatus](/docs/types/#NodeStatus)" in body
    types = (out / "content/docs/types.md").read_text()
    assert "[Here](#exampleioname)" in types
    assert types.count("[Here](#example-io-name)") == 1
    translated = (out / "content/_locale/zh-cn/docs/example.md").read_text()
    assert "[Default](/docs/types/#Ready)" in translated
    assert "[Local](/zh-cn/docs/types/#ab)" in translated
    assert "[Keep](/zh-cn/docs/types/#ab)" in translated
    assert "[Peer](/docs/types/#FeatureFlag)" in translated
    assert "[中文](/zh-cn/docs/types/#ports-zh)" in translated
    assert "[English](/docs/types/#Ready)" in translated


def test_qualified_symbol_requires_a_unique_sibling_heading(tmp_path: Path) -> None:
    src = _create_k8s_fixture(tmp_path / "src")
    docs = src / "content/en/docs"
    (docs / "first.md").write_text("""---
title: First
---
[TypeName](#api-v2-TypeName)
[OtherType](#api-v2-OtherType)
[ThirdType](#api-v2-ThirdType)
[Unqualified](#Unqualified)
[Wrong label](#api-v2-TypeName)
""")
    (docs / "second.md").write_text("""---
title: Second
---
## `TypeName` {#api-v2-TypeName}
## OtherType {#api-v2-OtherType}
## Wrong title {#api-v2-ThirdType}
## Unqualified {#Unqualified}
""")
    (docs / "third.md").write_text("---\ntitle: Third\n---\n## OtherType {#api-v2-OtherType}\n")
    out = tmp_path / "out"
    report = import_hugo_site(src, out, section="docs")
    body = (out / "content/docs/first.md").read_text()
    assert "[TypeName](/docs/second/#api-v2-TypeName)" in body
    for name in ("OtherType", "ThirdType"):
        assert f"[{name}](#api-v2-{name})" in body
    assert "[Unqualified](#Unqualified)" in body
    assert "[Wrong label](#api-v2-TypeName)" in body
    assert any(r["reason"] == "sibling-symbol" for r in report.link_audit["fragment_rewrites"])


def test_hugo_product_docs_import(tmp_path: Path) -> None:
    root = tmp_path / "site"
    content = root / "content/en"
    for folder in (
        "config/_default",
        "config/live",
        "content/en/api/latest/logs",
        "static/images",
        "layouts/shortcodes",
    ):
        (root / folder).mkdir(parents=True)
    (root / "config/_default/config.yaml").write_text(r"""
languages:
  en: {contentDir: content/en}
ignoreFiles: ['\.mdoc\.md$', '^examples/', 'unhandled.*\.md$']
cascade:
  - build: {render: never}
    target: {kind: page, path: '/api/latest/*/*'}
""")
    (root / "config/live/config.yaml").write_text("baseURL: https://docs.example.org/\n")
    (root / "static/images/logo.png").write_bytes(b"logo")
    (root / "layouts/shortcodes/X.html").write_text("icon-check")
    (content / "examples").mkdir()
    for name in ("examples/demo.md", "guide.mdoc.md", "api/latest/logs/stub.md"):
        (content / name).write_text("Not for publication")
    (content / "api/latest/logs/_index.md").write_text("Section")
    (content / "api/latest/logs/live.md").write_text("---\nbuild: {render: always}\n---\nLive")
    (content / "search.md").write_text('<div id="searchbox"></div>')
    (content / "logs.md").write_text(
        "---\naliases: [/legacy/]\n---\n## Setup\n\nIncluded instructions"
    )
    (content / "guide.md").write_text("""---
title: Guide
further_reading:
  - {link: logs/, text: Read more}
  - {link: 'javascript:alert(1)', text: Rejected}
---
[See logs][1] and [Search](/search/).

[1]: </legacy/#setup> "Guide title"
[2]: A note, not a definition.
[^3]: Footnote

```md
[4]: /unchanged/
```

{{< img src="logo.png" alt="Logo" >}}
{{< X >}} {{< ui >}}Click{{< /ui >}}
{{< nextlink href="logs/" >}}Next{{< /nextlink >}}
{{< partial name="whats-next/whats-next.html" >}}
{{< include-markdown "/logs" >}}
{{< code-block lang="sh" >}}echo {{< region-param key="dd_site" >}}{{< /code-block >}}
""")
    out = tmp_path / "project"
    dry = import_hugo_site(root, out, dry_run=True)
    assert not out.exists()
    result = import_hugo_site(root, out)
    assert result.site.base_url == "https://docs.example.org/"
    assert result.link_audit == dry.link_audit
    assert result.link_audit["broken_count"] == 0
    assert result.image_audit == dry.image_audit == {"resolved": 1, "missing": {}}
    assert any("unhandled" in warning for warning in result.warnings)
    pages = set(result.default_canonical_slugs)
    assert pages == {"", "guide", "logs", "api/latest/logs", "api/latest/logs/live"}
    body = (out / "content/guide.md").read_text()
    assert '[1]: </logs/#setup> "Guide title"' in body
    assert "[4]: /unchanged/" in body
    assert "✓ **Click**" in body
    assert "[Next](/logs/)" in body and "[Read more](/logs/)" in body
    assert "Included instructions" in body
    assert "javascript:" not in body
    assert "```sh\necho ${DD_SITE}" in body
    run_hugo_build(out, out / "public")
    assert (out / "public/search/index.html").is_file()
    assert 'href="/logs/#setup"' in (out / "public/guide/index.html").read_text()


def test_hugo_keeps_authored_service_guides_and_rejects_unsafe_language(tmp_path: Path) -> None:
    root = tmp_path / "site"
    content = root / "content"
    content.mkdir(parents=True)
    (content / "search.md").write_text("Search tips")
    (content / "search-guide.md").write_text("Another guide")
    (content / "intro.md").write_text("[Guide](/search/)\n")
    out = tmp_path / "out"
    import_hugo_site(root, out)
    assert "Search tips" in (out / "content/search-guide-2.md").read_text()
    assert "Another guide" in (out / "content/search-guide.md").read_text()
    assert "[Guide](/search-guide-2/)" in (out / "content/intro.md").read_text()
    (root / "hugo.yaml").write_text("languages: {'../escape': {contentDir: content}}\n")
    with pytest.raises(ValueError, match="Invalid Hugo language"):
        import_hugo_site(root, tmp_path / "invalid")


def test_hugo_sitemaps_are_offline_exact_and_secondary(tmp_path: Path) -> None:
    source = _create_k8s_fixture(tmp_path / "site")
    (source / "content/en/docs/example.md").write_text(
        "[Local](/docs/concepts/pods/) [Outside](/other/) [Ignored](/bad/)\n\n"
        "[Learn][1]\n\n[1]: /generated/?lang=en#install\n"
    )
    file = tmp_path / "source.xml"
    file.write_text("""<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
    <url><loc>https://kubernetes.io/generated/</loc></url>
    <url><loc>https://kubernetes.io/docs/concepts/pods/</loc></url>
    <url><loc>https://kubernetes.io.evil.invalid/other/</loc></url>
    <url><loc>https://kubernetes.io/../bad/</loc></url>
    </urlset>""")
    out = tmp_path / "out"
    dry = import_hugo_site(source, out, hugo_sitemaps=(file,), dry_run=True)
    assert not out.exists()
    result = import_hugo_site(source, out, hugo_sitemaps=(file,))
    assert dry.link_audit == result.link_audit
    assert result.link_audit["sitemap_count"] == 1
    body = (out / "content/docs/example.md").read_text()
    assert "[1]: https://kubernetes.io/generated/?lang=en#install" in body
    assert "[Local](/docs/concepts/pods/) [Outside](/other/) [Ignored](/bad/)" in body
    for invalid in ("<sitemapindex/>", "<urlset", "<!DOCTYPE urlset><urlset/>", "<urlset/>"):
        file.write_text(invalid)
        with pytest.raises(ValueError):
            import_hugo_site(source, tmp_path / "unused", hugo_sitemaps=(file,))
    assert not (tmp_path / "unused").exists()


def test_video_shortcode_publishes_referenced_media_and_reports_missing(tmp_path: Path) -> None:
    src = _create_k8s_fixture(tmp_path / "source")
    media = src / "static/images"
    media.mkdir(parents=True, exist_ok=True)
    (media / "demo.mp4").write_bytes(b"video fixture")
    (media / "unused.mp4").write_bytes(b"unpublished")
    (media / "cats&dogs.webm").write_bytes(b"second fixture")
    (src / "content/en/docs/show.md").write_text(
        """---
title: Show
---

{{< img src="/demo.mp4" alt="Watch & learn" video="true" >}}

<video controls data-src="/unused.mp4"><source src="/cats&amp;dogs.webm"></video>

{{< img src="/missing.webm" video="true" >}}

{{< img src="https://example.org/remote.mp4" >}}

```
<video src="/unused.mp4"></video>
```
"""
    )
    output = tmp_path / "import"
    dry = import_hugo_site(src, output, dry_run=True, section="docs")
    assert not output.exists()
    actual = import_hugo_site(src, output, section="docs")
    assert (
        dry.video_audit
        == actual.video_audit
        == {"resolved": 2, "missing": {"/missing.webm": "content/en/docs/show.md"}}
    )
    assets = output / "theme/assets/imported-videos"
    (video,) = assets.glob("*.mp4")
    (alternate,) = assets.glob("*.webm")
    assert alternate.read_bytes() == b"second fixture"
    assert video.read_bytes() == b"video fixture"
    run_hugo_build(output, output / "public")
    report = build_hugo_dry_run_report(actual, build_output_dir=output / "public")
    assert report["videos"] == dry.video_audit
    assert "## Article videos" in render_hugo_dry_run_markdown(report)
    article = (output / "public/docs/show/index.html").read_text()
    assert "<video controls" in article
    assert f"/docs-theme/imported-videos/{alternate.name}" in article
    assert 'aria-label="Watch &amp; learn"' in article
    assert f'src="/docs-theme/imported-videos/{video.name}?v=' in article
    assert (
        output / "public/docs-theme/imported-videos" / video.name
    ).read_bytes() == b"video fixture"
    assert "https://example.org/remote.mp4" in article
    assert any("missing.webm" in row["target"] for row in report["rendered_links"]["unresolved"])
