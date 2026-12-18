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
