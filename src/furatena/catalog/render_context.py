"""App-independent assembly of page, shell, and view rendering contexts."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field, replace
from functools import partial
from html import unescape
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from chirp.i18n import MessageCatalog
from kida.template import Markup

from furatena.catalog.access import AccessPermission, AccessSubject, accessible_nodes
from furatena.catalog.brand import SystemPage
from furatena.catalog.catalog_nav import derive_site_navigation
from furatena.catalog.check import check_catalog
from furatena.catalog.config import default_site_navigation
from furatena.catalog.context import catalog_children
from furatena.catalog.delivery import resolve_delivery_for_node
from furatena.catalog.develop_exports import DEVELOP_EXPORTS
from furatena.catalog.export import markdown_page_alias
from furatena.catalog.home_landing import (
    Landing,
    resolve_home,
    search_available,
    static_nav_externalized,
)
from furatena.catalog.i18n import (
    LocaleResolutionService,
    LocalizedNodeMatch,
    active_language_override,
)
from furatena.catalog.models import has_leading_title, title_is_first_heading
from furatena.catalog.page_assets import (
    detect_node_features,
    frozen_body_html,
    page_optional_assets_markup,
    record_for_features,
)
from furatena.catalog.registry import nav_section_key
from furatena.catalog.search_experience import search_nav_attrs
from furatena.catalog.seo import (
    canonical_url as build_canonical_url,
)
from furatena.catalog.seo import (
    docs_base_url,
    json_ld_article,
    page_metadata,
)
from furatena.catalog.seo_cards import can_share, page_card, tool_card, tool_description
from furatena.catalog.seo_theme import SocialTheme, social_theme
from furatena.catalog.versions import (
    channel_context,
    edition_banner_context,
    version_fallback_context,
)
from furatena.catalog.view_kinds import DEFAULT_CATALOG_VIEW_TEMPLATES
from furatena.catalog.view_models import backlinks_fragment_href, build_backlinks_view

_PLAYGROUND = re.compile(r'<pre><code class="language-api-playground">([^<>]+)</code></pre>')


def _promoted_title(body: str, title: str) -> tuple[str, str] | None:
    """Move only a matching leading title into the surrounding heading."""
    heading = re.match(r'\s*<h1 id="([^"]+)">([^<]*|<code>[^<]*</code>)</h1>', body)
    if heading and unescape(heading[2].removeprefix("<code>").removesuffix("</code>")) == title:
        return unescape(heading[1]), body[heading.end() :]
    return None


def _example_query(query: str, operation: dict[str, Any]) -> dict[str, str] | None:
    """Examples can only fill documented query inputs. They never configure a request."""
    if len(query) > 2048 or re.search(r"%(?![0-9A-Fa-f]{2})", query):
        return None
    try:
        pairs = parse_qsl(
            query, keep_blank_values=True, strict_parsing=True, errors="strict", max_num_fields=32
        )
    except ValueError:
        return None
    defaults = dict(pairs)
    if len(defaults) != len(pairs) or defaults.keys() - set(operation.get("query_names", ())):
        return None
    return defaults


def markdown_page_url(base: str, page_url: str) -> str:
    """Return the canonical extension alias for a content page."""
    alias = markdown_page_alias(page_url)
    return f"{base.rstrip('/')}/{alias.lstrip('/')}"


def _playground_url() -> str:
    from furatena.catalog.playground_policy import public_endpoint

    return public_endpoint(os.environ.get("FURA_PLAYGROUND_URL", ""))


# Approved nav design: a (locale, section) sidebar with <= 40 links may be inline.
NAV_NOJS_INLINE_MAX_LINKS = 40


def _operation_preview(operation: dict[str, Any]) -> str:
    """Only include public summary data. Never serialize the whole operation into the index."""
    preview = {
        key: operation[key]
        for key in ("tags", "auth", "query_names", "responses")
        if operation.get(key)
    }
    if operation.get("request_bodies"):
        preview["body"] = (
            "JSON" if operation.get("request_skeleton") else ", ".join(operation["request_bodies"])
        )
    if fields := operation.get("response_fields"):
        first = fields[0]
        kind = "Array of objects" if first.get("array_item") else "Object"
        if first.get("variant"):
            kind = "Response variants"
        preview["shape"] = f"{first['status']} · {kind}"
        preview["fields"] = [(field["name"], field["type"]) for field in fields[:5]]
        preview["total"] = len(fields)
    return json.dumps(preview, ensure_ascii=False, separators=(",", ":"))


def _api_neighbors(node: Any, operations: list[Any]) -> list[Any]:
    """Include the resource group, bounding very large or untagged specifications."""

    def group(page: Any) -> tuple[str, str]:
        operation = page.meta["api_operation"]
        tags = operation.get("tags") or []
        return operation.get("source_spec", ""), tags[0] if tags else ""

    current = group(node)
    peers = [page for page in operations if group(page) == current]
    position = next((i for i, page in enumerate(peers) if page.node_id == node.node_id), 0)
    limit = 220 if current[1] else 32
    start = max(0, min(position - limit // 2, len(peers) - limit))
    return peers[start : start + limit]


@dataclass(frozen=True, slots=True)
class RenderContextService:
    """Produce render-ready dictionaries without route registration or app startup."""

    config: Any
    catalog: Any
    views: Any
    locale_service: LocaleResolutionService
    theme: Any = None
    validation: Any = None
    signin_enabled: bool = False
    playground_url: str = field(default_factory=_playground_url)

    card_theme: SocialTheme = field(init=False)
    messages: MessageCatalog = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        from furatena.catalog.theme import DocsTheme

        directory = self.config.locales_dir or self.config.root / "locales"
        object.__setattr__(self, "messages", MessageCatalog(directory))
        theme = self.theme or DocsTheme.from_docs_config(self.config)
        object.__setattr__(self, "card_theme", social_theme(self.config, theme))

    def system_page(self, name: str) -> SystemPage | None:
        """Keep authored recovery actions within the public catalog for this site."""
        kit = self.config.brand
        page = kit.system_page(name) if kit else None
        if not page or not page.href:
            return page
        href = page.href.rstrip("/") + "/"
        node = self.catalog.get(href)
        if node is None or not self.catalog.can_access_node(
            node, permission=AccessPermission.EXPORT
        ):
            return replace(page, action="", href="")
        return replace(page, href=self.catalog.scoped_url(node.url))

    def request_language(self, request: Any | None = None, *, node: Any = None) -> str:
        return self.locale_service.request_language(
            path=request.path if request is not None else "",
            node=node,
            override=active_language_override(),
        )

    def locale_context(
        self,
        *,
        request: Any | None = None,
        node: Any = None,
        locale_match: LocalizedNodeMatch | None = None,
    ) -> dict[str, Any]:
        active_lang = (
            locale_match.requested_lang
            if locale_match is not None
            else self.request_language(request, node=node)
        )
        context = self.locale_service.template_context(
            self.catalog,
            path=request.path if request is not None else "",
            node=node,
            locale_match=locale_match,
            override=active_lang,
            base_url=self.site_base(request),
        )

        # Rendering can be deferred until after the request's locale scope exits.
        # Bind to the requested language, including on fallback pages.
        if self.config.i18n.enabled and active_lang in self.config.i18n.language_codes():
            context["t"] = partial(self.messages.translate, active_lang)
        return context

    def site_base(self, request: Any | None = None) -> str:
        host = request.headers.get("host") if request is not None else None
        return docs_base_url(host)

    def site_context(self, lang: str | None = None) -> dict[str, Any]:
        site = self.config.site
        i18n = self.config.i18n
        if not i18n.enabled or lang not in i18n.language_codes():
            lang = None
        home_url = f"/{lang}/" if lang and lang != i18n.default_language else "/"
        site_nav = (
            site.navigation
            if site.navigation_explicit
            else derive_site_navigation(
                self.catalog,
                self.config,
                lang=lang,
                labels=self.messages.load(lang) if lang else None,
            )
        )
        default_nav = (
            site_nav == default_site_navigation(site.name)
            if site.navigation_explicit
            else not site_nav.documentation.links
        )
        return {
            "site": site,
            "site_name": site.name,
            "page_optional_assets": "",
            "site_tagline": site.tagline,
            "site_description": site.description,
            "site_mark": site.mark,
            "site_home": site.home,
            "site_home_url": home_url,
            "minimal_home": False,
            "search_enabled": search_available.get(),
            "landing": None,
            "site_nav": site_nav,
            "default_navigation": default_nav,
            "navigation_explicit": site.navigation_explicit,
            "llms_url": "/llms.txt",
            "develop_exports": DEVELOP_EXPORTS if self.config.extras.develop else (),
            "extras_develop": self.config.extras.develop,
        }

    def theme_effects_context(self) -> dict[str, str]:
        effects = self.config.theme.effects
        return {
            "fura_effects_code": effects.code,
            "fura_effects_cards": effects.cards,
            "fura_effects_hero": effects.hero,
        }

    def homepage(self, node: Any, pages: list[Any]) -> Landing | None:
        """Use the same projection for HTML and its incremental export key."""
        if self.config.site.home.layout is None and "home_layout" not in node.meta:
            return None
        return resolve_home(
            self.config.site,
            node,
            accessible_nodes(self.catalog, pages),
            self.views.home_members(node),
        )

    @staticmethod
    def api_index_path(node: Any) -> str:
        if node.meta.get("api_operation"):
            # Generated operations sit below <index>/<spec>/<operation>/.
            return node.url.rstrip("/").rsplit("/", 2)[0] + "/"
        return node.url.rstrip("/") + "/"

    def api_operations(self, node: Any, pages: list[Any]) -> list[Any]:
        """Restrict an OpenAPI index to readable operations in its own namespace."""
        prefix = self.api_index_path(node)
        return sorted(
            accessible_nodes(
                self.catalog,
                [
                    page
                    for page in pages
                    if page.mount == node.mount
                    and page.edition == node.edition
                    and page.url.startswith(prefix)
                    and page.meta.get("api_operation")
                ],
            ),
            key=lambda page: (page.meta["api_operation"]["path"], page.title),
        )

    def playground_parts(
        self, node: Any, pages: list[Any], *, body: str | None = None
    ) -> list[dict[str, Any]]:
        """Resolve only public generated operations in the guide's own catalog namespace."""
        blocks = _PLAYGROUND.split(body if body is not None else self.catalog.body_html(node))
        if len(blocks) == 1:
            return []
        operations: dict[str, Any] = {}
        for page in accessible_nodes(
            self.catalog,
            [
                page
                for page in pages
                if page.mount == node.mount
                and page.edition == node.edition
                and page.lang == node.lang
                and page.meta.get("source_provider") == "openapi"
                and page.meta.get("source") == "autodoc"
                and page.meta.get("api_operation")
            ],
        ):
            key = page.meta["api_operation"]["operation_id"]
            operations[key] = None if key in operations else page
        parts = []
        for index, text in enumerate(blocks):
            if index % 2 == 0:
                parts.append({"html": text, "endpoint": None})
                continue
            operation_id, _, query = unescape(text).strip().partition("?")
            endpoint = operations.get(operation_id)
            defaults = _example_query(query, endpoint.meta["api_operation"]) if endpoint else None
            if defaults is None:
                parts.append(
                    {
                        "html": "<p>API example unavailable. Check the operation ID and query parameters.</p>",
                        "endpoint": None,
                    }
                )
                continue
            parts.append(
                {"endpoint": endpoint, "query": defaults, "panel_id": f"api-embed-{index // 2 + 1}"}
            )
        return parts

    def _section_children(
        self, node: Any, view_name: str, child_count: int
    ) -> list[dict[str, str]]:
        if child_count <= 0 or not view_name.endswith("doc_list.html"):
            return []
        body_md = getattr(node, "body_md", "") or ""
        if "child-cards" in body_md or "{cards}" in body_md or ":::cards" in body_md:
            return []
        stubs = catalog_children(node, self.catalog, include="all")
        # If the authored body already lists its child pages (e.g. a Topics
        # list with wikilinks or markdown links), skip auto-generated cards
        # so the page does not list every child twice.
        linked = sum(
            1
            for stub in stubs
            if (stub.slug and stub.slug in body_md) or (stub.url and stub.url in body_md)
        )
        if stubs and linked * 2 >= len(stubs):
            return []
        return [
            {
                "title": stub.title,
                "href": stub.url,
                "description": stub.description,
                "type": stub.page_type or "page",
            }
            for stub in stubs
        ]

    def _readable_backlinks(self, node: Any, subject: AccessSubject | None) -> list[dict[str, str]]:
        """The author catalog can index links from other teams' private pages."""
        refs = []
        for ref in self.catalog.backlinks_for(node):
            source = self.catalog.get(ref["href"])
            if source is not None:
                if self.catalog.can_access_node(source, subject, permission=AccessPermission.READ):
                    refs.append(ref)
            elif any(
                mount.id == node.mount and mount.source.provider == "remote-shard"
                for mount in self.catalog.mounts
            ):
                # Published shards can carry backlink metadata without shipping
                # the referring page to the hub. Its mount was checked at read time.
                refs.append(ref)
        return refs

    def _backlinks_view(
        self,
        node: Any,
        page_lang: str,
        active_url: str,
        rail_items: list[dict[str, Any]],
        backlinks: list[dict[str, str]],
        subject: AccessSubject | None,
    ) -> Any:
        """Capped, same-locale "Linked from" list for the page the reader requested."""
        from furatena.catalog.i18n import locale_url

        catalog = self.catalog
        i18n = self.config.i18n
        sections = sorted(
            (
                (item["href"], item.get("title"))
                for item in rail_items
                if isinstance(item.get("href"), str) and item["href"] != "/"
            ),
            key=lambda pair: -len(pair[0]),
        )

        def section_title(source: Any) -> str:
            for href, title in sections:
                if isinstance(title, str) and source.url.startswith(href):
                    return title
            return str(getattr(source, "section", "") or "").replace("-", " ").title()

        def localize(href: str, lang: str) -> str:
            if not i18n.enabled or lang == i18n.default_language:
                return href
            source = catalog.get(href)
            if source is not None and source.lang == lang:
                return href
            candidate = locale_url(href, lang, i18n)
            translated = catalog.get(candidate)
            if translated is not None:
                return candidate if catalog.can_access_node(translated, subject) else href
            return candidate if i18n.fallback_to_default else href

        def overflow_href(url: str) -> str:
            return catalog.scoped_url(backlinks_fragment_href(active_url, page_lang))

        return build_backlinks_view(
            node,
            backlinks,
            catalog.get,
            page_lang=page_lang,
            localize=localize,
            overflow_href=overflow_href,
            section_title=section_title,
            translate=partial(self.messages.translate, page_lang),
        )

    def _nav_fragment_src(
        self,
        rail_items: list[dict[str, Any]],
        page_lang: str,
        current_url: str = "",
        nav_items: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
    ) -> str:
        sections = [
            item
            for item in rail_items
            if isinstance(item.get("href"), str) and item["href"] not in ("/", "/search")
        ]
        active = next((item for item in sections if item.get("active")), None)
        if active is None:
            # Locale fallback pages render default-language content, so no rail
            # entry is active. Pick the section that contains the requested URL.
            active = self._section_for_url(sections, page_lang, current_url)
        if active is not None:
            return f"/_nav/{page_lang}/{nav_section_key(active['href'])}/sidebar.html"
        # Pages whose docs_section_nav scoped to a single section (e.g. /docs/
        # defaulting to the first section, or /releases/ which is not in the rail)
        # must load that section's scoped fragment instead of the unscoped root.
        if len(nav_items) == 1:
            scoped_href = nav_items[0].get("href")
            if isinstance(scoped_href, str) and scoped_href not in ("/", "/search"):
                return f"/_nav/{page_lang}/{nav_section_key(scoped_href)}/sidebar.html"
        return f"/_nav/{page_lang}/sidebar.html"

    @staticmethod
    def _nav_link_count(items: Any) -> int:
        """Number of links in a nav tree (each entry with an href, at any depth)."""
        total = 0
        for item in items or ():
            if not isinstance(item, dict):
                continue
            if item.get("href"):
                total += 1
            total += RenderContextService._nav_link_count(item.get("children"))
        return total

    def _nav_nojs_inline(self, nav_items: Any) -> bool:
        """Small section sidebars (<= 40 links) also ship inline for no-JS visitors."""
        if not static_nav_externalized.get():
            return False
        if self.config.presentation.layout == "vanilla":
            return False
        return self._nav_link_count(nav_items) <= NAV_NOJS_INLINE_MAX_LINKS

    @staticmethod
    def _section_for_url(
        sections: list[dict[str, Any]], page_lang: str, current: str
    ) -> dict[str, Any] | None:
        parts = [part for part in current.strip("/").split("/") if part]
        if parts and parts[0] == page_lang:
            parts = parts[1:]
        if len(parts) < 2:
            return None
        section_prefix = "/" + "/".join(parts[:2]) + "/"
        locale_prefix = f"/{page_lang}"

        def strip_locale(href: str) -> str:
            if href == locale_prefix or href.startswith(locale_prefix + "/"):
                return href[len(locale_prefix) :] or "/"
            return href

        matches = [
            item for item in sections if strip_locale(item["href"]).startswith(section_prefix)
        ]
        if not matches:
            return None
        return min(matches, key=lambda item: len(item["href"]))

    def page_context(
        self,
        node: Any,
        *,
        query: str = "",
        request: Any | None = None,
        locale_match: LocalizedNodeMatch | None = None,
        author_chrome: dict[str, Any] | None = None,
        subject: AccessSubject | None = None,
    ) -> dict[str, Any]:
        self.catalog.refresh_if_stale()
        if locale_match is None:
            page_lang = self.request_language(request, node=node)
            locale_match = LocalizedNodeMatch(
                node=node,
                requested_lang=page_lang,
                fallback=False,
                requested_url=node.url,
            )
        page_lang = locale_match.requested_lang
        active_url = locale_match.requested_url if locale_match.fallback else node.url
        prev_node, next_node = self.catalog.prev_next(node)
        base = self.site_base(request)
        # Node and locale paths are site-relative even when a section happens
        # to have the same name as the deployment prefix.
        page_url = f"{base.rstrip('/')}/{active_url.lstrip('/')}"
        view_name = self.views.resolve(node, self.catalog)
        surface = self.views.surface(view_name)
        # Locale fallback pages render the default-language node, so count that
        # node's own children rather than the requested locale's translations.
        content_lang = node.lang if locale_match.fallback and node.lang else page_lang
        # A fallback page shows default-language content, so its sidebar card and
        # section branch follow the content node, not the untranslated locale URL.
        content_fallback = bool(locale_match.fallback and node.lang and node.lang != page_lang)
        nav_url = node.url if content_fallback else active_url
        nav_lang = node.lang if content_fallback else page_lang
        child_count = self.catalog.direct_child_count(
            node.slug, lang=content_lang, mount=node.mount
        )
        llm_txt_url = f"{page_url.rstrip('/')}/index.txt"
        # Vanilla has one navigation tree. Only a split sidebar can narrow
        # the tree to the active section and keep other sections reachable.
        # Keep this page's section branch: the static sidebar fallback renders the
        # page-specific section card from it. The section tree itself is not rendered.
        nav_items = (
            self.catalog.docs_section_nav(active_url=nav_url, lang=nav_lang)
            if surface == "catalog" and self.config.presentation.layout != "vanilla"
            else self.catalog.nav_tree(active_url=nav_url, lang=nav_lang)
        )
        pages = self.catalog.doc_nodes(lang=page_lang)
        delivery = resolve_delivery_for_node(self.config, node)
        site = self.config.site
        home = node.url == "/" or node.layout == "home"
        description = node.description.strip() or (site.description if home else node.title)
        card = (
            page_card(self.config, node, self.card_theme)
            if self.config.extras.og_images and can_share(self.catalog, node)
            else None
        )
        if home:
            structured = {"@context": "https://schema.org", "@type": "WebSite", "name": site.name}
        else:
            structured = json_ld_article(node=node, page_url=page_url, site_name=site.name)
            structured["isPartOf"]["url"] = base.rstrip("/") + "/"
        structured["inLanguage"] = node.lang
        context: dict[str, Any] = {
            "node": node,
            "delivery": delivery,
            "rendering_head": delivery.head,
            "resolved_theme": delivery,
            "active_view": view_name,
            "reference_layout": "",
            "playground_parts": [],
            "chirp_docs_surface": surface,
            "nav_items": nav_items,
            "catalog_rail_items": (
                rail_items := self.catalog.catalog_rail_items(active_url=nav_url, lang=nav_lang)
            ),
            "nav_nojs_inline": self._nav_nojs_inline(nav_items),
            "nav_fragment_src": (
                self._nav_fragment_src(
                    self.catalog.catalog_rail_items(active_url=node.url, lang=node.lang),
                    node.lang,
                    node.url,
                    nav_items=nav_items,
                )
                if content_fallback
                else self._nav_fragment_src(rail_items, page_lang, active_url, nav_items=nav_items)
            ),
            "child_page_count": child_count,
            "section_children": self._section_children(node, view_name, child_count),
            "llm_txt_url": llm_txt_url,
            # An unconfigured export uses a loopback origin for metadata. Page
            # actions must resolve against the host serving the downloaded site.
            "relative_page_actions": static_nav_externalized.get()
            and urlsplit(base).hostname in {"127.0.0.1", "localhost", "::1"},
            "breadcrumb_items": self.catalog.trail(node),
            "prev_page": prev_node,
            "next_page": next_node,
            "search_query": query,
            "page_count": len(pages),
            "backlinks": (backlinks := self._readable_backlinks(node, subject)),
            "backlinks_view": self._backlinks_view(
                node, page_lang, active_url, rail_items, backlinks, subject
            ),
            "markdown_url": markdown_page_url(base, active_url),
            **page_metadata(
                base=base,
                page_url=page_url,
                title=node.title,
                description=description,
                card=card,
                structured=structured,
            ),
            **self.site_context(page_lang),
            "signin_enabled": self.signin_enabled and request is not None,
            **channel_context(
                self.catalog.channels_for(node.mount),
                self.catalog.active_channel,
                catalog=self.catalog,
                node=node,
            ),
            "archived_page": self.system_page("archived"),
            **edition_banner_context(self.catalog, node),
            **version_fallback_context(self.catalog, node, request),
            **self.locale_context(request=request, node=node, locale_match=locale_match),
            **self.locale_service.fallback_context(locale_match),
            **self.theme_effects_context(),
        }
        if self.views.is_home_view(view_name):
            context["home_body_has_title"] = has_leading_title(node)
            context["landing"] = self.homepage(node, pages)
            # Keep the minimal landing page free of extra navigation. A bare
            # collection has only the destinations in its resolved homepage.
            context["minimal_home"] = bool(context["landing"] and context["default_navigation"])
        if author_chrome is not None:
            context["author_chrome"] = author_chrome
        context.update(self.views.compose(node, self.catalog))
        if view_name == "views/collection.html" and self.config.presentation.layout in (
            None,
            "docs",
        ):
            for index, section in enumerate(context.get("collection_sections", ())):
                if title_is_first_heading(section.node) and (
                    title := _promoted_title(section.body_html, section.node.title)
                ):
                    context["collection_sections"][index] = replace(
                        section, title_anchor=title[0], body_html=title[1]
                    )
        context.update(self.view_chrome_context(view_name, node, context))
        if view_name in ("views/doc.html", "views/api_reference.html"):
            layout = self.views.reference_layout(node, self.catalog)
            if layout:
                context["reference_layout"] = layout
                context["catalog_with_toc"] = False
        if view_name == "views/api_reference.html":
            context["playground_url"] = self.playground_url
            if node.meta.get("source_provider") == "openapi":
                operations = self.api_operations(node, pages)
                context["api_operations"] = operations
                if not node.meta.get("api_operation"):
                    context["api_previews"] = {
                        op.node_id: _operation_preview(op.meta["api_operation"])
                        for op in operations
                    }
                elif len(operations) > 32:
                    index = self.catalog.get_path(self.api_index_path(node))
                    if index and index in pages and self.catalog.can_access_node(index):
                        context["api_index_href"] = index.url
                        context["api_neighbors"] = _api_neighbors(node, operations)
        # Section indexes often have a concise navigation label and a more
        # descriptive authored heading. The rendered heading owns its fragment.
        leading_title = node.title if title_is_first_heading(node) else None
        if view_name == "views/doc_list.html":
            headings = getattr(getattr(node, "content_ir", None), "headings", ())
            if headings and headings[0].level == 1:
                leading_title = headings[0].text
        if (
            surface == "catalog"
            and leading_title
            and context.get("catalog_title", node.title) == node.title
        ):
            if (
                self.config.presentation.layout in (None, "docs")
                and view_name in DEFAULT_CATALOG_VIEW_TEMPLATES
            ):
                # A leading comment can disappear during rendering. Only promote
                # the first visible element, preserving the renderer's fragment
                # and every subsequent heading ID, even on frozen pages.
                body = self.catalog.body_html(node)
                if title := _promoted_title(body, leading_title):
                    context["catalog_title"] = leading_title
                    context["catalog_title_anchor"], context["catalog_body"] = title
            if "catalog_title_anchor" not in context and has_leading_title(node):
                # Other layouts keep the authored heading in the article.
                context["catalog_title"] = ""
        if view_name == "views/doc.html" and "api-playground" in node.body_md:
            context["playground_parts"] = self.playground_parts(
                node, pages, body=context.get("catalog_body")
            )
            context["playground_url"] = self.playground_url
        features = detect_node_features(
            node, context, body_html=frozen_body_html(self.catalog, node)
        )
        context["page_features"] = features
        page_assets = record_for_features(node.url, features)
        context["page_assets"] = page_assets
        context["page_optional_assets"] = Markup(page_optional_assets_markup(page_assets))
        return context

    def _tool_metadata(self, request: Any) -> dict[str, Any]:
        if request is None:
            return {}
        path = request.path
        card = (
            tool_card(self.config, path, self.card_theme) if self.config.extras.og_images else None
        )
        if card is None:
            return {}
        base = self.site_base(request)
        url = build_canonical_url(base, "/search" if path == "/search/" else path)
        return page_metadata(
            base=base,
            page_url=url,
            title=card.title,
            description=tool_description(self.config, path),
            card=card,
            structured={"@context": "https://schema.org", "@type": "WebPage", "name": card.title},
        )

    def shell_context(
        self,
        *,
        query: str = "",
        request: Any | None = None,
        local_only: bool = False,
    ) -> dict[str, Any]:
        self.catalog.refresh_if_stale()
        page_lang = self.request_language(request)
        if static_nav_externalized.get() and self.config.presentation.layout != "vanilla":
            nav_items: Any = ()
        else:
            nav_items = (
                self.catalog._local_nav_tree(lang=page_lang)
                if local_only
                else self.catalog.nav_tree(lang=page_lang)
            )
        page_nodes = (
            self.catalog._local_doc_nodes(lang=page_lang)
            if local_only
            else self.catalog.doc_nodes(lang=page_lang)
        )
        return {
            "nav_items": nav_items,
            "chirp_docs_surface": "app",
            "breadcrumb_items": [{"label": "Search", "href": "/search"}],
            "search_query": query,
            "search_section": "",
            "search_sections": [],
            "search_facet_links": [],
            "search_global_expand_url": "",
            "search_global_expand_nav_attrs": {},
            "search_reset_nav_attrs": search_nav_attrs("/search"),
            "search_popular_links": [],
            "search_aside_links": [],
            "search_discovery_sections": [],
            "search_result_section_links": [],
            "page_count": len(page_nodes),
            **self._tool_metadata(request),
            "node": None,
            **channel_context(self.catalog.channels, self.catalog.active_channel),
            **self.site_context(page_lang),
            "signin_enabled": self.signin_enabled and request is not None,
            **self.locale_context(request=request),
            **self.theme_effects_context(),
        }

    def author_dashboard_context(
        self,
        request: Any,
        *,
        source_info: Any,
        force_validation: bool = False,
    ) -> dict[str, Any]:
        snapshot = (
            self.validation.snapshot(force=force_validation)
            if self.validation is not None
            else None
        )
        if snapshot is None:
            errors, warnings = check_catalog(
                self.catalog,
                views=getattr(self, "views", None),
                docs=getattr(self, "config", None),
                theme=getattr(self, "theme", None),
                inventory_store=self.catalog.inventory_store,
            )
        else:
            errors, warnings = list(snapshot.errors), list(snapshot.warnings)
        source_to_node = {
            str(getattr(node, "source_path", "") or ""): node
            for node in self.catalog.nodes
            if getattr(node, "source_path", "")
        }
        source_to_mount = {
            source: getattr(node, "mount", "") for source, node in source_to_node.items()
        }
        diagnostics = [
            *(
                _author_dashboard_diagnostic(message, "error", source_to_node, source_to_mount)
                for message in errors
            ),
            *(
                _author_dashboard_diagnostic(message, "warning", source_to_node, source_to_mount)
                for message in warnings
            ),
        ]
        diagnostics_by_mount: dict[str, list[dict[str, Any]]] = {}
        for diagnostic in diagnostics:
            diagnostics_by_mount.setdefault(str(diagnostic["mount"]), []).append(diagnostic)

        stale_entries = self.catalog.author_stale_entries()
        stale_by_mount: dict[str, list[dict[str, Any]]] = {}
        for entry in stale_entries:
            stale_by_mount.setdefault(str(entry.get("mount") or "<catalog>"), []).append(
                dict(entry)
            )

        health_by_mount = {
            item["id"]: item
            for item in self.catalog.source_health().get("mounts", [])
            if isinstance(item, dict) and item.get("id")
        }
        mount_cards: list[dict[str, Any]] = []
        dirty_page_total = 0
        doc_nodes = self.catalog.doc_nodes()
        for mount in self.catalog.mounts:
            nodes = [node for node in doc_nodes if node.mount == mount.id]
            format_counts: dict[str, int] = {}
            dirty_pages: list[dict[str, str]] = []
            for node in nodes:
                content_format = str(getattr(node, "content_format", "") or "unknown")
                format_counts[content_format] = format_counts.get(content_format, 0) + 1
                source = source_info(node)
                if source["dirty"]:
                    dirty_pages.append(
                        {
                            "title": node.title,
                            "slug": node.slug,
                            "url": node.url,
                            "source_path": str(getattr(node, "source_path", "") or ""),
                        }
                    )
            dirty_page_total += len(dirty_pages)
            mount_diagnostics = diagnostics_by_mount.get(mount.id, [])
            mount_errors = [item for item in mount_diagnostics if item["severity"] == "error"]
            mount_warnings = [item for item in mount_diagnostics if item["severity"] == "warning"]
            mount_stale = stale_by_mount.get(mount.id, [])
            source_health = health_by_mount.get(mount.id, {})
            if mount_errors:
                status = "blocked"
            elif source_health.get("status") not in {None, "healthy"}:
                status = "degraded"
            elif dirty_pages or mount_stale:
                status = "stale"
            elif mount_warnings:
                status = "review"
            else:
                status = "clean"
            mount_cards.append(
                {
                    "id": mount.id,
                    "label": mount.label,
                    "default": mount.default,
                    "url_prefix": mount.url_prefix or "/",
                    "source_root": str(mount.content_root),
                    "provider": source_health.get("provider") or mount.source.provider,
                    "status": status,
                    "health": source_health,
                    "page_count": len(nodes),
                    "formats": [
                        {"format": key, "count": count}
                        for key, count in sorted(format_counts.items())
                    ],
                    "dirty_pages": dirty_pages,
                    "dirty_count": len(dirty_pages),
                    "stale_entries": mount_stale,
                    "stale_count": len(mount_stale),
                    "error_count": len(mount_errors),
                    "warning_count": len(mount_warnings),
                    "diagnostics": mount_diagnostics[:6],
                }
            )

        blocking = [item for item in diagnostics if item["severity"] == "error"]
        ctx = {
            **self.shell_context(request=request),
            "app_surface": "author-dashboard",
            "app_page_cls": "chirp-theme-author-dashboard",
            "chirp_docs_surface": "author-dashboard",
            "catalog_title": "Author dashboard",
            "catalog_subtitle": "Import, freshness, and lint status",
            "breadcrumb_items": [{"label": "Author dashboard", "href": "/docs/_author/dashboard"}],
            "author_dashboard": {
                "catalog_generation": snapshot.catalog_generation if snapshot else None,
                "configuration_fingerprint": (
                    snapshot.configuration_fingerprint if snapshot else None
                ),
                "mounts": mount_cards,
                "diagnostics": diagnostics,
                "blocking": blocking[:12],
                "stale_entries": stale_entries,
                "summary": {
                    "mount_count": len(mount_cards),
                    "page_count": sum(item["page_count"] for item in mount_cards),
                    "error_count": len(blocking),
                    "warning_count": len(
                        [item for item in diagnostics if item["severity"] == "warning"]
                    ),
                    "dirty_page_count": dirty_page_total,
                    "stale_entry_count": len(stale_entries),
                    "freshness_count": dirty_page_total + len(stale_entries),
                },
            },
        }
        return ctx

    @staticmethod
    def view_chrome_context(view_name: str, node: Any, context: dict[str, Any]) -> dict[str, Any]:
        if view_name in {"views/doc.html", "views/changelog.html"}:
            return _catalog_layout("doc", node)
        if view_name == "views/api_reference.html":
            return _catalog_layout("api-reference", node)
        if view_name == "views/doc_list.html":
            return _catalog_layout("doc-list", node)
        if view_name == "views/collection.html":
            sections = context.get("collection_sections") or ()
            collection = context.get("collection")
            subtitle = getattr(node, "description", "") or (
                collection.title if collection is not None else ""
            )
            return {
                "catalog_surface": "collection",
                "catalog_with_toc": len(sections) > 0,
                "catalog_layout_extra": "chirp-theme-track-layout",
                "catalog_title": getattr(node, "title", ""),
                "catalog_subtitle": subtitle if subtitle != node.title else "",
            }
        if view_name == "views/home.html":
            return {
                "app_surface": "home",
                "app_page_cls": "chirp-theme-home",
                "home_body_has_title": has_leading_title(node),
            }
        if view_name == "views/portal.html":
            return {"app_surface": "portal", "app_page_cls": "fura-page"}
        if view_name == "views/page.html":
            # Both packaged page templates inherit their home template.
            return {
                "app_surface": "page",
                "app_page_cls": "chirp-theme-home",
                "home_body_has_title": has_leading_title(node),
            }
        return {}


def _catalog_layout(surface: str, node: Any) -> dict[str, Any]:
    return {
        "catalog_surface": surface,
        "catalog_with_toc": len(getattr(node, "toc", ()) or ()) > 0,
        "catalog_layout_extra": "",
    }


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
