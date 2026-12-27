"""Read-only, page-scoped public output comparisons for Studio."""

from __future__ import annotations

from dataclasses import replace
from difflib import SequenceMatcher
from typing import TYPE_CHECKING, Any

from furatena.catalog.access import AccessPermission, AccessSubject, visibility_state
from furatena.catalog.authoring import _transition_metadata, author_read_source, author_transition
from furatena.catalog.chunks import chunk_node
from furatena.catalog.content_ir import content_ir_to_toc
from furatena.catalog.edition_lifecycle import lifecycle_statuses
from furatena.catalog.export import (
    _edition_status,
    _llms_entry,
    _llms_full_entry,
    _search_entry,
    page_markdown,
)
from furatena.catalog.i18n import resolve_page_lang, resolve_translation_key, strip_locale_prefix
from furatena.catalog.loader import DocCatalog, _infer_section
from furatena.catalog.node_text import node_document
from furatena.catalog.render import DocsRenderer
from furatena.catalog.rewrites import redirect_paths
from furatena.catalog.sources.parse import parse_source_text
from furatena.catalog.text import derive_search_content

if TYPE_CHECKING:
    from furatena.catalog.docs_app import DocsApp
    from furatena.catalog.models import DocNode


def _page(app: DocsApp, node: DocNode, source: str) -> DocNode:
    """Parse a buffer without indexing it or resolving includes from the filesystem."""
    meta, body = parse_source_text(source, content_format=node.content_format)
    if not body.strip():
        raise ValueError("Missing body")
    if "[[" in body and node.mount == app.catalog.default_mount.id:
        # Match the public loader without scanning the draft directory or reading includes.
        from furatena.catalog.author_review import resolve_studio_wikilinks

        urls = {
            n.slug: n.url
            for n in app.catalog.nodes
            if n.mount == node.mount and app.catalog.can_access_node(n, AccessSubject.anonymous())
        }
        body = resolve_studio_wikilinks(body, urls, node.content_format)
    document, ir = DocsRenderer().parse(body)
    text, sections = derive_search_content(ir, document, source=body)
    order = meta.get("order")
    i18n = app.config.i18n
    lang = resolve_page_lang(meta, config=i18n, slug=node.slug)
    translation = resolve_translation_key(meta, slug=node.slug, lang=lang, config=i18n)
    return replace(
        node,
        meta=meta,
        title=str(meta.get("title") or node.slug.rsplit("/", 1)[-1].replace("-", " ").title()),
        description=str(meta.get("description") or ""),
        section=str(meta.get("section") or _infer_section(strip_locale_prefix(node.slug, i18n))),
        tags=frozenset(meta.get("tags") or ()),
        layout=str(meta.get("layout") or meta.get("kind") or meta.get("type") or "doc"),
        weight=DocCatalog._coerce_weight(order if order is not None else meta.get("weight")),
        lang=lang,
        translation_key=translation,
        body_md=body,
        body_html="",
        body_text=text,
        sections=sections,
        toc=content_ir_to_toc(ir),
        ast_json=document,
        content_ir=ir,
    )


def _add_section(fields: dict[str, str], label: str, text: str) -> None:
    # A heading named “Summary” can share the synthetic summary chunk's ID.
    key = label
    index = 1
    while key in fields:
        index += 1
        key = f"{label} ({index})"
    fields[key] = text


def _records(app: DocsApp, node: DocNode) -> dict[str, dict[str, str]]:
    catalog = app.catalog
    anonymous = AccessSubject.anonymous()
    website: dict[str, str] = {}
    search: dict[str, str] = {}
    ai: dict[str, str] = {}
    document = node_document(node)
    if catalog.can_access_node(node, anonymous, permission=AccessPermission.READ):
        website = {
            "Address": node.url,
            "Title": node.title,
            "Description": node.description,
            "Navigation label": node.nav_title,
            "Order": str(node.weight),
            "Layout": node.layout,
            "Redirects": "\n".join(redirect_paths(node)),
            "Page Markdown": node.body_md,
        }
    if (
        catalog.can_access_node(node, anonymous, permission=AccessPermission.SEARCH)
        and _edition_status(catalog, node) in lifecycle_statuses()
    ):
        entry = _search_entry(catalog, node, document, "", app.config.profiles)
        search = {
            "Title": entry["title"],
            "Description": entry["description"],
            "Snippet": entry["snippet"],
            "Section": entry["section"],
            "Tags": ", ".join(entry["tags"]),
            "Language": entry["lang"],
            "Translation key": entry.get("translation_key", ""),
            "Profile": entry.get("profile", ""),
        }
        for section in entry.get("sections", ()):
            anchor = section["anchor"]
            text = "\n".join(
                part
                for part in (
                    f"H{section['depth']} · {section['heading']}" if section["heading"] else "",
                    section["body"],
                    section.get("role"),
                    ", ".join(section.get("role_terms", ())),
                )
                if part
            )
            _add_section(search, "#" + anchor if anchor else "Introduction", text)
    if catalog.can_access_node(node, anonymous, permission=AccessPermission.EXPORT):
        ai["llms.txt"] = _llms_entry(node)
        ai["llms-full.txt"] = "\n".join(_llms_full_entry(catalog, node, document))
        ai["Markdown download"] = page_markdown(node, catalog)
    if catalog.can_access_node(node, anonymous, permission=AccessPermission.RETRIEVE):
        for chunk in chunk_node(node):
            label = "Retrieval · " + chunk.chunk_id.removeprefix(node.node_id)
            _add_section(ai, label, f"{chunk.heading}\n{chunk.text}")
    return {"Website": website, "Search": search, "AI": ai}


