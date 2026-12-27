"""Review and apply a set of local source changes. No Git or deployment operations."""

from __future__ import annotations

import json
import secrets
import sqlite3
import time
from contextlib import closing, nullcontext
from dataclasses import dataclass
from datetime import date, datetime
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote, urljoin

from furatena.catalog._studio_impact import _page, studio_impact
from furatena.catalog._studio_pages import _read
from furatena.catalog._studio_recovery import private_path, recovery, studio_owner
from furatena.catalog.access import (
    AccessPermission,
    AccessSubject,
    evaluate_author_access,
    is_public_meta,
    visibility_state,
)
from furatena.catalog.author_store import (
    AuthorSourceSnapshot,
    AuthorStoreError,
    FilesystemAuthorMutationStore,
    _directory_lock,
    source_revision,
)
from furatena.catalog.authoring import _compose_source, _transition_metadata
from furatena.catalog.check import _page_links, _resolve_catalog_target
from furatena.catalog.link_lint import catalog_url_prefixes
from furatena.catalog.rewrites import normalize_internal_url
from furatena.catalog.sources.parse import parse_source_text

if TYPE_CHECKING:
    from furatena.catalog.docs_app import DocsApp
    from furatena.catalog.models import DocNode

_TTL = 7 * 86400


class _Changed(Exception):
    """A source, recovery copy or receipt changed since review."""


@dataclass
class _Change:
    node: DocNode
    snapshot: AuthorSourceSnapshot
    source: str
    version: str
    copy: dict[str, str]
    surfaces: list[dict[str, Any]]
    edit: bool


def available(app: DocsApp) -> bool:
    mount = app.catalog.default_mount
    return (
        app._is_author_mode()
        and isinstance(app.author_store, FilesystemAuthorMutationStore)
        and mount.source.provider == "filesystem"
        and evaluate_author_access("publish", mount.access, app._browser_author_subject()).allowed
    )


def _eligible(app: DocsApp, node: DocNode) -> bool:
    user = app._browser_author_subject()
    return (
        app._studio_editable(node, user)
        and app._studio_manageable(node)
        and app.catalog.can_access_node(node, user, permission=AccessPermission.PUBLISH)
    )


def _issues(app: DocsApp, node: DocNode, group: dict[str, DocNode]) -> list[dict[str, Any]]:
    issues = []
    reviewed = node.meta.get("reviewed_at")
    if reviewed:
        try:
            days = (date.today() - date.fromisoformat(str(reviewed))).days
            if days > 180:
                issues.append({"message": f"Last reviewed {days} days ago", "blocking": False})
        except ValueError:
            issues.append({"message": "Invalid review date", "blocking": False})
    expires = node.meta.get("expires_at")
    if expires:
        try:
            if datetime.fromisoformat(str(expires)).date() < date.today():
                issues.append({"message": "Past its expiry date", "blocking": False})
        except ValueError:
            issues.append({"message": "Invalid expiry date", "blocking": True})
    catalog = app.catalog
    prefixes = tuple(catalog_url_prefixes(catalog))
    table = catalog.rewrite_table
    seen = set()
    for link in _page_links(node, table):
        raw = str(link["href"])
        href = normalize_internal_url(urljoin(node.url, raw), table)
        fragment = unquote(raw.partition("#")[2])
        if not href or not href.startswith(prefixes) or (href, fragment) in seen:
            continue
        seen.add((href, fragment))
        target = _resolve_catalog_target(catalog, href, source=node)
        if target is None and href.endswith(".md/"):
            target = _resolve_catalog_target(catalog, href[:-4] + "/", source=node)
        target = group.get(target.url, target) if target else group.get(href)
        if not target or not catalog.can_access_node(target, AccessSubject.anonymous()):
            issues.append({"message": f"Unavailable link · {raw}", "blocking": True})
        elif fragment and not any(section.id == fragment for section in target.sections):
            # A custom component may supply an id outside the heading index.
            issues.append({"message": f"Check section · {raw}", "blocking": False})
    return issues


def _copies(app: DocsApp) -> dict[str, dict[str, str]]:
    # Never choose between competing copies or consume another editor's draft.
    data, status = recovery(app, {"recovery": "list"})
    if status != 200:
        raise OSError
    copies = {}
    for row in data.get("copies", []):
        slug = row["slug"]
        if row["revision"]:
            copies[slug] = (
                {}
                if slug in copies
                else {
                    "copy": row["id"],
                    "version": str(row["modified"]),
                    "source_revision": row["revision"],
                    "slug": slug,
                }
            )
    return copies


