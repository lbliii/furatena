"""Bundle theme CSS and fingerprint the published browser asset graph."""

from __future__ import annotations

import hashlib
import json
import posixpath
import re
import shutil
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Protocol
from urllib.parse import quote, unquote

from furatena.catalog.paths import BROWSER_ASSETS, PACKAGED_THEMES
from furatena.catalog.presentation_pack import PresentationRecord


@dataclass(frozen=True, slots=True)
class ThemeAssets:
    """Static asset mounts for a docs theme."""

    url_prefix: str
    directory: Path
    # Cache-backed mounts share storage across builds. Export only the selected file.
    export_file: str | None = None


class PublishedTheme(Protocol):
    """The parts of a resolved theme that the asset release publishes."""

    @property
    def template_roots(self) -> tuple[Path, ...]: ...

    @property
    def stylesheet_hrefs(self) -> tuple[str, ...]: ...

    @property
    def static_mounts(self) -> tuple[ThemeAssets, ...]: ...

    @property
    def presentation(self) -> PresentationRecord: ...


_IMPORT_RE = re.compile(
    r"@import\s+url\(['\"]?([^'\")]+)['\"]?\)\s*;?",
    re.MULTILINE,
)


# Keep decoration and interactive states together. These imports are all in
# @layer components. The layout loads its sheet inside the swappable page root.
_CORE_ENTRY = PACKAGED_THEMES / "furatena/assets/css/style.css"
_SURFACE_IMPORTS = {
    "components/search.css": "search",
    "components/tracks.css": "collection",
    "components/reference.css": "api-reference",
    "components/toc.css": "reader",
    "components/versioning.css": "reader",
}

# Only compact our own CSS. Protect quoted content, escaped characters and
# token boundaries (notably descendant selectors and +/- in math functions).
_CSS_TRIVIA = re.compile(
    r"""("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\\.)|(/\*.*?\*/)|\s*([{};,])\s*|\s+""",
    re.DOTALL,
)


@lru_cache(maxsize=8)
def _compact_css(source: str) -> str:
    def compact(match: re.Match[str]) -> str:
        literal, comment, delimiter = match.groups()
        if literal or delimiter:
            return literal or delimiter
        if comment:
            return comment if comment.startswith("/*!") else ""
        return " "

    return _CSS_TRIVIA.sub(compact, source).strip() + "\n"


def bundle_css(entry: Path, *, cache_dir: Path, author: bool = False) -> tuple[Path, str]:
    """Resolve local imports, keeping packaged view styles separately cacheable."""
    entry = entry.resolve()
    cache_dir.mkdir(parents=True, exist_ok=True)
    seen: set[Path] = set()
    chunks: list[str] = []
    surfaces: dict[str, list[str]] = {}
    packaged = entry == _CORE_ENTRY

    def _collect(path: Path) -> None:
        path = path.resolve()
        if path in seen or not path.is_file():
            return
        seen.add(path)
        text = path.read_text(encoding="utf-8")
        pos = 0
        for match in _IMPORT_RE.finditer(text):
            chunks.append(text[pos : match.start()])
            pos = match.end()
            rel = match.group(1).strip()
            # Only the packaged author shell needs Studio. Keep it in cascade order
            # and fingerprint the actual bytes so preview and author can share a cache.
            if packaged and path == entry and rel == "components/studio.css" and not author:
                continue
            if packaged and path == entry and rel in _SURFACE_IMPORTS:
                component = (path.parent / rel).read_text(encoding="utf-8")
                surfaces.setdefault(_SURFACE_IMPORTS[rel], []).append(component)
            elif rel.startswith(("http://", "https://", "data:")):
                chunks.append(match.group(0))
            else:
                _collect((path.parent / rel).resolve())
        chunks.append(text[pos:])

    _collect(entry)
    content = "\n".join(chunks)
    if packaged:
        content = _compact_css(content)
        directory = cache_dir / "surfaces"
        directory.mkdir(exist_ok=True)
        for name, parts in surfaces.items():
            target = directory / f"{name}.css"
            css = _compact_css("@layer components {\n" + "\n".join(parts) + "\n}")
            if not target.is_file() or target.read_text(encoding="utf-8") != css:
                target.write_text(css, encoding="utf-8")
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()[:12]
    out = cache_dir / f"theme.{digest}.css"
    if not out.is_file() or out.read_text(encoding="utf-8") != content:
        out.write_text(content, encoding="utf-8")
    return out, digest


