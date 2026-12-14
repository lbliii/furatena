"""Request-local settings operations for the signed author session.

Each proposal covers one settings document. Immutable review IDs bind the proposed bytes,
the site, the proposer and the exact source revision. The existing POSIX store
serializes target replacement across cooperating threads and processes.
"""

from __future__ import annotations

import base64
import hashlib
import json
from html import escape
from pathlib import Path
from typing import Any

import yaml
from chirp.http.response import Response

from furatena.catalog.access import AccessRole, AccessSubject
from furatena.catalog.author_store import (
    AuthorSourceConflict,
    FilesystemAuthorMutationStore,
    source_revision,
)
from furatena.catalog.brand import (
    FAMILIES,
    PAIRS,
    SOCIAL_PATTERNS,
    SYSTEM_PAGES,
    brand_from_data,
    kit_files,
    public_kit,
    resolve_rules,
    starter_brand,
    upload_asset,
)
from furatena.catalog.config import DocsConfig
from furatena.catalog.presentation_pack import resolve_presentation
from furatena.catalog.settings_store import (
    check_path,
    mapping,
    parse_settings,
    read_source,
    save_source,
)
from furatena.catalog.standards import check_draft, guidance, starter_library, validate_library

_ASSETS = Path(__file__).parent / "settings_assets"
_HEADERS = (
    ("Cache-Control", "private, no-store"),
    ("X-Robots-Tag", "noindex, nofollow"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "no-referrer"),
    ("X-Content-Type-Options", "nosniff"),
)


def _response(data: Any, status: int = 200) -> Response:
    return Response(
        json.dumps(data, ensure_ascii=False),
        content_type="application/json; charset=utf-8",
        headers=_HEADERS,
        status=status,
    )


def screen(resource: str, token: str) -> Response:
    if resource in ("settings.css", "settings.js"):
        kind = "text/css" if resource.endswith(".css") else "application/javascript"
        return Response(
            (_ASSETS / resource).read_text(),
            content_type=kind + "; charset=utf-8",
            headers=_HEADERS,
        )
    if resource:
        return _response({"error": "Unknown settings asset."}, 404)
    html = (_ASSETS / "index.html").read_text().replace("@csrf", escape(token, quote=True))
    return Response(html, content_type="text/html; charset=utf-8", headers=_HEADERS)


def _proposal_path(path: Path, proposal_id: str) -> Path:
    if len(proposal_id) != 64 or not all(c in "abcdef0123456789" for c in proposal_id):
        raise ValueError("Select a saved proposal to review.")
    target = path.parent / ".proposals" / (proposal_id + ".json")
    check_path(target)
    return target


def _current(path: Path, config: DocsConfig) -> tuple[str, dict[str, Any]]:
    if not path.exists():
        if path == config.brand_path:
            if config.brand and not path.with_name("starter.yaml").is_file():
                raise FileNotFoundError
            return "", starter_brand(path, config.site.name)
        return "", starter_library()
    source = read_source(path)
    return source_revision(source), parse_settings(source)


def _review_context(config: DocsConfig) -> dict[str, Any]:
    return {
        "independent": config.settings_review,
        "layout": config.presentation.layout,
        "theme": config.theme.id,
        "skin": config.theme.use,
        "language": config.i18n.default_language,
        **(
            {"starter": source_revision(read_source(config.brand_path.with_name("starter.yaml")))}
            if config.brand_path
            and not config.brand_path.exists()
            and config.brand_path.with_name("starter.yaml").is_file()
            else {}
        ),
    }


def _drafts(path: Path, revision: str, config: DocsConfig) -> list[dict[str, str]]:
    directory = path.parent / ".proposals"
    if directory.is_symlink():
        raise ValueError("Use a real proposal directory.")
    rows = []
    for item in sorted(directory.glob("*.json"), key=lambda p: p.stat().st_mtime_ns, reverse=True):
        entry = json.loads(read_source(item))
        if (
            entry.get("base") == revision
            and entry.get("identity") == config.identity.to_meta()
            and entry.get("file") == path.name
            and entry.get("context") == _review_context(config)
        ):
            rows.append({"id": item.stem, "actor": entry["actor"]})
    return rows


