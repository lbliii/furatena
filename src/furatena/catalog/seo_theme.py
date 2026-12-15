"""Resolve a single, deterministic light-mode snapshot of the site's mounted theme."""

from __future__ import annotations

import hashlib
import io
import re
import warnings
from dataclasses import dataclass, field
from functools import lru_cache
from importlib.resources import files
from typing import TYPE_CHECKING, Any
from urllib.parse import urljoin, urlsplit

from furatena.catalog.exceptions import CatalogConfigError

if TYPE_CHECKING:
    from pathlib import Path

    from PIL import Image

    from furatena.catalog.brand import Brand
    from furatena.catalog.config import DocsConfig
    from furatena.catalog.theme import DocsTheme

type RGB = tuple[int, int, int]


@dataclass(frozen=True, slots=True)
class SocialTheme:
    background: RGB
    text: RGB
    accent: RGB
    sans: bytes = field(repr=False)
    display: bytes = field(repr=False)
    logo: bytes = field(repr=False)
    mark: str
    pattern: str = "minimal"
    revision: str = field(init=False)

    def __post_init__(self) -> None:
        digest = hashlib.sha256(bytes(self.background + self.text + self.accent))
        digest.update(self.pattern.encode())
        for data in (self.sans, self.display, self.logo, self.mark.encode()):
            digest.update(hashlib.sha256(data).digest())
        object.__setattr__(self, "revision", digest.hexdigest())


def _local(theme: DocsTheme, href: str) -> Path | None:
    """CSS can only reference files inside a mounted theme asset directory."""
    url = urlsplit(href)
    if url.scheme or url.netloc or not url.path.startswith("/docs-"):
        return None
    for mount in theme.static_mounts:
        prefix = mount.url_prefix + "/"
        if url.path.startswith(prefix):
            root = mount.directory.resolve()
            path = (root / url.path.removeprefix(prefix)).resolve()
            if path.is_relative_to(root) and path.is_file():
                return path
    return None


def _urls(tokens: list[Any]) -> tuple[str, ...]:
    result = []
    for token in tokens:
        if token.type in ("url", "string"):
            result.append(token.value)
        elif token.type == "function" and token.lower_name == "url":
            result.extend(_urls(token.arguments))
    return tuple(result)


@lru_cache(maxsize=48)
def _rules(css: str) -> tuple[tuple[str, ...], ...]:
    """Keep only immutable root tokens, local imports and normal faces across app builds."""
    import tinycss2

    result: list[tuple[str, ...]] = []

    def collect(rules: list[Any]) -> None:
        for rule in rules:
            kind = getattr(rule, "lower_at_keyword", "")
            if kind == "import":
                result.extend(("import", url) for url in _urls(rule.prelude))
            elif getattr(rule, "content", None) and (
                kind == "layer"
                or (kind == "media" and tinycss2.serialize(rule.prelude).strip() == "screen")
            ):
                collect(tinycss2.parse_rule_list(rule.content))
            elif kind == "font-face" and rule.content:
                face = {
                    d.name: d.value
                    for d in tinycss2.parse_blocks_contents(rule.content)
                    if d.type == "declaration"
                }
                family = tinycss2.serialize(face.get("font-family", [])).strip(" \"'")
                weight = tinycss2.serialize(face.get("font-weight", [])).strip()
                if family and tinycss2.serialize(face.get("font-style", [])).strip() in (
                    "",
                    "normal",
                ):
                    result.append(("font", family.casefold(), weight, *_urls(face.get("src", []))))
            elif rule.type == "qualified-rule":
                selector = tinycss2.serialize(rule.prelude).strip().replace("'", '"')
                # The site's reader and showcase share a screen palette scoped to the shell.
                reader = selector == ".fura-root:has(.gilded, .docs-bar)"
                if not reader and not any(
                    re.fullmatch(r'(?:html|:root)?(?:\[data-theme="?light"?\])?|body', s.strip())
                    for s in selector.split(",")
                ):
                    continue
                for d in tinycss2.parse_blocks_contents(rule.content):
                    if d.type == "declaration" and d.name.startswith("--"):
                        key = "reader:" + d.name if reader else d.name
                        result.append(("token", key, tinycss2.serialize(d.value).strip()))

    collect(tinycss2.parse_stylesheet(css))
    return tuple(result)


