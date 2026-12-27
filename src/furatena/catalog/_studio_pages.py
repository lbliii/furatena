"""Page organization for Studio's editable filesystem mount."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml

from furatena.catalog.access import AccessPolicy, evaluate_author_access
from furatena.catalog.author_store import (
    AuthorSourceSnapshot,
    AuthorStoreError,
    FilesystemAuthorMutationStore,
    _directory_lock,
    source_revision,
)
from furatena.catalog.catalog_nav import journey_pages
from furatena.catalog.rewrites import is_doc_path, redirect_paths
from furatena.catalog.sources.parse import parse_source_text

if TYPE_CHECKING:
    from furatena.catalog.docs_app import DocsApp
    from furatena.catalog.models import DocNode


class _Invalid(ValueError):
    pass


def _patch(source: str, key: str, value: int | list[str]) -> str:
    """Change one YAML field, preserving unrelated comments, quotes and Markdown."""
    encoded = json.dumps(value)
    match = re.match(r"\A---[ \t]*\n(.*?)(?=^---[ \t]*$)", source, re.M | re.S)
    if not match:
        return f"---\n{key}: {encoded}\n---\n{source}"
    header = match[1]
    tree = yaml.compose(header, Loader=yaml.SafeLoader)
    if tree is not None and (not isinstance(tree, yaml.MappingNode) or tree.flow_style):
        raise _Invalid("Use a block mapping in the page header.")
    for field, entry in tree.value if tree else ():
        if field.value == key:
            start, end = entry.start_mark.index, entry.end_mark.index
            if isinstance(entry, yaml.SequenceNode) and not entry.flow_style:
                # Preserve the line break and comments following a block list.
                end = entry.value[-1].end_mark.index
                start = field.end_mark.index + 1
                encoded = " " + encoded
            # Only replace values owned by this field.
            elif start < field.end_mark.index or "\n" in header[start:end].rstrip():
                raise _Invalid(f"Use a single line for {key} in Source.")
            header = header[:start] + encoded + header[end:]
            break
    else:
        header += f"{key}: {encoded}\n"
    result = source[: match.start(1)] + header + source[match.end(1) :]
    # A YAML alias, duplicate key or merge must never rewrite another value.
    before, body = parse_source_text(source, content_format="patitas-markdown")
    after, new_body = parse_source_text(result, content_format="patitas-markdown")
    if after != {**before, key: value} or new_body != body:
        raise _Invalid("Check the page header in Source.")
    return result


def _read(app: DocsApp, node: DocNode, root: Path) -> AuthorSourceSnapshot:
    path = root / node.source_path
    if not path.is_relative_to(root / "docs") or path.resolve() != path:
        raise PermissionError
    snapshot = app.author_store.read(path)
    meta, _ = parse_source_text(snapshot.source, content_format=node.content_format)
    user = app._browser_author_subject()
    if not evaluate_author_access("save_source", AccessPolicy.from_page_meta(meta), user).allowed:
        raise PermissionError
    return snapshot


def _path(raw: str) -> str:
    path = raw.strip().removeprefix("/").removesuffix("/")
    url = f"/{path}/"
    if not is_doc_path(url):
        raise _Invalid("Use a path under /docs/ with letters, numbers, dashes or underscores.")
    return url


def _list(raw: str) -> list[str]:
    values = json.loads(raw)
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        raise _Invalid("Check the list of paths.")
    return values


def _available(app: DocsApp, root: Path, url: str, node: DocNode) -> Path:
    slug = url.strip("/")
    target = root / f"{slug}.md"
    folder = root / slug
    mount = app.catalog.default_mount
    if (
        target.resolve() != target
        or folder.resolve() != folder
        or target.is_symlink()
        or target.exists()
        or target.name in mount.source.index_files
        or any((folder / name).exists() for name in mount.source.index_files)
        or app.catalog._resolve_mount(url).id != mount.id
        or any(
            n.url == url or (n is not node and url in redirect_paths(n)) for n in app.catalog.nodes
        )
    ):
        raise _Invalid(f"{url} is already in use.")
    return target


def _organize(
    app: DocsApp, fields: dict[str, str], root: Path, store: FilesystemAuthorMutationStore
) -> dict[str, Any]:
    catalog = app.catalog
    mount = catalog.default_mount
    user = app._browser_author_subject()
    node = catalog.get_by_slug(fields["slug"], mount=mount.id)
    if node is None or not app._studio_editable(node, user) or not app._studio_manageable(node):
        raise PermissionError
    action = fields["action"]
    parent = node.slug.rsplit("/", 1)[0]
    peers = sorted(
        (
            n
            for n in catalog.nodes
            if n.mount == mount.id
            and n.slug.rpartition("/")[0] == parent
            and app._studio_manageable(n)
            and app._studio_editable(n, user)
        ),
        key=lambda n: (n.weight, n.title),
    )
    group = f"/{parent}/"
    pinned = False
    for section in app.config.catalog.sections:
        if section.hidden or not section.pages:
            continue
        pages = journey_pages(catalog, section.pages)
        if any(n is node for n in pages):
            group = section.label or section.id
            pinned = True
            peers = [
                n for n in pages if app._studio_manageable(n) and app._studio_editable(n, user)
            ]
            break
    snapshots = {n.slug: _read(app, n, root) for n in peers}
    current = snapshots[node.slug]
    revision = source_revision(json.dumps([(k, s.revision) for k, s in snapshots.items()]))
    movable = (
        node.source_path == node.slug + ".md"
        and not any(
            n.mount == mount.id and n.slug.startswith(node.slug + "/") for n in catalog.nodes
        )
        and evaluate_author_access("new", mount.access, user).allowed
    )
    if action == "load":
        folders = {"docs", parent}
        for n in catalog.nodes:
            if n.mount == mount.id and app._studio_manageable(n) and app._studio_editable(n, user):
                folders.add(n.slug.rsplit("/", 1)[0])
                if n.source_path.endswith("/_index.md"):
                    folders.add(n.slug)
        return {
            "revision": revision,
            "title": node.nav_title,
            "url": node.url,
            "movable": movable,
            "group": group,
            "folders": sorted(folders),
            "redirects": redirect_paths(node),
            "pages": [{"slug": n.slug, "title": n.nav_title} for n in peers],
        }

    if revision != fields["revision"]:
        raise AuthorStoreError
    changes: dict[Path, str] = {}
    destination = None
    url = node.url
    checked = [current]
    if action == "order":
        order = _list(fields["values"])
        if len(order) != len(peers) or set(order) != snapshots.keys():
            raise _Invalid("Reorder pages in this folder only.")
        checked = list(snapshots.values())
        # Keep existing gaps when possible. Equal weights need distinct positions.
        weights = [p.weight for p in peers]
        if len(set(weights)) != len(weights):
            weights = list(range(10, 10 * len(order) + 1, 10))
        original = {p.slug: p.weight for p in peers}
        if pinned:
            weights = list(range(1, len(order) + 1))
            original = {p.slug: p.meta.get("journey_order") for p in peers}
        for slug, weight in zip(order, weights, strict=True):
            if weight != original[slug]:
                item = snapshots[slug]
                changes[item.path] = _patch(
                    item.source, "journey_order" if pinned else "order", weight
                )
    elif action in {"move", "redirects"}:
        aliases = list(redirect_paths(node))
        if action == "move":
            if not movable:
                raise _Invalid("Only individual pages can move.")
            url = _path(fields["destination"])
            destination = _available(app, root, url, node)
            aliases = [a for a in aliases if a != url] + [node.url]
        else:
            aliases = [_path(a) for a in _list(fields["values"])]
            if len(set(aliases)) != len(aliases):
                raise _Invalid("Each old path must be unique.")
            for alias in aliases:
                _available(app, root, alias, node)
        if len(aliases) > 100:
            raise _Invalid("Keep up to 100 old paths per page.")
        changes[current.path] = _patch(current.source, "redirect_from", aliases)
    else:
        raise _Invalid("Choose a page action.")

    store.organize(checked, changes, destination=destination)
    if changes:
        catalog.apply_source_changes([*changes, *([destination] if destination else [])])
    if action == "order":
        # Undo is another conditional reorder. Never undo across a subsequent edit.
        versions = []
        for slug in order:
            item = snapshots[slug]
            version = source_revision(changes[item.path]) if item.path in changes else item.revision
            versions.append((slug, version))
        return {"url": url, "revision": source_revision(json.dumps(versions))}
    return {"url": url}


def organize(app: DocsApp, fields: dict[str, str]) -> tuple[dict[str, Any], int]:
    store = app.author_store
    if not isinstance(store, FilesystemAuthorMutationStore):
        return {"error": "This source does not support page management."}, 403
    try:
        root = app.catalog.default_mount.content_root.resolve()
        # Serialize redirect claims across folders. Page writes take narrower
        # directory locks, always below this root, alongside ordinary saves.
        with _directory_lock(root):
            app.catalog.refresh_if_stale()
            return {"ok": True, **_organize(app, fields, root, store)}, 200
    except PermissionError:
        return {"error": "This page is unavailable."}, 403
    except AuthorStoreError:
        return {"error": "Pages changed. Reopen to see the latest version."}, 409
    except _Invalid as exc:
        return {"error": str(exc)}, 422
    except ValueError, yaml.YAMLError:
        return {"error": "Check the page paths and front matter."}, 422
    except OSError:
        return {"error": "Could not update these files. Check folder permissions."}, 503