def _same_bytes(source: Path, target: Path) -> bool:
    """A restored checkout can have older timestamps than the cached copy."""
    if not target.is_file() or source.stat().st_size != target.stat().st_size:
        return False
    with source.open("rb") as left, target.open("rb") as right:
        return (
            hashlib.file_digest(left, "sha256").digest()
            == hashlib.file_digest(right, "sha256").digest()
        )


def copy_tree_files(src: Path, dest: Path, *, names: tuple[str, ...] | None = None) -> None:
    """Copy selected files from *src* into *dest* (flat, no subdirs)."""
    if not src.is_dir():
        return
    dest.mkdir(parents=True, exist_ok=True)
    for path in src.iterdir():
        if not path.is_file():
            continue
        if names is not None and path.name not in names:
            continue
        target = dest / path.name
        if not _same_bytes(path, target):
            shutil.copy2(path, target)


def copy_fonts(fonts_dir: Path, dest: Path) -> None:
    """Copy theme font files into a static assets directory."""
    if not fonts_dir.is_dir():
        return
    dest.mkdir(parents=True, exist_ok=True)
    for path in fonts_dir.rglob("*"):
        if path.is_file():
            target = dest / path.relative_to(fonts_dir)
            target.parent.mkdir(parents=True, exist_ok=True)
            if not _same_bytes(path, target):
                shutil.copy2(path, target)


def write_assets_manifest(
    out_dir: Path,
    *,
    theme_href: str,
    fonts_prefix: str | None = None,
    branding_prefix: str | None = None,
) -> Path:
    """Write ``assets/manifest.json`` for preview/deploy serves."""
    assets_dir = out_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "schema_version": 1,
        "theme_css": theme_href,
        "fonts_prefix": fonts_prefix,
        "branding_prefix": branding_prefix,
    }
    path = assets_dir / "manifest.json"
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return path


def load_assets_manifest(frozen_dir: Path) -> dict | None:
    path = frozen_dir / "assets" / "manifest.json"
    if not path.is_file():
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    return raw if isinstance(raw, dict) else None


# Packaged theme directories also contain Python modules and server templates.
WEB_ASSET_SUFFIXES = frozenset(
    [
        ".css",
        ".js",
        ".mjs",
        ".json",
        ".webmanifest",
        ".wasm",
        ".svg",
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".ico",
        ".webp",
        ".avif",
        ".woff",
        ".woff2",
        ".otf",
        ".ttf",
        ".eot",
        ".mp4",
        ".webm",
        ".mp3",
        ".ogg",
        ".wav",
        ".vtt",
        ".pdf",
    ]
)


RELEASE_PATH = "/docs-assets/release.json"