def _styles(theme: DocsTheme) -> tuple[dict[str, str], dict[str, list[tuple[int, Path]]]]:
    tokens: dict[str, str] = {}
    fonts: dict[str, list[tuple[int, Path]]] = {}
    seen: set[Path] = set()

    def visit(href: str) -> None:
        path = _local(theme, href)
        if not path or path in seen or path.suffix != ".css" or len(seen) >= 128:
            return
        seen.add(path)
        for kind, key, *values in _rules(path.read_text(encoding="utf-8")):
            if kind == "import":
                visit(urljoin(href, key))
            elif kind == "token":
                tokens[key] = values[0]
            elif kind == "font":
                weight, *urls = values
                rank = (
                    abs(int(weight) - 700)
                    if weight.isdigit() and len(weight) <= 4
                    else (0 if weight == "bold" else 300)
                )
                for url in urls:
                    font = _local(theme, urljoin(href, url))
                    if font and font.suffix.lower() in {".ttf", ".otf", ".woff", ".woff2"}:
                        fonts.setdefault(key, []).append((rank, font))

    for href in theme.stylesheet_hrefs:
        visit(href)
    return tokens, fonts


def _value(tokens: dict[str, str], key: str) -> str:
    value = tokens.get(key, "")
    for _ in range(12):
        match = re.fullmatch(r"var\(\s*(--[\w-]+)\s*(?:,\s*(.*))?\)", value)
        if not match:
            return value
        value = tokens.get(match[1], match[2] or "")
    return ""


def _color(value: str, fallback: RGB) -> RGB:
    from tinycss2.color4 import parse_color

    pair = re.fullmatch(r"light-dark\(\s*(#[0-9a-fA-F]+)\s*,[^)]+\)", value)
    color = parse_color(pair[1] if pair else value)
    if getattr(color, "space", "") not in {"srgb", "hsl", "hwb"} or color.alpha != 1:
        return fallback
    r, g, b = color.to("srgb").coordinates

    def channel(c: float) -> int:
        return round(max(0, min(1, c)) * 255)

    return channel(r), channel(g), channel(b)


