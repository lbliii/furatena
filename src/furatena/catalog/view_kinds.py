"""Built-in view kinds and surface metadata for Furatena."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

__all__ = ["VIEW_KINDS", "ViewKindSpec"]

Surface = Literal["app", "catalog"]


@dataclass(frozen=True, slots=True)
class ViewKindSpec:
    """Author-facing page kind (front matter ``layout`` / ``kind``).

    A **view kind** selects which view template renders a catalog node.
    It is not the template itself — see ``ViewRegistry.resolve``.
    """

    kind: str
    template_key: str
    default_template: str
    surface: Surface = "catalog"
    compose: bool = False
    description: str = ""
    required_context: frozenset[str] = frozenset()
    required_blocks: frozenset[str] = frozenset({"page_root"})
    optional_context: frozenset[str] = frozenset()


_CATALOG_CONTEXT = frozenset(
    {
        "node",
        "nav_items",
        "breadcrumb_items",
        "breadcrumbs",
        "chirp_docs_surface",
        "active_view",
        "catalog_rail_items",
        "catalog_surface",
        "catalog_with_toc",
        "catalog_layout_extra",
        "catalog_title",
        "catalog_subtitle",
        "child_page_count",
        "section_children",
        "prev_page",
        "next_page",
        "backlinks",
        "backlinks_view",
        "search_query",
        "page_count",
        "canonical_url",
        "og_image_url",
        "og_type",
        "social_tags",
        "page_description",
        "page_title",
        "json_ld",
        "llm_txt_url",
        "relative_page_actions",
    }
)

_APP_CONTEXT = frozenset({"nav_items", "chirp_docs_surface", "active_view"})
_APP_CHROME = frozenset(
    {
        "minimal_home",
        "app_surface",
        "app_page_cls",
        "node",
        "mounts",
        "page_count",
        "search_query",
        "breadcrumb_items",
    }
)

_SHELL_OPTIONAL = frozenset(
    {
        "error_title",
        "html_lang",
        "i18n_enabled",
        "pr_preview",
        "pr_preview.head_sha",
        "pr_preview.pull_request_number",
        "pr_preview.review_url",
        "pr_preview.short_sha",
        "route_link_attrs",
        "rendering_head",
        "rendering_head.id",
        "resolved_theme",
        "resolved_theme.theme_id",
        "resolved_theme.theme_use",
        "shell_outlet_attrs",
        "shell_runtime_script",
        "site_name",
        "t",
        "toast_container",
    }
)

_CATALOG_OPTIONAL = frozenset(
    {
        "catalog_title_anchor",
        "catalog_body",
        "csp_nonce",
        "csrf_token",
        "docs_stylesheets",
        "docs_branding_files",
        "author_chrome",
        "author_chrome.actions.studio",
        "author_chrome.visibility",
        "llms_url",
        "reference_layout",
        "playground_parts",
        "playground_url",
        "node.edition",
        "node.toc",
        "node.description",
        "node.slug",
        "node.title",
        "node.body_md",
        "page_subtitle",
        "page_title",
        "hits",
        "search_section",
        "search_sections",
        "search_facet_links",
        "search_scope_rail",
        "search_spotlight",
        "search_global",
        "search_hit_groups",
        "search_global_expand_url",
        "search_global_expand_nav_attrs",
        "search_reset_nav_attrs",
        "search_popular_links",
        "search_aside_links",
        "search_discovery_sections",
        "search_result_section_links",
        "search_oob",
        "search_partial_attrs",
        "search_hit_url",
        "search_hit_heading",
    }
    | _SHELL_OPTIONAL
)

_APP_OPTIONAL = (
    _APP_CHROME
    | _SHELL_OPTIONAL
    | frozenset(
        {
            "develop_exports",
            "extras_develop",
            "home_body_has_title",
            "home",
            "landing",
            "home.aria_label",
            "home.cta_primary.href",
            "home.cta_primary.label",
            "home.cta_secondary.href",
            "home.cta_secondary.label",
            "home.hero_points",
            "home.visual",
            "node.body_md",
            "node.description",
            "node.slug",
            "node.title",
            "shell_mega_item",
            "site_home",
            "site_nav.documentation.links",
            "site_mark",
            "site_tagline",
            "step_index",
            "visual",
            "visual.aria_label",
            "visual.proof_tags",
        }
    )
)

VIEW_KINDS: tuple[ViewKindSpec, ...] = (
    ViewKindSpec(
        "doc",
        "doc",
        "views/doc.html",
        "catalog",
        False,
        "Single documentation page — icon rail, section nav, hero, article, optional TOC.",
        required_context=_CATALOG_CONTEXT,
        optional_context=_CATALOG_OPTIONAL,
    ),
    ViewKindSpec(
        "doc_list",
        "doc_list",
        "views/doc_list.html",
        "catalog",
        False,
        "Section index — same chrome as doc, with child-page cards.",
        required_context=_CATALOG_CONTEXT,
        optional_context=_CATALOG_OPTIONAL,
    ),
    ViewKindSpec(
        "collection",
        "collection",
        "views/collection.html",
        "catalog",
        True,
        "Multi-node read-through — stitches member pages from ``compose.collection`` data.",
        required_context=_CATALOG_CONTEXT
        | frozenset({"collection_sections", "toc_items", "toc_panel_title"}),
        optional_context=_CATALOG_OPTIONAL | frozenset({"collection", "collection_error"}),
    ),
    ViewKindSpec(
        "changelog",
        "changelog",
        "views/changelog.html",
        "catalog",
        False,
        "Release notes — doc chrome with changelog-specific body treatment.",
        required_context=_CATALOG_CONTEXT,
        optional_context=_CATALOG_OPTIONAL,
    ),
    ViewKindSpec(
        "api_reference",
        "api_reference",
        "views/api_reference.html",
        "catalog",
        False,
        "API reference page — OpenAPI operation index/detail layout with request, response, auth, and related-doc affordances.",
        required_context=_CATALOG_CONTEXT,
        optional_context=_CATALOG_OPTIONAL
        | frozenset(
            {
                "node.node_id",
                "playground_url",
                "api_operations",
                "api_neighbors",
                "api_previews",
                "api_index_href",
                "node.meta.api_operation",
                "node.meta.api_operation.operation_id",
                "node.meta.api_operation.method",
                "node.meta.api_operation.path",
                "node.meta.api_operation.summary",
                "node.meta.api_operation.tags",
                "node.meta.api_operation.schemas",
                "node.meta.api_operation.request_bodies",
                "node.meta.api_operation.responses",
                "node.meta.api_operation.response_fields",
                "node.meta.api_operation.examples",
                "node.meta.api_operation.auth",
                "node.meta.api_operation.environments",
                "node.meta.api_operation.external_docs",
                "node.meta.api_try_it",
                "node.meta.element_type",
                "operation",
                "operation.operation_id",
                "operation.method",
                "operation.path",
                "operation.summary",
                "operation.tags",
                "operation.schemas",
                "operation.request_bodies",
                "operation.responses",
                "operation.examples",
                "operation.auth",
                "operation.environments",
                "operation.external_docs",
                "try_it",
                "try_it.modes",
                "try_it.boundaries.tenant",
                "try_it.boundaries.site",
                "try_it.boundaries.mount",
                "try_it.base_urls",
                "try_it.auth",
                "try_it.static_export.fallback_mode",
                "try_it.static_export.reason",
                "mode.id",
                "mode.available",
                "mode.disabled_reason",
                "mode.request_behavior",
                "base.label",
                "base.url",
                "base.base_url_env",
                "auth.scheme",
                "auth.storage",
                "auth.configured",
            }
        ),
    ),
    ViewKindSpec(
        "page",
        "page",
        "views/page.html",
        "app",
        False,
        "Simple marketing/content page inside the app surface (extends home by default).",
        required_context=_APP_CONTEXT | frozenset({"node"}),
        optional_context=_APP_OPTIONAL
        | frozenset({"node.url", "node.body_md", "home_body_has_title"}),
    ),
    ViewKindSpec(
        "home",
        "home",
        "views/home.html",
        "app",
        False,
        "Site home — app surface with optional site nav; no docs catalog rail.",
        required_context=_APP_CONTEXT | frozenset({"node"}),
        optional_context=_APP_OPTIONAL
        | frozenset({"node.url", "node.body_md", "home_body_has_title"}),
    ),
    ViewKindSpec(
        "portal",
        "portal",
        "views/portal.html",
        "app",
        False,
        "Multi-mount portal hub — app surface listing federated doc mounts.",
        required_context=_APP_CONTEXT | frozenset({"mounts", "page_count"}),
        optional_context=_APP_OPTIONAL | frozenset({"node"}),
    ),
)

VIEW_KIND_BY_NAME: dict[str, ViewKindSpec] = {spec.kind: spec for spec in VIEW_KINDS}

DEFAULT_CATALOG_VIEW_TEMPLATES: frozenset[str] = frozenset(
    spec.default_template for spec in VIEW_KINDS if spec.surface == "catalog"
)

DEFAULT_APP_VIEW_TEMPLATES: frozenset[str] = frozenset(
    spec.default_template for spec in VIEW_KINDS if spec.surface == "app"
)
