"""Review and apply a set of local source changes. Submit a private GitHub review without applying source."""

from __future__ import annotations

import http.client
import json
import secrets
import sqlite3
import time
from contextlib import closing, nullcontext
from copy import copy as clone
from dataclasses import dataclass
from datetime import date, datetime
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote, urljoin

from furatena.catalog import _studio_delivery as delivery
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
from furatena.catalog.author_github import GitHubReviewTransport, release_manifest
from furatena.catalog.author_review import AuthorReviewService, ReviewSubmission
from furatena.catalog.author_store import (
    AuthorSourceSnapshot,
    AuthorStoreError,
    FilesystemAuthorMutationStore,
    _directory_lock,
    source_revision,
)
from furatena.catalog.authoring import _compose_source, _now_iso, _transition_metadata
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
            issues.append(
                {
                    "message": f"Fix this link or include its page in the release · {raw}",
                    "blocking": True,
                }
            )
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


def _remote(app: DocsApp) -> bool:
    service = app.author_review
    return bool(
        service and isinstance(service.transport, GitHubReviewTransport) and not service.public_path
    )


def _managed(app: DocsApp) -> bool:
    return bool(
        app.author_review
        and isinstance(app.author_review.transport, GitHubReviewTransport)
        and app.author_review.transport.delivery_token
    )


def _plan(
    app: DocsApp, slug: str, copy: dict[str, str] | None, *, saved: bool, stamp: str
) -> _Change:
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
    if state == "public" and source == snapshot.source and not saved:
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
        if stamp:
            updated["updated_at"] = stamp
            updated["published_at"] = meta.get("published_at", stamp)
            updated["draft"] = False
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
    if stamp:
        version = source_revision(version + source_revision(source))
    return _Change(
        after, snapshot, source, version, copy or {}, impact["surfaces"], state == "public"
    )


def _list(app: DocsApp, db: sqlite3.Connection, owner: str) -> dict[str, Any]:
    copies = _copies(app)
    pages = []
    remote = _remote(app)
    for node in app.catalog.nodes:
        state = visibility_state(node.meta)
        if (
            state == "draft" or (state == "public" and (node.slug in copies or remote))
        ) and _eligible(app, node):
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
                    "saved": state == "public" and node.slug not in copies,
                }
            )
    history = []
    for key, created, slugs in db.execute(
        "SELECT id,created,slugs FROM releases WHERE owner=? ORDER BY rowid DESC", (owner,)
    ):
        names = json.loads(slugs)
        nodes = [app.catalog.get_by_slug(s) for s in names]
        if all(n and _eligible(app, n) for n in nodes):
            history.append(
                {
                    "id": key,
                    "created": created,
                    "slugs": names,
                    "titles": [n.title for n in nodes if n],
                }
            )
    reviews = []
    if remote:
        for created, selection in db.execute(
            "SELECT created, selection FROM review_sets WHERE owner=? AND submitted=1 ORDER BY rowid DESC LIMIT 20",
            (owner,),
        ):
            versions = json.loads(selection)
            if all((n := app.catalog.get_by_slug(s)) and _eligible(app, n) for s in versions):
                reviews.append({"created": created, "versions": versions})
    return {
        "group_review": remote,
        "managed": _managed(app),
        "pages": sorted(pages, key=lambda p: (p["saved"], p["title"].casefold())),
        "history": history,
        "reviews": reviews,
    }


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


