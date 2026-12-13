"""Private freeze metadata for distinguishing explicit documents from site pages."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

    from furatena.catalog.loader import DocCatalog

_FILENAME = "document-scope.json"


def write_document_scope(directory: Path, shard: DocCatalog, public_ids: set[str]) -> None:
    """Record only IDs in this shard's export projection, never author-only metadata."""
    payload = {
        "docs_tree": (shard.content_root / "docs").is_dir(),
        "documents": sorted(
            node.node_id
            for node in shard.nodes
            if node.node_id in public_ids and node.meta.get("type") == "doc"
        ),
    }
    (directory / _FILENAME).write_text(json.dumps(payload, sort_keys=True) + "\n", encoding="utf-8")


def read_document_scope(directory: Path) -> tuple[bool | None, frozenset[str]]:
    """Older artifacts retain their existing directory-based selection until rebuilt."""
    path = directory / _FILENAME
    if not path.is_file():
        return None, frozenset()
    data = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("docs_tree"), bool)
        or not isinstance(data.get("documents"), list)
        or not all(isinstance(item, str) for item in data["documents"])
    ):
        raise ValueError(f"Invalid frozen document scope at {path}. Rebuild the frozen catalog.")
    return data["docs_tree"], frozenset(data["documents"])
