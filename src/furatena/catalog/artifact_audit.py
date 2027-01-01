"""Crawl static artifacts for broken or incorrectly scoped public URLs."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import unquote, urljoin, urlsplit
from xml.etree import ElementTree

_MARKDOWN_LINK_RE = re.compile(r"\[[^\]]*\]\((?P<url>[^)\s]+)(?:\s+[^)]*)?\)")
_HTML_URL_ATTRS = frozenset(
    {"action", "formaction", "href", "hx-get", "hx-post", "hx-push-url", "src"}
)
_URL_KEYS = frozenset(
    {
        "canonical_url",
        "href",
        "og_url",
        "page_url",
        "self",
        "url",
    }
)
_ARTIFACT_KEYS = frozenset({"artifacts", "paths"})


@dataclass(frozen=True, slots=True)
class ArtifactReference:
    """One URL or artifact path discovered in generated output."""

    source: Path
    referrer: str
    target: str
    kind: str
    requires_page_root: bool = False


@dataclass(frozen=True, slots=True)
class ArtifactAuditFinding:
    """One actionable static-artifact URL failure."""

    code: str
    message: str
    source: Path
    referrer: str
    target: str

    def format(self) -> str:
        return f"{self.code}: {self.source} ({self.referrer}) -> {self.target}: {self.message}"


@dataclass(frozen=True, slots=True)
class ArtifactAuditReport:
    """Stable result returned by :func:`audit_static_artifacts`."""

    output_dir: Path
    base_path: str
    site_url: str
    references: tuple[ArtifactReference, ...]
    findings: tuple[ArtifactAuditFinding, ...]

    @property
    def ok(self) -> bool:
        return not self.findings


_VOID = frozenset(
    [
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    ]
)


@dataclass(frozen=True, slots=True)
class _Anchors:
    ids: set[str]
    names: set[str]


class _HTMLReferenceParser(HTMLParser):
    def __init__(self, *, source: Path, referrer: str, check_boost: bool = False) -> None:
        super().__init__(convert_charrefs=True)
        self.source = source
        self.referrer = referrer
        self.references: list[ArtifactReference] = []
        self.ids: Counter[str] = Counter()
        self.names: set[str] = set()
        self.toc: list[tuple[str, str]] = []
        self.check_boost = check_boost
        self._scopes: list[tuple[str, bool, str]] = []

        self.in_head = False
        self.canonical = ""
        self.metadata: dict[str, str] = {}
        self.social_counts: Counter[str] = Counter()
        self.misplaced_fields: dict[str, str] = {}

    def handle_endtag(self, tag: str) -> None:
        if tag == "head":
            self.in_head = False

        if self.check_boost and self._scopes and tag == self._scopes[-1][0]:
            self._scopes.pop()

    def _needs_page_root(self, tag: str, attrs: dict[str, str]) -> bool:
        """Follow the inherited boost and selector used by the Furatena shell."""
        _, boost, selector = self._scopes[-1] if self._scopes else ("", False, "")
        disinherit = attrs.get("hx-disinherit", "").split()
        if "*" in disinherit or "hx-boost" in disinherit:
            boost = False
        if "*" in disinherit or "hx-select" in disinherit:
            selector = ""
        if "hx-boost" in attrs:
            boost = attrs["hx-boost"] == "true"
        selector = attrs.get("hx-select", selector)
        if tag not in _VOID:
            self._scopes.append((tag, boost, selector))
        return (
            tag == "a"
            and boost
            and selector == "#fura-page-stage"
            and attrs.get("target", "_self") == "_self"
            and not attrs.get("href", "").startswith("#")
        )

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name.lower(): value for name, value in attrs if value is not None}
        if tag == "head":
            self.in_head = True
        if self.in_head and tag == "link" and values.get("id") == "fura-doc-canonical":
            self.canonical = values.get("href", "")
        boosted = self.check_boost and self._needs_page_root(tag, values)
        if anchor := values.get("id"):
            self.ids[anchor] += 1
        if tag == "a" and values.get("name"):
            self.names.add(values["name"])
        if tag == "a" and "data-toc-item" in values:
            self.toc.append((values.get("href", ""), values["data-toc-item"]))
        rel_tokens = set(values.get("rel", "").lower().split())
        if self.in_head and tag == "link" and "canonical" in rel_tokens:
            self.social_counts["canonical"] += 1
            self.metadata["canonical"] = values.get("href", "")
        for name, value in values.items():
            if name in _HTML_URL_ATTRS:
                if name == "hx-push-url" and value.lower() in {"true", "false"}:
                    continue
                kind = (
                    "canonical" if tag == "link" and "canonical" in rel_tokens else f"html:{name}"
                )
                if tag == "a" and name == "href" and "data-toc-item" not in values:
                    kind = "html:anchor"
                self._append(value, kind=kind, requires_page_root=boosted and name == "href")
            elif name == "srcset":
                for candidate in value.split(","):
                    target = candidate.strip().split(maxsplit=1)[0]
                    self._append(target, kind="html:srcset")
        if tag == "meta":
            field = (values.get("property") or values.get("name", "")).lower()
            if self.in_head:
                if field.startswith(("og:", "twitter:")):
                    self.social_counts[field] += 1
                    attribute = "property" if field.startswith("og:") else "name"
                    if values.get(attribute) != field:
                        self.misplaced_fields[field] = attribute
                self.metadata[field] = values.get("content", "")
            if field == "og:url":
                self._append(values.get("content", ""), kind="canonical")
            if field in {
                "og:image",
                "og:image:url",
                "og:image:secure_url",
                "twitter:image",
                "twitter:image:src",
            }:
                self._append(values.get("content", ""), kind=field)

    def social_findings(
        self, *, expected_url: str = "", page_type: str | None = None
    ) -> list[ArtifactAuditFinding]:
        """Check both formats on pages using the built-in metadata partial."""
        if not self.canonical and not expected_url:
            return []
        required: dict[str, str | None] = {
            "og:title": None,
            "og:description": None,
            "og:type": page_type,
            "og:site_name": None,
            "og:url": expected_url or self.canonical,
            "og:image": None,
            "og:image:alt": None,
            "og:image:type": "image/png",
            "og:image:width": "1200",
            "og:image:height": "630",
            "twitter:card": "summary_large_image",
            "twitter:title": None,
            "twitter:description": None,
            "twitter:image": None,
            "twitter:image:alt": None,
        }
        findings = []
        # Sites that turn off generated preview images publish the text tags only.
        has_image = bool(
            self.metadata.get("og:image", "").strip()
            or self.metadata.get("twitter:image", "").strip()
        )
        if not has_image:
            for field in [f for f in required if f.startswith("twitter:") or "image" in f]:
                del required[field]
        if expected_url:
            required["canonical"] = expected_url
            for key in ("title", "description", "image:alt"):
                if f"twitter:{key}" in required:
                    required[f"twitter:{key}"] = self.metadata.get(f"og:{key}", "").strip()
            for field, attribute in self.misplaced_fields.items():
                findings.append(
                    ArtifactAuditFinding(
                        "invalid-social-tag",
                        f'Use {attribute}="{field}" on the meta tag.',
                        self.source,
                        self.referrer,
                        field,
                    )
                )
            for field, count in self.social_counts.items():
                if count > 1:
                    findings.append(
                        ArtifactAuditFinding(
                            "duplicate-social-tag",
                            f"Keep only one {field} tag.",
                            self.source,
                            self.referrer,
                            field,
                        )
                    )
        for field, expected in required.items():
            actual = self.metadata.get(field, "").strip()
            if actual and (expected is None or actual == expected):
                continue
            message = (
                f"Set {field} to {expected}." if expected else f"Supply a nonempty {field} tag."
            )
            findings.append(
                ArtifactAuditFinding(
                    "invalid-social-tag" if actual else "missing-social-tag",
                    message,
                    self.source,
                    self.referrer,
                    field,
                )
            )
        return findings

    def toc_findings(self) -> list[ArtifactAuditFinding]:
        """Check both the browser href and the script's target after the page is complete."""
        findings = []
        for href, target in self.toc:
            ref = ArtifactReference(self.source, self.referrer, href, "toc")
            if not href.startswith("#") or href != target:
                findings.append(
                    _finding(ref, "toc-target", "TOC href and data-toc-item must agree")
                )
                continue
            count = self.ids[unquote(href[1:])]
            if count != 1:
                findings.append(
                    _finding(ref, "toc-fragment", f"expected one TOC target, found {count}")
                )
        return findings

    def _append(self, target: str, *, kind: str, requires_page_root: bool = False) -> None:
        target = target.strip()
        if target:
            self.references.append(
                ArtifactReference(
                    source=self.source,
                    referrer=self.referrer,
                    target=target,
                    kind=kind,
                    requires_page_root=requires_page_root,
                )
            )