def _luminance(rgb: RGB) -> float:
    def linear(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    return sum(linear(c / 255) * w for c, w in zip(rgb, (0.2126, 0.7152, 0.0722), strict=True))


def readable(foreground: RGB, background: RGB) -> RGB:
    light, dark = sorted((_luminance(foreground), _luminance(background)), reverse=True)
    if (light + 0.05) / (dark + 0.05) >= 4.5:
        return foreground
    return (0, 0, 0) if _luminance(background) > 0.179 else (255, 255, 255)


def _logo(config: DocsConfig, theme: DocsTheme) -> bytes:
    from PIL import Image

    root = (config.theme_dir / "assets/branding").resolve()
    for name in ("logo.png", "mark.png", "apple-touch-icon.png", "favicon-32x32.png"):
        path = _local(theme, "/docs-theme/branding/" + name)
        if path is None:
            path = (root / name).resolve()
            if path.parent != root or not path.is_file():
                continue
        try:
            if path.stat().st_size > 5_000_000:
                raise ValueError("logo exceeds 5 MB")
            with Image.open(path, formats=("PNG",)) as image:
                if max(image.size) > 4096 or getattr(image, "is_animated", False):
                    raise ValueError("oversized or animated logo")
                return _thumbnail(image)
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            raise CatalogConfigError(
                f"Invalid social logo {path}. Use a still PNG up to 4096 px and 5 MB."
            ) from exc
    return b""


@lru_cache(maxsize=8)
def _web_font(data: bytes) -> bytes | None:
    """Pin the weight before rasterization. A 700 face can still default to 400."""
    from fontTools.ttLib import TTFont, woff2
    from fontTools.varLib.instancer import instantiateVariableFont

    if data.startswith(b"wOF2") and not woff2.haveBrotli:
        # The browser still consumes the original asset. Only the card needs a substitute.
        return None
    try:
        with TTFont(io.BytesIO(data), recalcTimestamp=False) as font:
            if "fvar" in font:
                axes = {
                    a.axisTag: min(a.maxValue, max(a.minValue, 700))
                    if a.axisTag == "wght"
                    else a.defaultValue
                    for a in font["fvar"].axes
                }
                instantiateVariableFont(font, axes, inplace=True)
            font.flavor = None
            output = io.BytesIO()
            font.save(output)
            return output.getvalue()
    except Exception as exc:
        # The WOFF2 decoder can raise font table, struct and compression errors.
        raise CatalogConfigError(
            "Social preview cannot decode the web font. Supply a valid WOFF2 outline font."
        ) from exc


def _kit_theme(kit: Brand, fallback: bytes) -> SocialTheme:
    """Use only the public projection, including when it came from a frozen kit."""
    from PIL import Image

    assets = dict(kit.assets)
    faces = dict(kit.fonts)

    def face(family: str) -> bytes:
        if family not in faces:
            # Match the kit's serif/sans choice without consulting host fonts.
            if family in ("Georgia", "Times New Roman"):
                return files("reportlab").joinpath("fonts", "_eb_____.pfb").read_bytes()
            if family in ("Arial", "Helvetica"):
                return files("reportlab").joinpath("fonts", "_ab_____.pfb").read_bytes()
            return fallback
        decoded = _web_font(assets[faces[family].rsplit("/", 1)[-1]])
        if decoded is None:
            warnings.warn(
                f"Social previews use a built-in font for {family}. "
                "Install 'furatena[woff2]' to use the selected web font.",
                stacklevel=2,
            )
            return fallback
        return decoded

    logo = b""
    if kit.logo:
        logo = assets[kit.logo.rsplit("/", 1)[-1]]
        try:
            if kit.logo.endswith(".svg"):
                from resvg_py import svg_to_bytes

                # Only the kit's validated, passive SVG subset reaches this renderer.
                logo = svg_to_bytes(
                    svg_string=logo.decode(), width=240, height=88, skip_system_fonts=True
                )
            with Image.open(io.BytesIO(logo), formats=("PNG", "WEBP")) as image:
                logo = _thumbnail(image)
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            raise CatalogConfigError(
                "Social preview cannot render the Brand Kit logo. Replace it with a still PNG, WebP or plain SVG."
            ) from exc

    def rgb(hex_color: str) -> RGB:
        # Palette.checked guarantees six opaque hex digits.
        red, green, blue = bytes.fromhex(hex_color[1:])
        return red, green, blue

    body = face(kit.body)
    return SocialTheme(
        rgb(kit.light.background),
        rgb(kit.light.text),
        rgb(kit.light.accent),
        body,
        body if kit.headings == kit.body else face(kit.headings),
        logo,
        "" if logo else kit.name[0],
        kit.social_pattern,
    )


def _thumbnail(image: Image.Image) -> bytes:
    from PIL import Image

    image.thumbnail((240, 88), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    image.convert("RGBA").save(buf, "PNG")
    return buf.getvalue()


def social_theme(config: DocsConfig, theme: DocsTheme) -> SocialTheme:
    """Read the same ordered styles and branding as the shell, once per app."""
    from PIL import ImageFont

    fallback = files("reportlab").joinpath("fonts", "VeraBd.ttf").read_bytes()
    if config.brand is not None and not config.brand.inherit_theme:
        return _kit_theme(config.brand, fallback)
    tokens, fonts = _styles(theme)

    def face(key: str, fallback: bytes) -> bytes:
        for family in _value(tokens, key).split(","):
            candidates = fonts.get(family.strip(" \"'").casefold(), ())
            for _, path in sorted(reversed(candidates), key=lambda item: item[0]):
                if path.stat().st_size > 10_000_000:
                    continue
                data = path.read_bytes()
                try:
                    if data.startswith((b"wOF2", b"wOFF")):
                        decoded = _web_font(data)
                        if decoded is None:
                            continue
                        data = decoded
                    ImageFont.truetype(io.BytesIO(data), 34, layout_engine=ImageFont.Layout.BASIC)
                except CatalogConfigError, OSError:
                    # A CSS font stack can provide another face for an unsupported source.
                    continue
                return data
        return fallback

    def color(key: str, vanilla: str, fallback: RGB) -> RGB:
        if theme.presentation.variant:
            palette = theme.presentation.variant.light
            return _color(
                {"bg": palette.background, "text": palette.text, "accent": palette.accent}[key],
                fallback,
            )
        if theme.presentation.layout.id == "vanilla":
            value = _value(tokens, "--vanilla-" + vanilla)
        else:
            value = _value(tokens, "--fura-" + key)
            if not config.theme.overrides.tokens and not config.theme.overrides.styles:
                reader = "ink" if key == "text" else key
                value = _value(tokens, "reader:--" + reader) or value
        return _color(value, fallback)

    bg = color("bg", "bg", (255, 255, 255))
    text = readable(color("text", "text", (0, 0, 0)), bg)
    accent = color("accent", "link", (0, 0, 238))
    sans = face("--font-family-sans", fallback)
    logo = _logo(config, theme)
    mark = "" if logo else config.site.mark.strip()[:8]
    pattern = config.brand.social_pattern if config.brand else "minimal"
    return SocialTheme(bg, text, accent, sans, face("--font-display", sans), logo, mark, pattern)
