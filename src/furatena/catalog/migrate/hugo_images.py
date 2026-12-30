"""Publish only referenced local Hugo article images and videos, with stable content URLs."""

from __future__ import annotations

import base64
import hashlib
import html
import math
import re
from pathlib import Path
from urllib.parse import unquote
from xml.etree import ElementTree

# Protect examples and translation comments. Match only the URL in a Markdown
# image or HTML media tag, leaving titles, alternate text and attributes intact.
_IMAGE = re.compile(
    r"^[ \t]*(?P<fence>`{3,}|~{3,})[^\n]*\n[\s\S]*?^[ \t]*(?P=fence)[ \t]*$"
    r"|<!--[\s\S]*?-->|`+[^`\n]+`+"
    r"""|(?:!\[(?:[^\[\]\n]|\n(?![ \t]*\n)|\[[^\[\]\n]*\])*\]\(\s*|<(?P<tag>img|video|source)\b[^>]*?\ssrc\s*=\s*["'])(?P<url>[^\s"')?#]+)""",
    re.MULTILINE | re.IGNORECASE,
)
_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".avif"}


def _passive_svg(data: bytes) -> bytes:
    """Keep complex diagrams in image context, including when opened directly."""
    # Never serve source markup as a top-level document. In an SVG image,
    # scripts and external resources are disabled by the browser.
    root = ElementTree.fromstring(data)
    if root.tag != "{http://www.w3.org/2000/svg}svg":
        raise ValueError("Expected SVG image")
    box = root.get("viewBox", "").replace(",", " ").split()
    if len(box) == 4:
        width, height = map(float, box[2:])
    else:
        width = float(root.get("width", "").removesuffix("px"))
        height = float(root.get("height", "").removesuffix("px"))
    if not all(math.isfinite(n) and n > 0 for n in (width, height)):
        raise ValueError("Invalid SVG dimensions")
    encoded = base64.b64encode(data).decode("ascii")
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}"><image width="100%" height="100%" '
        f'href="data:image/svg+xml;base64,{encoded}"/></svg>'
    ).encode()


class ArticleImages:
    """Identical resolution in dry runs and written imports."""

    def __init__(self, root: Path, output: Path | None) -> None:
        self.root = root
        self.output = output
        self.files: dict[Path, str] = {}
        self.missing: dict[str, str] = {}
        self.videos: dict[Path, str] = {}
        self.missing_videos: dict[str, str] = {}

    def rewrite(self, body: str, source: Path, roots: tuple[Path, ...], lang: str) -> str:
        def replace(match: re.Match[str]) -> str:
            url = match["url"]
            if not url:
                return match[0]
            original = url
            if match["tag"]:
                url = html.unescape(url)
            if url.startswith("//") or ":" in url:
                return match[0]
            path = unquote(url).lstrip("/").removeprefix(f"{lang}/")
            ext = Path(path).suffix.lower()
            video = (match["tag"] or "").lower() in {"video", "source"}
            types = {".mp4", ".webm"} if video else _TYPES
            files = self.videos if video else self.files
            missing = self.missing_videos if video else self.missing
            folder = "imported-videos" if video else "imported-images"
            if ext not in types or "\x00" in path:
                return match[0]
            # Image shortcodes often omit the static image directory. Keep
            # authored and bundle paths authoritative before trying this root.
            candidates = [self.root / "static", *roots, self.root / "static/images"]
            if not url.startswith("/"):
                candidates.insert(0, source.parent)
            for base in candidates:
                file = (base / path).resolve()
                if (
                    not file.is_relative_to(self.root)
                    or not file.is_file()
                    or file.suffix.lower() != ext
                ):
                    continue
                if not any(
                    file.is_relative_to(folder) for folder in (self.root / "static", *roots)
                ):
                    continue
                if file not in files:
                    try:
                        data = file.read_bytes()
                        if ext == ".svg":
                            data = _passive_svg(data)
                    except OSError, ValueError, ElementTree.ParseError:
                        continue
                    name = hashlib.sha256(data).hexdigest() + ext
                    if self.output is not None:
                        dest = self.output / "theme/assets" / folder / name
                        if not dest.resolve().is_relative_to(self.output) or dest.is_symlink():
                            raise ValueError(
                                "Choose an image destination inside the imported project directory."
                            )
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        dest.write_bytes(data)
                    files[file] = f"/docs-theme/{folder}/{name}"
                return match[0][: -len(original)] + files[file]
            missing.setdefault(url, str(source.relative_to(self.root)))
            return match[0]

        return _IMAGE.sub(replace, body)