def _normalize_base_path(value: str) -> str:
    text = str(value or "").strip()
    if text in {"", "/"}:
        return ""
    return "/" + text.strip("/")


def _public_referrer(source: Path, *, base_path: str) -> str:
    if source.name == "index.html":
        path = source.parent.as_posix().strip("/")
        suffix = f"/{path}/" if path and path != "." else "/"
    else:
        suffix = f"/{source.as_posix().lstrip('/')}"
    return f"{base_path}{suffix}" if base_path else suffix


def _walk_json(
    value: Any,
    *,
    source: Path,
    referrer: str,
    trail: str = "$",
    parent_key: str = "",
    planned: bool = False,
) -> list[ArtifactReference]:
    references: list[ArtifactReference] = []
    if isinstance(value, dict):
        object_planned = planned or str(value.get("status", "")).lower() == "planned"
        # The keys of a Python annotation map are parameter names, including
        # names like "url" and "paths". The surrounding symbol owns the link.
        annotations = (
            parent_key == "annotations"
            and source.as_posix() == "reference-data/python-reference.json"
            and re.fullmatch(r"\$\.modules\[\d+\]\.symbols\[\d+\]\.annotations", trail)
        )
        for key, item in value.items():
            # Content links belong to the page, even in a nested mount catalog.
            owner = referrer
            if key == "content" and parent_key == "pages" and isinstance(value.get("url"), str):
                owner = value["url"]
            references.extend(
                _walk_json(
                    item,
                    source=source,
                    referrer=owner,
                    trail=f"{trail}.{key}",
                    parent_key="annotation" if annotations and isinstance(item, str) else str(key),
                    planned=object_planned,
                )
            )
        return references
    if isinstance(value, list):
        for index, item in enumerate(value):
            references.extend(
                _walk_json(
                    item,
                    source=source,
                    referrer=referrer,
                    trail=f"{trail}[{index}]",
                    parent_key=parent_key,
                    planned=planned,
                )
            )
        return references
    if not isinstance(value, str) or planned:
        return references
    target = value.strip()
    if (
        parent_key in _ARTIFACT_KEYS
        and target
        and not target.startswith(("/", "http://", "https://"))
    ):
        kind = "artifact"
    elif (
        parent_key in _URL_KEYS
        or parent_key.endswith(("_href", "_url"))
        or (source.suffix == ".webmanifest" and parent_key in {"src", "scope", "action"})
    ):
        kind = f"json:{trail}"
    else:
        return references
    references.append(ArtifactReference(source=source, referrer=referrer, target=target, kind=kind))
    return references