def _snapshot(app: DocsApp, slug: str) -> tuple[DocNode, AuthorSourceSnapshot]:
    node = app.catalog.get_by_slug(slug)
    if not node or node.slug != slug or not _eligible(app, node):
        raise PermissionError
    snapshot = _read(app, node, app.catalog.default_mount.content_root.resolve())
    if len(snapshot.source.encode()) > 512 * 1024:
        raise OverflowError
    return node, snapshot


def _plan(app: DocsApp, slug: str, copy: dict[str, str] | None) -> _Change:
    node, snapshot = _snapshot(app, slug)
    state = visibility_state(node.meta)
    if state not in {"draft", "public"} or copy == {}:
        raise _Changed
    source = snapshot.source
    if copy:
        if snapshot.revision != copy["source_revision"]:
            raise _Changed
        data, status = recovery(app, {"recovery": "read", **copy})
        if status != 200 or data["revision"] != snapshot.revision:
            raise _Changed
        source = data["source"]
    if state == "public" and source == snapshot.source:
        raise _Changed
    before, _ = parse_source_text(snapshot.source, content_format=node.content_format)
    meta, body = parse_source_text(source, content_format=node.content_format)
    if state != visibility_state(before) or state != visibility_state(meta):
        raise _Changed
    # Normal Studio writes and grouped writes share the same page-level impact/permission gate.
    operation = "publish" if state == "draft" else "edit"
    impact, status = studio_impact(app, node, snapshot.revision, operation, source, "")
    if status == 403:
        raise PermissionError
    if status != 200:
        raise _Changed
    if state == "draft":
        updated, _ = _transition_metadata(meta, "publish")
        source = _compose_source(updated, body)
    # The post-write snapshot must fit the same bound as the rollback reader.
    if len(source.encode()) > 512 * 1024:
        raise OverflowError
    after = _page(app, node, source)
    if not is_public_meta(after.meta) or not app.catalog.can_access_node(
        after, AccessSubject.anonymous()
    ):
        raise PermissionError
    version = source_revision(json.dumps([slug, snapshot.revision, copy], sort_keys=True))
    return _Change(
        after, snapshot, source, version, copy or {}, impact["surfaces"], state == "public"
    )


def _list(app: DocsApp, db: sqlite3.Connection, owner: str) -> dict[str, Any]:
    copies = _copies(app)
    pages = []
    for node in app.catalog.nodes:
        state = visibility_state(node.meta)
        if (state == "draft" or (state == "public" and node.slug in copies)) and _eligible(
            app, node
        ):
            copy = copies.get(node.slug)
            conflict = copy == {}
            if copy:
                try:
                    _, snap = _snapshot(app, node.slug)
                    conflict = snap.revision != copy["source_revision"]
                except AuthorStoreError, OSError, OverflowError:
                    continue
            pages.append(
                {
                    "title": node.title,
                    "slug": node.slug,
                    "edit": state == "public",
                    "conflict": conflict,
                }
            )
    history = []
    for key, created, slugs in db.execute(
        "SELECT id,created,slugs FROM releases WHERE owner=? ORDER BY rowid DESC", (owner,)
    ):
        names = json.loads(slugs)
        if all((n := app.catalog.get_by_slug(s)) and _eligible(app, n) for s in names):
            history.append({"id": key, "created": created, "slugs": names})
    return {"pages": sorted(pages, key=lambda p: p["title"].casefold()), "history": history}


def _rollback(
    app: DocsApp,
    store: FilesystemAuthorMutationStore,
    db: sqlite3.Connection,
    owner: str,
    receipt: str,
) -> None:
    row = db.execute(
        "SELECT changes FROM releases WHERE owner=? AND id=?", (owner, receipt)
    ).fetchone()
    if not row:
        raise _Changed
    snapshots = []
    restore = {}
    for slug, revision, source in json.loads(row[0]):
        node, snap = _snapshot(app, slug)
        if snap.revision != revision:
            raise _Changed
        for text in (snap.source, source):
            if not app.catalog.can_access_node(
                _page(app, node, text),
                app._browser_author_subject(),
                permission=AccessPermission.PUBLISH,
            ):
                raise PermissionError
        snapshots.append(snap)
        restore[snap.path] = source
    store.organize(snapshots, restore)
    db.execute("DELETE FROM releases WHERE owner=? AND id=?", (owner, receipt))
    db.commit()
    app.catalog.apply_source_changes(list(restore))


