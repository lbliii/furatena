"""Private freeze metadata for distinguishing explicit documents from site pages."""

from __future__ import annotations

import json
from datetime import date, datetime
from typing import TYPE_CHECKING, Any

from furatena.catalog.homepage import PRESETS
from furatena.catalog.view_kinds import VIEW_KIND_BY_NAME

if TYPE_CHECKING:
    from pathlib import Path

    from furatena.catalog.snapshot import CatalogReadable

_FILENAME = "document-scope.json"
_HOME_PRESETS = tuple(p.name for p in PRESETS)


def publication_date(value: Any) -> str | None:
    """Normalize a front matter calendar date without inferring it from a file timestamp."""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, str) and len(value) == 10:
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            return None
    return None


def write_document_scope(directory: Path, shard: CatalogReadable, public_ids: set[str]) -> None:
    """Record only IDs in this shard's export projection, never author-only metadata."""
    payload: dict[str, Any] = {
        "docs_tree": (shard.content_root / "docs").is_dir(),
        "documents": sorted(
            node.node_id
            for node in shard.nodes
            if node.node_id in public_ids and node.meta.get("type") == "doc"
        ),
    }
    dates = {
        node.node_id: day
        for node in shard.nodes
        if node.node_id in public_ids and (day := publication_date(node.meta.get("date")))
    }
    if dates:
        payload["dates"] = dates
    # Keep presentation out of the public graph. Persist only built-in view
    # kinds and presets, never template paths or arbitrary author front matter.
    views = {}
    layouts = {}
    for node in shard.nodes:
        if node.node_id not in public_ids:
            continue
        if node.layout != "doc" and node.layout in VIEW_KIND_BY_NAME:
            views[node.node_id] = {"kind": node.layout}
        if node.nav_title != node.title:
            views.setdefault(node.node_id, {})["nav_title"] = node.nav_title
        if node.meta.get("main_menu") is False:
            views.setdefault(node.node_id, {})["menu"] = "hidden"
        if (preset := node.meta.get("home_layout")) in _HOME_PRESETS:
            views.setdefault(node.node_id, {})["home_layout"] = preset
        cascade = node.meta.get("cascade")
        page = node.meta.get("reference_layout")
        section = cascade.get("reference_layout") if isinstance(cascade, dict) else None
        values = {
            key: value
            for key, value in (("page", page), ("section", section))
            if value in ("api", "cli", "python", "article")
        }
        if values:
            layouts[node.node_id] = values
    if views:
        payload["views"] = views
    if layouts:
        payload["reference_layouts"] = layouts
    (directory / _FILENAME).write_text(json.dumps(payload, sort_keys=True) + "\n", encoding="utf-8")


def read_document_scope(
    directory: Path,
) -> tuple[bool | None, frozenset[str], dict[str, str], dict[str, dict[str, str]]]:
    """Older artifacts retain their existing directory-based selection until rebuilt."""
    path = directory / _FILENAME
    if not path.is_file():
        return None, frozenset(), {}, {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("docs_tree"), bool)
        or not isinstance(data.get("documents"), list)
        or not all(isinstance(item, str) for item in data["documents"])
    ):
        raise ValueError(f"Invalid frozen document scope at {path}. Rebuild the frozen catalog.")
    dates = data.get("dates", {})
    if not isinstance(dates, dict) or not all(
        isinstance(day, str) and publication_date(day) == day for day in dates.values()
    ):
        raise ValueError(f"Invalid frozen publication dates at {path}. Rebuild the frozen catalog.")
    layouts = data.get("reference_layouts", {})
    if not isinstance(layouts, dict) or not all(
        isinstance(item, dict)
        and all(
            key in ("page", "section") and value in ("api", "cli", "python", "article")
            for key, value in item.items()
        )
        for item in layouts.values()
    ):
        raise ValueError(f"Invalid frozen reference layouts at {path}. Rebuild the frozen catalog.")
    views = data.get("views", {})
    if not isinstance(views, dict) or not all(
        isinstance(item, dict)
        and all(
            isinstance(value, str)
            and (
                (key == "kind" and value in VIEW_KIND_BY_NAME)
                or (key == "home_layout" and value in _HOME_PRESETS)
                or (key == "menu" and value == "hidden")
                or (key == "nav_title" and bool(value.strip()))
            )
            for key, value in item.items()
        )
        for item in views.values()
    ):
        raise ValueError(f"Invalid frozen page views at {path}. Rebuild the frozen catalog.")
    for node_id, view in views.items():
        layouts.setdefault(node_id, {}).update(view)
    return data["docs_tree"], frozenset(data["documents"]), dates, layouts
