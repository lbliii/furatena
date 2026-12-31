"""Wave 24 landing surface — home contract, mobile nav, develop previews."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
APP_ROOT = REPO / "app"

sys.path.insert(0, str(REPO / "src"))


@pytest.fixture(scope="module")
def docs_client():
    from chirp.testing import TestClient

    from furatena.catalog.docs_app import DocsApp

    docs = DocsApp.from_paths(
        APP_ROOT / "docs.yaml",
        repo_root=REPO,
        autodoc=False,
    )
    return TestClient(docs.create_app())


class TestLandingSurface:
    def test_home_includes_docs_stylesheet_stack(self, docs_client) -> None:
        import asyncio

        async def _fetch() -> str:
            resp = await docs_client.get("/")
            return resp.text

        html = asyncio.run(_fetch())
        assert "/docs-theme/local/styles.css" in html
        assert 'class="docs-home"' in html
        assert 'class="gilded-hero valley-intro"' in html
        assert 'href="#report"' in html
        assert 'id="report"' in html
        for choice in ("setup", "history", "unsupported", "baseline", "recheck"):
            assert f'id="{choice}"' in html
            assert f'for="{choice}"' in html
        assert "uv run fura theme list" in html
        assert 'class="wrap index valley-uses"' in html
        assert 'class="valley-footer"' in html
        assert "chirp-theme-page__content" not in html
        assert "chirp-theme-home__hero-title" not in html

    def test_landing_uses_owned_kida_marketing_components(self) -> None:
        home_view = (APP_ROOT / "theme" / "views" / "home.html").read_text(encoding="utf-8")
        marketing_view = (APP_ROOT / "theme" / "views" / "marketing_page.html").read_text(
            encoding="utf-8"
        )
        assert '{% from "chirpui/' not in home_view
        assert '{% from "chirpui/' not in marketing_view
        assert '{% from "components/marketing.html"' in home_view
        assert '{% from "components/marketing.html"' in marketing_view

    def test_home_includes_mobile_shell_nav(self, docs_client) -> None:
        import asyncio

        async def _fetch() -> str:
            resp = await docs_client.get("/")
            return resp.text

        html = asyncio.run(_fetch())
        assert 'id="gilded-links"' in html
        assert 'aria-controls="gilded-links"' in html
        assert "chirp-theme-shell__mega" not in html

    def test_doc_page_keeps_catalog_shell_without_mobile_site_drawer(self, docs_client) -> None:
        import asyncio

        async def _fetch() -> str:
            resp = await docs_client.get("/docs/get-started/installation/")
            return resp.text

        html = asyncio.run(_fetch())
        assert "chirp-theme-doc-catalog" in html
        assert 'id="fura-shell-mobile-nav"' not in html

    @pytest.mark.parametrize(
        ("path", "heading", "content_marker"),
        (
            ("/product/testing/", "Test your docs", "What counts as a good result?"),
            ("/use-cases/release-checks/", "Catch a search regression", "Run the browser check"),
            ("/platform/", "One Markdown source,", "One edit travels with the page."),
            ("/agents/", "What did the", "Read the evidence behind a result."),
            ("/product/editions/", "One product.", "The command depends on the edition."),
            ("/product/studio/", "Review the change", "One instruction, before and after."),
            (
                "/use-cases/developer-onboarding/",
                "Get developers to",
                "From checkout to a running site.",
            ),
            (
                "/use-cases/api-changes/",
                "Catch a breaking change",
                "Follow a field change through the docs.",
            ),
            (
                "/use-cases/technical-support/",
                "Give support a link",
                "The same error, two different fixes.",
            ),
            ("/migration/", "Keep the guides.", "Account for the hard parts first."),
            ("/enterprise/", "Test the guide", "Two products share one network guide."),
            ("/start/", "Try Furatena", "Run the example catalog."),
            ("/product/", "Draft, publish, test, and fix your docs", "Review an edit"),
            ("/use-cases/", "Where do readers get stuck?", "Follow a new required field"),
            ("/proof/", "Can readers find the right guide?", "Inspect the published files"),
        ),
    )
    def test_marketing_pages_render_their_own_content(
        self,
        docs_client,
        path: str,
        heading: str,
        content_marker: str,
    ) -> None:
        import asyncio

        async def _fetch() -> str:
            resp = await docs_client.get(path)
            assert resp.status == 200
            return resp.text

        html = asyncio.run(_fetch())
        assert heading in html
        assert content_marker in html
        assert "valley-story" in html
        assert 'class="valley-footer"' in html
        assert 'id="gilded-links"' in html
        if path in {"/product/", "/use-cases/"}:
            assert "story-directory" in html
        elif path == "/proof/":
            assert html.count('name="library"') == 8
            assert 'id="reader-questions"' in html
        else:
            assert "fura-doc-tabs" in html
        assert "Documentation is no longer one website" not in html


class TestDevelopExports:
    def test_develop_index_lists_exports(self, docs_client) -> None:
        import asyncio

        async def _fetch() -> str:
            resp = await docs_client.get("/develop/")
            assert resp.status == 200
            return resp.text

        html = asyncio.run(_fetch())
        assert "chirp-theme-develop" in html
        assert "chirpui-hero--page-editorial" not in html
        assert 'href="/develop/catalog/"' in html
        assert 'href="/develop/llms/"' in html
        assert 'href="/develop/channels/"' in html
        assert 'href="/develop/deployment-profiles/"' in html

    def test_develop_preview_links_to_raw_export(self, docs_client) -> None:
        import asyncio

        async def _fetch() -> str:
            resp = await docs_client.get("/develop/llms/")
            assert resp.status == 200
            return resp.text

        html = asyncio.run(_fetch())
        assert 'href="/llms.txt"' in html
        assert "chirp-theme-develop__sample" in html
        assert 'class="chirp-theme-button chirp-theme-button--primary"' in html
        assert 'class="chirp-theme-button chirp-theme-button--secondary"' in html
        assert "chirpui-btn" not in html.split("fura-hero__actions", 1)[1].split("</section>", 1)[0]

    def test_channels_export_describes_publication_channels(self, docs_client) -> None:
        import asyncio
        import json

        async def _fetch() -> dict[str, object]:
            resp = await docs_client.get("/channels.json")
            assert resp.status == 200
            return json.loads(resp.text.split("<script", 1)[0])

        payload = asyncio.run(_fetch())
        channels = {item["id"]: item for item in payload["channels"]}
        assert payload["schema_version"] == 3
        assert payload["manifest_type"] == "furatena.deployment"
        assert payload["target"] == "channels"
        assert payload["sync"]["sources"] == payload["sources"]
        assert {"live", "static", "agent", "pdf"} <= set(channels)
        assert channels["agent"]["status"] == "available"
        assert channels["pdf"]["status"] == "planned"
        assert payload["fingerprints"]["catalog"]

    def test_deployment_profiles_export_describes_supported_profiles(self, docs_client) -> None:
        import asyncio
        import json

        async def _fetch(path: str) -> str:
            resp = await docs_client.get(path)
            assert resp.status == 200
            return resp.text

        payload = json.loads(
            asyncio.run(_fetch("/deployment-profiles.json")).split("<script", 1)[0]
        )
        profile_ids = {item["id"] for item in payload["profiles"]}
        assert payload["schema_version"] == 1
        assert payload["default_profile"] == "local-author"
        assert {
            "local-author",
            "static-pages",
            "cloud-live",
            "self-hosted-enterprise",
        } <= profile_ids
        assert payload["agent_modes"]["local_mcp"]
        assert payload["links"]["docs"].endswith("/develop/deployment-profiles/")
        local = next(item for item in payload["profiles"] if item["id"] == "local-author")
        assert local["default"] is True
        assert "local_mcp" in local["agent_modes"]
        static = next(item for item in payload["profiles"] if item["id"] == "static-pages")
        assert "deployment-profiles.json" in static["requirements"]["publishing"]

        preview = asyncio.run(_fetch("/develop/deployment-profiles/"))
        assert 'href="/deployment-profiles.json"' in preview
        assert "self-hosted-enterprise" in preview

    def test_raw_llms_export_still_served(self, docs_client) -> None:
        import asyncio
        import re

        async def follow_index() -> None:
            hub = await docs_client.get("/llms.txt")
            assert hub.status == 200
            assert "# Furatena Documentation" in hub.text
            assert "\n> " in hub.text and "## Mount indexes" in hub.text
            mounts = re.findall(r"^\- \[[^\]]+\]\(([^)]+)\)", hub.text, re.MULTILINE)
            assert "/llms/furatena.txt" in mounts
            assert all(re.fullmatch(r"/llms/[^/]+\.txt", href) for href in mounts)

            mount = await docs_client.get("/llms/furatena.txt")
            assert mount.status == 200
            link = re.search(r"^\- \[([^\]]+)\]\((/[^)]+\.md)\)", mount.text, re.MULTILINE)
            assert link, mount.text
            title, href = link.groups()
            page = await docs_client.get(href)
            assert page.status == 200 and page.content_type.startswith("text/markdown")
            assert f"# {title}" in page.text.splitlines()

        asyncio.run(follow_index())