# Rewrite references to deployed files only. Keep links outside the asset mounts
# (including private media routes), inline data, examples and CDN assets intact.
_CSS_LINK = re.compile(
    r"""(?P<start>\burl\(\s*|@import\s+(?=['"]))(?P<q>['"]?)(?P<url>[^'")\s]+)(?P=q)""", re.I
)
_MODULE_LINK = re.compile(
    r"""(?P<start>\b(?:from\s+|import\s*(?:\(\s*)?|new\s+URL\(\s*))(?P<q>['"])(?P<url>(?:\.{1,2}/|/)[^'"\s]+)(?P=q)"""
)
_ICON_LINK = re.compile(r'(?P<start>"src"\s*:\s*)(?P<q>")(?P<url>[^"]+)"')
_ASSET_TAG = re.compile(r"<(?:script|link|a|img|source|image|use|audio|video|track)\b[^<>]*>", re.I)
_SRCSET = re.compile(r"""(\s(?:imagesrcset|srcset)\s*=\s*)(["'])([^"']+)\2""", re.I)
_SRCSET_URL = re.compile(r"""(?<!\S)/(?!/)[^\s,]+""")
_HTML_LINK = re.compile(
    r"""(?P<start>\s(?:href|src|poster)\s*=\s*)(?P<q>["'])(?P<url>/(?:docs-(?:theme|assets|presentation|vendor)|static)/[^'"]+)(?P=q)""",
    re.I,
)
# Vendor files carry their version in the filename, so their URLs stay unversioned.
_PINNED = re.compile(r"/docs-vendor/(?:htmx|hx-sse|hx-preload)-\d+\..+\.min\.js$")


def _web_files(theme: PublishedTheme) -> dict[str, Path]:
    files: dict[str, Path] = {}
    for mount in theme.static_mounts:
        root = mount.directory
        candidates = (root / mount.export_file,) if mount.export_file else root.rglob("*")
        for path in candidates:
            relative = path.relative_to(root)
            if (
                (
                    path.suffix.lower() not in WEB_ASSET_SUFFIXES
                    and path
                    not in {
                        BROWSER_ASSETS / "examples/runner.html",
                        BROWSER_ASSETS / "examples/oauth.html",
                    }
                    and not (
                        mount.url_prefix == "/docs-theme/local/python"
                        and relative.as_posix() in {"python_stdlib.zip", "project.zip"}
                    )
                )
                or path.is_symlink()
                or any(part.startswith(".") or part == "__pycache__" for part in relative.parts)
                or not path.is_file()
            ):
                continue
            url = f"{mount.url_prefix}/{relative.as_posix()}"
            # Frozen directories may retain older builds. Hash and export only
            # the content-addressed stylesheet named by this release.
            if (
                re.fullmatch(r"/docs-assets/theme\.[0-9a-f]{12}\.css", url)
                and url not in theme.stylesheet_hrefs
            ):
                continue
            if url != RELEASE_PATH:
                files[url] = path
    return files


