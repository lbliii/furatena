"""Wave 13 tests for Kida view lint and author selective reload."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest
from chirp.testing.sse import extract_sse_attrs

REPO = Path(__file__).resolve().parents[1]
APP_ROOT = REPO / "app"

sys.path.insert(0, str(REPO / "src"))

from chirp.testing.client import TestClient

from furatena.catalog.access import AccessRole, AccessSubject
from furatena.catalog.author_truth import (
    ArtifactTruthState,
    AuthorActionCapability,
    AuthorActionKey,
    AuthorActionState,
    AuthorFreshness,
    AuthorPlaneKey,
    AuthorPublicationTruth,
    AuthorTruthPlane,
    DeploymentTruthState,
    RepositoryTruthState,
)
from furatena.catalog.config import load_docs_config
from furatena.catalog.docs_app import DocsApp
from furatena.catalog.incremental import is_partial_reload
from furatena.catalog.registry import CatalogRegistry, MountConfig
from furatena.catalog.runtime import ServeConfig, ServeMode
from furatena.catalog.theme import DocsTheme
from furatena.catalog.view_lint import check_view_templates
from tests.support import copy_app_theme, write_inline_mounts, write_minimal_docs_yaml


@pytest.fixture(scope="module")
def docs_config():
    return load_docs_config(APP_ROOT / "docs.yaml")


@pytest.fixture(scope="module")
def docs_theme(docs_config):
    return DocsTheme.from_docs_config(docs_config)


class TestViewLint:
    def test_registered_views_load_without_errors(self, docs_config, docs_theme) -> None:
        registry = CatalogRegistry.from_config(
            APP_ROOT / "docs.yaml",
            repo_root=REPO,
            autodoc=False,
            autodoc_config=None,
        )
        errors, warnings = check_view_templates(
            docs_config,
            docs_theme,
            repo_root=REPO,
            catalog=registry,
        )
        assert not errors, errors
        assert isinstance(warnings, list)

    def test_only_imported_components_are_excluded_from_route_context(self, tmp_path: Path) -> None:
        write_minimal_docs_yaml(tmp_path / "docs.yaml")
        content = tmp_path / "content"
        content.mkdir()
        write_inline_mounts(tmp_path / "docs.yaml", content)
        templates = tmp_path / "templates"
        (templates / "views").mkdir(parents=True)
        (templates / "components.html").write_text(
            "{% def good() %}OK{% end %}{% def unused() %}OK{% end %}", encoding="utf-8"
        )
        (templates / "views/home.html").write_text(
            '{% extends "layouts/docs_app.html" %}'
            '{% imports %}{% from "../components.html" import good as render_good %}{% end %}'
            "{% block app_content %}{{ render_good() }}{{ unused() }}{{ real_missing }}{% end %}",
            encoding="utf-8",
        )
        config = load_docs_config(tmp_path / "docs.yaml")
        theme = DocsTheme.from_docs_config(config)
        errors, warnings = check_view_templates(config, theme, repo_root=tmp_path)
        assert not errors, errors
        for view in ("views/home.html", "views/page.html"):
            messages = [line for line in warnings if line.startswith(f"{view}:")]
            assert not any("'render_good'" in line for line in messages), messages
            assert any("'unused'" in line for line in messages), messages
            assert any("'real_missing'" in line for line in messages), messages

    def test_search_shell_partials_smoke_render(self, docs_config, docs_theme) -> None:
        from furatena.catalog.template_env import check_search_shell_templates

        registry = CatalogRegistry.from_config(
            APP_ROOT / "docs.yaml",
            repo_root=REPO,
            autodoc=False,
            autodoc_config=None,
        )
        from furatena.catalog.template_env import build_docs_template_env

        env = build_docs_template_env(docs_config, docs_theme, repo_root=REPO)
        errors = check_search_shell_templates(env, registry)
        assert not errors, errors


class TestAuthorInvalidationRegistry:
    def test_registry_delegates_hints_and_clear(self, tmp_path: Path) -> None:
        content = tmp_path / "content"
        docs = content / "docs"
        docs.mkdir(parents=True)
        page = docs / "page.md"
        page.write_text("---\ntitle: Page\n---\n# Page\n\nHello.\n", encoding="utf-8")

        registry = CatalogRegistry(
            (
                MountConfig(
                    id="chirp",
                    label="Chirp",
                    content_root=content,
                    default=True,
                ),
            ),
            repo_root=tmp_path,
            autodoc=False,
            auto_reload=True,
        )
        shard = registry._shards["chirp"]

        page.write_text(
            "---\ntitle: Page\n---\n# Page\n\n## Section\n\nHello.\n",
            encoding="utf-8",
        )
        shard._reindex_paths({page})
        hints = registry.invalidation_hints("docs/page")
        assert "toc-panel" in hints
        assert is_partial_reload(hints)

        entries = registry.author_stale_entries("docs/page")
        assert entries and entries[0]["slug"] == "docs/page"

        registry.clear_invalidation_hints("docs/page")
        assert registry.invalidation_hints("docs/page") == ()
        assert registry.author_stale_entries("docs/page") == []

    def test_single_page_source_edit_uses_selective_author_hints(self, tmp_path: Path) -> None:
        import os
        import time

        content = tmp_path / "content"
        docs = content / "docs"
        docs.mkdir(parents=True)
        page = docs / "page.md"
        page.write_text("---\ntitle: Page\n---\n# Page\n\nHello.\n", encoding="utf-8")

        registry = CatalogRegistry(
            (
                MountConfig(
                    id="chirp",
                    label="Chirp",
                    content_root=content,
                    default=True,
                ),
            ),
            repo_root=tmp_path,
            autodoc=False,
            auto_reload=True,
        )
        assert registry.get_by_slug("docs/page") is not None
        registry._watcher = None

        page.write_text("---\ntitle: Page\n---\n# Page\n\nUpdated.\n", encoding="utf-8")
        now = time.time() + 2
        os.utime(page, (now, now))

        assert registry.refresh_if_stale() is True
        assert registry.invalidation_hints("docs/page") == ("head-meta", "toc-panel", "page-root")


class TestAuthorStaleRoute:
    def _write_author_app(
        self,
        tmp_path: Path,
        *,
        visibility: str | None = None,
        author_subject: AccessSubject | None = None,
    ) -> tuple[DocsApp, Path]:
        copy_app_theme(tmp_path, APP_ROOT)
        write_minimal_docs_yaml(tmp_path / "docs.yaml")
        content = tmp_path / "content"
        docs = content / "docs"
        docs.mkdir(parents=True)
        page = docs / "page.md"
        visibility_line = f"visibility: {visibility}\n" if visibility is not None else ""
        page.write_text(
            f"---\ntitle: Page\n{visibility_line}---\n# Page\n\nHello.\n",
            encoding="utf-8",
        )
        write_inline_mounts(tmp_path / "docs.yaml", content)
        app = DocsApp.from_paths(
            tmp_path / "docs.yaml",
            repo_root=REPO,
            autodoc=False,
            serve=ServeConfig(ServeMode.AUTHOR, None, False, True),
            author_subject=author_subject,
        )
        return app, page

    @staticmethod
    def _author_form_context(response) -> tuple[str, str, str]:
        token = re.search(r'<meta name="csrf-token" content="([^"]+)">', response.text)
        revision = re.search(r'name="source_revision" value="([^"]+)"', response.text)
        headers = {str(key).lower(): str(value) for key, value in response.headers}
        cookie = headers.get("set-cookie", "").split(";", 1)[0]
        assert token is not None
        assert revision is not None
        assert cookie.startswith("chirp_session=")
        return token.group(1), cookie, revision.group(1)

    @staticmethod
    def _author_headers(token: str, cookie: str, *, htmx: bool = False) -> dict[str, str]:
        headers = {"Cookie": cookie, "X-CSRF-Token": token}
        if htmx:
            headers["HX-Request"] = "true"
        return headers

    def test_studio_refresh_acknowledges_edit_before_sse_reconnects(self, tmp_path: Path) -> None:
        import asyncio
        import json

        docs, page = self._write_author_app(tmp_path)
        page.write_text("---\ntitle: Page\n---\n# Page\n\nUpdated preview.\n")
        assert docs.catalog.apply_source_changes([page])

        async def refresh():
            client = TestClient(docs.app)
            preview = await client.get(
                "/docs/_author/studio?slug=docs/page",
                headers={"HX-Request": "true", "HX-Docs-Author-Reload": "1"},
            )
            assert preview.status == 200
            assert "Updated preview." in preview.text
            return await client.get("/docs/_author/stale?slug=docs/page")

        status = asyncio.run(refresh())
        assert json.loads(status.text)["current"] is None

    def test_author_stale_json_when_auto_reload(self, docs_config) -> None:
        import asyncio

        app = DocsApp(
            docs_config,
            repo_root=REPO,
            autodoc=False,
            serve=ServeConfig(ServeMode.AUTHOR, None, False, True),
        ).create_app()
        client = TestClient(app)

        async def _fetch():
            return await client.get("/docs/_author/stale?slug=docs")

        response = asyncio.run(_fetch())
        assert response.status == 200
        payload = json.loads(response.text.split("<", 1)[0])
        assert "stale" in payload
        assert "current" in payload

    def test_reconnecting_tab_can_replay_an_acknowledged_edit(self, tmp_path: Path) -> None:
        import asyncio

        docs, page = self._write_author_app(tmp_path)
        client = TestClient(docs.create_app())
        original = page.read_text()

        async def exercise():
            revisions = []
            for text in ("Again", "Hello", "Again"):
                page.write_text(original.replace("Hello", text))
                assert docs.catalog.apply_source_changes([page])
                docs.catalog.clear_invalidation_hints("docs/page")
                path = "/docs/_author/stale?slug=docs/page"
                assert json.loads((await client.get(path)).text)["current"] is None
                replay = json.loads((await client.get(path + "&watch=1")).text)
                assert replay["current"]["dirty"]
                stream = await client.sse("/docs/_author/events?slug=docs/page", max_events=1)
                assert json.loads(stream.events[0].data) == replay
                rendered = await client.get("/docs/page/")
                assert f'data-fura-revision="{replay["generation"]}"' in rendered.text
                revisions.append(replay["generation"])
            assert len(set(revisions)) == 3

        asyncio.run(exercise())

    def test_watch_rechecks_read_access_after_withdrawal(self, tmp_path: Path) -> None:
        import asyncio

        docs, page = self._write_author_app(tmp_path, author_subject=AccessSubject.anonymous())
        client = TestClient(docs.create_app())

        async def exercise():
            assert (await client.get("/docs/page/")).status == 200
            page.write_text("---\ntitle: Page\nvisibility: private\n---\n# Page\n")
            assert docs.catalog.apply_source_changes([page])
            assert (await client.get("/docs/page/")).status == 404
            path = "/docs/_author/stale?slug=docs/page&watch=1"
            withdrawn = json.loads((await client.get(path)).text)
            assert withdrawn["stale"] == []
            assert withdrawn["current"]["reload"]
            assert withdrawn["current"]["dirty_paths"] == []
            page.unlink()
            assert docs.catalog.apply_source_changes([page])
            stream = await client.sse("/docs/_author/events?slug=docs/page", max_events=1)
            assert json.loads(stream.events[0].data) == withdrawn

        asyncio.run(exercise())

    def test_author_stale_empty_when_not_auto_reload(self, docs_config) -> None:
        import asyncio

        app = DocsApp(
            docs_config,
            repo_root=REPO,
            autodoc=False,
            serve=ServeConfig(ServeMode.PREVIEW, None, True, False),
        ).create_app()
        client = TestClient(app)

        async def _fetch():
            return await client.get("/docs/_author/stale?slug=docs")

        response = asyncio.run(_fetch())
        payload = json.loads(response.text.split("<", 1)[0])
        assert payload["stale"] == []
        assert payload["current"] is None

    def test_author_sse_event_reports_invalidation_payload(self, tmp_path: Path) -> None:
        import asyncio
        from unittest.mock import patch

        docs, _page = self._write_author_app(tmp_path)
        docs.catalog._shards["chirp"]._last_invalidations["docs/page"] = ("toc-panel",)
        client = TestClient(docs.create_app())

        async def _collect():
            return await client.sse("/docs/_author/events?slug=docs/page", max_events=1)

        with patch.object(
            docs,
            "_author_invalidation_payload",
            wraps=docs._author_invalidation_payload,
        ) as invalidation_payload:
            result = asyncio.run(_collect())
        assert result.status == 200
        assert invalidation_payload.call_count == 1
        assert result.events
        event = result.events[0]
        assert event.event == "author-invalidate"
        payload = json.loads(event.data)
        assert payload["generation"]
        assert payload["current"]["slug"] == "docs/page"
        assert "toc-panel" in payload["current"]["target_hints"]
        assert payload["current"]["reload"] is False
        assert payload["current"]["dirty_paths"] == ["docs/page.md"]

    def test_author_sse_event_marks_full_reload_for_theme_level_hints(self, tmp_path: Path) -> None:
        import asyncio

        docs, _page = self._write_author_app(tmp_path)
        docs.catalog._shards["chirp"]._last_invalidations["docs/page"] = (
            "page-root",
            "toc-panel",
            "head-meta",
            "docs-sidebar",
        )
        client = TestClient(docs.create_app())

        async def _collect():
            return await client.sse("/docs/_author/events?slug=docs/page", max_events=1)

        result = asyncio.run(_collect())
        assert result.status == 200
        event = result.events[0]
        assert event.event == "author-invalidate"
        payload = json.loads(event.data)
        assert payload["current"]["reload"] is True
        assert payload["current"]["target_hints"] == [
            "page-root",
            "toc-panel",
            "head-meta",
            "docs-sidebar",
        ]

    def test_author_sse_stream_emits_after_source_edit_and_htmx_reload_clears_hints(
        self,
        tmp_path: Path,
    ) -> None:
        import asyncio
        import os
        import time

        docs, page = self._write_author_app(tmp_path)
        docs.catalog._watcher = None
        client = TestClient(docs.create_app())

        async def _exercise() -> tuple[dict[str, object], str]:
            warm_response = await client.get("/docs/page/")
            assert warm_response.status == 200
            stream = asyncio.create_task(
                client.sse("/docs/_author/events?slug=docs/page", max_events=3, timeout=5.0)
            )
            await asyncio.sleep(0.35)
            page.write_text(
                "---\ntitle: Page\n---\n# Page\n\nUpdated through SSE.\n",
                encoding="utf-8",
            )
            future = time.time() + 5
            os.utime(page, (future, future))

            result = await stream
            assert result.status == 200
            assert result.events
            assert result.events[0].event == "author-ready"
            # Background validation may finish first and emit author-validation;
            # the edit itself must still arrive as author-invalidate.
            invalidations = [item for item in result.events if item.event == "author-invalidate"]
            assert invalidations, [item.event for item in result.events]
            assert {item.event for item in result.events} <= {
                "author-invalidate",
                "author-validation",
                "author-ready",
            }
            event = invalidations[0]
            payload = json.loads(event.data)

            reload_response = await client.get(
                "/docs/page/",
                headers={"HX-Request": "true", "HX-Docs-Author-Reload": "1"},
            )
            return payload, reload_response.text

        payload, reload_html = asyncio.run(_exercise())

        assert payload["current"]["slug"] == "docs/page"
        assert payload["current"]["dirty"] is True
        assert payload["current"]["reload"] is (
            not is_partial_reload(tuple(payload["current"]["target_hints"]))
        )
        assert "page-root" in payload["current"]["target_hints"]
        assert payload["current"]["dirty_paths"] == ["docs/page.md"]
        assert "Updated through SSE." in reload_html
        assert docs.catalog.invalidation_hints("docs/page") == ()
        assert docs.catalog.author_stale_entries("docs/page") == []

    def test_author_page_wires_htmx_sse_before_polling_fallback(self, tmp_path: Path) -> None:
        import asyncio

        docs, _page = self._write_author_app(tmp_path)
        client = TestClient(docs.create_app())

        async def _fetch():
            return await client.get("/docs/page/")

        response = asyncio.run(_fetch())
        assert response.status == 200
        connects, swaps = extract_sse_attrs(response.text)

        # The author and shell runtimes are external files now; inspect the served
        # scripts alongside the page markup that loads them.
        async def _runtime_sources() -> str:
            import re

            sources = []
            for name in ("fura-author-runtime", "fura-shell-runtime"):
                match = re.search(
                    r'<script src="(/docs-theme/local/js/' + name + r'[.]js[^"]*)"', response.text
                )
                assert match, f"author page does not load {name}"
                script = await client.get(match.group(1))
                assert script.status == 200
                sources.append(script.text)
            return chr(10).join(sources)

        runtime_sources = asyncio.run(_runtime_sources())
        page_sources = response.text + chr(10) + runtime_sources
        assert "/docs/_author/events?slug=docs/page" in page_sources
        if 'hx-sse:connect="' in page_sources:
            assert 'data-fura-sse-extension-active="1"' in page_sources
        else:
            assert "/docs/_author/events?slug=docs/page" in connects
            assert "author-invalidate" in swaps
        assert 'window.__furaAuthorReloadMode = "sse"' in page_sources
        assert "if (!startSseReload(false))" in page_sources
        assert "window.__furaDocsAuthorReloadState" in page_sources
        assert "if (window.__furaDocsAuthorReload) return;" not in page_sources
        assert 'marker.dataset.furaAuthorSseBound === "1"' in page_sources
        assert 'marker.addEventListener("htmx:sse:after:connection"' in page_sources
        assert 'marker.addEventListener("htmx:sse:error"' in page_sources
        assert (
            'marker.dataset.furaSseExtensionActive === "1" && !window.__furaSseExtensionFailed'
            in page_sources
        )
        assert "if (htmxOwnsAuthorSse(marker))" in page_sources
        assert "if (!allowCompatibilityFallback && markerDeclaresHtmxSse(marker))" in page_sources
        probe_start = page_sources.index("function deferSseOwnershipProbe")
        probe_end = page_sources.index("function bindHtmxSse", probe_start)
        ownership_probe = page_sources[probe_start:probe_end]
        assert "bindHtmxSse(marker);" in ownership_probe
        assert "}, 100);" in ownership_probe
        assert "if (!startSseReload(true)) startPollingFallback();" in page_sources
        assert "clearSseOwnershipProbe();\n        closeCustomEventSource();" in page_sources
        assert "closeCustomEventSource();" in page_sources
        assert "state.eventSourceSlug === slug" in page_sources
        assert 'new EventSource("/docs/_author/events?slug="' in page_sources
        assert 'source.addEventListener("author-invalidate"' in page_sources
        assert "source.onerror = function ()" in page_sources
        assert "window.setTimeout(startPollingFallback, 500);" in page_sources
        assert 'window.addEventListener("pagehide", cleanupSource' in page_sources
        assert "function stopPollingFallback" in page_sources
        assert "window.clearInterval(state.pollTimer)" in page_sources
        assert "window.setInterval(pollAuthorStale, 2000)" in page_sources
        assert "function restoreViewport" in page_sources
        assert "target.focus({ preventScroll: true });" in page_sources
        assert "target.setSelectionRange(snapshot.focus.start, snapshot.focus.end);" in page_sources
        assert "window.scrollTo(snapshot.scrollX, snapshot.scrollY);" in page_sources
        assert "function requestHardReload" in page_sources
        assert "function applyAuthorReloadHtml" in page_sources
        assert 'id="page-root"' in page_sources
        assert 'replaceFragmentById(template.content, "page-root")' in page_sources
        assert "window.FuraDocs.enhance.refresh(root)" in page_sources
        assert "function restoreAuthorConnectionAfterReload" in page_sources
        assert 'guide.dataset.returnTop = "0"' in page_sources
        assert "window.__furaAuthorLastReloadKind" in page_sources
        assert "window.__furaAuthorLastReloadHints" in page_sources
        assert "var forceFullReload = Boolean(payload.current.reload);" in page_sources
        assert "reloadCurrentPage(forceFullReload);" in page_sources
        assert "if (forceFullReload) requestHardReload();" in page_sources
        assert '"HX-Docs-Author-Reload": "1"' in page_sources
        assert '"Accept": "text/html"' in page_sources
        assert 'window.__furaAuthorReloadMode = "poll"' in page_sources
        assert "function setupPageActionCopies" in page_sources
        assert 'target.closest("[data-action]")' in page_sources
        assert "copyPayloadForAction(button, action)" in page_sources
        assert "button.dataset.copyState = state" in page_sources
        assert page_sources.index("function startSseReload") < page_sources.rindex(
            "if (!startSseReload(false))"
        )

    def test_author_page_actions_contract_is_stable_for_mobile_and_htmx(
        self, tmp_path: Path
    ) -> None:
        import asyncio

        docs, _page = self._write_author_app(tmp_path)
        client = TestClient(docs.create_app())

        async def _fetch():
            return await client.get("/docs/page/")

        response = asyncio.run(_fetch())
        assert response.status == 200
        assert "data-chirp-page-actions" in response.text
        assert 'data-action="copy-source-path"' in response.text
        assert 'data-source-path="' in response.text
        assert "Author workflow" in response.text
        assert 'data-author-truth-schema="1"' in response.text
        assert "fura-author-chrome__pathline" in response.text
        assert "fura-author-chrome__details-panel" in response.text
        assert 'data-fura-author-output="included"' in response.text
        assert 'data-fura-author-view="read"' in response.text
        assert 'data-fura-author-tray-open="false"' in response.text
        assert "data-fura-author-open-workflow" in response.text
        assert "data-fura-author-open-workflow-link" in response.text
        assert 'class="fura-author-tray"' in response.text
        assert "data-fura-author-close-workflow" in response.text
        assert "fura-author-chrome__workflow-panel" in response.text
        assert response.text.count("data-author-plane=") == 1
        assert 'data-author-plane="lifecycle"' in response.text
        assert 'data-author-plane="repository"' not in response.text
        assert "publication workflow is connected" in response.text
        for label in (
            "Validate",
            "Inspect public output",
            "Review lifecycle diff",
            "Request approval",
            "Mark public",
            "Mark draft",
            "Create PR",
            "Build artifact",
            "Promote",
            "Verify deployment",
            "Roll back",
        ):
            assert label in response.text
        assert "Confirm Mark draft" in response.text
        assert '<summary class="fura-author-chrome__action">Mark draft</summary>' in response.text
        assert 'name="confirmed"' in response.text
        assert "Open state and actions" in response.text
        assert "Exact publication identities" in response.text
        assert "Plan digest" in response.text
        assert 'data-author-action-state="blocked"' in response.text
        assert 'aria-disabled="true"' in response.text
        assert "/docs/_author/page.json?slug=docs/page&amp;inspect_public=1" in response.text
        assert 'id="fura-author-chrome"' in response.text
        assert response.text.count("Copy source path") >= 2

        css_root = REPO / "src/furatena/themes/furatena/assets/css"
        css = (css_root / "chirp-theme.css").read_text(encoding="utf-8")
        css += (css_root / "components/studio.css").read_text(encoding="utf-8")
        assert "width: min(22rem, calc(100vw - 1rem));" in css
        assert ".fura-author-truth__planes" in css
        assert "grid-template-columns: repeat(4, minmax(0, 1fr));" in css
        assert ".fura-author-truth__workflow" in css
        assert ".fura-author-truth__step" in css
        assert ".fura-author-truth__confirm-panel" in css
        assert ".fura-author-chrome__pathline" in css
        assert ".fura-author-chrome__details-panel" in css
        assert ".fura-author-truth .fura-author-chrome__details[open]" in css
        assert 'aria-label="Details for Validate"' in response.text
        assert "grid-template-columns: repeat(2, minmax(0, 1fr));" in css
        assert ".fura-author-chrome__details-actions" in css
        assert "@media (max-width: 700px)" in css
        assert ".fura-author-truth__step-action" in css
        assert "@media (max-width: 480px)" in css
        assert ".fura-author-truth__planes," in css
        assert ".fura-author-tray" in css
        assert '[data-fura-author-tray-open="true"] .fura-author-tray' in css
        assert ".fura-author-tray__scrim" in css

    def test_connected_publication_truth_renders_exact_service_records(
        self, tmp_path: Path
    ) -> None:
        import asyncio

        artifact_digest = f"sha256:{'a' * 64}"
        plan_digest = f"sha256:{'b' * 64}"

        class Provider:
            def snapshot(
                self, node: object, *, source_revision: str | None
            ) -> AuthorPublicationTruth:
                assert getattr(node, "slug", None) == "docs/page"
                assert source_revision is not None
                return AuthorPublicationTruth(
                    repository=AuthorTruthPlane(
                        key=AuthorPlaneKey.REPOSITORY,
                        label="Repository",
                        state=RepositoryTruthState.MERGED,
                        freshness=AuthorFreshness.CURRENT,
                        summary="The reviewed change is merged.",
                        identity_label="Merged commit",
                        identity="8cd567dcd30ccd7bd7e13224955ec4fc3f70be51",
                    ),
                    artifact=AuthorTruthPlane(
                        key=AuthorPlaneKey.ARTIFACT,
                        label="Artifact",
                        state=ArtifactTruthState.VERIFIED,
                        freshness=AuthorFreshness.CURRENT,
                        summary="The immutable artifact passed verification.",
                        identity_label="Artifact digest",
                        identity=artifact_digest,
                    ),
                    deployment=AuthorTruthPlane(
                        key=AuthorPlaneKey.DEPLOYMENT,
                        label="Deployment",
                        state=DeploymentTruthState.HEALTHY,
                        freshness=AuthorFreshness.CURRENT,
                        summary="Production serves the verified artifact.",
                        identity_label="Deployment identity",
                        identity="production@deploy-394",
                    ),
                    plan_id="plan-394",
                    plan_digest=plan_digest,
                    approval_summary="Approval is bound to the exact displayed plan.",
                    capabilities={
                        AuthorActionKey.PROMOTE: AuthorActionCapability(
                            allowed=True,
                            state=AuthorActionState.AVAILABLE,
                            reason="Trusted automation authorizes exact artifact promotion.",
                            remediation="No remediation is required.",
                            href="/publication/promote/plan-394",
                        )
                    },
                )

        copy_app_theme(tmp_path, APP_ROOT)
        write_minimal_docs_yaml(tmp_path / "docs.yaml")
        content = tmp_path / "content"
        page = content / "docs" / "page.md"
        page.parent.mkdir(parents=True)
        page.write_text("---\ntitle: Page\n---\n# Page\n", encoding="utf-8")
        write_inline_mounts(tmp_path / "docs.yaml", content)
        docs = DocsApp.from_paths(
            tmp_path / "docs.yaml",
            repo_root=REPO,
            autodoc=False,
            serve=ServeConfig(ServeMode.AUTHOR, None, False, True),
            author_truth_provider=Provider(),
        )
        response = asyncio.run(TestClient(docs.create_app()).get("/docs/page/"))

        assert response.status == 200
        assert response.text.count("data-author-plane=") == 4
        assert 'data-author-plane-state="merged"' in response.text
        assert 'data-author-plane-state="verified"' in response.text
        assert 'data-author-plane-state="healthy"' in response.text
        assert "8cd567dcd30ccd7bd7e13224955ec4fc3f70be51" in response.text
        assert artifact_digest in response.text
        assert plan_digest in response.text
        assert "production@deploy-394" in response.text
        assert 'href="/publication/promote/plan-394"' in response.text

    def test_author_lifecycle_dry_run_never_reindexes_or_mutates(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import asyncio

        docs, page = self._write_author_app(tmp_path)
        client = TestClient(docs.create_app())
        rendered = asyncio.run(client.get("/docs/page/"))
        token, cookie, revision = self._author_form_context(rendered)
        source_before = page.read_bytes()
        reindexed: list[object] = []
        monkeypatch.setattr(docs, "_reindex_author_result", reindexed.append)

        response = asyncio.run(
            client.post(
                "/docs/_author/transition",
                headers=self._author_headers(token, cookie, htmx=True),
                data={
                    "slug": "docs/page",
                    "operation": "draft",
                    "dry_run": "1",
                    "source_revision": revision,
                },
            )
        )

        assert response.status == 200
        assert 'id="fura-author-feedback"' in response.text
        assert "Dry-run diff" in response.text
        assert "visibility: draft" in response.text
        assert page.read_bytes() == source_before
        assert reindexed == []
        assert docs.catalog.get_by_slug("docs/page").meta.get("visibility") != "draft"

    def test_author_lifecycle_requires_explicit_confirmation_and_preserves_422(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import asyncio

        docs, page = self._write_author_app(tmp_path)
        client = TestClient(docs.create_app())
        rendered = asyncio.run(client.get("/docs/page/"))
        token, cookie, revision = self._author_form_context(rendered)
        source_before = page.read_bytes()
        reindexed: list[object] = []
        monkeypatch.setattr(docs, "_reindex_author_result", reindexed.append)

        response = asyncio.run(
            client.post(
                "/docs/_author/transition",
                headers=self._author_headers(token, cookie, htmx=True),
                data={
                    "slug": "docs/page",
                    "operation": "draft",
                    "dry_run": "0",
                    "confirmed": "0",
                    "source_revision": revision,
                },
            )
        )

        assert response.status == 422
        assert 'id="fura-author-feedback"' in response.text
        assert "Needs recovery" in response.text
        assert page.read_bytes() == source_before
        assert reindexed == []

    def test_author_conflict_fragment_preserves_409_for_htmx_recovery(self, tmp_path: Path) -> None:
        import asyncio

        docs, page = self._write_author_app(tmp_path)
        client = TestClient(docs.create_app())
        rendered = asyncio.run(client.get("/docs/page/"))
        token, cookie, _revision = self._author_form_context(rendered)
        source_before = page.read_bytes()

        response = asyncio.run(
            client.post(
                "/docs/_author/transition",
                headers=self._author_headers(token, cookie, htmx=True),
                data={
                    "slug": "docs/page",
                    "operation": "draft",
                    "dry_run": "0",
                    "confirmed": "1",
                    "source_revision": f"sha256:{'0' * 64}",
                },
            )
        )

        assert response.status == 409
        assert 'id="fura-author-feedback"' in response.text
        assert page.read_bytes() == source_before
        # The author runtime moved from inline shell markup to a cacheable external file.
        scripts = (
            REPO / "src/furatena/catalog/browser_assets/js/fura-author-runtime.js"
        ).read_text(encoding="utf-8")
        assert 'addEventListener("htmx:response:error"' in scripts
        assert "status !== 409 && status !== 422" in scripts

    def test_public_inspection_of_draft_is_exact_read_only_projection(self, tmp_path: Path) -> None:
        import asyncio

        docs, page = self._write_author_app(tmp_path, visibility="draft")
        client = TestClient(docs.create_app())
        source_before = page.read_bytes()

        response = asyncio.run(
            client.get("/docs/_author/page.json?slug=docs/page&inspect_public=1")
        )
        payload = json.loads(response.text)

        assert response.status == 200
        inspection = payload["public_inspection"]
        assert inspection["ok"] is True
        assert inspection["dry_run"] is True
        assert inspection["previous_visibility"] == "draft"
        assert inspection["resulting_visibility"] == "public"
        assert inspection["publication_impact"]["change"] == "added_to_public_output"
        assert "visibility: public" in inspection["diff"]
        assert inspection["read_only"] is True
        assert inspection["complete"] is True
        assert inspection["plan"]["source_revision"] == payload["source_revision"]
        assert inspection["privacy"]["status"] == "pass"
        assert {surface["change"] for surface in inspection["surfaces"]} == {"added"}
        assert page.read_bytes() == source_before
        assert docs.catalog.get_by_slug("docs/page").meta["visibility"] == "draft"

    def test_inspect_public_capability_matches_server_denial_for_contributor(
        self, tmp_path: Path
    ) -> None:
        import asyncio

        contributor = AccessSubject.from_values(
            actor="contributor",
            roles=[AccessRole.CONTRIBUTOR],
        )
        docs, page = self._write_author_app(
            tmp_path,
            visibility="draft",
            author_subject=contributor,
        )
        client = TestClient(docs.create_app())
        source_before = page.read_bytes()

        status = asyncio.run(client.get("/docs/_author/page.json?slug=docs/page"))
        payload = json.loads(status.text)
        inspect_action = next(
            action for action in payload["truth"]["actions"] if action["key"] == "inspect_public"
        )
        forged = asyncio.run(client.get("/docs/_author/page.json?slug=docs/page&inspect_public=1"))

        assert status.status == 200
        assert inspect_action["allowed"] is False
        assert inspect_action["state"] == "denied"
        assert "publisher" in inspect_action["remediation"]
        assert forged.status == 403
        assert json.loads(forged.text)["diagnostics"][0]["rule_id"] == ("fura.author.authorization")
        assert page.read_bytes() == source_before

    def test_author_runtime_keeps_external_sse_header_warning_unsuppressed(self) -> None:
        # The author runtime moved from inline shell markup to a cacheable external file.
        scripts = (
            REPO / "src/furatena/catalog/browser_assets/js/fura-author-runtime.js"
        ).read_text(encoding="utf-8")
        assert "SSEResponse.with_header" not in scripts
        assert "logging.Filter" not in scripts
        assert "filterwarnings" not in scripts

    def test_author_reload_after_source_edit_updates_dom_and_clears_hints(
        self, tmp_path: Path
    ) -> None:
        import asyncio
        import os
        import time

        docs, page = self._write_author_app(tmp_path)
        client = TestClient(docs.create_app())

        page.write_text(
            "---\ntitle: Page\n---\n# Page\n\n## New section\n\nUpdated body.\n",
            encoding="utf-8",
        )
        now = time.time() + 2
        os.utime(page, (now, now))
        docs.catalog._shards["chirp"]._reindex_paths({page})

        async def _reload():
            return await client.get(
                "/docs/page/",
                headers={"HX-Request": "true", "HX-Docs-Author-Reload": "1"},
            )

        response = asyncio.run(_reload())
        assert response.status == 200
        assert "Updated body." in response.text
        assert "New section" in response.text
        assert 'hx-swap-oob="true:#toc-panel"' in response.text or 'id="toc-panel"' in response.text
        assert docs.catalog.invalidation_hints("docs/page") == ()

    def test_author_sse_payload_marks_full_reload_for_theme_level_hints(
        self, tmp_path: Path
    ) -> None:
        import asyncio

        docs, _page = self._write_author_app(tmp_path)
        docs.catalog._shards["chirp"]._last_invalidations["docs/page"] = (
            "page-root",
            "toc-panel",
            "head-meta",
            "docs-sidebar",
        )
        client = TestClient(docs.create_app())

        async def _fetch():
            return await client.get("/docs/_author/stale?slug=docs/page")

        response = asyncio.run(_fetch())
        payload = json.loads(response.text.split("<", 1)[0])
        assert payload["current"]["reload"] is True
        assert payload["current"]["target_hints"] == [
            "page-root",
            "toc-panel",
            "head-meta",
            "docs-sidebar",
        ]