def _release(
    app: DocsApp,
    fields: dict[str, str],
    db: sqlite3.Connection,
    store: FilesystemAuthorMutationStore,
) -> tuple[dict[str, Any], int]:
    action = fields["release"]
    owner = studio_owner(app)
    if action == "list":
        return {"ok": True, **_list(app, db, owner)}, 200
    if action in {"rollback", "publish"} and fields.get("confirmed") != "1":
        return {"error": "Confirm the release action."}, 400
    if action == "rollback":
        _rollback(app, store, db, owner, fields.get("receipt", ""))
        return {"ok": True}, 200
    values = json.loads(fields.get("pages", "[]"))
    if (
        action not in {"review", "publish", "preview"}
        or not isinstance(values, dict)
        or not 1 <= len(values) <= 20
        or not all(isinstance(v, str) for v in values.values())
    ):
        return {"error": "Choose up to 20 pages."}, 400
    copies = _copies(app)
    plans = []
    size = 0
    for slug, expected in values.items():
        plan = _plan(app, slug, copies.get(slug))
        if action != "review" and plan.version != expected:
            raise _Changed
        size += max(len(plan.snapshot.source.encode()), len(plan.source.encode()))
        if size > 2 * 1024 * 1024:
            raise OverflowError
        plans.append(plan)
    if action == "preview":
        from furatena.catalog._studio_release_preview import preview

        return {"ok": True, **preview(app, [p.node for p in plans], fields.get("path", ""))}, 200
    group = {p.node.url: p.node for p in plans}
    pages: list[dict[str, Any]] = [
        {
            "slug": p.node.slug,
            "title": p.node.title,
            "url": p.node.url,
            "revision": p.version,
            "edit": p.edit,
            "issues": _issues(app, p.node, group),
            "surfaces": p.surfaces,
        }
        for p in plans
    ]
    if action == "review":
        return {"ok": True, "pages": pages}, 200
    if any(i["blocking"] for p in pages for i in p["issues"]):
        return {"error": "Resolve the blocking issues before publishing."}, 422
    receipt = secrets.token_hex(16)
    changes = [[p.node.slug, source_revision(p.source), p.snapshot.source] for p in plans]
    # Persist the recovery data before touching any file. A stale receipt cannot
    # restore anything unless every file matches its post-release revision.
    db.execute(
        "INSERT INTO releases VALUES (?,?,?,?,?)",
        (owner, receipt, int(time.time()), json.dumps(list(values)), json.dumps(changes)),
    )
    db.commit()
    try:
        store.organize([p.snapshot for p in plans], {p.snapshot.path: p.source for p in plans})
    except OSError, AuthorStoreError:
        db.execute("DELETE FROM releases WHERE id=?", (receipt,))
        db.commit()
        raise
    db.execute(
        "DELETE FROM releases WHERE owner=? AND rowid NOT IN (SELECT rowid FROM releases WHERE owner=? ORDER BY rowid DESC LIMIT 20)",
        (owner, owner),
    )
    db.commit()
    app.catalog.apply_source_changes([p.snapshot.path for p in plans])
    for plan in plans:
        if plan.copy:
            recovery(app, {"recovery": "discard", **plan.copy})
    return {"ok": True, "receipt": receipt}, 200


def release(app: DocsApp, fields: dict[str, str]) -> tuple[dict[str, Any], int]:
    store = app.author_store
    if not available(app) or not isinstance(store, FilesystemAuthorMutationStore):
        return {"error": "Publisher access required."}, 403
    try:
        path = private_path(app, "releases.sqlite3")
        if not path:
            raise PermissionError
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with closing(sqlite3.connect(path, timeout=2)) as db, db:
            db.execute("PRAGMA secure_delete=ON")
            db.execute("""CREATE TABLE IF NOT EXISTS releases (
                owner TEXT, id TEXT PRIMARY KEY, created INTEGER, slugs TEXT, changes TEXT)""")
            db.execute("DELETE FROM releases WHERE created <= ?", (time.time() - _TTL,))
            db.commit()
            # Keep read-only preview rendering out of the writer critical section.
            writing = fields["release"] in {"publish", "rollback"}
            root = app.catalog.default_mount.content_root.resolve()
            with _directory_lock(root) if writing else nullcontext():
                app.catalog.refresh_if_stale()
                return _release(app, fields, db, store)
    except PermissionError:
        return {"error": "This release is unavailable."}, 403
    except _Changed, AuthorStoreError:
        return {"error": "Pages changed. Reopen the release to check revisions."}, 409
    except OverflowError:
        return {"error": "Keep each page within 512 KiB and the release within 2 MiB."}, 413
    except OSError, sqlite3.Error:
        return {"error": "Check permissions for the source and private state folders."}, 503
    except ValueError, TypeError, RecursionError:
        return {"error": "Check page content and paths before continuing."}, 422