def _references_from_file(
    path: Path,
    *,
    root: Path,
    base_path: str,
    findings: list[ArtifactAuditFinding],
    anchors: dict[Path, _Anchors],
    check_boost: bool = False,
) -> list[ArtifactReference]:
    source = path.relative_to(root)
    referrer = _public_referrer(source, base_path=base_path)
    text = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix == ".html":
        if path.name != "index.html":
            return []
        parser = _HTMLReferenceParser(source=source, referrer=referrer, check_boost=check_boost)
        parser.feed(text)
        parser.close()
        anchors[path] = _Anchors(set(parser.ids), parser.names)
        findings.extend(parser.toc_findings())
        findings.extend(parser.social_findings())
        return parser.references
    if path.suffix in {".json", ".webmanifest"}:
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            return []
        return _walk_json(payload, source=source, referrer=referrer)
    if path.suffix == ".xml":
        try:
            root_element = ElementTree.fromstring(text)
        except ElementTree.ParseError:
            return []
        references: list[ArtifactReference] = []
        for element in root_element.iter():
            local_name = element.tag.rsplit("}", 1)[-1]
            if local_name == "loc" and element.text:
                references.append(
                    ArtifactReference(source, referrer, element.text.strip(), "sitemap")
                )
            href = element.attrib.get("href")
            if href:
                references.append(ArtifactReference(source, referrer, href.strip(), "sitemap"))
        return references
    if path.suffix == ".txt":
        if path.name == "llms-full.txt":
            return []
        references: list[ArtifactReference] = []
        fence: str | None = None
        for line in text.splitlines():
            stripped = line.lstrip()
            marker = stripped[:3]
            if marker in {"```", "~~~"}:
                fence = None if fence == marker else marker
                continue
            # Autodoc text can include Python console examples outside fences.
            if fence is None and not stripped.startswith((">>> ", "&gt;&gt;&gt; ")):
                navigable = re.sub(r"`+[^`]*`+", "", line)
                references.extend(
                    ArtifactReference(source, referrer, match.group("url"), "markdown")
                    for match in _MARKDOWN_LINK_RE.finditer(navigable)
                    if match.group("url") not in {"{{<", "{{%"}
                )
        for line in text.splitlines():
            if line.lower().startswith("sitemap:"):
                references.append(
                    ArtifactReference(source, referrer, line.split(":", 1)[1].strip(), "sitemap")
                )
        return references
    return []