def _compare(name: str, before: dict[str, str], after: dict[str, str]) -> dict[str, Any]:
    if not before:
        state = "Added" if after else "Excluded"
    elif not after:
        state = "Removed"
    else:
        state = "Updated" if before != after else "Unchanged"
    fields = []
    for key in dict.fromkeys((*before, *after)):
        old, new = before.get(key), after.get(key)
        if old == new and not new:
            continue
        field: dict[str, Any] = {"name": key, "before": old, "after": new}
        if old and new and old != new:
            a, b = old.split("\n"), new.split("\n")
            # Bound work for pathological files. Large records still show both sides.
            if len(a) * len(b) <= 4_000_000:
                field["edits"] = [
                    [a[i:j], b[start:end]]
                    for tag, i, j, start, end in SequenceMatcher(None, a, b).get_opcodes()
                    if tag != "equal"
                ]
        fields.append(field)
    return {"name": name, "state": state, "fields": fields}


def studio_impact(
    app: DocsApp, node: DocNode, revision: str, operation: str, source: str, baseline: str
) -> tuple[dict[str, Any], int]:
    """Never accept a client-supplied comparison as the basis for a visibility change."""
    subject = app._browser_author_subject()
    if not app._studio_editable(node, subject):
        return {"error": "This page cannot be edited in Studio."}, 403
    if operation not in ("edit", "publish", "unpublish"):
        return {"error": "Unknown comparison."}, 400
    mounts = tuple(app.catalog.mounts)
    read, saved = author_read_source(
        node.slug, mounts=mounts, subject=subject, mount_id=node.mount, store=app.author_store
    )
    if not read.ok or saved is None:
        return {"error": "Cannot read this page."}, 403
    if not revision or revision != read.source_revision:
        return {"error": "Page changed. Reload before reviewing."}, 409
    if any(len(value.encode()) > 512 * 1024 for value in (saved, source, baseline)):
        return {"error": "Review supports pages up to 512 KiB."}, 413

    try:
        current = _page(app, node, saved)
        if not app.catalog.can_access_node(current, subject, permission=AccessPermission.PUBLISH):
            return {"error": "Publication inspection requires publisher access."}, 403
        before = after = current
        if operation == "edit":
            if baseline and baseline != saved:
                before = _page(app, node, baseline)
            if source != saved:
                after = _page(app, node, source)
        else:
            candidate = current
            if baseline or (source != saved and operation != "publish"):
                return {"error": "Update the file before changing visibility."}, 409
            if source != saved:
                candidate = _page(app, node, source)
                if (
                    visibility_state(current.meta) != "draft"
                    or visibility_state(candidate.meta) != "draft"
                    or not app.catalog.can_access_node(
                        candidate, subject, permission=AccessPermission.PUBLISH
                    )
                ):
                    return {"error": "Review the file permissions before publishing."}, 409
            plan = author_transition(
                operation,
                node.slug,
                mounts=mounts,
                subject=subject,
                mount_id=node.mount,
                expected_revision=revision,
                dry_run=True,
                store=app.author_store,
            )
            if not plan.ok or plan.source_revision != revision:
                return {"error": "Cannot change this revision. Reload and retry."}, 409
            meta, _ = _transition_metadata(candidate.meta, operation)
            after = replace(candidate, meta=meta, ast_json=candidate._ast_payload)
        left = _records(app, before)
        right = left if before is after else _records(app, after)
    except Exception:
        # The renderer and source adapters can include paths and source in diagnostics.
        return {"error": "Cannot compare this page. Check the Markdown and metadata."}, 422

    if operation == "publish" and not right["Website"]:
        return {"error": "Access rules still restrict this page."}, 422
    return {
        "revision": revision,
        "visibility": visibility_state(current.meta),
        "surfaces": [_compare(name, fields, right[name]) for name, fields in left.items()],
    }, 200
