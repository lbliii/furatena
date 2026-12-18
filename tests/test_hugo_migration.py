"""Tests for the Hugo documentation importer and migration dry-run report.

Fixture excerpts adapted from Kubernetes documentation (https://kubernetes.io/docs/),
licensed under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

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