def _target_file(root: Path, path: str, *, base_path: str) -> Path | None:
    decoded = unquote(path)
    if base_path:
        if decoded == base_path:
            decoded = "/"
        elif decoded.startswith(f"{base_path}/"):
            decoded = decoded[len(base_path) :]
        else:
            return None
    rel = decoded.lstrip("/")
    candidate = root / rel
    # Published release directories often have dotted names like "v1.2".
    if not rel or decoded.endswith("/") or not PurePosixPath(rel).suffix or candidate.is_dir():
        candidate /= "index.html"
    return candidate


def _finding(reference: ArtifactReference, code: str, message: str) -> ArtifactAuditFinding:
    return ArtifactAuditFinding(
        code=code,
        message=message,
        source=reference.source,
        referrer=reference.referrer,
        target=reference.target,
    )


def _navigation(kind: str) -> bool:
    return kind in {"html:anchor", "markdown"} or (
        kind.startswith("json:") and ".content.links[" in kind and kind.endswith("].href")
    )


def _page_anchors(path: Path, anchors: dict[Path, _Anchors]) -> _Anchors:
    # A sibling page need not have been crawled in this invocation.
    if path not in anchors:
        parser = _HTMLReferenceParser(source=path, referrer="")
        parser.feed(path.read_text(encoding="utf-8", errors="replace"))
        parser.close()
        anchors[path] = _Anchors(set(parser.ids), parser.names)
    return anchors[path]


def _has_fragment(path: Path, fragment: str, anchors: dict[Path, _Anchors]) -> bool:
    page = _page_anchors(path, anchors)
    return fragment.lower() == "top" or fragment in page.ids or fragment in page.names


