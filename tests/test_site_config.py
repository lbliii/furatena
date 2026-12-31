"""Site branding configuration tests."""

from __future__ import annotations

from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
APP_ROOT = REPO / "app"


@pytest.fixture(scope="module")
def docs_config():
    from furatena.catalog.config import load_docs_config

    return load_docs_config(APP_ROOT / "docs.yaml")


class TestSiteConfig:
    def test_site_name_from_docs_yaml(self, docs_config) -> None:
        assert docs_config.site.name == "Furatena"
        assert docs_config.site.mark == "𐂛"

    def test_navigation_separates_product_and_resource_links(self, docs_config) -> None:
        nav = docs_config.site.navigation
        assert nav is not None
        product_hrefs = {link.href for link in nav.documentation.links}
        resource_hrefs = {link.href for link in nav.develop.links}
        assert nav.documentation.overview_href == "/platform/"
        assert product_hrefs == {
            "/product/testing/",
            "/proof/",
            "/agents/",
            "/product/editions/",
            "/product/studio/",
        }
        assert "/docs/get-started/" in resource_hrefs
        assert "/docs/operations/consume-agent-outputs/" in resource_hrefs

    def test_home_ctas(self, docs_config) -> None:
        home = docs_config.site.home
        assert home.cta_primary.href == "/docs/get-started/"
        assert home.cta_secondary.href == "/docs/operations/consume-agent-outputs/"
        assert home.visual.cta_href == "#report"
        assert home.ideas is not None
        assert {item.action.href for item in home.ideas.features if item.action} == {
            "/platform/",
            "/product/testing/",
            "/docs/authoring/lifecycle-workflow/",
            "/docs/operations/docs-quality/",
            "/product/studio/",
        }
        assert home.quick_start is not None
        assert "uv run fura serve" in home.quick_start.commands
        assert home.explore is not None
        assert {link.href for link in home.explore.links} == {
            "/themes/",
            "/platform/",
            "/product/testing/",
            "/agents/",
            "/product/editions/",
            "/product/studio/",
            "/use-cases/release-checks/",
            "/use-cases/developer-onboarding/",
            "/use-cases/api-changes/",
            "/use-cases/technical-support/",
            "/migration/",
            "/product/",
            "/use-cases/",
            "/docs/",
            "/enterprise/",
            "/start/",
            "/develop/",
            "/proof/",
        }

    def test_theme_id_furatena(self, docs_config) -> None:
        assert docs_config.theme.id == "furatena"

    def test_identity_defaults(self, docs_config) -> None:
        assert docs_config.identity.tenant == "default"
        assert docs_config.identity.workspace == "default"
        assert docs_config.identity.site == "default"

    def test_identity_from_docs_yaml(self, tmp_path: Path) -> None:
        from furatena.catalog.config import load_docs_config

        config_path = tmp_path / "docs.yaml"
        config_path.write_text(
            """
site:
  name: Enterprise Docs
identity:
  tenant: acme
  workspace: platform
  site: developer-docs
""".lstrip(),
            encoding="utf-8",
        )

        config = load_docs_config(config_path)

        assert config.identity.tenant == "acme"
        assert config.identity.workspace == "platform"
        assert config.identity.site == "developer-docs"

    def test_identity_site_id_alias(self, tmp_path: Path) -> None:
        from furatena.catalog.config import load_docs_config

        config_path = tmp_path / "docs.yaml"
        config_path.write_text(
            """
tenant: acme
workspace: docs
site:
  id: support-kb
  name: Support Knowledge Base
""".lstrip(),
            encoding="utf-8",
        )

        config = load_docs_config(config_path)

        assert config.identity.tenant == "acme"
        assert config.identity.workspace == "docs"
        assert config.identity.site == "support-kb"

    def test_partial_home_panel_has_no_publisher_copy(self, tmp_path: Path) -> None:
        from furatena.catalog.config import load_docs_config

        path = tmp_path / "docs.yaml"
        path.write_text("site:\n  name: Field Notes\n  home:\n    visual:\n      title: Map\n")
        site = load_docs_config(path).site
        assert site.description == "Field Notes"
        assert not site.tagline
        assert site.home.visual.title == "Map"
        assert not site.home.visual.feature_title
        assert not site.home.visual.feature_body
        assert not site.home.visual.description
        assert not site.home.visual.proof_tags
