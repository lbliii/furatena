"""DocsApp — configure and run a Furatena hypermedia application."""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import secrets
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock
from typing import TYPE_CHECKING, Any
from urllib.parse import quote, urlencode

from furatena.catalog.home_landing import search_available, static_nav_externalized
from furatena.catalog.rewrites import is_doc_path, redirect_paths

if TYPE_CHECKING:
    from furatena.catalog.authoring import AuthorOperationResult
    from furatena.catalog.federated_scopes import ScopedResult
    from furatena.catalog.remote_shards import RemoteRefreshReport, RemoteShardMountRegistry

import yaml
from chirp import (
    OOB,
    App,
    AppConfig,
    Fragment,
    Page,
    Request,
    Response,
    Template,
)
from chirp.errors import NotFound
from chirp.i18n import get_locale, set_locale, t
from chirp.middleware.csrf import CSRFMiddleware, get_csrf_token
from chirp.middleware.security_headers import SecurityHeadersConfig
from chirp.middleware.sessions import SessionMiddleware, get_session
from chirp.middleware.stack import secure_stack
from chirp.middleware.static import StaticFiles
from kida.template import Markup

from furatena.catalog._studio_sections import studio_sections
from furatena.catalog.access import (
    AccessPermission,
    AccessPolicy,
    AccessRole,
    AccessSubject,
    author_permission_for,
    evaluate_author_access,
    is_public_node,
    visibility_state,
)
from furatena.catalog.application_roots import ApplicationRoots
from furatena.catalog.assets import AssetRelease, ThemeAssets
from furatena.catalog.author_review import AuthorReviewService, author_review_from_environment
from furatena.catalog.author_store import AuthorMutationStore, FilesystemAuthorMutationStore
from furatena.catalog.author_truth import (
    AuthorActionCapability,
    AuthorActionKey,
    AuthorActionState,
    AuthorFreshness,
    AuthorJobState,
    AuthorTruthProvider,
    LifecycleTruthState,
    build_author_truth_surface,
)
from furatena.catalog.authoring import (
    author_read_source,
)
from furatena.catalog.brand import read_brand
from furatena.catalog.channel_manifest import channel_manifest
from furatena.catalog.conditional_response import (
    AssetResponseMiddleware,
    ConditionalResponseMiddleware,
    LiveArtifactCache,
)
from furatena.catalog.config import DocsConfig, load_docs_config
from furatena.catalog.content_profiles import ContentProfile, studio_guidance
from furatena.catalog.csp import ExampleFrameMiddleware, ShellStylesCSPMiddleware
from furatena.catalog.deployment_profiles import deployment_profiles_manifest
from furatena.catalog.dev_banner import configure_pounce_display_defaults
from furatena.catalog.dev_reload import (
    browser_reload_dirs,
    clear_dev_server_record,
    dev_server_pid_path,
    pounce_tcp_compatibility,
    run_docs_dev_server,
    stop_dev_server,
    write_dev_server_record,
)
from furatena.catalog.develop_exports import DevelopExport
from furatena.catalog.embedding_providers import EmbeddingSearchIndex, build_embedding_index
from furatena.catalog.embeddings import EmbeddingIndex
from furatena.catalog.error_experience import build_error_context
from furatena.catalog.export import (
    api_operations_json,
    catalog_graph,
    llms_full_txt,
    meta_json,
    page_markdown,
    search_json,
    surface_json,
    tools_manifest,
)
from furatena.catalog.export import (
    llms_txt as llms_index_txt,
)
from furatena.catalog.frozen_artifacts import FrozenArtifactStore
from furatena.catalog.gateway_identity import (
    GatewayIdentityError,
    identity_from_trusted_session,
)
from furatena.catalog.highlight import response_examples
from furatena.catalog.i18n import (
    LocaleResolutionService,
    LocalizedNodeMatch,
    supported_app_locales,
)
from furatena.catalog.identity import scoped_frozen_dir
from furatena.catalog.incremental import is_partial_reload
from furatena.catalog.links import boost_internal_links, shell_link_attrs
from furatena.catalog.observability import OperationalEventEmitter
from furatena.catalog.page_assets import (
    PageAssetManifest,
    build_page_asset_manifest,
    detect_node_features,
    frozen_body_html,
    page_optional_assets_markup,
    record_for_features,
)
from furatena.catalog.preview_grant_runtime import PreviewGrantRuntime
from furatena.catalog.preview_security import (
    PreviewAccessCredentials,
    PreviewConfigurationError,
    PreviewEnvironment,
    PreviewGrantSecurityMiddleware,
    PreviewSecurityMiddleware,
)
from furatena.catalog.registry import CatalogRegistry, nav_section_key
from furatena.catalog.render_context import RenderContextService
from furatena.catalog.retrieval_feedback import RetrievalFeedbackCollector
from furatena.catalog.runtime import ServeConfig, ServeMode
from furatena.catalog.safe_html import trusted_renderer_fragment
from furatena.catalog.search_experience import (
    build_search_workspace_context,
    highlight_search_terms,
    hybrid_search_hits,
    search_hit_heading,
    search_hit_url,
    search_nav_attrs,
)
from furatena.catalog.seo import (
    docs_base_url,
)
from furatena.catalog.shard_discovery import (
    discovery_mount_id,
    llms_hub_txt,
    sitemap_index_xml,
)
from furatena.catalog.theme import DocsTheme
from furatena.catalog.toc import build_toc_tree, collection_toc_items, node_toc_items
from furatena.catalog.validation import ValidationSnapshotService
from furatena.catalog.vendor_paths import HTMX_FILES, HTMX_VERSION
from furatena.catalog.versions import channel_context
from furatena.catalog.views import ViewRegistry
from furatena.catalog.workers import resolve_workers

__all__ = ["DocsApp"]


def _accept_quality(accept: str, media_type: str) -> tuple[float, int]:
    """Return the RFC-style quality and specificity for one representation."""
    target_type, target_subtype = media_type.split("/", 1)
    best: tuple[int, float] | None = None
    for item in accept.split(","):
        media_range, *parameters = (part.strip() for part in item.split(";"))
        if "/" not in media_range:
            continue
        range_type, range_subtype = media_range.lower().split("/", 1)
        if range_type not in {"*", target_type}:
            continue
        if range_subtype not in {"*", target_subtype}:
            continue

        quality = 1.0
        for parameter in parameters:
            name, separator, value = parameter.partition("=")
            if separator and name.strip().lower() == "q":
                try:
                    quality = float(value.strip())
                except ValueError:
                    quality = 0.0
                quality = min(1.0, max(0.0, quality))
                break

        specificity = int(range_type != "*") + int(range_subtype != "*")
        candidate = (specificity, quality)
        if best is None or candidate > best:
            best = candidate

    if best is None:
        return 0.0, -1
    return best[1], best[0]


def _prefers_markdown(accept: str | None) -> bool:
    """Select markdown only when the client explicitly prefers it to HTML."""
    if not accept:
        return False
    markdown_quality, markdown_specificity = _accept_quality(accept, "text/markdown")
    html_quality, _ = _accept_quality(accept, "text/html")
    return markdown_specificity == 2 and markdown_quality > 0 and markdown_quality > html_quality


_AUTHOR_SSE_EVENT = "author-invalidate"
_DEPLOYMENT_ENVS = frozenset({"staging", "production"})


def _htmx_assets_markup() -> Markup:
    """Head markup for the self-hosted htmx runtime: config, core, SSE, preload."""
    version = HTMX_VERSION
    policy = html.escape(
        json.dumps(
            {"noSwap": [204, 304, "5xx"], "defaultTimeout": 60_000},
            separators=(",", ":"),
        ),
        quote=True,
    )
    core, sse, preload = HTMX_FILES
    return Markup(
        f'<meta name="htmx-config" content="{policy}" data-chirp="htmx-config" '
        f'data-chirp-htmx-version="{version}">\n'
        f'<script src="/docs-vendor/{core}" data-chirp="htmx" '
        f'data-chirp-htmx-role="core" data-chirp-htmx-version="{version}"></script>\n'
        "<script>"
        'window.addEventListener("error",function(e){'
        'var t=e.target;if(t&&t.tagName==="SCRIPT"&&'
        't.getAttribute("data-chirp-htmx-extension")==="sse")'
        "window.__furaSseExtensionFailed=true},true)"
        "</script>\n"
        f'<script src="/docs-vendor/{sse}" '
        f'data-chirp="htmx-extension" data-chirp-htmx-extension="sse" '
        f'data-chirp-htmx-version="{version}"></script>\n'
        f'<script src="/docs-vendor/{preload}" '
        f'data-chirp="htmx-extension" data-chirp-htmx-extension="preload" '
        f'data-chirp-htmx-version="{version}"></script>'
    )


def _author_sse_markup(node: Any, revision: str = "") -> Markup:
    slug = html.escape(str(node.slug), quote=True)
    return Markup(
        '<div id="fura-author-sse" hidden '
        f'data-fura-revision="{revision}" hx-sse:connect="/docs/_author/events?slug={slug}" '
        'data-fura-sse-extension-active="1" '
        'hx-target="this"></div>'
    )


def _runtime_environment() -> str:
    """Return the Chirp security posture for this Furatena process."""
    return (
        (os.environ.get("FURA_ENV") or os.environ.get("CHIRP_ENV") or "development").strip().lower()
    )


def _session_secret(environment: str) -> str:
    """Resolve a stable deployment secret or an ephemeral local-only secret."""
    configured = os.environ.get("FURA_SESSION_SECRET") or os.environ.get("CHIRP_SECRET_KEY")
    if configured:
        return configured
    if environment in _DEPLOYMENT_ENVS:
        return ""
    return secrets.token_urlsafe(32)


def _server_keep_alive_timeout() -> float:
    """Return the Pounce keep-alive timeout configured for this process."""
    raw = os.environ.get("FURA_KEEP_ALIVE_TIMEOUT", "5").strip()
    try:
        timeout = float(raw)
    except ValueError as exc:
        raise ValueError("FURA_KEEP_ALIVE_TIMEOUT must be a number") from exc
    if timeout <= 0:
        raise ValueError("FURA_KEEP_ALIVE_TIMEOUT must be greater than zero")
    return timeout


def _server_workers() -> int:
    """Return the Pounce serving-process count for this deployment.

    Pounce uses ``0`` for automatic sizing. Private-image deployments instead
    default to one serving process because the Railway volume is the v1 content
    generation and lease authority.
    """
    raw = os.environ.get("FURA_SERVER_WORKERS", "").strip()
    if not raw:
        distribution = os.environ.get("FURA_DISTRIBUTION", "").strip().lower()
        return 1 if distribution == "private-image" else 0
    try:
        workers = int(raw)
    except ValueError as exc:
        raise ValueError("FURA_SERVER_WORKERS must be a positive integer") from exc
    if workers <= 0:
        raise ValueError("FURA_SERVER_WORKERS must be a positive integer")
    return workers


def _active_form_proof() -> str:
    """Return the request token, or no token while rendering an error handler."""
    try:
        return get_csrf_token()
    except LookupError:
        return ""


_AUTHOR_REVIEW_UNSET = object()