def check_social_image(
    reference: ArtifactReference, target_file: Path, *, generated: bool
) -> ArtifactAuditFinding | None:
    """Decode the actual bytes and enforce the generated card dimensions."""
    from PIL import Image

    try:
        with Image.open(target_file) as image:
            if image.format not in {"PNG", "JPEG", "GIF", "WEBP"}:
                raise ValueError("Use a supported image format for this preview file.")
            if target_file.stat().st_size >= 5_000_000:
                raise ValueError("The preview image file must be smaller than 5 MB.")
            if generated:
                expected = (
                    ("JPEG", (1200, 600))
                    if reference.kind.startswith("twitter:")
                    else ("PNG", (1200, 630))
                )
                if (image.format, image.size) != expected:
                    raise ValueError(
                        f"Use a {expected[0]} preview image with dimensions {expected[1]}."
                    )
            image.load()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        return _finding(reference, "social-image", f"Replace invalid preview image: {exc}")
    return None


def _audit_worker_count() -> int:
    raw = os.environ.get("FURA_EXPORT_WORKERS", "").strip()
    if raw.isdigit() and int(raw) >= 1:
        return int(raw)
    return max(1, min(8, os.cpu_count() or 4))


def _check_social_images(
    checks: list[tuple[ArtifactReference, Path, bool]],
) -> list[ArtifactAuditFinding]:
    """Decode each referenced social image, on worker threads when there are several."""
    if not checks:
        return []
    workers = min(_audit_worker_count(), len(checks))
    if workers <= 1:
        results = [
            check_social_image(reference, target, generated=generated)
            for reference, target, generated in checks
        ]
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(
                pool.map(
                    lambda check: check_social_image(check[0], check[1], generated=check[2]),
                    checks,
                )
            )
    return [failure for failure in results if failure is not None]


