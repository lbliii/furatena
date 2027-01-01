"""Detect protected content canaries in public export artifacts."""

from __future__ import annotations

import gzip
import html
import json
import re
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote, unquote_to_bytes

from furatena.catalog.exceptions import ExportError


@dataclass(frozen=True, slots=True)
class VisibilityCanary:
    """Unique protected-source tokens that must never reach public output."""

    source_path: str
    boundary: str
    tokens: tuple[str, ...]
    # Route context is only populated for catalog-derived identities.
    # Explicit tokens and protected prose retain literal matching.
    route_slug: str = ""
    route_url: str = ""
    public_history: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class VisibilityLeakFinding:
    """One protected token found in a public artifact."""

    artifact: Path
    source_path: str
    boundary: str
    token: str

    def format(self) -> str:
        return (
            f"{self.artifact}: leaked {self.boundary} content from {self.source_path} "
            f"(matched {self.token!r})"
        )


@dataclass(frozen=True, slots=True)
class VisibilityAuditReport:
    """Result of scanning a public artifact tree for protected canaries."""

    output_dir: Path
    canaries: tuple[VisibilityCanary, ...]
    scanned_artifacts: int
    findings: tuple[VisibilityLeakFinding, ...]

    @property
    def ok(self) -> bool:
        return not self.findings


class StaticExportVisibilityError(ExportError):
    """Raised when protected source content appears in public artifacts."""

    def __init__(self, report: VisibilityAuditReport) -> None:
        super().__init__(
            f"public artifact visibility audit found {len(report.findings)} leak(s)",
            path=report.output_dir,
            operation="visibility_audit",
        )
        self.report = report


def _boundary(meta: dict[str, Any]) -> str:
    from furatena.catalog.access import visibility_state

    visibility = visibility_state(meta)
    if visibility == "draft" or bool(meta.get("draft")):
        return "draft"
    if visibility == "archived" or bool(meta.get("archived_at")):
        return "archived"
    if visibility == "private":
        return "private"
    return "protected"


def _candidate_tokens(record: Any) -> list[str]:
    meta = record.meta
    values = [record.url, record.slug, record.source_path, str(meta.get("title") or "")]
    for line in record.body.splitlines():
        candidate = line.strip().strip("#").strip()
        if 12 <= len(candidate) <= 240:
            values.append(candidate)
    return [value.strip() for value in values if len(value.strip()) >= 6]


def visibility_canaries(catalog: Any) -> tuple[VisibilityCanary, ...]:
    """Derive unique canaries for every source excluded by public policy."""
    from furatena.catalog.lifecycle import lifecycle_records

    records, _errors = lifecycle_records(catalog)
    return _source_canaries(catalog, records)


def _source_canaries(catalog: Any, records: list[Any]) -> tuple[VisibilityCanary, ...]:
    from furatena.catalog.access import is_public_meta

    # Only the export-authorized projection can establish that another
    # edition of this exact document is public.
    histories: dict[tuple[str, str, str], list[str]] = {}
    projection = getattr(catalog, "edition_projection", None)
    if callable(projection) and any(not is_public_meta(r.meta) for r in records):
        for page in projection().pages:
            if page.edition != "latest":
                key = (page.mount, page.slug, page.source_path)
                histories.setdefault(key, []).append(page.url)
    allowed = {
        (record.mount, record.source_path) for record in records if is_public_meta(record.meta)
    }
    return projection_canaries(records, allowed, histories)


def projection_canaries(
    records: list[Any],
    allowed: set[tuple[str, str]],
    histories: dict[tuple[str, str, str], list[str]],
) -> tuple[VisibilityCanary, ...]:
    """Find excluded tokens that do not also appear in the intended audience."""
    if all((r.mount, r.source_path) in allowed for r in records):
        return ()
    public_text = "\n".join(
        "\n".join(
            (
                record.url,
                record.slug,
                record.source_path,
                str(record.meta.get("title") or ""),
                record.body,
            )
        )
        for record in records
        if (record.mount, record.source_path) in allowed
    )
    canaries: list[VisibilityCanary] = []
    for record in records:
        if (record.mount, record.source_path) in allowed:
            continue
        candidates = _candidate_tokens(record)
        tokens = tuple(dict.fromkeys(token for token in candidates if token not in public_text))
        if tokens:
            canaries.append(
                VisibilityCanary(
                    source_path=record.source_path,
                    boundary=_boundary(record.meta),
                    tokens=tokens,
                    route_slug=record.slug if candidates.count(record.slug) == 1 else "",
                    route_url=record.url if candidates.count(record.url) == 1 else "",
                    public_history=tuple(
                        histories.get((record.mount, record.slug, record.source_path), ())
                    ),
                )
            )
    return tuple(canaries)