class DocsApp:
    """Hypermedia docs app: catalog graph + views + theme + shell."""

    def __init__(
        self,
        config: DocsConfig,
        *,
        repo_root: Path,
        autodoc_config: Path | None = None,
        autodoc: bool = True,
        serve: ServeConfig | None = None,
        frozen_dir: Path | None = None,
        lazy_html: bool = False,
        workers: int | None = None,
        author_subject: AccessSubject | None = None,
        author_store: AuthorMutationStore | None = None,
        author_truth_provider: AuthorTruthProvider | None = None,
        retrieval_feedback: RetrievalFeedbackCollector | None = None,
        observability: OperationalEventEmitter | None = None,
        remote_shards: RemoteShardMountRegistry | None = None,
        preview_grant_runtime: PreviewGrantRuntime | None = None,
        _hosted_preview: tuple[PreviewEnvironment, PreviewAccessCredentials] | None = None,
        studio_review: AuthorReviewService | None | object = _AUTHOR_REVIEW_UNSET,
    ) -> None:
        self.config = config
        from furatena.catalog.public_projection import PublicProjectionInspectionCache

        self._public_projection_inspection_cache = PublicProjectionInspectionCache()
        self.roots = ApplicationRoots.from_environment(config.root)
        if self.roots.managed:
            self.roots.ensure_writable_roots()
            for label, path in (
                ("rewrite configuration", config.rewrites_path),
                ("inventory configuration", config.inventories_path),
                ("locale directory", config.locales_dir),
            ):
                if path is not None:
                    self.roots.require_site_path(path, label=label)
        self.locale_service = LocaleResolutionService(config.i18n)
        self.repo_root = repo_root
        self.serve = serve or ServeConfig(ServeMode.AUTHOR, None, False, True)
        self.preview_environment = (
            _hosted_preview[0] if _hosted_preview else PreviewEnvironment.from_environment()
        )
        self._preview_access = _hosted_preview[1] if _hosted_preview else None
        self.preview_grant_runtime = preview_grant_runtime
        if self.preview_grant_runtime is not None and self.preview_environment is None:
            raise PreviewConfigurationError(
                "Hosted preview authorization requires an explicit pull-request preview identity."
            )
        if self.preview_environment is not None and (
            self.serve.mode != ServeMode.PREVIEW or self.serve.auto_reload
        ):
            raise PreviewConfigurationError(
                "a pull-request preview requires frozen preview mode with auto-reload disabled"
            )
        if self.preview_environment is not None and self.preview_grant_runtime is not None:
            self.preview_grant_runtime.assert_environment(
                pull_request_number=self.preview_environment.pull_request_number,
                head_sha=self.preview_environment.head_sha,
                origin=self.preview_environment.origin,
            )
        self.author_subject = author_subject or (
            AccessSubject.from_values(actor="local-author", roles=[AccessRole.ADMIN])
            if self.serve.mode == ServeMode.AUTHOR
            else AccessSubject.anonymous()
        )
        self.author_store = author_store or FilesystemAuthorMutationStore()
        if studio_review is _AUTHOR_REVIEW_UNSET:
            self.author_review: AuthorReviewService | None = (
                author_review_from_environment() if self._is_author_mode() else None
            )
        elif studio_review is None or isinstance(studio_review, AuthorReviewService):
            self.author_review = studio_review
        else:
            raise TypeError(
                "Pass an AuthorReviewService instance or None as the studio_review argument."
            )
        self.author_truth_provider = author_truth_provider
        self.retrieval_feedback = retrieval_feedback or RetrievalFeedbackCollector.disabled()
        self.observability = observability or OperationalEventEmitter.from_environment()
        frozen = self.serve.frozen_dir or frozen_dir
        if frozen is not None and self.serve.mode != ServeMode.AUTHOR:
            identity = config.identity
            snapshot = scoped_frozen_dir(frozen, identity.to_meta()) / "brand-kit" / "brand.yaml"
            if snapshot.is_file():
                brand = read_brand(snapshot, site=identity.site, team=identity.workspace)
                config = self.config = config.with_brand(brand)
        self.theme = DocsTheme.from_docs_config(
            config,
            frozen_dir=frozen if self.serve.mode != ServeMode.AUTHOR else None,
            platform_root=self.roots.platform,
            state_root=self.roots.state / "theme",
            author=self._is_author_mode(),
        )
        if self.serve.mode != ServeMode.AUTHOR:
            self.theme.presentation.validate_artwork(config.brand)
        elif not self.roots.managed:
            # Accept a first public image without creating folders or restarting Studio.
            images = config.root / "theme/assets/imported-images"
            if not images.exists() and images.resolve() == images.absolute():
                mount = ThemeAssets(url_prefix="/docs-theme/imported-images", directory=images)
                self.theme = replace(self.theme, static_mounts=(*self.theme.static_mounts, mount))
        self._asset_lock = RLock()
        self.asset_release = self._build_asset_release()
        self.views = ViewRegistry(
            config,
            presentation_views=dict(self.theme.view_templates),
        )
        self.catalog = CatalogRegistry(
            config.mounts,
            repo_root=repo_root,
            app_root=config.root,
            rewrites_path=config.rewrites_path,
            inventories_path=config.inventories_path,
            autodoc_config=autodoc_config,
            autodoc=autodoc,
            auto_reload=self.serve.auto_reload,
            frozen_dir=frozen,
            lazy_html=self.serve.lazy_html if serve else lazy_html,
            serve_mode=self.serve.mode,
            include_private=self.serve.mode == ServeMode.AUTHOR,
            workers=resolve_workers(workers),
            i18n_config=config.i18n,
            catalog_nav=config.catalog,
            site_mark=config.site.mark,
            catalog_identity=config.identity.to_meta(),
            profiles=config.profiles,
            state_root=self.roots.state / "source-sync-state",
            remote_shards=remote_shards,
        )
        if self.roots.managed:
            for mount in self.catalog.mounts:
                if mount.source.provider == "remote-shard":
                    continue
                self.roots.require_site_path(
                    mount.content_root,
                    label=f"content root for mount {mount.id!r}",
                )
        self.frozen_artifacts = FrozenArtifactStore(
            self.catalog.frozen_root if self.serve.mode != ServeMode.AUTHOR else None
        )
        self.validation = ValidationSnapshotService(
            self.catalog,
            views=self.views,
            docs=self.config,
            theme=self.theme,
            template_env=self._validation_template_env,
        )
        self.validation.add_listener(lambda _snapshot: self.catalog._notify_validation_update())
        self.render_context = RenderContextService(
            config,
            self.catalog,
            self.views,
            self.locale_service,
            self.theme,
            self.validation,
        )
        # A previous export can sit beside edited Markdown. Only pair its
        # passages with a reader explicitly serving the same frozen catalog.
        semantic_root = self.catalog.frozen_root
        local_nodes = self.catalog._local_nodes()
        persisted_index = None
        if (
            semantic_root is not None
            and self.serve.mode == ServeMode.PREVIEW
            and not self.catalog._remote_mount_ids()
        ):
            persisted_index = EmbeddingIndex.load(semantic_root / "semantic.json")
        self.embedding_index = persisted_index or build_embedding_index(
            local_nodes,
            documents=self.catalog._local_ast_documents(),
        )
        self._edition_embedding_indexes: dict[str, EmbeddingSearchIndex] = {}
        self._edition_embedding_lock = RLock()
        self.app = self._build_app()

    def _validation_template_env(self):
        app = getattr(self, "app", None)
        runtime = getattr(app, "_runtime_state", None)
        return getattr(runtime, "kida_env", None)

    def _build_asset_release(self) -> AssetRelease:
        return AssetRelease(
            self.theme,
            HTMX_VERSION,
            self.config.framework_templates_dir,
            watch=self.serve.auto_reload,
        )

    def _current_assets(self, path: str) -> AssetRelease:
        if self.serve.auto_reload and self.asset_release.changed(path):
            with self._asset_lock:
                if self.asset_release.changed(path):
                    self.asset_release = self._build_asset_release()
        return self.asset_release

    def page_asset_manifest(self) -> PageAssetManifest:
        """Build the per-page optional asset manifest for all catalog pages."""
        records = []
        for node in self.catalog.doc_nodes():
            view_name = self.views.resolve(node, self.catalog)
            ctx: dict[str, Any] = {}
            if view_name in ("views/doc.html", "views/api_reference.html"):
                layout = self.views.reference_layout(node, self.catalog)
                if layout:
                    ctx["reference_layout"] = layout
            features = detect_node_features(
                node, ctx, body_html=frozen_body_html(self.catalog, node)
            )
            records.append(record_for_features(node.url, features))
        return build_page_asset_manifest(records, asset_release=self.asset_release)

    def _owned_template_roots(self) -> tuple[Path, ...]:
        """Project directories whose templates and routes belong to the site author.

        Everything else the template loader reaches (Furatena's packaged
        templates and themes, Chirp's macros) is framework- or Chirp-owned, so
        contract diagnostics about it are not the site author's to fix.
        """
        roots = [self.roots.site]
        if self.roots.platform != self.roots.site:
            roots.append(self.roots.platform)
        return tuple(roots)

    def _build_app(self) -> App:
        # Public projection builds a new app over a cloned catalog.
        self.live_artifacts = LiveArtifactCache(self.catalog)
        component_dirs = tuple(
            str(path) for path in (*self.theme.template_roots, self.config.framework_templates_dir)
        )
        preview = self.serve.mode == ServeMode.PREVIEW
        skip_checks = (
            self.serve.skip_contract_checks
            or preview
            or os.environ.get("CHIRP_SKIP_CONTRACT_CHECKS", "").lower()
            in {
                "1",
                "true",
                "yes",
            }
        )
        i18n = self.config.i18n
        locales_dir = self.config.locales_dir or self.config.root / "locales"
        environment = _runtime_environment()
        # An empty script block otherwise triggers Chirp's managed CDN bundle.
        enhanced = self.theme.presentation.layout.id != "vanilla"
        app_config = AppConfig(
            template_dir=self.config.templates_dir,
            component_dirs=component_dirs,
            owned_roots=self._owned_template_roots(),
            debug=not preview,
            # The dev stream reloads on disconnect, even with an unsaved Studio form.
            dev_browser_reload=not preview and self.serve.auto_reload,
            skip_contract_checks=skip_checks,
            htmx=enhanced,
            safe_target=enhanced,
            sse_lifecycle=enhanced,
            csp_nonce_enabled=True,
            htmx_version=HTMX_VERSION,
            reload_dirs=browser_reload_dirs(self.theme),
            # Markdown changes are delivered by the catalog's per-page stream.
            # A second browser reload loses focus and in-progress author drafts.
            reload_include=(".html", ".css")
            if self.serve.auto_reload
            else (".html", ".css", ".md"),
            i18n_enabled=i18n.enabled,
            i18n_supported_locales=supported_app_locales(i18n),
            i18n_default_locale=i18n.default_language,
            i18n_directory=str(locales_dir),
            env=environment,
            secret_key=_session_secret(environment),
            keep_alive_timeout=_server_keep_alive_timeout(),
            workers=_server_workers(),
        )
        app = App(app_config)
        app.add_middleware(
            AssetResponseMiddleware(
                self._current_assets,
                page_manifest=lambda: self.page_asset_manifest().to_json(
                    asset_release=self.asset_release
                ),
            ),
            priority=-1,
        )
        app.template_global("fura_asset_release")(lambda: self.asset_release.identity)

        if self.preview_environment is not None:
            preview_security = (
                PreviewGrantSecurityMiddleware(self.preview_grant_runtime)
                if self.preview_grant_runtime is not None
                else PreviewSecurityMiddleware(
                    self._preview_access or PreviewAccessCredentials.from_environment()
                )
            )
            app.add_middleware(
                preview_security,
                priority=-100,
            )
        security_middleware = secure_stack(
            app_config,
            headers=SecurityHeadersConfig(content_security_policy=None),
        )
        if preview:
            # Preview serves only public, frozen content.  Chirp's session
            # middleware currently saves a cookie on every response, so keep
            # the public stack stateless until conditional cookie writes land
            # upstream.  CSRF is paired with those sessions and only protects
            # author mutations; author mode keeps the complete stack below.
            security_middleware = [
                middleware
                for middleware in security_middleware
                if not isinstance(middleware, (SessionMiddleware, CSRFMiddleware))
            ]
        app.add_middleware(ExampleFrameMiddleware())
        for middleware in security_middleware:
            app.add_middleware(middleware)
        app.template_global("fura_form_proof")(_active_form_proof)
        if i18n.enabled:
            app.template_global("get_locale")(get_locale)
        else:
            # Keep the same template contract on single-language sites.
            # Chirp's translator returns the source string without a catalog.
            app.template_global("t")(t)
        app.template_global("fura_author")(lambda: self.serve.auto_reload)
        app.template_global("fura_author_mode")(lambda: self._is_author_mode())
        app.template_global("fura_static_nav_externalized")(lambda: static_nav_externalized.get())

        def surface_styles(surface: str) -> tuple[str, ...]:
            names = ("search",) if surface == "search" else ("reader", surface)
            return tuple(
                href
                for name in names
                if (href := f"/docs-assets/surfaces/{name}.css") in self.asset_release.files
            )

        app.template_global("fura_surface_styles")(surface_styles)
        app.template_global("docs_stylesheets")(lambda: self.theme.stylesheet_hrefs)
        branding_files = frozenset(
            asset.name
            for mount in self.theme.static_mounts
            if mount.url_prefix == "/docs-theme/branding"
            for asset in mount.directory.iterdir()
            if asset.is_file()
        )
        app.template_global("docs_branding_files")(
            lambda: (
                () if self.config.brand and not self.config.brand.inherit_theme else branding_files
            )
        )
        app.template_global("fura_brand")(lambda: self.config.brand)
        app.template_global("fura_settings")(
            lambda: (
                self._is_author_mode()
                and bool(self.config.brand_path or self.config.standards_path)
            )
        )
        presentation = self.theme.presentation
        app.template_global("fura_presentation")(presentation.to_dict)
        # Reader features belong to the layout, independent of brand and skin.
        reader = "docs" if presentation.layout.id == "docs" else ""
        app.template_global("fura_reader")(lambda: reader)
        app.template_global("fura_python_runtime")(
            lambda: self.asset_release.versions.get("/docs-theme/local/python/runtime.json", "")
        )
        app.template_global("fura_htmx_assets")(_htmx_assets_markup)
        app.template_global("fura_page_optional_assets")(
            lambda record=None: Markup(page_optional_assets_markup(record))
        )
        app.template_global("fura_author_sse_markup")(
            lambda node: _author_sse_markup(
                node,
                self.catalog._author_update(node.slug)[0],
            )
        )
        app.template_global("fura_effects_code")(lambda: self.config.theme.effects.code)
        app.template_global("fura_effects_cards")(lambda: self.config.theme.effects.cards)
        app.template_global("fura_effects_hero")(lambda: self.config.theme.effects.hero)
        app.template_filter("doc_body")(self.body_html)
        app.template_filter("boost_doc_links")(self._boost_doc_links)
        app.template_filter("node_toc_items")(node_toc_items)
        app.template_filter("collection_toc_items")(collection_toc_items)
        app.template_global("build_toc_tree")(build_toc_tree)
        app.template_global("search_hit_url")(lambda hit: search_hit_url(hit, self.embedding_index))
        app.template_global("search_hit_heading")(
            lambda hit: search_hit_heading(hit, self.embedding_index)
        )
        app.template_global("search_partial_attrs")(lambda: search_nav_attrs("/search"))
        app.template_filter("search_shell_nav")(search_nav_attrs)
        app.template_filter("highlight_search")(highlight_search_terms)
        app.template_filter("response_examples")(response_examples)
        app.template_global("route_link_attrs")(self._shell_route_link_attrs)

        for assets in reversed(self.theme.static_mounts):  # Match AssetRelease: last mount wins.
            app.add_middleware(
                StaticFiles(
                    directory=str(assets.directory),
                    prefix=assets.url_prefix,
                    cache_control="public, no-cache",
                )
            )
        app.add_middleware(ShellStylesCSPMiddleware(self.render_context.playground_url))
        app.add_middleware(ConditionalResponseMiddleware(self._response_last_modified))
        self._register_contract_refs(app)
        # Content validation is warmed asynchronously after the author dev server
        # starts listening (see run_docs_dev_server) so startup preflight does not
        # block binding on a full catalog content check.

        def _render_nav_fragment(
            lang: str, request: Request, *, section: str | None = None
        ) -> Template:
            self._ensure_catalog()
            active_lang = lang or self.config.i18n.default_language
            if self.config.i18n.enabled:
                set_locale(active_lang)
            self.catalog.refresh_if_stale()
            _ = self.catalog.snapshot()
            shell = self.render_context.shell_context(request=request, local_only=True)
            active_url = ""
            if section:
                candidates = list(self.catalog.catalog_rail_items(active_url="", lang=active_lang))
                candidates.extend(self.catalog.nav_tree(active_url="", lang=active_lang))
                for mount in self.catalog.mounts:
                    shard = self.catalog._active_shard(mount.id)
                    if shard is not None:
                        candidates.extend(
                            shard.catalog_rail_items(
                                active_url="",
                                lang=active_lang,
                                home_mark=self.catalog.site_mark,
                            )
                        )
                        candidates.extend(shard.nav_tree(active_url="", lang=active_lang))
                matched = next(
                    (
                        item
                        for item in candidates
                        if isinstance(item.get("href"), str)
                        and item["href"] not in ("/", "/search")
                        and nav_section_key(item["href"]) == section
                    ),
                    None,
                )
                if matched is not None:
                    active_url = matched["href"]
            nav_items = (
                self.catalog.docs_section_nav(active_url=active_url, lang=active_lang)
                if self.theme.presentation.layout.id != "vanilla"
                else self.catalog.nav_tree(active_url=active_url, lang=active_lang)
            )
            rail_items = self.catalog.catalog_rail_items(active_url=active_url, lang=active_lang)
            ctx = {
                **shell,
                **self._locale_template_context(request=request),
                "active_language": active_lang,
                "i18n_active_lang": active_lang,
                "nav_items": nav_items,
                "catalog_rail_items": rail_items,
                "search_enabled": search_available.get(),
            }
            # The fragment URL names the locale; the request itself carries none.
            if self.config.i18n.enabled and active_lang in self.config.i18n.language_codes():
                set_locale(active_lang)
                ctx["t"] = lambda key, **kw: self.render_context.messages.translate(
                    active_lang, key, **kw
                )
            self._scope_author_navigation(ctx)
            return Template("partials/docs_catalog_sidebar_fragment.html", **ctx)

        @app.route("/_backlinks/{lang}/{rest:path}", referenced=True)
        def backlinks_fragment(lang: str, rest: str, request: Request) -> Template | Response:
            """Full same-locale "Linked from" list, fetched on demand by large pages."""
            from furatena.catalog.view_models import (
                group_backlinks,
                page_url_from_backlinks_fragment,
            )

            self._ensure_catalog()
            i18n = self.config.i18n
            active_lang = lang or i18n.default_language
            if i18n.enabled:
                set_locale(active_lang)
            self.catalog.refresh_if_stale()
            page_url = page_url_from_backlinks_fragment(active_lang, rest)
            if active_lang != i18n.default_language and not page_url.startswith(f"/{active_lang}/"):
                page_url = f"/{active_lang}{page_url}"
            match = self.locale_service.resolve_page(
                self.catalog, page_url, requested_lang=active_lang
            )
            node = match.node if match is not None else self.catalog.get(page_url)
            if node is None and page_url == f"/{active_lang}/" and i18n.fallback_to_default:
                node = self.catalog.get("/")
            subject = self._browser_page_subject()
            if node is None or not self.catalog.can_access_node(
                node, subject, permission=AccessPermission.READ
            ):
                # Missing and inaccessible lists return the same minimal response.
                return Response("Page not found.", status=404, content_type="text/plain")
            view = self.render_context._backlinks_view(
                node,
                active_lang,
                page_url,
                list(self.catalog.catalog_rail_items(active_url=node.url, lang=active_lang)),
                self.render_context._readable_backlinks(node, subject),
                subject,
            )
            groups = group_backlinks((*view.featured, *view.overflow))
            return Template(
                "backlinks_fragment.html",
                lang=active_lang,
                page_title=node.title,
                page_href=page_url,
                groups=groups,
                backlinks_view=view,
            )

        @app.route("/_nav/{lang}/sidebar.html", referenced=True)
        def static_nav_sidebar_fragment(lang: str, request: Request) -> Template:
            return _render_nav_fragment(lang, request)

        @app.route("/_nav/{lang}/{section}/sidebar.html", referenced=True)
        def static_nav_section_sidebar_fragment(
            lang: str, section: str, request: Request
        ) -> Template:
            return _render_nav_fragment(lang, request, section=section)

        self._register_routes(app)
        # Chirp 0.11 releases its condition lock while the freeze owner runs
        # contract probes. Keep those requests descriptor-only until freeze
        # finishes, then let normal requests and explicit checks load shards.
        self.catalog._remote_materialization_allowed = lambda: app._freeze_owner is None
        return app

    def body_html(self, node) -> str:
        return self.catalog.body_html(node)

    def _boost_doc_links(self, html: str) -> str:
        return boost_internal_links(html, self._route_link_attrs)

    def _shell_route_link_attrs(
        self,
        href: str | None,
        *,
        boost: bool = True,
        external: bool = False,
        disabled: bool = False,
        **_kwargs: object,
    ) -> dict[str, object]:
        if href is None or disabled or not boost or external:
            return {}
        return shell_link_attrs(href)

    def _route_link_attrs(self, href: str) -> dict[str, object]:
        return shell_link_attrs(href)

    def _ensure_catalog(self) -> None:
        self.catalog.refresh_if_stale()

    def _frozen_artifact_response(
        self,
        relative_path: str,
        *,
        content_type: str,
    ) -> Response | None:
        """Return a frozen public sidecar outside mutable author mode."""
        if self.serve.mode == ServeMode.AUTHOR:
            return None
        # A frozen catalog may be exported at a different origin or mount. Let
        # routes with absolute URLs project the new location from the catalog.
        if os.environ.get("FURA_STATIC") == "1" and (
            relative_path
            in {"sitemap.xml", "search.json", "tools.json", "catalog/api-operations.json"}
            or relative_path.startswith("sitemaps/")
        ):
            return None
        return self.frozen_artifacts.response(relative_path, content_type=content_type)

    def _request_language(self, request: Request | None, *, node=None) -> str:
        return self.render_context.request_language(request, node=node)

    def _locale_template_context(
        self,
        *,
        request: Request | None = None,
        node=None,
        locale_match: LocalizedNodeMatch | None = None,
    ) -> dict[str, Any]:
        active_lang = (
            locale_match.requested_lang
            if locale_match is not None
            else self._request_language(request, node=node)
        )
        if self.config.i18n.enabled:
            set_locale(active_lang)
        return self.render_context.locale_context(
            request=request,
            node=node,
            locale_match=locale_match,
        )

    def _node_markdown(self, node) -> str:
        return page_markdown(node, self.catalog)

    def _plaintext_node_response(self, node) -> Response:
        body = self._node_markdown(node)
        return Response(body, content_type="text/plain; charset=utf-8")

    def _markdown_node_response(self, node) -> Response:
        body = self._node_markdown(node)
        return Response(body, content_type="text/markdown; charset=utf-8")

    def _render_negotiated_node(
        self,
        node,
        request: Request,
        *,
        locale_match: LocalizedNodeMatch | None = None,
    ):
        if _prefers_markdown(request.headers.get("accept")):
            return self._markdown_node_response(node).with_vary("Accept")
        return self._render_node(node, request, locale_match=locale_match)

    def _resolve_page_from_path(
        self,
        path: str,
        *,
        requested_lang: str | None = None,
    ) -> LocalizedNodeMatch:
        match = self.locale_service.resolve_page(
            self.catalog,
            path,
            requested_lang=requested_lang,
        )
        if match is None:
            raise NotFound(f"Page not found: {path}")
        return match

    def _render_catalog_page(
        self,
        request: Request,
        *,
        requested_lang: str | None = None,
    ):
        self.catalog.refresh_if_stale()
        _ = self.catalog.snapshot()
        return self._render_catalog_page_in_generation(
            request,
            requested_lang=requested_lang,
        )

    def _render_catalog_page_in_generation(
        self,
        request: Request,
        *,
        requested_lang: str | None = None,
    ):
        self._ensure_catalog()
        path = request.path
        if path.endswith("/index.txt"):
            doc_path = f"{path[: -len('index.txt')].rstrip('/')}/"
            match = self._resolve_page_from_path(doc_path, requested_lang=requested_lang)
            if not self.catalog.can_access_node(
                match.node,
                self._output_access_subject(request),
                permission=AccessPermission.READ,
            ):
                raise NotFound("Page not found.")
            return self._plaintext_node_response(match.node)
        if path.endswith("/index.md") or path.endswith(".md"):
            if path.endswith("/index.md"):
                doc_path = f"{path[: -len('index.md')].rstrip('/')}/"
            else:
                doc_path = f"{path[: -len('.md')].rstrip('/')}/"
            match = self._resolve_page_from_path(doc_path, requested_lang=requested_lang)
            if not self.catalog.can_access_node(
                match.node,
                self._output_access_subject(request),
                permission=AccessPermission.READ,
            ):
                raise NotFound("Page not found.")
            return self._markdown_node_response(match.node)
        match = self._resolve_page_from_path(path, requested_lang=requested_lang)
        if not self.catalog.can_access_node(
            match.node,
            self._browser_page_subject(),
            permission=AccessPermission.READ,
        ):
            raise NotFound("Page not found.")
        if self.catalog.strip_identity_route(path).rstrip("/") + "/" in redirect_paths(match.node):
            target = self.catalog.scoped_url(match.node.url)
            if request.query:
                target += "?" + urlencode(request.query)
            return (
                Response("", status=307)
                .with_header("Location", target)
                .with_header("Cache-Control", "private, no-store")
            )
        return self._render_negotiated_node(match.node, request, locale_match=match)

    def _edition_route_for_request(self, request: Request, segment: str):
        from furatena.catalog.edition_routing import route_for_segment

        path = self.catalog.strip_identity_route(request.path)
        content_path = path[len(f"/{segment}") :] or "/"
        mount = self.catalog._resolve_mount(content_path)
        route = route_for_segment(
            path,
            segment,
            edition_ids=self.catalog.edition_ids_for(mount.id),
            aliases=self.catalog.edition_aliases_for(mount.id),
        )
        if route is None or not self.catalog.has_edition(mount.id, route.edition):
            raise NotFound(f"Edition route not found: {path}")
        return mount, route

    def _edition_redirect(self, route) -> Response:
        target = self.catalog.scoped_url(route.canonical_path)
        return Response("", status=301).with_header("Location", target)

    def _edition_embedding_index(self, edition: str) -> EmbeddingSearchIndex:
        if edition == "latest":
            return self.embedding_index
        with self._edition_embedding_lock:
            cached = self._edition_embedding_indexes.get(edition)
            if cached is not None:
                return cached
            with self.catalog.use_edition(edition):
                index = build_embedding_index(
                    self.catalog._local_nodes(),
                    documents=self.catalog._local_ast_documents(),
                )
            self._edition_embedding_indexes[edition] = index
            return index

    @staticmethod
    def _edition_mismatch(request: Request, edition: str) -> Response | None:
        query_edition = (request.query.get("edition") or "").strip()
        if not query_edition or query_edition == edition:
            return None
        return Response(
            json.dumps(
                {
                    "error": "edition context mismatch",
                    "path_edition": edition,
                    "query_edition": query_edition,
                    "recovery": "remove edition= or make it match the path edition",
                },
                indent=2,
            ),
            status=400,
            content_type="application/json; charset=utf-8",
        )

    def _render_edition_catalog_page(self, request: Request, segment: str):
        _mount, route = self._edition_route_for_request(request, segment)
        if route.alias:
            return self._edition_redirect(route)
        with self.catalog.use_edition(route.edition):
            return self._render_catalog_page(request)

    def _edition_sitemap(self, request: Request, segment: str) -> Response:
        _mount, route = self._edition_route_for_request(request, segment)
        if route.alias:
            return self._edition_redirect(route)
        with self.catalog.use_edition(route.edition):
            body = sitemap_index_xml(
                self.catalog,
                base_url=self._site_base(request),
                path_prefix=f"/{segment}",
                subject=self._output_access_subject(request),
            )
        return Response(body, content_type="application/xml; charset=utf-8")

    def _edition_llms(self, request: Request, segment: str, *, full: bool = False) -> Response:
        _mount, route = self._edition_route_for_request(request, segment)
        if route.alias:
            return self._edition_redirect(route)
        with self.catalog.use_edition(route.edition):
            if full:
                body = llms_full_txt(
                    self.catalog,
                    site_name=self.config.site.name,
                    subject=self._output_access_subject(request),
                )
            else:
                body = llms_hub_txt(
                    self.catalog,
                    site_name=self.config.site.name,
                    site_description=self.config.site.description,
                    path_prefix=f"/{segment}",
                    subject=self._output_access_subject(request),
                )
        return Response(body, content_type="text/plain; charset=utf-8")

    def _edition_mount_sitemap(self, request: Request, segment: str, mount_file: str) -> Response:
        from furatena.catalog.sitemap import sitemap_xml

        _mount, route = self._edition_route_for_request(request, segment)
        if route.alias:
            return self._edition_redirect(route)
        if not mount_file.endswith(".xml"):
            raise NotFound(f"Mount sitemap not found: {mount_file}")
        token = mount_file[: -len(".xml")]
        mount_id = discovery_mount_id(self.catalog, token)
        subject = self._output_access_subject(request)
        if mount_id is None or not self.catalog.can_access_mount(
            mount_id, subject, permission="export"
        ):
            raise NotFound(f"Mount sitemap not found: {mount_file}")
        with self.catalog.use_edition(route.edition):
            body = sitemap_xml(
                self.catalog,
                base_url=self._site_base(request),
                subject=subject,
                mount=mount_id,
            )
        return Response(body, content_type="application/xml; charset=utf-8")

    def _edition_mount_llms(self, request: Request, segment: str, mount_file: str) -> Response:
        _mount, route = self._edition_route_for_request(request, segment)
        if route.alias:
            return self._edition_redirect(route)
        if not mount_file.endswith(".txt"):
            raise NotFound(f"Mount LLM index not found: {mount_file}")
        token = mount_file[: -len(".txt")]
        mount_id = discovery_mount_id(self.catalog, token)
        subject = self._output_access_subject(request)
        if mount_id is None or not self.catalog.can_access_mount(
            mount_id, subject, permission="export"
        ):
            raise NotFound(f"Mount LLM index not found: {mount_file}")
        with self.catalog.use_edition(route.edition):
            body = llms_index_txt(
                self.catalog,
                site_name=self.config.site.name,
                site_description=self.config.site.description,
                subject=subject,
                mount=mount_id,
            )
        return Response(body, content_type="text/plain; charset=utf-8")

    def _edition_catalog_query(self, request: Request, segment: str) -> Response:
        from furatena.catalog.query import DEFAULT_GRAPH_QUERY_LIMIT, query_catalog_graph

        _mount, route = self._edition_route_for_request(request, segment)
        if route.alias:
            return self._edition_redirect(route)
        mismatch = self._edition_mismatch(request, route.edition)
        if mismatch is not None:
            return mismatch
        params = request.query
        with self.catalog.use_edition(route.edition):
            try:
                payload = query_catalog_graph(
                    self.catalog,
                    mount=params.get("mount"),
                    edition=route.edition,
                    status=params.get("status"),
                    include_preview=_query_bool(request, "include_preview", default=False),
                    include_eol=_query_bool(request, "include_eol", default=False),
                    tag=params.get("tag"),
                    format=params.get("format"),
                    owner=params.get("owner") or params.get("team"),
                    locale=params.get("locale") or params.get("lang"),
                    subject=self._output_access_subject(request),
                    limit=int(params.get("limit") or DEFAULT_GRAPH_QUERY_LIMIT),
                    offset=int(params.get("offset") or 0),
                )
            except ValueError as exc:
                return Response(
                    json.dumps({"error": "invalid lifecycle filter", "detail": str(exc)}),
                    status=400,
                    content_type="application/json; charset=utf-8",
                )
        return Response(
            json.dumps(payload, indent=2), content_type="application/json; charset=utf-8"
        )

    def _edition_semantic_search(self, request: Request, segment: str) -> Response:
        from furatena.catalog.route_registrars import _request_scope
        from furatena.catalog.semantic import semantic_search_json

        _mount, route = self._edition_route_for_request(request, segment)
        if route.alias:
            return self._edition_redirect(route)
        mismatch = self._edition_mismatch(request, route.edition)
        if mismatch is not None:
            return mismatch
        query = (request.query.get("q") or "").strip()
        scoped = _request_scope(self, request, query, edition=route.edition, semantic=True)
        if isinstance(scoped, Response):
            return scoped
        if not query:
            payload = {"schema_version": 1, "query": "", "count": 0, "results": []}
        else:
            with self.catalog.use_edition(route.edition):
                payload = semantic_search_json(
                    self.catalog,
                    self._edition_embedding_index(route.edition),
                    query,
                    base_url=self._site_base(request),
                    mount=(request.query.get("mount") or "").strip() or None,
                    edition=route.edition,
                    tag=(request.query.get("tag") or "").strip() or None,
                    subject=self._output_access_subject(request),
                    status=(request.query.get("status") or "").strip() or None,
                    include_preview=_query_bool(request, "include_preview", default=False),
                    include_eol=_query_bool(request, "include_eol", default=False),
                )
        return Response(
            json.dumps(payload, indent=2), content_type="application/json; charset=utf-8"
        )

    def _register_edition_routes(self, app: App) -> None:
        """Register concrete edition routes discovered during source synchronization."""
        tenant_prefix = self.catalog.route_prefix.rstrip("/")
        for route_segment in self.catalog.edition_route_segments():
            base = f"{tenant_prefix}/{route_segment}" if tenant_prefix else f"/{route_segment}"

            @app.route(f"{base}/sitemap.xml", referenced=True)
            def edition_sitemap(request: Request, _segment=route_segment):
                return self._edition_sitemap(request, _segment)

            @app.route(f"{base}/llms.txt", referenced=True)
            def edition_llms_txt(request: Request, _segment=route_segment):
                return self._edition_llms(request, _segment)

            @app.route(f"{base}/llms-full.txt", referenced=True)
            def edition_llms_full_txt(request: Request, _segment=route_segment):
                return self._edition_llms(request, _segment, full=True)

            @app.route(f"{base}/sitemaps/{{mount_file}}", referenced=True)
            def edition_mount_sitemap(request: Request, mount_file: str, _segment=route_segment):
                return self._edition_mount_sitemap(request, _segment, mount_file)

            @app.route(f"{base}/llms/{{mount_file}}", referenced=True)
            def edition_mount_llms(request: Request, mount_file: str, _segment=route_segment):
                return self._edition_mount_llms(request, _segment, mount_file)

            @app.route(f"{base}/catalog/query.json", referenced=True)
            def edition_catalog_query(request: Request, _segment=route_segment):
                return self._edition_catalog_query(request, _segment)

            @app.route(f"{base}/search/semantic", referenced=True)
            def edition_search_semantic(request: Request, _segment=route_segment):
                return self._edition_semantic_search(request, _segment)

            @app.route(f"{base}/", referenced=True)
            @app.route(f"{base}/{{slug:path}}", referenced=True)
            def edition_catalog_page(request: Request, slug: str = "", _segment=route_segment):
                return self._render_edition_catalog_page(request, _segment)

            edition_catalog_page.__name__ = f"edition_{route_segment.replace('-', '_')}"

    def _register_mount_routes(self, app: App) -> None:
        """Register URL handlers from mount configuration."""
        tenant_prefix = self.catalog.route_prefix.rstrip("/")
        if tenant_prefix:

            @app.route(f"{tenant_prefix}/", referenced=True)
            def tenant_home(request: Request):
                self._ensure_catalog()
                node = self.catalog.get("/")
                if node is None:
                    raise NotFound("Home page not found.")
                return self._render_negotiated_node(node, request)

            @app.route(f"{tenant_prefix}.md", referenced=True)
            @app.route(f"{tenant_prefix}/{{slug:path}}", referenced=True)
            def tenant_catalog_page(request: Request, slug: str = ""):
                return self._render_catalog_page(request)

        @app.route("/")
        def home(request: Request):
            self._ensure_catalog()
            node = self.catalog.get("/")
            if node is None:
                raise NotFound("Home page not found.")
            return self._render_negotiated_node(node, request)

        @app.route("/index.md", referenced=True)
        def home_markdown(request: Request):
            self._ensure_catalog()
            node = self.catalog.get("/")
            if node is None or not self.catalog.can_access_node(
                node,
                self._output_access_subject(request),
                permission=AccessPermission.READ,
            ):
                raise NotFound("Page not found.")
            return self._markdown_node_response(node)

        for mount in self.catalog.mounts:
            prefix = (mount.url_prefix or "").rstrip("/")
            if prefix:
                mount_id = mount.id
                mount_prefix = prefix

                @app.route(f"{mount_prefix}.md", referenced=True)
                @app.route(f"{mount_prefix}/")
                @app.route(f"{mount_prefix}/{{slug:path}}", referenced=True)
                def prefixed_mount(request: Request, slug: str = "", _mount_id=mount_id):
                    return self._render_catalog_page(request)

                prefixed_mount.__name__ = f"mount_{mount_id.replace('-', '_')}"
                continue

            if not mount.default:
                continue

            locale_sections = set()
            if self.config.i18n.enabled:
                locale_sections = {
                    code
                    for code in self.config.i18n.language_codes()
                    if code != self.config.i18n.default_language
                }
            for section in self.catalog.default_mount_sections():
                section_name = section
                if section_name in locale_sections:
                    continue

                @app.route(f"/{section_name}.md", referenced=True)
                @app.route(f"/{section_name}/")
                @app.route(f"/{section_name}/{{slug:path}}", referenced=True)
                def default_mount_section(request: Request, slug: str = "", _section=section_name):
                    return self._render_catalog_page(request)

                default_mount_section.__name__ = f"default_{section_name.replace('-', '_')}"

    def _site_base(self, request: Request | None = None) -> str:
        host = request.headers.get("host") if request is not None else None
        return docs_base_url(host)

    def _include_private_output(self, request: Request | None = None) -> bool:
        if self.serve.mode != ServeMode.AUTHOR:
            return False
        if request is None:
            return False
        return (request.query.get("include_private") or "").strip().lower() in {"1", "true", "yes"}

    def _output_access_subject(self, request: Request | None = None) -> AccessSubject:
        if request is not None and self._include_private_output(request):
            return self._browser_author_subject()
        return AccessSubject.anonymous()

    def _is_author_mode(self) -> bool:
        return self.serve.mode == ServeMode.AUTHOR

    def _browser_page_subject(self) -> AccessSubject:
        return (
            self._browser_author_subject() if self._is_author_mode() else AccessSubject.anonymous()
        )

    def _browser_author_subject(self) -> AccessSubject:
        """Resolve the server-owned subject from the signed browser session."""
        session = get_session()
        if "fura_recovery_session" not in session:
            session["fura_recovery_session"] = secrets.token_urlsafe(24)
        raw = session.get("fura_author_subject")
        if isinstance(raw, dict) and raw.get("source") == "trusted_gateway":
            try:
                return identity_from_trusted_session(
                    raw,
                    expected_identity=self.config.identity.to_meta(),
                ).subject
            except GatewayIdentityError:
                return AccessSubject.anonymous()
        if not isinstance(raw, dict):
            raw = {
                "actor": self.author_subject.actor,
                "roles": [role.value for role in self.author_subject.roles],
                "teams": sorted(self.author_subject.teams),
            }
            session["fura_author_subject"] = raw
        return AccessSubject.from_values(
            actor=str(raw.get("actor") or ""),
            roles=raw.get("roles") or (),
            teams=raw.get("teams") or (),
        )

    def _browser_author_denial(self, operation: str) -> Response | None:
        decision = evaluate_author_access(
            operation,
            AccessPolicy(),
            self._browser_author_subject(),
        )
        if decision.allowed:
            return None
        return _json_response(
            {
                "ok": False,
                "diagnostics": [
                    {
                        "severity": "error",
                        "message": (
                            f"browser subject requires role {decision.required_role.value} "
                            f"for {operation}"
                        ),
                        "rule_id": "fura.author.authorization",
                    }
                ],
            },
            status=403,
        )

    def _browser_node_denial(self, node: Any, operation: str) -> Response | None:
        decision = self.catalog.access_decision_for_node(
            node,
            self._browser_author_subject(),
            permission=author_permission_for(operation),
        )
        if decision.allowed:
            return None
        return _json_response(
            {
                "ok": False,
                "diagnostics": [
                    {
                        "severity": "error",
                        "message": (
                            f"browser subject requires role {decision.required_role.value} "
                            f"for {operation}; {decision.reason}"
                        ),
                        "rule_id": "fura.author.authorization",
                    }
                ],
            },
            status=403,
        )

    def _author_page_chrome(
        self,
        node,
        *,
        force_validation: bool = False,
        allow_stale_validation: bool = False,
        feedback: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        source = self._author_source_info(node)
        validation = self._author_validation_status(
            node,
            force=force_validation,
            allow_stale=allow_stale_validation,
        )
        visibility = visibility_state(getattr(node, "meta", {}) or {})
        export_included = self.catalog.can_access_node(node, permission=AccessPermission.EXPORT)
        stale_entries = self.catalog.author_stale_entries(node.slug)
        dirty = bool(source["dirty"])
        stale = dirty or bool(stale_entries)
        states: list[str] = [visibility]
        if visibility in {"private", "internal", "unlisted"}:
            states.append("private")
        if validation.get("stale") or validation.get("pending"):
            states.append("validating")
        states.append("invalid" if validation["errors"] else "valid")
        if dirty:
            states.append("dirty")
        states.append("stale" if stale else "clean")
        states.append("public-output" if export_included else "excluded-output")
        source_path = source["path"]
        query = f"slug={quote(node.slug)}"
        action_urls = {
            "dashboard": "/docs/_author/dashboard",
            "status": f"/docs/_author/page.json?{query}",
            "studio": f"/docs/_author/studio?{query}",
            "open_source": f"/docs/_author/source?{query}",
            "validate": f"/docs/_author/page.json?{query}&validate=1",
            "transition": "/docs/_author/transition",
            "inspect_public": f"/docs/_author/page.json?{query}&inspect_public=1",
        }
        lifecycle = {
            "public": LifecycleTruthState.PUBLIC,
            "draft": LifecycleTruthState.DRAFT,
            "private": LifecycleTruthState.PRIVATE,
            "internal": LifecycleTruthState.INTERNAL,
            "unlisted": LifecycleTruthState.UNLISTED,
            "archived": LifecycleTruthState.ARCHIVED,
        }.get(visibility, LifecycleTruthState.RESTRICTED)
        publication = (
            self.author_truth_provider.snapshot(node, source_revision=source["revision"])
            if self.author_truth_provider is not None
            else None
        )
        truth = build_author_truth_surface(
            lifecycle=lifecycle,
            source_revision=source["revision"],
            source_freshness=(AuthorFreshness.STALE if stale else AuthorFreshness.CURRENT),
            source_summary=(
                "Source differs from the indexed catalog and requires validation."
                if stale
                else "Source matches the currently indexed catalog revision."
            ),
            validation_ok=bool(validation["ok"]),
            validation_error_count=int(validation["error_count"]),
            validation_warning_count=int(validation["warning_count"]),
            export_included=export_included,
            local_capabilities=self._author_local_capabilities(
                node,
                visibility=visibility,
            ),
            actions=action_urls,
            publication=publication,
            feedback=feedback,
        )
        publication_plane_keys = frozenset({"repository", "artifact", "deployment"})
        publication_connected = any(
            str(plane.get("state")) != "unavailable"
            for plane in truth["planes"]
            if str(plane.get("key")) in publication_plane_keys
        )
        return {
            "enabled": True,
            "node_id": node.node_id,
            "slug": node.slug,
            "title": node.title,
            "source_path": source_path,
            "source_exists": source["exists"],
            "sections": studio_sections(node)
            if not dirty and self._studio_editable(node, self._browser_author_subject())
            else [],
            "can_manage": evaluate_author_access(
                "status", AccessPolicy(), self._browser_author_subject()
            ).allowed,
            "can_edit": source["exists"]
            and self._studio_editable(node, self._browser_author_subject()),
            "content_format": node.content_format,
            "visibility": visibility,
            "states": sorted(set(states), key=states.index),
            "freshness": "dirty" if dirty else ("stale" if stale else "clean"),
            "validation": validation,
            "last_indexed_at": source["last_indexed_at"],
            "source_modified_at": source["modified_at"],
            "source_revision": source["revision"],
            "export_impact": {
                "included": export_included,
                "label": "Included in public output"
                if export_included
                else "Excluded from public output",
                "reason": "public visibility" if export_included else f"{visibility} visibility",
            },
            "stale": stale_entries,
            "actions": action_urls,
            "truth": truth,
            "publication_connected": publication_connected,
        }

    def _author_local_capabilities(
        self,
        node: Any,
        *,
        visibility: str,
    ) -> dict[AuthorActionKey, AuthorActionCapability]:
        inspect_decision = self.catalog.access_decision_for_node(
            node,
            self._browser_author_subject(),
            permission=author_permission_for("inspect_publication_impact"),
        )
        capabilities = {
            AuthorActionKey.VALIDATE: AuthorActionCapability(
                allowed=True,
                state=AuthorActionState.AVAILABLE,
                reason="The server authorizes validation for the current author session.",
                remediation="No remediation is required.",
            ),
            AuthorActionKey.INSPECT_PUBLIC: AuthorActionCapability(
                allowed=inspect_decision.allowed,
                state=(
                    AuthorActionState.AVAILABLE
                    if inspect_decision.allowed
                    else AuthorActionState.DENIED
                ),
                reason=(
                    "The server authorizes inspection of the exact public projection."
                    if inspect_decision.allowed
                    else inspect_decision.reason
                ),
                remediation=(
                    "No remediation is required."
                    if inspect_decision.allowed
                    else f"Authenticate with the required {inspect_decision.required_role.value} role."
                ),
            ),
        }
        for key, operation, already in (
            (AuthorActionKey.MARK_PUBLIC, "publish", visibility == "public"),
            (AuthorActionKey.MARK_DRAFT, "draft", visibility == "draft"),
            (
                AuthorActionKey.REVIEW_PLAN,
                "draft" if visibility == "public" else "publish",
                False,
            ),
        ):
            decision = self.catalog.access_decision_for_node(
                node,
                self._browser_author_subject(),
                permission=author_permission_for(operation),
            )
            allowed = decision.allowed and not already
            capabilities[key] = AuthorActionCapability(
                allowed=allowed,
                state=(
                    AuthorActionState.AVAILABLE
                    if allowed
                    else AuthorActionState.BLOCKED
                    if already
                    else AuthorActionState.DENIED
                ),
                reason=(
                    "The server will reauthorize this source operation on submission."
                    if allowed
                    else f"The lifecycle is already {visibility}."
                    if already
                    else decision.reason
                ),
                remediation=(
                    "No remediation is required."
                    if allowed
                    else "Choose an action that changes the current lifecycle."
                    if already
                    else f"Authenticate with the required {decision.required_role.value} role."
                ),
                job_state=AuthorJobState.IDLE,
            )
        return capabilities

    def _author_page_chrome_fragment(
        self,
        node,
        *,
        status: int = 200,
        force_validation: bool = False,
        feedback: dict[str, Any] | None = None,
    ):
        fragment = Fragment(
            "partials/author_chrome.html",
            "author_chrome",
            author_chrome=self._author_page_chrome(
                node,
                force_validation=force_validation,
                feedback=feedback,
            ),
        )
        if status == 200:
            return fragment
        return Response(
            self.app.render(fragment),
            status=status,
            render_intent="fragment",
        )

    def _author_dashboard_context(self, request: Request) -> dict[str, Any]:
        return self.render_context.author_dashboard_context(
            request,
            source_info=self._author_source_info,
            force_validation=(request.query.get("validate") or "").strip().lower()
            in {"1", "true", "yes", "on"},
        )

    def _studio_editable(self, node: Any, subject: AccessSubject) -> bool:
        # Studio saves by slug on the default mount. Never offer another
        # mount's same-named page, generated references or imported formats.
        return bool(
            node.slug
            and node.mount == self.catalog.default_mount.id
            and node.content_format == "patitas-markdown"
            and node.source_path in (f"{node.slug}.md", f"{node.slug}/_index.md")
            and self.catalog.can_access_node(node, subject, permission=AccessPermission.AUTHOR)
        )

    def _studio_manageable(self, node: Any) -> bool:
        mount = self.catalog.default_mount
        return (
            isinstance(self.author_store, FilesystemAuthorMutationStore)
            and mount.source.provider == "filesystem"
            and is_doc_path(node.url)
            and node.url == f"/{node.slug}/"
        )

    def _studio_library(self, request: Request) -> dict[str, Any]:
        subject = self._browser_author_subject()
        mount = self.catalog.default_mount
        query = (request.query.get("q") or "").strip()
        terms = query.casefold().split()
        state = request.query.get("visibility") or ""
        choices: set[str] = set()
        pages = []
        can_create = evaluate_author_access("new", mount.access, subject).allowed
        parents = {
            str(parent)
            for item in self.catalog.nodes
            if item.mount == mount.id
            for parent in Path(item.slug).parents
        }
        for node in self.catalog.nodes:
            if not self._studio_editable(node, subject):
                continue
            visibility = visibility_state(node.meta)
            choices.add(visibility)
            if state and state != visibility:
                continue
            searchable = f"{node.title} {node.source_path}".casefold()
            if all(term in searchable for term in terms):
                pages.append(
                    {
                        "title": node.title,
                        "path": node.source_path,
                        "manage": node.slug if self._studio_manageable(node) else "",
                        "movable": can_create
                        and node.source_path == node.slug + ".md"
                        and node.slug not in parents,
                        "label": node.nav_title,
                        "visibility": visibility,
                        "href": f"/docs/_author/studio?slug={quote(node.slug)}",
                    }
                )
        pages.sort(key=lambda item: (item["title"].casefold(), item["path"]))
        size = 15
        try:
            number = int(request.query.get("page") or "1")
        except ValueError:
            number = 1
        number = max(1, min(number, (len(pages) + size - 1) // size))
        start = (number - 1) * size
        base = "/docs/_author/dashboard?" + urlencode({"q": query, "visibility": state})
        return {
            "name": mount.label,
            "retry": _query_bool(request, "new", default=False),
            "title": request.query.get("title") or "",
            "slug": request.query.get("slug") or "",
            "can_create": can_create,
            "query": query,
            "visibility": state,
            "choices": sorted(choices),
            "pages": pages[start : start + size],
            "count": len(pages),
            "first": start + 1 if pages else 0,
            "last": min(start + size, len(pages)),
            "previous": f"{base}&page={number - 1}" if start else "",
            "next": f"{base}&page={number + 1}" if start + size < len(pages) else "",
        }

    def _author_source_info(self, node) -> dict[str, Any]:
        source_path = str(getattr(node, "source_path", "") or "")
        mount = next((item for item in self.catalog.mounts if item.id == node.mount), None)
        path = (
            (mount.content_root / source_path).resolve()
            if mount is not None and source_path
            else None
        )
        indexed_mtime = self._author_indexed_mtime(node, path)
        current_mtime = path.stat().st_mtime if path is not None and path.is_file() else None
        revision = (
            f"sha256:{hashlib.sha256(path.read_text(encoding='utf-8').encode('utf-8')).hexdigest()}"
            if path is not None and path.is_file()
            else None
        )
        return {
            "path": str(path) if path is not None else source_path,
            "exists": bool(path is not None and path.is_file()),
            "dirty": bool(
                path is not None
                and path.is_file()
                and indexed_mtime is not None
                and current_mtime is not None
                and indexed_mtime != current_mtime
            ),
            "last_indexed_at": _iso_from_mtime(indexed_mtime),
            "modified_at": _iso_from_mtime(current_mtime),
            "revision": revision,
        }

    def _author_indexed_mtime(self, node, path: Path | None) -> float | None:
        if path is None:
            return None
        shard = getattr(self.catalog, "_shards", {}).get(node.mount)
        source_mtimes = getattr(shard, "_source_mtimes", {}) if shard is not None else {}
        return source_mtimes.get(path)

    def _response_last_modified(self, request: Request) -> float | None:
        path = request.path
        if path == "/index.md" or path == "/index.txt":
            doc_path = "/"
        elif path.endswith("/index.md"):
            doc_path = f"{path[: -len('index.md')].rstrip('/')}/"
        elif path.endswith(".md"):
            doc_path = f"{path[: -len('.md')].rstrip('/')}/"
        elif path.endswith("/index.txt"):
            doc_path = f"{path[: -len('index.txt')].rstrip('/')}/"
        elif "." not in path.rsplit("/", 1)[-1]:
            doc_path = path
        else:
            return None

        try:
            match = self._resolve_page_from_path(doc_path)
        except NotFound:
            return None
        source_path = str(getattr(match.node, "source_path", "") or "")
        mount = next(
            (item for item in self.catalog.mounts if item.id == match.node.mount),
            None,
        )
        source = (mount.content_root / source_path).resolve() if mount and source_path else None
        if source is not None and source.is_file():
            return source.stat().st_mtime
        return self._author_indexed_mtime(match.node, source)

    def _author_validation_status(
        self,
        node,
        *,
        force: bool = False,
        allow_stale: bool = False,
    ) -> dict[str, Any]:
        if allow_stale and not force:
            snapshot, is_stale = self.validation.snapshot_nonblocking(trigger_refresh=True)
            if snapshot is None:
                return {
                    "ok": True,
                    "errors": [],
                    "warnings": [],
                    "error_count": 0,
                    "warning_count": 0,
                    "catalog_generation": -1,
                    "configuration_fingerprint": "",
                    "stale": True,
                    "pending": True,
                }
        else:
            snapshot = self.validation.snapshot(force=force)
            is_stale = False
        source = str(getattr(node, "source_path", "") or "")
        page_errors = _messages_for_source(snapshot.errors, source)
        page_warnings = _messages_for_source(snapshot.warnings, source)
        return {
            "ok": not page_errors,
            "errors": page_errors,
            "warnings": page_warnings,
            "error_count": len(page_errors),
            "warning_count": len(page_warnings),
            "catalog_generation": snapshot.catalog_generation,
            "configuration_fingerprint": snapshot.configuration_fingerprint,
            "stale": is_stale,
            "pending": False,
        }

    def _author_node_from_request(self, request: Request):
        node_id = (request.query.get("node_id") or "").strip()
        if node_id:
            node = self.catalog.get_by_node_id(node_id)
            if node is not None:
                return node
        slug = (request.query.get("slug") or "").strip().strip("/")
        if slug:
            node = self.catalog.get_by_slug(slug)
            if node is not None:
                return node
        raise NotFound("Author page target not found.")

    def _author_node_from_request_or_none(self, request: Request):
        try:
            return self._author_node_from_request(request)
        except NotFound:
            return None

    def _author_studio_context(
        self,
        request: Request,
        *,
        node=None,
        source_text: str | None = None,
        result: Any | None = None,
        create_slug: str | None = None,
        title: str | None = None,
        saved: bool = False,
        review_receipt: Any | None = None,
    ) -> dict[str, Any]:
        fresh = node is None and source_text is None
        selected = self.config.profiles.get(request.query.get("profile") or "") if fresh else None
        if node is not None:
            ctx = self._page_context(node, request=request)
            read_result, current_source = author_read_source(
                node.slug,
                mounts=tuple(self.catalog.mounts),
                subject=self._browser_author_subject(),
                mount_id=node.mount,
                store=self.author_store,
            )
            if result is None and not read_result.ok:
                result = read_result
            source_text = source_text if source_text is not None else (current_source or "")
            slug = node.slug
            page_title = node.title
            source_info = self._author_source_info(node)
            # Studio opens destinations separately. Reader boosts would replace the editor.
            preview_html = trusted_renderer_fragment(self.body_html(node))
            visibility = visibility_state(getattr(node, "meta", {}) or {})
            source_path = source_info["path"]
            mode = "edit"
        else:
            slug = (create_slug or (request.query.get("slug") or "")).strip().strip("/")
            page_title = title or _title_from_slug(slug)
            source_text = (
                source_text
                if source_text is not None
                else _compose_draft_source(slug, page_title, profile=selected)
            )
            ctx = {
                **self._site_context(),
                **self._locale_template_context(request=request),
                **self._theme_effects_context(),
                **channel_context(self.catalog.channels, self.catalog.active_channel),
                "node": None,
                "page_count": len(self.catalog.doc_nodes()),
                "search_query": "",
                "app_surface": "author-studio",
                "app_page_cls": "chirp-theme-author-studio",
                "chirp_docs_surface": "author-studio",
            }
            source_path = ""
            preview_html = ""
            visibility = "draft"
            mode = "create"

        diagnostics = []
        data = None
        if result is not None:
            data = result.to_dict() if hasattr(result, "to_dict") else result
            diagnostics = list(data.get("diagnostics") or []) if isinstance(data, dict) else []
        public_review_path = self.author_review.public_path if self.author_review else ""
        review_available = (
            self.author_review is not None
            and node is not None
            and self.catalog.can_access_node(
                node,
                self._browser_author_subject(),
                permission=author_permission_for("submit_review"),
            )
        )
        if public_review_path:
            review_available = bool(
                review_available
                and source_path
                and Path(source_path).resolve() == self.repo_root.resolve() / public_review_path
            )
        review_payload = review_receipt.to_dict() if review_receipt is not None else None
        if isinstance(review_payload, dict):
            review_payload = dict(review_payload)
            review_payload["share_code"] = review_payload.pop("preview_token", "")
        if isinstance(review_payload, dict) and not review_payload.get("ok", True):
            diagnostics.extend(list(review_payload.get("diagnostics") or []))

        ctx.update(
            {
                "app_surface": "author-studio",
                "app_page_cls": "chirp-theme-author-studio",
                "chirp_docs_surface": "author-studio",
                "catalog_title": "Author studio",
                "catalog_subtitle": page_title,
                "author_studio": {
                    "mode": mode,
                    "profile_choices": tuple(self.config.profiles) if fresh else (),
                    "guidance": studio_guidance(self.config.profiles, source_text or ""),
                    "slug": slug,
                    "title": page_title,
                    "source_text": source_text or "",
                    "source_revision": read_result.source_revision if node is not None else None,
                    "preview_revision": self.catalog._author_update(slug)[0] if node else "",
                    "source_path": source_path,
                    "source_regions": _source_heading_regions(source_text or ""),
                    "sections": studio_sections(node, source_text)
                    if node and source_text == current_source
                    else [],
                    "file_label": node.source_path if node else f"{slug}.md",
                    "has_ast": bool(getattr(node, "ast_json", None)) if node is not None else False,
                    "source_provenance": "patitas-ast"
                    if getattr(node, "ast_json", None)
                    else "source-lines",
                    "preview_html": preview_html,
                    "visibility": visibility,
                    "save_url": "/docs/_author/studio/save",
                    "review": {
                        "available": review_available,
                        "can_inspect": node is not None
                        and self._studio_editable(node, self._browser_author_subject())
                        and self.catalog.can_access_node(
                            node,
                            self._browser_author_subject(),
                            permission=author_permission_for("inspect_publication_impact"),
                        ),
                        "public_source": bool(public_review_path),
                        "missing_navigation": bool(
                            review_available
                            and self.author_review
                            and self.author_review.supports_status
                            and not self.config.catalog.append_unlisted
                            and node is not None
                            and is_public_node(node)
                            and not _navigation_includes(self.catalog.nav_tree(), node.url)
                        ),
                        "submit_url": "/docs/_author/studio/review",
                        "supports_status": bool(
                            self.author_review and self.author_review.supports_status
                        ),
                        "repository": (
                            self.author_review.target.repository
                            if self.author_review is not None
                            else ""
                        ),
                        "base_ref": (
                            self.author_review.target.base_ref
                            if self.author_review is not None
                            else ""
                        ),
                        "receipt": review_payload,
                    },
                    "page_url": getattr(node, "url", "") if node is not None else "",
                    "saved": saved,
                    "ok": not diagnostics,
                    "diagnostics": diagnostics,
                    "result": data,
                },
            }
        )
        return ctx

    def _reindex_author_result(self, result: AuthorOperationResult) -> None:
        if result.ok and result.changed_files:
            self.catalog.apply_source_changes(result.changed_files)

    def _theme_effects_context(self) -> dict[str, str]:
        return self.render_context.theme_effects_context()

    def _site_context(self) -> dict[str, Any]:
        return self.render_context.site_context()

    def _page_context(
        self,
        node,
        *,
        query: str = "",
        request: Request | None = None,
        locale_match: LocalizedNodeMatch | None = None,
    ) -> dict[str, Any]:
        active_lang = (
            locale_match.requested_lang
            if locale_match is not None
            else self._request_language(request, node=node)
        )
        if self.config.i18n.enabled:
            set_locale(active_lang)
        author_chrome = None
        subject = self._browser_page_subject()
        if self._is_author_mode() and self.catalog.can_access_node(
            node,
            subject,
            permission=AccessPermission.AUTHOR,
        ):
            author_chrome = self._author_page_chrome(node, allow_stale_validation=True)
        return {
            **self.render_context.page_context(
                node,
                query=query,
                request=request,
                locale_match=locale_match,
                author_chrome=author_chrome,
                subject=subject,
            ),
            **self._preview_template_context(),
        }

    @staticmethod
    def _view_chrome_context(view_name: str, node, ctx: dict[str, Any]) -> dict[str, Any]:
        return RenderContextService.view_chrome_context(view_name, node, ctx)

    def _search_edition(self, channel: str | None) -> str:
        """Only materialize known editions. The requested channel still filters the results."""
        if channel and any(self.catalog.has_edition(m.id, channel) for m in self.catalog.mounts):
            return channel
        return self.catalog.active_channel

    def _search_hits(
        self,
        query: str,
        *,
        limit: int = 12,
        section: str | None = None,
        mount: str | None = None,
        tag: str | None = None,
        channel: str | None = None,
        lang: str | None = None,
        global_search: bool = False,
        subject: AccessSubject | None = None,
        include_private: bool = False,
    ):
        effective_lang = lang or self.config.i18n.default_language
        return hybrid_search_hits(
            self.catalog,
            self.embedding_index,
            query,
            limit=limit,
            section=section,
            mount=mount,
            tag=tag,
            channel=channel,
            lang=effective_lang if self.config.i18n.enabled else None,
            global_search=global_search,
            subject=subject,
            include_private=include_private,
        ).hits

    def _search_context(
        self,
        request: Request,
        query: str,
        *,
        section: str | None = None,
        mount: str | None = None,
        tag: str | None = None,
        channel: str | None = None,
        lang: str | None = None,
        global_search: bool = False,
        limit: int = 24,
        partial: bool = False,
        scoped: ScopedResult | None = None,
    ) -> dict[str, Any]:
        section_value = section or ""
        mount_value = mount or ""
        tag_value = tag or ""
        channel_value = channel or self.catalog.active_channel or "latest"
        page_lang = lang or self._request_language(request)
        workspace = build_search_workspace_context(
            self.catalog,
            self.embedding_index,
            query=query,
            scoped=scoped,
            section=section_value,
            mount=mount_value,
            tag=tag_value,
            channel=channel_value,
            lang=page_lang if self.config.i18n.enabled else "",
            global_search=global_search,
            limit=limit,
            include_shell_extras=not partial,
            # include_private requests the signed subject, never a catalog-wide bypass.
            subject=self._output_access_subject(request),
        )
        if query:
            hits = workspace.get("hits")
            self.retrieval_feedback.record_query(
                query,
                tenant=self.config.identity.tenant,
                surface="browser",
                result_count=len(hits) if isinstance(hits, (list, tuple)) else 0,
                metadata={
                    "workspace": self.config.identity.workspace,
                    "site": self.config.identity.site,
                    "public": not self._include_private_output(request),
                    "section": section_value or None,
                    "mount": mount_value or None,
                    "tag": tag_value or None,
                    "edition": channel_value,
                    "lang": page_lang,
                    "global": global_search,
                    **({"scope": scoped.scope} if scoped else {}),
                },
            )
        layout = {
            "empty_page": self.render_context.system_page("empty"),
            "catalog_surface": "search",
            "catalog_with_toc": True,
            "catalog_layout_extra": "chirp-theme-search-layout",
            "catalog_title": "",
            "catalog_subtitle": "",
            "chirp_docs_surface": "catalog",
            "app_surface": "search",
            "app_page_cls": "",
            "breadcrumb_items": [{"label": "Search", "href": "/search"}],
        }
        if partial:
            return {
                **workspace,
                **layout,
                **channel_context(self.catalog.channels, self.catalog.active_channel),
                **self._locale_template_context(request=request),
            }
        shell = self._shell_context(query=query, request=request)
        if self.theme.presentation.layout.id != "vanilla":
            shell["nav_items"] = self.catalog._local_docs_section_nav(
                active_url="/search", lang=page_lang
            )
        context = {
            **shell,
            **workspace,
            **layout,
            "catalog_rail_items": self.catalog._local_catalog_rail_items(
                active_url="/search",
                lang=page_lang,
            ),
        }
        self._scope_author_navigation(context)
        return context

    def _shell_context(self, *, query: str = "", request: Request | None = None) -> dict[str, Any]:
        active_lang = self._request_language(request)
        if self.config.i18n.enabled:
            set_locale(active_lang)
        return {
            **self.render_context.shell_context(
                query=query,
                request=request,
                local_only=True,
            ),
            **self._preview_template_context(),
        }

    def _preview_template_context(self) -> dict[str, object]:
        preview = self.preview_environment
        return {"pr_preview": preview.template_context if preview is not None else None}

    def _is_author_reload(self, request: Request) -> bool:
        return self.serve.auto_reload and bool(request.headers.get("HX-Docs-Author-Reload"))

    def _author_invalidation_payload(
        self, slug: str | None = None, *, replay_for: AccessSubject | None = None
    ) -> dict[str, Any]:
        """Recheck the latest catalog snapshot on every poll and long-lived SSE event."""
        self._ensure_catalog()
        snap = self.catalog.snapshot()
        normalized = slug.strip("/") if slug else ""
        if normalized and replay_for is not None:
            node = snap.get_by_slug(normalized)
            if node is None or not self.catalog.can_access_node(node, replay_for):
                # Revisit the page without distinguishing withdrawal from absence.
                return {
                    "event": _AUTHOR_SSE_EVENT,
                    "generation": "unavailable",
                    "stale": [],
                    "current": {
                        "slug": normalized,
                        "dirty": True,
                        "reload": True,
                        "hints": [],
                        "target_hints": [],
                        "dirty_paths": [],
                    },
                }
            if self.serve.mode == ServeMode.AUTHOR:
                self.catalog._prioritize_preview(node)
        return self._read_author_invalidation(normalized, replay=replay_for is not None)

    def _read_author_invalidation(self, normalized: str, *, replay: bool = False) -> dict[str, Any]:
        entries = self.catalog.author_stale_entries(normalized or None)
        stale: list[dict[str, Any]] = []
        for entry in entries:
            entry_slug = str(entry.get("slug") or "")
            node = self.catalog.get_by_slug(entry_slug, mount=str(entry.get("mount") or "") or None)
            source_path = node.source_path if node is not None else ""
            stale.append(
                {
                    "slug": entry_slug,
                    "mount": str(entry.get("mount") or ""),
                    "hints": list(entry.get("hints") or ()),
                    "dirty_paths": [source_path] if source_path else [],
                }
            )

        current = None
        revision = ""
        if normalized:
            revision, saved_hints = self.catalog._author_update(normalized)
            hints = self.catalog.invalidation_hints(normalized)
            if replay and saved_hints:
                hints = saved_hints
            if hints:
                node = self.catalog.get_by_slug(normalized)
                source_path = node.source_path if node is not None else ""
                current = {
                    "slug": normalized,
                    "hints": list(hints),
                    "target_hints": list(hints),
                    "dirty_paths": [source_path] if source_path else [],
                    "dirty": True,
                    "reload": not is_partial_reload(hints),
                }
        generation_seed = json.dumps(
            {"current": current, "stale": stale},
            sort_keys=True,
            separators=(",", ":"),
        )
        generation = revision or hashlib.sha256(generation_seed.encode("utf-8")).hexdigest()[:16]
        return {
            "event": _AUTHOR_SSE_EVENT,
            "generation": generation,
            "stale": stale,
            "current": current,
        }

    def _render_author_reload(self, view_name: str, request: Request, **context: Any):
        node = context.get("node")
        if node is None:
            return Response("", status=204)
        if request.headers.get("X-Fura-Author-Revision"):
            # A revision-aware browser needs one complete root, including the
            # fresh form and nested TOC. Never consume another tab's update.
            return Template(view_name, **context)
        hints = self.catalog.invalidation_hints(node.slug)
        if not hints:
            return Response("", status=204)

        hint_set = set(hints)
        oob_fragments: list[Any] = []

        if "head-meta" in hint_set:
            oob_fragments.append(
                Fragment("partials/head_meta_oob.html", "head_meta_oob", **context),
            )
        if "toc-panel" in hint_set:
            oob_fragments.append(
                Fragment("partials/toc_panel_oob.html", "toc_panel_oob", **context),
            )
        if "docs-sidebar" in hint_set:
            oob_fragments.append(
                Fragment("partials/docs_sidebar_oob.html", "docs_sidebar_oob", **context),
            )

        if "page-root" in hint_set or not is_partial_reload(hints):
            main: Any = Page.mounted(view_name, **context)
        elif oob_fragments:
            main = oob_fragments.pop(0)
        else:
            main = Page.mounted(view_name, **context)

        self.catalog.clear_invalidation_hints(node.slug)
        if oob_fragments:
            return OOB(main, *oob_fragments)
        return main

    def _scope_author_navigation(
        self, context: dict[str, Any], *, subject: AccessSubject | None = None
    ) -> None:
        """Project shared navigation for this browser without mutating the cached tree."""
        if not self._is_author_mode():
            return
        subject = subject or self._browser_page_subject()
        shards = self.catalog._local_active_shards()
        decisions: dict[str, bool] = {}

        def readable(href: str) -> bool:
            if not href.startswith("/"):
                return True
            if href not in decisions:
                # Navigation also contains synthetic routes such as search. Never
                # fetch a remote shard to render the local shell or a 404.
                decisions[href] = all(
                    self.catalog.can_access_node(node, subject, permission=AccessPermission.READ)
                    for shard in shards.values()
                    if (node := shard.get(href)) is not None
                )
            return decisions[href]

        def visible(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
            result = []
            for item in items:
                if not readable(item.get("href") or ""):
                    continue
                if item.get("children"):
                    item = {**item, "children": visible(item["children"])}
                result.append(item)
            return result

        for key in ("nav_items", "catalog_rail_items", "breadcrumb_items", "section_children"):
            if context.get(key):
                context[key] = visible(context[key])
        for key in ("prev_page", "next_page"):
            if (page := context.get(key)) is not None and not readable(page.url):
                context[key] = None
        if site_nav := context.get("site_nav"):
            docs = site_nav.documentation
            links = tuple(link for link in docs.links if readable(link.href))
            context["site_nav"] = replace(site_nav, documentation=replace(docs, links=links))

    def _render_view(self, view_name: str, request: Request, **context: Any):
        self._scope_author_navigation(context)
        node = context.get("node")
        if node is not None and self._is_author_reload(request):
            return self._render_author_reload(view_name, request, **context)

        # hx-select needs the full document, including its title and shell regions.
        if request.htmx_request_type == "full":
            return Template(view_name, **context), 200, {"Vary": "HX-Request, HX-Request-Type"}

        main = Page.mounted(view_name, **context)
        if request.is_htmx and request.is_boosted and not request.is_history_restore:
            return OOB(
                main,
                Fragment(
                    "partials/head_meta_oob.html",
                    "head_meta_oob",
                    **context,
                ),
            )
        return main

    def _render_node(
        self,
        node,
        request: Request,
        *,
        locale_match: LocalizedNodeMatch | None = None,
    ) -> Any:
        ctx = self._page_context(node, request=request, locale_match=locale_match)
        view_name = ctx["active_view"]
        return self._render_view(view_name, request, **ctx)

    def _render_error(self, request: Request, exc: Exception | None, *, status: int):
        ctx = build_error_context(self, request, status=status, exc=exc)
        # Session middleware may have unwound before the error handler runs.
        self._scope_author_navigation(ctx, subject=AccessSubject.anonymous())
        main = Page.mounted("error.html", **ctx)
        if request.is_htmx and request.is_boosted and not request.is_history_restore:
            return OOB(
                main,
                Fragment("partials/error_meta_oob.html", "error_meta_oob", **ctx),
            )
        return main, status

    def _develop_export_sample(self, export: DevelopExport, *, limit: int = 12_000) -> str:
        self._ensure_catalog()
        if export.id == "catalog":
            body = json.dumps(catalog_graph(self.catalog), indent=2)
        elif export.id == "llms":
            body = llms_index_txt(
                self.catalog,
                site_name=self.config.site.name,
                site_description=self.config.site.description,
            )
        elif export.id == "llms-full":
            body = llms_full_txt(self.catalog, site_name=self.config.site.name)
        elif export.id == "search":
            body = json.dumps(search_json(self.catalog), indent=2)
        elif export.id == "tools":
            body = json.dumps(
                tools_manifest(self.catalog, site_name=self.config.site.name),
                indent=2,
            )
        elif export.id == "api-operations":
            body = json.dumps(api_operations_json(self.catalog), indent=2)
        elif export.id == "meta":
            body = json.dumps(meta_json(self.catalog), indent=2)
        elif export.id == "surface":
            body = json.dumps(surface_json(self.config, self.catalog), indent=2)
        elif export.id == "channels":
            body = json.dumps(
                channel_manifest(
                    self.catalog,
                    config=self.config,
                ),
                indent=2,
            )
        elif export.id == "deployment-profiles":
            body = json.dumps(
                deployment_profiles_manifest(include_develop=self.config.extras.develop), indent=2
            )
        else:
            body = ""
        if len(body) > limit:
            return (
                body[:limit] + "\n\n… (truncated preview — download raw export for full payload)\n"
            )
        return body

    def _register_routes(self, app: App) -> None:
        from furatena.catalog.route_registrars import (
            register_author_routes,
            register_catalog_routes,
            register_error_routes,
            register_media_routes,
            register_public_routes,
            register_search_routes,
        )

        register_public_routes(self, app)
        self._register_edition_routes(app)
        self._register_mount_routes(app)
        register_author_routes(self, app)
        register_search_routes(self, app)
        register_catalog_routes(self, app)
        register_media_routes(self, app)
        self._register_localized_routes(app)
        register_error_routes(self, app)

    def _register_localized_routes(self, app: App) -> None:
        """Register localized page and agent sidecar routes for non-default locales."""
        i18n = self.config.i18n
        if not i18n.enabled:
            return

        from furatena.catalog.export import (
            catalog_graph,
            compact_json,
            search_json,
        )
        from furatena.catalog.export import (
            llms_txt as llms_index_txt,
        )

        for lang_code in sorted(i18n.language_codes()):
            if lang_code == i18n.default_language:
                continue
            prefix = f"/{lang_code}"

            @app.route(f"{prefix}/catalog.json", referenced=True)
            def localized_catalog_json(request: Request, lang=lang_code):
                self._ensure_catalog()
                body = compact_json(
                    catalog_graph(
                        self.catalog,
                        subject=self._output_access_subject(request),
                        lang=lang,
                    ),
                )
                return Response(body, content_type="application/json; charset=utf-8")

            @app.route(f"{prefix}/search.json", referenced=True)
            def localized_search_json(request: Request, lang=lang_code):
                self._ensure_catalog()
                body = search_json(
                    self.catalog,
                    base_url=self._site_base(request),
                    subject=self._output_access_subject(request),
                    lang=lang,
                )
                return Response(
                    compact_json(body),
                    content_type="application/json; charset=utf-8",
                )

            @app.route(f"{prefix}/llms.txt", referenced=True)
            def localized_llms_txt(request: Request, lang=lang_code):
                self._ensure_catalog()
                body = llms_index_txt(
                    self.catalog,
                    site_name=self.config.site.name,
                    site_description=self.config.site.description,
                    subject=self._output_access_subject(request),
                    lang=lang,
                )
                return Response(body, content_type="text/plain; charset=utf-8")

            @app.route(f"{prefix}.md", referenced=True)
            def localized_home_md(request: Request, lang=lang_code):
                self._ensure_catalog()
                match = self.locale_service.resolve_page(
                    self.catalog,
                    f"/{lang}/",
                    requested_lang=lang,
                )
                node = (
                    match.node
                    if match is not None
                    else self.catalog.get_by_slug(lang, mount=self.catalog.default_mount.id)
                )
                if node is None and i18n.fallback_to_default:
                    node = self.catalog.get_path("/")
                if node is None:
                    raise NotFound(
                        f"Home page not found for locale: {lang}. Check that the locale has a translated home page."
                    )
                return self._markdown_node_response(node)

            @app.route(f"{prefix}/", referenced=True)
            def localized_home(request: Request, lang=lang_code):
                self._ensure_catalog()
                match = self.locale_service.resolve_page(
                    self.catalog,
                    f"/{lang}/",
                    requested_lang=lang,
                )
                if match is None:
                    node = self.catalog.get_by_slug(lang, mount=self.catalog.default_mount.id)
                    if node is None and i18n.fallback_to_default:
                        node = self.catalog.get_path("/")
                    if node is None:
                        raise NotFound(
                            f"Home page not found for locale: {lang}. Check that the locale has a translated home page."
                        )
                    return self._render_node(node, request)
                return self._render_negotiated_node(match.node, request, locale_match=match)

            @app.route(f"{prefix}/{{slug:path}}", referenced=True)
            def localized_page(request: Request, slug: str = "", lang=lang_code):
                slug = slug.strip("/")
                if not slug:
                    return localized_home(request, lang=lang)
                if slug == "index.md":
                    return localized_home_md(request, lang=lang)
                return self._render_catalog_page(request, requested_lang=lang)

    def _register_contract_refs(self, app: App) -> None:
        directive_templates = (
            "accordion",
            "callout",
            "card_grid",
            "card_link",
            "card_static",
            "child_cards",
            "code_block",
            "figure",
            "glossary",
            "gist",
            "literalinclude",
            "related",
            "step",
            "steps",
            "table",
            "tabs",
            "version_callout",
            "youtube",
        )
        for name in directive_templates:
            app.declare_template(f"directives/{name}.html")

        dynamic_templates = {
            *self.config.views.values(),
            *self.config.overrides.values(),
        }
        dynamic_templates.update(
            {
                "error.html",
                "layout.html",
                "partials/author_sse.html",
                "partials/error_meta_oob.html",
                # Public includes used by custom views and the fallback search page.
                # A site's active layout can replace that entire page.
                "partials/reader_tools.html",
                "partials/search_form.html",
                "partials/search_page_results.html",
            }
        )
        for template in sorted(dynamic_templates):
            app.declare_template(template)

    @classmethod
    def from_paths(
        cls,
        docs_yaml: Path,
        *,
        repo_root: Path,
        autodoc_config: Path | None = None,
        autodoc: bool | None = None,
        serve: ServeConfig | None = None,
        frozen_dir: Path | None = None,
        lazy_html: bool = False,
        workers: int | None = None,
        author_subject: AccessSubject | None = None,
        author_store: AuthorMutationStore | None = None,
        author_truth_provider: AuthorTruthProvider | None = None,
        retrieval_feedback: RetrievalFeedbackCollector | None = None,
        observability: OperationalEventEmitter | None = None,
        remote_shards: RemoteShardMountRegistry | None = None,
        preview_grant_runtime: PreviewGrantRuntime | None = None,
        _hosted_preview: tuple[PreviewEnvironment, PreviewAccessCredentials] | None = None,
        studio_review: AuthorReviewService | None | object = _AUTHOR_REVIEW_UNSET,
    ) -> DocsApp:
        config = load_docs_config(docs_yaml)
        if autodoc is None:
            autodoc = os.environ.get("FURA_AUTODOC", "1") != "0"
        return cls(
            config,
            repo_root=repo_root,
            autodoc_config=autodoc_config,
            autodoc=autodoc,
            serve=serve,
            frozen_dir=frozen_dir,
            lazy_html=lazy_html,
            workers=workers,
            author_subject=author_subject,
            author_store=author_store,
            author_truth_provider=author_truth_provider,
            retrieval_feedback=retrieval_feedback,
            observability=observability,
            remote_shards=remote_shards,
            preview_grant_runtime=preview_grant_runtime,
            _hosted_preview=_hosted_preview,
            studio_review=studio_review,
        )

    def refresh_remote_shards(self) -> RemoteRefreshReport:
        """Refresh and atomically publish all configured remote shard mounts."""
        return self.catalog.refresh_remote_shards()

    def create_app(self) -> App:
        return self.app

    def run_serve(self, *, host: str | None = None, port: int | None = None) -> None:
        """Start the dev or preview server with Furatena reload wiring."""
        configure_pounce_display_defaults()
        resolved_host = host or self.app.config.host
        resolved_port = port or self.app.config.port
        runtime_state = self.roots.state if self.roots.managed else None
        pid_path = dev_server_pid_path(self.repo_root, state_root=runtime_state)
        stop_dev_server(
            self.repo_root,
            host=resolved_host,
            port=resolved_port,
            state_root=runtime_state,
        )
        write_dev_server_record(
            pid_path,
            pid=os.getpid(),
            host=resolved_host,
            port=resolved_port,
        )
        try:
            with pounce_tcp_compatibility():
                if self.serve.mode == ServeMode.PREVIEW or not self.serve.auto_reload:
                    self.app.run(host=host, port=port)
                    return
                run_docs_dev_server(self, host=host, port=port)
        finally:
            clear_dev_server_record(pid_path)


def _json_response(payload: dict[str, Any], *, status: int = 200) -> Response:
    return Response(
        json.dumps(_jsonable(payload), sort_keys=True),
        status=status,
        content_type="application/json; charset=utf-8",
    )


def _form_bool(form: Any, key: str, *, default: bool = False) -> bool:
    value = form.get(key)
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _author_authorization_denied(result: Any) -> bool:
    return any(
        getattr(diagnostic, "rule_id", "") == "fura.author.authorization"
        for diagnostic in getattr(result, "diagnostics", ())
    )


def _author_conflict(result: Any) -> bool:
    return any(
        getattr(diagnostic, "rule_id", "") == "fura.author.conflict"
        for diagnostic in getattr(result, "diagnostics", ())
    )


def _jsonable(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_jsonable(item) for item in value]
    return value


def _title_from_slug(slug: str) -> str:
    leaf = (slug.strip("/").rsplit("/", 1)[-1] or "Untitled").strip()
    return leaf.replace("-", " ").replace("_", " ").title()


def _compose_draft_source(
    slug: str, title: str | None = None, *, profile: ContentProfile | None = None
) -> str:
    page_title = title or _title_from_slug(slug)
    meta = {
        "title": page_title,
        **({"profile": profile.name} if profile else {}),
        "draft": True,
        "visibility": "draft",
        "updated_at": datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
    }
    front = yaml.safe_dump(meta, sort_keys=False, allow_unicode=True).strip()
    return f"---\n{front}\n---\n\n# {page_title}\n" + (profile.outline() if profile else "")


def _draft_source_text(source_text: str, *, slug: str, title: str | None = None) -> str:
    try:
        from furatena.catalog.sources.parse import parse_source_text

        meta, body = parse_source_text(source_text, content_format="patitas-markdown")
    except Exception:
        return source_text
    meta = dict(meta)
    meta.setdefault("title", title or _title_from_slug(slug))
    meta["draft"] = True
    meta["visibility"] = "draft"
    meta.setdefault(
        "updated_at",
        datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
    )
    front = yaml.safe_dump(meta, sort_keys=False, allow_unicode=True).strip()
    return f"---\n{front}\n---\n\n{body.lstrip()}"


def _navigation_includes(items: list[dict[str, Any]], url: str) -> bool:
    return any(
        item.get("href") == url or _navigation_includes(item.get("children") or [], url)
        for item in items
    )


def _source_heading_regions(source_text: str) -> list[dict[str, object]]:
    regions: list[dict[str, object]] = []
    for line_number, line in enumerate(source_text.splitlines(), start=1):
        match = re.match(r"^(#{1,6})\s+(.+?)\s*$", line)
        if not match:
            continue
        heading = match.group(2).strip()
        anchor = re.sub(r"[^a-z0-9 -]", "", heading.lower()).replace(" ", "-")
        regions.append(
            {
                "line": line_number,
                "depth": len(match.group(1)),
                "heading": heading,
                "anchor": anchor,
            }
        )
    return regions


def _messages_for_source(messages: list[str], source_path: str) -> list[str]:
    if not source_path:
        return []
    return [message for message in messages if message.startswith(f"{source_path}:")]


def _author_dashboard_diagnostic(
    message: str,
    severity: str,
    source_to_node: dict[str, Any],
    source_to_mount: dict[str, str],
) -> dict[str, Any]:
    source_path = "<catalog>"
    line = None
    detail = message
    match = re.match(r"^(?P<source>[^:]+)(?::(?P<line>\d+))?:\s*(?P<detail>.*)$", message)
    if match is not None:
        source_path = match.group("source")
        detail = match.group("detail") or message
        if match.group("line"):
            line = int(match.group("line"))
    node = source_to_node.get(source_path)
    mount = source_to_mount.get(source_path) or getattr(node, "mount", "") or "<catalog>"
    payload: dict[str, Any] = {
        "severity": severity,
        "source_path": source_path,
        "line": line,
        "message": detail,
        "raw_message": message,
        "mount": mount,
    }
    if node is not None:
        payload.update(
            {
                "title": node.title,
                "slug": node.slug,
                "url": node.url,
                "studio_url": f"/docs/_author/studio?slug={node.slug}",
            }
        )
    return payload


def _iso_from_mtime(mtime: float | None) -> str | None:
    if mtime is None:
        return None
    return (
        datetime.fromtimestamp(mtime, UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    )


def _query_bool(request: Request, name: str, *, default: bool) -> bool:
    raw = request.query.get(name)
    if raw is None:
        return default
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}