def _audit_reference(
    reference: ArtifactReference,
    *,
    root: Path,
    base_path: str,
    site_url: str,
    sibling_sites: Mapping[str, Path],
    anchors: dict[Path, _Anchors],
    image_checks: list[tuple[ArtifactReference, Path, bool]] | None = None,
) -> list[ArtifactAuditFinding]:
    target = reference.target
    if reference.kind == "artifact":
        path = root / target
        return (
            []
            if path.is_file()
            else [_finding(reference, "missing-artifact", "artifact does not exist")]
        )
    is_image = reference.kind.startswith(("og:image", "twitter:image"))
    if is_image and not target.lower().startswith(("http://", "https://")):
        return [_finding(reference, "social-image-url", "Use an absolute HTTP(S) image URL.")]
    if target.startswith("#") and reference.kind != "html:anchor":
        return []
    if target.startswith(("data:", "mailto:", "tel:", "javascript:")):
        return []
    if any(char.isspace() for char in target) or "\\" in target:
        return [_finding(reference, "malformed-url", "URL contains whitespace or a backslash")]
    try:
        parsed = urlsplit(target)
    except ValueError as exc:
        return [_finding(reference, "malformed-url", str(exc))]
    configured = urlsplit(site_url)
    configured_origin = f"{configured.scheme}://{configured.netloc}" if configured.netloc else ""
    target_origin = (
        f"{parsed.scheme or configured.scheme}://{parsed.netloc}" if parsed.netloc else ""
    )
    requires_canonical_origin = reference.kind in {"canonical", "sitemap"}
    if parsed.scheme and parsed.scheme not in {"http", "https"}:
        return []
    if is_image and not parsed.netloc:
        return [_finding(reference, "social-image-url", "Supply an image URL with a host.")]
    if parsed.netloc and target_origin != configured_origin:
        if requires_canonical_origin:
            return [
                _finding(
                    reference,
                    "canonical-origin",
                    f"expected canonical origin {configured_origin or '(not configured)'}",
                )
            ]
        return []
    if requires_canonical_origin and not (parsed.scheme and parsed.netloc):
        return [
            _finding(
                reference,
                "canonical-origin",
                f"expected an absolute URL on {configured_origin or '(configured site)'}",
            )
        ]
    path = parsed.path
    if not parsed.netloc and not path.startswith("/"):
        path = urlsplit(urljoin(reference.referrer, target)).path
    if ".." in PurePosixPath(unquote(path)).parts:
        return [_finding(reference, "malformed-url", "URL contains a parent-directory segment")]
    sibling = False
    if (
        base_path
        and parsed.netloc
        and _navigation(reference.kind)
        and path != base_path
        and not path.startswith(f"{base_path}/")
    ):
        for prefix, directory in sibling_sites.items():
            if path == prefix or path.startswith(f"{prefix}/"):
                root, base_path = directory, prefix
                sibling = True
                break
    findings: list[ArtifactAuditFinding] = []
    doubled = f"{base_path}{base_path}" if base_path else ""
    target_file = _target_file(root, path, base_path=base_path)
    if (
        doubled
        and (path == doubled or path.startswith(f"{doubled}/"))
        and (target_file is None or not target_file.is_file())
    ):
        findings.append(
            _finding(reference, "repeated-base-path", f"base path {base_path} appears twice")
        )
        return findings
    if base_path and path != base_path and not path.startswith(f"{base_path}/"):
        findings.append(
            _finding(reference, "escaped-base-path", f"URL must remain under {base_path}")
        )
        return findings
    if target_file is not None and not target_file.is_file():
        findings.append(
            _finding(
                reference,
                "missing-target",
                f"resolved artifact {target_file.relative_to(root)} does not exist",
            )
        )
    elif is_image and target_file is not None:
        generated = target_file.parent == root / "og"
        if image_checks is not None:
            # Decoding is independent per image; the caller runs the checks together.
            image_checks.append((reference, target_file, generated))
        elif failure := check_social_image(reference, target_file, generated=generated):
            findings.append(failure)
    elif (
        reference.requires_page_root
        and target_file is not None
        and target_file.suffix == ".html"
        and "fura-page-stage" not in _page_anchors(target_file, anchors).ids
    ):
        findings.append(
            _finding(
                reference,
                "missing-page-root",
                'Boosted link selects #fura-page-stage but the target has none. Set hx-boost="false" on the link.',
            )
        )
    elif (
        target_file is not None
        and target_file.suffix == ".html"
        and parsed.fragment
        and (
            reference.kind == "html:anchor"
            or sibling
            or (reference.source.name == "semantic.json" and reference.kind.endswith(".url"))
        )
    ):
        fragment = unquote(parsed.fragment.partition(":~:")[0])
        if fragment and not _has_fragment(target_file, fragment, anchors):
            findings.append(
                _finding(reference, "missing-fragment", f"no target for #{fragment} in {path}")
            )
    return findings


def _sibling_roots(sites: Mapping[str, Path], base_path: str) -> dict[str, Path]:
    roots = {}
    for prefix, root in sites.items():
        if (
            not prefix.startswith("/")
            or any(part in {"", ".", ".."} for part in prefix[1:].split("/"))
            or any(c.isspace() or c in "?#%\\" for c in prefix)
        ):
            raise ValueError(f"expected a sibling base path like /guide, got {prefix!r}")
        if any(
            prefix == other or prefix.startswith(other + "/") or other.startswith(prefix + "/")
            for other in (base_path, *roots)
        ):
            raise ValueError(f"overlapping site prefix {prefix!r}")
        if not root.is_dir():
            raise ValueError(f"missing sibling site directory: {root}")
        roots[prefix] = root.resolve()
    return roots