class AssetRelease:
    """Snapshot one app's public presentation at startup, shared by HTTP and export."""

    def __init__(
        self, theme: PublishedTheme, runtime: str, templates: Path, *, watch: bool = False
    ) -> None:
        self.files = _web_files(theme)
        self.transformed: dict[str, str] = {}
        self.versions: dict[str, str] = {}
        self.source_digests: dict[str, str] = {}
        sources: dict[str, str] = {}
        inputs = [theme.presentation.content_digest, runtime]
        tracked = set(self.files.values()) if watch else set()
        for directory in dict.fromkeys((*theme.template_roots, templates)):
            for template in sorted(directory.rglob("*.html")):
                if template.is_file() and not template.is_symlink():
                    if watch:
                        tracked.add(template)
                    inputs.append(template.relative_to(directory).as_posix())
                    inputs.append(hashlib.sha256(template.read_bytes()).hexdigest())
        if watch:
            tracked.update(p.parent for p in tuple(tracked))
        self._modified = {p: p.stat().st_mtime_ns for p in tracked}
        for url, file in sorted(self.files.items()):
            if file.suffix.lower() in {
                ".css",
                ".js",
                ".mjs",
                ".webmanifest",
            } and not url.startswith("/docs-vendor/"):
                contents = file.read_bytes()
                digest = hashlib.sha256(contents).hexdigest()
                sources[url] = contents.decode("utf-8")
            else:
                with file.open("rb") as stream:
                    digest = hashlib.file_digest(stream, "sha256").hexdigest()
            inputs.extend((url, digest))
            self.source_digests[url] = digest
            self.versions[url] = digest[:12]
        graph_key = hashlib.sha256("\0".join(inputs).encode()).hexdigest()[:24]
        # Resolve dependencies before their parents so a changed font or module
        # also invalidates unchanged importers. Cycles share one release key.
        visiting: set[str] = set()
        cycles: set[str] = set()

        def resolve(url: str) -> None:
            if url in visiting:
                cycles.update(visiting)
                for member in visiting:
                    self.versions[member] = graph_key
                return
            source = sources.pop(url, None)
            if source is None:
                return
            visiting.add(url)

            def rewrite(match: re.Match[str]) -> str:
                ref = match["url"]
                if ref.startswith(("#", "//", "data:", "http:", "https:")):
                    return match[0]
                raw = ref.partition("?")[0].partition("#")[0]
                path = unquote(raw)
                dependency = posixpath.normpath(posixpath.join(posixpath.dirname(url), path))
                if dependency not in self.files:
                    return match[0]
                resolve(dependency)
                # Relative URLs survive a static subpath without a second CSS/JS build.
                if ref.startswith("/") and not url.endswith(".webmanifest"):
                    local = posixpath.relpath(dependency, posixpath.dirname(url))
                    ref = "./" + quote(local) + ref[len(raw) :]
                versioned = self.url(ref, dependency)
                return match["start"] + match["q"] + versioned + match["q"]

            pattern = (
                _CSS_LINK
                if url.endswith(".css")
                else _ICON_LINK
                if url.endswith(".webmanifest")
                else _MODULE_LINK
            )
            if (
                pattern is _CSS_LINK
                and "url(" not in source.lower()
                and "@import" not in source.lower()
            ):
                visiting.remove(url)
                return
            rendered = pattern.sub(rewrite, source)
            if rendered != source:
                self.transformed[url] = rendered
                if url not in cycles:
                    self.versions[url] = hashlib.sha256(rendered.encode()).hexdigest()[:12]
            visiting.remove(url)

        for url in sorted(sources):
            resolve(url)
        # Include the rewritten identities, so a publisher upgrade that changes
        # emitted references also invalidates the presentation.
        self.identity = hashlib.sha256(
            (graph_key + json.dumps(self.versions, sort_keys=True)).encode()
        ).hexdigest()[:24]
        self.marker = json.dumps({"release": self.identity}) + "\n"

    def changed(self, url: str) -> bool:
        """Watch existing inputs in the development server without hashing every request."""
        if not self._modified:
            return False
        file = self.files.get(url)
        try:
            if file:
                return file.stat().st_mtime_ns != self._modified[file]
            return any(p.stat().st_mtime_ns != stamp for p, stamp in self._modified.items())
        except FileNotFoundError:
            return True

    def is_pinned(self, path: str, version: str | None) -> bool:
        if version:
            return version == self.versions.get(path)
        return self.url(path) == path and path in self.versions

    def url(self, ref: str, path: str | None = None) -> str:
        bare, sep, fragment = ref.partition("#")
        name, _, query = bare.partition("?")
        path = path or unquote(name)
        digest = self.versions.get(path)
        if not digest or _PINNED.fullmatch(path):
            return ref
        if path.startswith("/docs-assets/theme.") and path.endswith(f".{digest}.css"):
            return ref
        parts = [part for part in query.split("&") if part and not part.startswith("v=")]
        return f"{name}?{'&'.join([*parts, 'v=' + digest])}{sep}{fragment}"

    def html(self, text: str) -> str:
        def rewrite(match: re.Match[str]) -> str:
            ref = self.url(match["url"])
            return match["start"] + match["q"] + ref + match["q"]

        def srcset(match: re.Match[str]) -> str:
            attrs, q, value = match.groups()
            candidates = _SRCSET_URL.sub(lambda token: self.url(token[0]), value)
            return attrs + q + candidates + q

        def tag(match: re.Match[str]) -> str:
            html = match[0]
            if "/docs-" not in html and "/static/" not in html:
                return html
            return _SRCSET.sub(srcset, _HTML_LINK.sub(rewrite, html))

        return _ASSET_TAG.sub(tag, text)
