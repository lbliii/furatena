"""Shared public page selection for document exports."""

from typing import Any

from furatena.catalog.access import AccessPermission, accessible_nodes


def select_export_nodes(
    catalog: Any,
    *,
    page: str | None,
    collection: str | None,
) -> tuple[str, list[Any]]:
    catalog_nodes = list(getattr(catalog, "nodes", ()) or catalog.doc_nodes())
    nodes = accessible_nodes(catalog, catalog_nodes, permission=AccessPermission.EXPORT)
    if page:
        node = _resolve_page(catalog, page)
        if node is None or node.node_id not in {item.node_id for item in nodes}:
            raise ValueError(
                f"Cannot export unknown or non-public page {page}. Choose a public page."
            )
        return "page", [node]
    if collection:
        key = collection.strip().strip("/")
        selected = [
            node
            for node in nodes
            if node.section == key
            or node.mount == key
            or node.slug == key
            or node.slug.startswith(f"{key}/")
            or node.url.strip("/").startswith(f"{key}/")
        ]
        if not selected:
            raise ValueError(
                f"Cannot export unknown or empty public collection {collection}. Choose a populated collection."
            )
        return "collection", sorted(
            selected, key=lambda item: (item.mount, item.section, item.weight, item.title)
        )
    return "site", sorted(
        nodes, key=lambda item: (item.mount, item.section, item.weight, item.title)
    )


def _resolve_page(catalog: Any, target: str) -> Any | None:
    text = target.strip()
    if not text:
        return None
    if text.startswith("/") and hasattr(catalog, "get_path"):
        return catalog.get_path(text)
    slug = text.strip("/")
    if hasattr(catalog, "get_by_slug"):
        node = catalog.get_by_slug(slug)
        if node is not None:
            return node
    if hasattr(catalog, "get_path"):
        return catalog.get_path(f"/{slug}/")
    return None