def audit_static_artifacts(
    output_dir: Path,
    *,
    base_path: str,
    site_url: str,
    sibling_sites: Mapping[str, Path] | None = None,
    check_boost: bool = False,
) -> ArtifactAuditReport:
    """Audit published URLs and HTML anchors against local output.

    Map sibling project prefixes to export directories to check same-origin
    navigation between projects. Without a mapping the audit is single-site.
    """
    root = output_dir.resolve()
    normalized_base = _normalize_base_path(base_path)
    siblings = _sibling_roots(sibling_sites or {}, normalized_base)
    anchors: dict[Path, _Anchors] = {}
    references: list[ArtifactReference] = []
    findings: list[ArtifactAuditFinding] = []
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.suffix in {".html", ".json", ".txt", ".webmanifest", ".xml"}:
            references.extend(
                _references_from_file(
                    path,
                    root=root,
                    base_path=normalized_base,
                    findings=findings,
                    anchors=anchors,
                    check_boost=check_boost,
                )
            )
    image_checks: list[tuple[ArtifactReference, Path, bool]] = []
    for reference in references:
        findings.extend(
            _audit_reference(
                reference,
                root=root,
                base_path=normalized_base,
                site_url=site_url.rstrip("/"),
                sibling_sites=siblings,
                anchors=anchors,
                image_checks=image_checks,
            )
        )
    findings.extend(_check_social_images(image_checks))
    unique = {
        (item.code, item.source, item.referrer, item.target, item.message): item
        for item in findings
    }
    return ArtifactAuditReport(
        output_dir=root,
        base_path=normalized_base,
        site_url=site_url.rstrip("/"),
        references=tuple(references),
        findings=tuple(
            unique[key] for key in sorted(unique, key=lambda item: tuple(map(str, item)))
        ),
    )


def _search_coverage(root: Path) -> None:
    """Report section counts only, without consulting source or non-public records."""
    pages = json.loads((root / "catalog.json").read_bytes().decode("utf-8"))["pages"]
    entries = json.loads((root / "search.json").read_text(encoding="utf-8"))["entries"]
    indexed = {entry["node_id"] for entry in entries}
    missing = Counter(
        page.get("section") or "top-level"
        for page in pages
        if page.get("slug") and page["node_id"] not in indexed
    )
    if missing:
        summary = ", ".join(f"{key} ({count})" for key, count in sorted(missing.items()))
        print(
            f"Published pages absent from search — {summary}. "
            "For intended docs outside docs/, check type: doc and the search policy."
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output_dir", type=Path)
    parser.add_argument("--base-path", required=True)
    parser.add_argument("--site-url", required=True)
    parser.add_argument(
        "--sibling-site",
        action="append",
        default=[],
        metavar="/PREFIX=DIRECTORY",
        help="Check same-origin links to another project against its local export (repeatable).",
    )
    parser.add_argument(
        "--check-boost", action="store_true", help="Check boosted links selecting #page-root"
    )
    parser.add_argument(
        "--search-coverage",
        action="store_true",
        help="List sections with published pages missing from search",
    )
    args = parser.parse_args(argv)
    siblings: dict[str, Path] = {}
    for item in args.sibling_site:
        prefix, _, directory = item.partition("=")
        if not directory or prefix in siblings:
            parser.error("expected a unique --sibling-site /PREFIX=DIRECTORY")
        siblings[prefix] = Path(directory)
    try:
        report = audit_static_artifacts(
            args.output_dir,
            base_path=args.base_path,
            site_url=args.site_url,
            sibling_sites=siblings,
            check_boost=args.check_boost,
        )
        if args.search_coverage:
            _search_coverage(report.output_dir)
    except (ValueError, KeyError, OSError) as exc:
        parser.error(str(exc))
    if report.ok:
        print(f"Audited {len(report.references)} static artifact references: no URL failures")
        return 0
    for finding in report.findings:
        print(f"error: {finding.format()}", file=sys.stderr)
    print(
        f"Static artifact URL audit failed with {len(report.findings)} finding(s)", file=sys.stderr
    )
    return 1


if __name__ == "__main__":  # pragma: no cover - module CLI boundary
    raise SystemExit(main())