def _pdf_text(path: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(path)
    parts = [str(key) + "=" + str(value) for key, value in (reader.metadata or {}).items()]
    parts.extend(page.extract_text() or "" for page in reader.pages)
    return "\n".join(parts)


def _inventory_text(path: Path) -> str:
    from furatena.catalog.inventories.sphinx import parse_objects_inv_bytes

    entries = parse_objects_inv_bytes(path.read_bytes(), inventory_id=path.parent.name)
    return json.dumps(
        [
            {
                "name": item.name,
                "display_name": item.display_name,
                "uri": item.uri,
                "domain": item.domain,
                "objtype": item.objtype,
            }
            for item in entries
        ],
        ensure_ascii=False,
    )


def _reader_index_text(path: Path) -> str:
    # Each projection contains a subset of the public response plus offsets.
    # Bound inflation by the source size, allowing overhead for small catalogs.
    source = path.parent.parent / "search.json"
    limit = max(1024 * 1024, 2 * source.stat().st_size if source.is_file() else 0)
    try:
        with gzip.open(path, "rb") as stream:
            payload = stream.read(limit + 1)
        if len(payload) > limit:
            msg = "compressed index exceeds its search response budget"
            raise ValueError(msg)
        return payload.decode("utf-8")
    except (OSError, EOFError, ValueError, zlib.error) as exc:
        raise ExportError(
            f"Cannot inspect compressed search artifact {path.name}. Rebuild the search index.",
            path=path,
            operation="scan_visibility_leaks",
        ) from exc


def _artifact_text(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        try:
            return _pdf_text(path)
        except Exception:
            return path.read_bytes().decode("utf-8", errors="replace")
    if path.suffix.lower() == ".inv":
        try:
            return _inventory_text(path)
        except Exception:
            return path.read_bytes().decode("utf-8", errors="replace")
    return path.read_bytes().decode("utf-8", errors="replace")


def _token_forms(token: str) -> tuple[str, ...]:
    return tuple(
        dict.fromkeys(
            (
                token,
                html.escape(token),
                json.dumps(token, ensure_ascii=False)[1:-1],
                quote(token, safe="/:"),
            )
        )
    )


def _contains_slug(text: str, slug: str, suffix: str) -> bool:
    """Match route segments, relative targets and record values, not property names."""
    if slug not in text:
        return False
    word = re.escape(slug)
    # Full routes and source paths have their own literal canaries. Also
    # catch a trailing path segment, a node ID, or a relative URL.
    end = r"""(?=$|[/#?&)"'<>\s]|\.(?:html?|md|txt)\b)"""
    if re.search(rf"(?:^|[/:]){word}{end}", text):
        return True
    if suffix == ".css":
        # The author theme styles lifecycle badges by state. Only remove
        # exact selectors, never href selectors, url() targets or paths.
        state = rf"""\[\s*data-author-(?:state|visibility)\s*=\s*(["']?){word}\1\s*\]"""
        text = re.sub(state, "", text)
    if suffix in {".css", ".js", ".mjs"}:
        # Property names and stylesheet declarations aren't route values.
        target = (
            r"""(?:=|\b(?:url|fetch|import|open)\("""
            r"""|\b(?:slug|url|href|src|path)["']?\s*:)\s*["']?"""
        )
        return bool(re.search(target + word + end, text))
    # JSON keys and dotted property names aren't values. Include quoted
    # targets, Markdown destinations, plain text and escaped JSON in HTML.
    # In HTML and JSON a bare word inside a sentence is not a route.
    # Keep value boundaries (including padded attributes) and references
    # with an explicit delimiter. Plain text artifacts stay conservative.
    start = r"""(?:^|[>\s=("'\[])"""
    if suffix in {".html", ".htm", ".json"}:
        start = rf"""(?:(?:^|[>=("'\[])\s*|\s(?={word}(?!\s)))"""
    value = rf"""{start}{word}{end}(?!["']\s*:)"""
    return bool(re.search(value, html.unescape(text)))


def _without_public_routes(text: str, routes: tuple[str, ...]) -> str:
    """Exclude only the historical page and its own download aliases."""
    for route in routes:
        stem = route.strip("/")
        if not stem or stem not in text:
            continue
        pattern = (
            rf"(?<![\w.-]){re.escape(stem)}"
            r"""(?:/index\.(?:html|md|txt)|/|\.md)?(?=$|[?#"'<>\s)])"""
        )
        text = re.sub(pattern, " ", text)
    return text


def _matches(canary: VisibilityCanary, token: str, text: str, routes: str, path: Path) -> bool:
    slug = canary.route_slug
    if token not in (slug, canary.route_url, canary.source_path) or not slug:
        return any(form in text for form in _token_forms(token))
    if token.isascii() and "%" not in token:
        text = routes
    if token not in text and token.isascii() and token.isidentifier():
        return False
    if canary.public_history:
        text = _without_public_routes(text, canary.public_history)
        # Only the edition projection and an actual public historical page
        # carry the shared identity as metadata. A latest URL is still private.
        projection = path.as_posix() == "edition-projection.json"
        historical_page = any(
            path.as_posix() == f"{route.strip('/')}/index.html" for route in canary.public_history
        )
        if projection and token in (slug, canary.source_path):
            field = "slug" if token == slug else "source_path"
            text = re.sub(rf'"{field}"\s*:\s*{re.escape(json.dumps(token))}', "", text)
        if historical_page and token == slug:
            # The docs shell records this public edition's own identity on
            # the body. Keep every link and other attribute in the scan.
            text = re.sub(
                rf'(<body\b[^>]*?\s)data-fura-slug="{re.escape(slug)}"(?=[\s>])',
                r"\1",
                text,
                count=1,
            )
        if token == slug and (projection or historical_page):
            # An edition-qualified node ID or a page's own slug is not a
            # link. Check for current IDs, links and relative downloads.
            target = r"""(?:[=(]["']?|["']/|:latest:|["'](?:url|href|slug)["']\s*:\s*["'])"""
            return bool(re.search(target + re.escape(token) + r"""(?=$|[/#?"')<>\s])""", text))
    if token == slug and token.isascii() and token.isidentifier():
        return _contains_slug(text, token, path.suffix.lower())
    return any(form in text for form in _token_forms(token))


_PERCENT_ESCAPE = re.compile(r"%[0-9A-Fa-f]{2}")


def _decode_routes(text: str) -> str:
    """Decode %XX escapes exactly like urllib.parse.unquote, without its per-part Python loop.

    Text with no real escape decodes to itself, so skip it. unquote_to_bytes works on
    UTF-8 bytes and matches unquote for every string that encodes as UTF-8; fall back
    to unquote if the text holds lone surrogates.
    """
    if not _PERCENT_ESCAPE.search(text):
        return text
    try:
        return unquote_to_bytes(text).decode("utf-8", errors="replace")
    except UnicodeEncodeError:
        return unquote(text)


def scan_visibility_leaks(
    output_dir: Path,
    canaries: tuple[VisibilityCanary, ...] | list[VisibilityCanary],
) -> VisibilityAuditReport:
    """Scan all generated files, including PDF and inventory payloads, for canaries."""
    root = output_dir.resolve()
    normalized_canaries = tuple(canaries)
    if not normalized_canaries:
        from furatena.catalog.packaging import _artifact_files

        return VisibilityAuditReport(root, (), sum(1 for _ in _artifact_files(root)), ())
    findings: list[VisibilityLeakFinding] = []
    scanned = 0
    check_routes = any(canary.route_slug for canary in normalized_canaries)
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        scanned += 1
        relative = path.relative_to(root)
        projection = relative.parent == Path("_search") and relative.suffix == ".bin"
        text = _reader_index_text(path) if projection else _artifact_text(path)
        # Apply the same JSON route rules while reporting the actual artifact.
        match_path = Path("search.json") if projection else relative
        # Decode route escapes once per artifact. Prose and explicit canaries
        # are always checked against the original text.
        routes = _decode_routes(text) if check_routes and "%" in text else text
        for canary in normalized_canaries:
            for token in canary.tokens:
                if _matches(canary, token, text, routes, match_path):
                    findings.append(
                        VisibilityLeakFinding(
                            artifact=relative,
                            source_path=canary.source_path,
                            boundary=canary.boundary,
                            token=token,
                        )
                    )
                    break
    unique = {
        (item.artifact, item.source_path, item.boundary, item.token): item for item in findings
    }
    return VisibilityAuditReport(
        output_dir=root,
        canaries=normalized_canaries,
        scanned_artifacts=scanned,
        findings=tuple(
            unique[key] for key in sorted(unique, key=lambda item: tuple(map(str, item)))
        ),
    )