def _view(config: DocsConfig, user: AccessSubject) -> dict[str, Any]:
    admin = user.has_role_at_least(AccessRole.ADMIN)
    meta = config.identity
    result: dict[str, Any] = {
        "admin": admin,
        "actor": user.actor,
        "name": config.site.name,
        "site": meta.site,
        "team": meta.workspace,
        "guidance": guidance(config, user),
        "pairs": PAIRS,
        "families": FAMILIES,
        "independent": config.settings_review,
    }
    for kind, path in (("brand", config.brand_path), ("standards", config.standards_path)):
        if not path or (not admin and kind == "standards"):
            continue
        revision, doc = _current(path, config)
        if admin:
            result[kind] = {
                "revision": revision,
                "data": doc,
                "yaml": yaml.safe_dump(doc, sort_keys=False, allow_unicode=True),
                "drafts": _drafts(path, revision, config),
            }
        elif (
            kind == "brand"
            and "governance" in doc
            and meta.workspace in user.teams
            and user.has_role_at_least(AccessRole.CONTRIBUTOR)
        ):
            rules = resolve_rules(doc, meta.site, meta.workspace)[meta.site]
            group = doc["governance"]["teams"][meta.workspace]
            result["brand"] = {
                "revision": revision,
                "rules": rules,
                "effective": public_kit(
                    brand_from_data(path, doc, site=meta.site, team=meta.workspace)
                ),
                "overrides": doc["governance"]["sites"][meta.site].get("overrides", {}),
            }
            if user.has_role_at_least(AccessRole.PUBLISHER):
                result["brand"]["team_settings"] = group
                result["brand"]["organization"] = doc["governance"]["rules"]
        if kind == "brand" and "brand" in result:
            kit = brand_from_data(path, doc, site=meta.site, team=meta.workspace)
            view: dict[str, Any] = mapping(result["brand"].get("effective", doc), "brand")
            files = {}
            for field in ("logo", "dark_logo", "favicon"):
                if name := view["identity"].get(field):
                    files[name] = getattr(kit, field)
            result["brand"]["slots"] = resolve_presentation(config).record.artwork_slots()
            for role, image in kit.artwork:
                files[view["artwork"][role]["src"]] = image.src
            result["brand"]["system_pages"] = SYSTEM_PAGES
            if admin:
                result["brand"]["social_patterns"] = SOCIAL_PATTERNS
                if kit.social_image:
                    files[view["social_image"]] = kit.social_image
            for name, page in kit.system_pages:
                if page.src:
                    files[view["system_pages"][name]["src"]] = page.src
            for family, url in kit.fonts:
                files[view["font_files"][family]] = url
            result["brand"]["previews"] = files
    return result


def _social_samples(config: DocsConfig) -> dict[str, str]:
    """Render a draft privately. Never materialize an unapproved kit in the served cache."""
    from tempfile import TemporaryDirectory

    from furatena.catalog.seo_cards import render_images, sample_card
    from furatena.catalog.seo_theme import social_theme
    from furatena.catalog.theme import DocsTheme

    with TemporaryDirectory() as folder:
        theme = DocsTheme.from_docs_config(config, state_root=Path(folder))
        card = sample_card(config, social_theme(config, theme))
        return {fmt: base64.b64encode(data).decode() for fmt, data in render_images(card).items()}


def _validate(
    kind: str, config: DocsConfig, path: Path, doc: dict[str, Any], *, preview_social: bool = False
) -> dict[str, Any]:
    if kind == "standards":
        validate_library(doc)
        return {}
    meta = config.identity
    kit = brand_from_data(path, doc, site=meta.site, team=meta.workspace)
    record = resolve_presentation(config).record
    record.validate_artwork(kit)
    assets = {key: hashlib.sha256(data).hexdigest() for key, data in kit_files(path, doc).items()}
    impacts = {}
    if "governance" in doc:
        impacts = resolve_rules(doc, meta.site, meta.workspace)
    details: dict[str, Any] = {"impact": impacts, "assets": assets}
    if preview_social:
        details["social"] = _social_samples(config.with_brand(kit))
    if record.artwork_slots():
        details["artwork"] = record.artwork_slots()
    return details


def _restrict(
    config: DocsConfig, user: AccessSubject, doc: dict[str, Any], patch: dict[str, Any]
) -> None:
    meta = config.identity
    if (
        "governance" not in doc
        or meta.workspace not in user.teams
        or not user.has_role_at_least(AccessRole.CONTRIBUTOR)
    ):
        raise PermissionError
    policy = doc["governance"]
    if "team_settings" in patch:
        if not user.has_role_at_least(AccessRole.PUBLISHER):
            raise PermissionError
        policy["teams"][meta.workspace] = mapping(
            patch["team_settings"], "team_settings", "defaults allow lock"
        )
    if "overrides" in patch:
        policy["sites"][meta.site]["overrides"] = mapping(
            patch["overrides"], "overrides", "accent headings"
        )


def _check_revisions(doc: dict[str, Any], old: dict[str, Any], actor: str) -> None:
    for name, entry in doc["entries"].items():
        previous = old["entries"].get(name)
        if entry != previous:
            entry["revision"] = previous["revision"] + 1 if previous else 1
            entry["owner"] = actor


