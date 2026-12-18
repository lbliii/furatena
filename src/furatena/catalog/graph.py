"""Doc graph helpers — backlinks and link extraction."""

from __future__ import annotations

from furatena.catalog.access import is_public_node
from furatena.catalog.content_ir import collect_content_ir_urls
from furatena.catalog.context import catalog_children
from furatena.catalog.models import DocNode
from furatena.catalog.render import DocsRenderer
from furatena.catalog.rewrites import normalize_internal_url


def build_backlinks(nodes: list[DocNode], catalog=None) -> dict[str, list[dict[str, str]]]:
    """Map target URL → referring pages within one shard (same mount + edition)."""
    return build_federated_backlinks(nodes, catalog=catalog)


def build_federated_backlinks(
    nodes: list[DocNode], catalog=None
) -> dict[str, list[dict[str, str]]]:
    """Map target URL → referring pages across federated mounts (same edition)."""

    by_url = {node.url: node for node in nodes}
    incoming: dict[str, list[dict[str, str]]] = {}
    for node in nodes:
        if not is_public_node(node):
            continue
        targets = extract_page_links(node, catalog=catalog, generated=False)
        for target in targets:
            if target == node.url:
                continue
            target_node = by_url.get(target)
            if target_node is None:
                continue
            if target_node.edition != node.edition or target_node.lang != node.lang:
                continue
            incoming.setdefault(target, []).append(
                {"title": node.title, "href": node.url},
            )
    for target, refs in incoming.items():
        seen: set[str] = set()
        deduped: list[dict[str, str]] = []
        for ref in refs:
            if ref["href"] in seen:
                continue
            seen.add(ref["href"])
            deduped.append(ref)
        incoming[target] = sorted(deduped, key=lambda r: r["title"].lower())
    return incoming


def extract_page_links(node: DocNode, catalog=None, *, generated: bool = True) -> set[str]:
    """Collect internal URLs for a page from Content IR and catalog-aware directives.

    With generated=False, links that directives derive from the catalog (child
    cards, related pages) are left out, so backlinks only count authored links.
    """

    urls: set[str] = set()
    content_ir = node.content_ir
    if content_ir is None and node.body_md:
        _document, content_ir = DocsRenderer().parse(node.body_md)
    if content_ir is not None:
        urls.update(
            collect_content_ir_urls(
                content_ir, getattr(catalog, "rewrite_table", None), source_url=node.url
            )
        )
        if generated and catalog is not None:
            for directive in content_ir.directives:
                if directive.name == "child-cards":
                    include = (directive.options or {}).get("include", "all")
                    urls.update(child.url for child in catalog_children(node, catalog, include))
                elif directive.name == "related":
                    urls.update(_related_directive_urls(node, catalog))
    return urls


def _related_directive_urls(node: DocNode, catalog) -> set[str]:
    urls: set[str] = set()
    if not hasattr(catalog, "backlinks_for"):
        return urls
    for ref in catalog.backlinks_for(node):
        href = ref.get("href")
        if not href:
            continue
        normalized = normalize_internal_url(str(href), getattr(catalog, "rewrite_table", None))
        if normalized is not None:
            urls.add(normalized)
    return urls