def _review_group(
    app: DocsApp,
    plans: list[_Change],
    db: sqlite3.Connection,
    fields: dict[str, str],
    owner: str,
    key: str,
) -> tuple[dict[str, Any], int]:
    service = app.author_review
    if not service or not _remote(app) or not isinstance(service.transport, GitHubReviewTransport):
        raise PermissionError
    transport = clone(service.transport)
    observe = fields["release"] != "submit"
    if transport.delivery_token:
        transport.source_base = delivery.source_base(db, transport, owner)
        service = AuthorReviewService(service.target, transport)
    elif len(plans) < 2 or fields["release"] not in ("submit", "status"):
        raise PermissionError
    root = app.repo_root.resolve()
    files = []
    for plan in plans:
        path = plan.snapshot.path.resolve()
        if (
            path != plan.snapshot.path
            or not path.is_relative_to(root)
            or app._browser_node_denial(plan.node, "submit_review") is not None
        ):
            raise PermissionError
        files.append((path.relative_to(root).as_posix(), plan.source))
    ordered = tuple(sorted(files))
    path_key, manifest = release_manifest(ordered) if len(plans) > 1 else ordered[0]
    receipt = service.submit(
        ReviewSubmission(
            repository=service.target.repository,
            base_ref=service.target.base_ref,
            source_key=path_key,
            slug="release",
            source_revision=source_revision(manifest),
            source_text=manifest,
            actor=app._browser_author_subject().actor,
            repository_path=path_key,
            files=ordered if len(plans) > 1 else (),
        ),
        status_only=observe,
    )
    if not receipt.ok:
        return {
            "error": receipt.diagnostics[0].message
            if receipt.diagnostics
            else "Check the GitHub review and retry."
        }, 409
    details: dict[str, Any] = receipt.to_dict()
    if receipt.state == "open" and receipt.pull_number and transport.preview_issuer:
        details["preview_url"], details["preview_token"] = transport.preview_issuer.issue(
            receipt.pull_number, receipt.head_commit, plans[0].node.url
        )
        details["full_site_preview"] = True
    if receipt.merged and observe:
        from furatena.catalog._studio_publication import verify_release

        details["deployment_status"], details["checks"] = verify_release(
            getattr(service.transport, "live_origin", ""), receipt, app, [p.node for p in plans]
        )
    if transport.delivery_token and observe:
        try:
            details["pages"] = [plan.node.title for plan in plans]
            delivery.delivery(
                db, transport, owner, key, receipt, details, fields, [p.node.url for p in plans]
            )
            if fields["release"] == "answer":
                if not details.get("can_check_answer"):
                    raise PermissionError
                details["answer"] = delivery.check_answer(
                    transport.live_origin,
                    receipt.merge_commit,
                    app,
                    [p.node for p in plans],
                    fields,
                )
        except PermissionError:
            raise
        except delivery.DeliveryError as exc:
            return {"error": str(exc)}, 409
        except (
            OSError,
            http.client.HTTPException,
            ValueError,
            KeyError,
            TypeError,
            RecursionError,
            AttributeError,
            IndexError,
        ):
            return {
                "error": "The live site did not confirm the operation. Check status before retrying."
            }, 503
    return {"ok": True, "review": details}, 200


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
    if (
        action in {"rollback", "publish", "submit", "deploy", "restore", "answer"}
        and fields.get("confirmed") != "1"
    ):
        return {"error": "Confirm the release action."}, 400
    if action == "rollback":
        _rollback(app, store, db, owner, fields.get("receipt", ""))
        return {"ok": True}, 200
    values = json.loads(fields.get("pages", "[]"))
    if action in ("restore", "recovery"):
        if not (
            _managed(app)
            and app.author_review
            and isinstance(app.author_review.transport, GitHubReviewTransport)
            and isinstance(values, dict)
            and 1 <= len(values) <= 20
            and all(isinstance(v, str) for v in values.values())
        ):
            raise PermissionError
        for slug in values:
            _snapshot(app, slug)
        try:
            return {
                "ok": True,
                "review": delivery.recovery_status(
                    db, app.author_review.transport, owner, values, fields
                ),
            }, 200
        except delivery.DeliveryError as exc:
            return {"error": str(exc)}, 409
        except (
            OSError,
            http.client.HTTPException,
            ValueError,
            KeyError,
            TypeError,
            RecursionError,
            AttributeError,
            IndexError,
        ):
            return {"error": "Check recovery status again when the live site is available."}, 503
    if (
        action not in {"review", "publish", "preview", "submit", "status", "deploy", "answer"}
        or not isinstance(values, dict)
        or not 1 <= len(values) <= 20
        or not all(isinstance(v, str) for v in values.values())
    ):
        return {"error": "Choose up to 20 pages."}, 400
    remote = _remote(app) and (len(values) >= 2 or _managed(app))
    if action in {"submit", "status", "deploy", "answer"} and not remote:
        raise PermissionError
    copies = _copies(app)
    stamp = ""
    key = ""
    if remote:
        # Reopening an unchanged set must reproduce the exact proposed front matter,
        # even after a lost response or server restart. Keep only hashes and timestamps.
        if not app.author_review or not isinstance(
            app.author_review.transport, GitHubReviewTransport
        ):
            raise PermissionError
        transport = app.author_review.transport
        inputs = [[transport.target.repository, transport.target.base_ref, transport.base]]
        for slug in sorted(values):
            _, snap = _snapshot(app, slug)
            inputs.append([slug, snap.revision, copies.get(slug)])
        key = source_revision(json.dumps(inputs, sort_keys=True))
        if action == "review":
            db.execute(
                "DELETE FROM review_sets WHERE owner=? AND submitted=0 AND rowid NOT IN (SELECT rowid FROM review_sets WHERE owner=? AND submitted=0 ORDER BY rowid DESC LIMIT 19)",
                (owner, owner),
            )
            db.execute(
                "INSERT OR IGNORE INTO review_sets VALUES (?,?,?,?,?,0)",
                (owner, key, int(time.time()), _now_iso(), "{}"),
            )
            db.commit()
        row = db.execute(
            "SELECT stamp FROM review_sets WHERE owner=? AND id=?", (owner, key)
        ).fetchone()
        if not row:
            raise _Changed
        if (
            action == "deploy"
            and not db.execute(
                "SELECT 1 FROM review_sets WHERE owner=? AND id=? AND submitted=1 AND selection=?",
                (owner, key, json.dumps(values, sort_keys=True)),
            ).fetchone()
        ):
            raise _Changed
        stamp = row[0]
    plans = []
    size = 0
    for slug, expected in values.items():
        plan = _plan(app, slug, copies.get(slug), saved=remote, stamp=stamp)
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
            "saved": p.source == p.snapshot.source,
            "issues": _issues(app, p.node, group),
            "surfaces": p.surfaces,
        }
        for p in plans
    ]
    if action == "review":
        target = app.author_review.target if remote and app.author_review else None
        return {
            "ok": True,
            "pages": pages,
            "repository": target.repository if target else "",
            "base": target.base_ref if target else "",
        }, 200
    if any(i["blocking"] for p in pages for i in p["issues"]):
        return {"error": "Resolve the blocking issues before publishing."}, 422
    if action in {"submit", "status", "deploy", "answer"}:
        result, status = _review_group(app, plans, db, fields, owner, key)
        if status == 200 and action == "submit":
            db.execute(
                "UPDATE review_sets SET submitted=1, selection=? WHERE owner=? AND id=?",
                (json.dumps(values, sort_keys=True), owner, key),
            )
        return result, status
    if any(p.source == p.snapshot.source for p in plans):
        return {"error": "Saved pages can only be included in a GitHub review."}, 422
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
            db.execute("""CREATE TABLE IF NOT EXISTS review_sets (
                owner TEXT, id TEXT, created INTEGER, stamp TEXT, selection TEXT, submitted INTEGER,
                PRIMARY KEY(owner,id))""")
            if _managed(app):
                delivery.install(db)
            db.execute("DELETE FROM review_sets WHERE created <= ?", (time.time() - _TTL,))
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
        return {"error": "These pages changed. Select them again to review the latest edits."}, 409
    except OverflowError:
        return {"error": "Keep each page within 512 KiB and the release within 2 MiB."}, 413
    except OSError, sqlite3.Error:
        return {"error": "Check permissions for the source and private state folders."}, 503
    except ValueError, TypeError, RecursionError:
        return {"error": "Check page content and paths before continuing."}, 422