def _change(config: DocsConfig, user: AccessSubject, payload: dict[str, Any]) -> dict[str, Any]:
    action = payload.get("action")
    admin = user.has_role_at_least(AccessRole.ADMIN)
    if action == "check":
        return {
            "missing": check_draft(
                config, user, str(payload.get("uri", "")), str(payload.get("source", ""))
            )
        }
    if action == "read":
        return _view(config, user)
    kind = payload.get("kind")
    if kind not in ("brand", "standards"):
        raise ValueError("Choose brand or standards.")
    path = config.brand_path if kind == "brand" else config.standards_path
    if not path or (not admin and (kind != "brand" or action != "propose")):
        raise PermissionError
    check_path(path)
    revision, old = _current(path, config)
    if action == "upload" and kind == "brand":
        name = upload_asset(
            path.parent,
            str(payload.get("name", "")),
            str(payload.get("bytes", "")),
            font=payload.get("font") is True,
        )
        return {"path": name}
    if action == "history":
        history = path.parent / ".history" / path.name
        if history.is_symlink() or history.parent.is_symlink():
            raise ValueError("Choose a local settings history.")
        cursor = revision
        records = {
            "sha256:" + row["result"]: row
            for row in (json.loads(read_source(p)) for p in sorted(history.glob("*.json")))
        }
        rows = []
        seen = set()
        while cursor in records and cursor not in seen:
            seen.add(cursor)
            item = records[cursor]
            if not item["previous"]:
                break
            cursor = item["previous"]
            if payload.get("restore") == cursor:
                return {"data": parse_settings(item["source"])}
            rows.append({"revision": cursor, "actor": item["actor"]})
        return {"history": rows}
    if revision != payload.get("revision"):
        raise ValueError("The approved source changed. Reload before continuing.")
    if action in ("review", "approve"):
        proposal_id = str(payload.get("id", ""))
        text = read_source(_proposal_path(path, proposal_id))
        if hashlib.sha256(text.encode()).hexdigest() != proposal_id:
            raise ValueError("Proposal content changed. Submit a fresh draft.")
        proposal = json.loads(text)
        if (
            proposal["identity"] != config.identity.to_meta()
            or proposal["base"] != revision
            or proposal["file"] != path.name
            or proposal.get("context") != _review_context(config)
        ):
            raise ValueError("This proposal no longer matches the site or source. Reload.")
        source = proposal["source"]
        doc = parse_settings(source)
        details = _validate(kind, config, path, doc)
        if details != proposal["details"]:
            raise ValueError("The referenced assets changed. Submit a new proposal.")
        if action == "review":
            return {"data": doc, "yaml": source, "actor": proposal["actor"], **details}
        if config.settings_review and proposal["actor"] == user.actor:
            raise PermissionError
        if payload.get("confirmed") is not True:
            raise ValueError("Confirm the reviewed change before applying.")
        return {"revision": save_source(path, source, revision, actor=user.actor)}
    if action not in ("preview", "propose", "download"):
        raise ValueError("Choose preview, propose or approve.")
    if admin:
        raw = payload.get("yaml")
        doc = parse_settings(
            raw if isinstance(raw, str) else json.dumps(payload.get("data"), ensure_ascii=False)
        )
    else:
        doc = old
        _restrict(
            config, user, doc, mapping(payload.get("data"), "site patch", "overrides team_settings")
        )
    details = _validate(
        kind,
        config,
        path,
        doc,
        preview_social=action == "preview" and payload.get("social") is True,
    )
    if kind == "standards":
        _check_revisions(doc, old, user.actor)
    source = yaml.safe_dump(doc, allow_unicode=True, sort_keys=False)
    if action == "download" and kind == "brand":
        from io import BytesIO
        from zipfile import ZipFile, ZipInfo

        output = BytesIO()
        with ZipFile(output, "w") as archive:
            archive.writestr(ZipInfo("brand/" + path.name), source.encode())
            for name, data in sorted(kit_files(path, doc).items()):
                archive.writestr(ZipInfo("brand/" + name), data)
        return {"archive": base64.b64encode(output.getvalue()).decode()}
    if action == "preview" or action == "download":
        return {"data": doc, "yaml": source, **details}
    record = json.dumps(
        {
            "base": revision,
            "identity": config.identity.to_meta(),
            "actor": user.actor,
            "file": path.name,
            "context": _review_context(config),
            "source": source,
            "details": details,
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    if len(record.encode()) > 4_000_000:
        raise ValueError("Split the settings file into a smaller library.")
    digest = hashlib.sha256(record.encode()).hexdigest()
    target = _proposal_path(path, digest)
    if not target.exists():
        FilesystemAuthorMutationStore().create(target, record)
    return {"id": digest}


def operate(config: DocsConfig, user: AccessSubject, payload: object, *, managed: bool) -> Response:
    if not user.has_role_at_least(AccessRole.READER):
        return _response({"error": "Sign in to the author workspace."}, 403)
    try:
        command = mapping(payload, "settings request")
        if managed and command.get("action") not in (
            "read",
            "review",
            "preview",
            "history",
            "check",
            "download",
        ):
            return _response(
                {"error": "This deployment is read-only. Update the source repository."}, 403
            )
        return _response(_change(config, user, command))
    except PermissionError:
        return _response(
            {
                "error": "Ask the site administrator or a different authorized reviewer to make this change."
            },
            403,
        )
    except FileNotFoundError, AuthorSourceConflict:
        return _response(
            {"error": "Settings or assets changed. Reload and review the current files."}, 409
        )
    except (ValueError, TypeError, RecursionError) as exc:
        return _response(
            {
                "error": str(exc)
                if isinstance(exc, ValueError)
                else "Use a well-formed settings document."
            },
            422,
        )
