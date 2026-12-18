"""Public link images. The same immutable inputs drive live and static rendering."""

from __future__ import annotations

import base64
import hashlib
import io
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING

from furatena.catalog.access import AccessPermission
from furatena.catalog.develop_exports import DEVELOP_EXPORTS
from furatena.catalog.exceptions import CatalogConfigError
from furatena.catalog.seo_theme import RGB, SocialTheme, readable

if TYPE_CHECKING:
    from PIL import Image, ImageFont

    from furatena.catalog.config import DocsConfig
    from furatena.catalog.models import DocNode
    from furatena.catalog.registry import CatalogRegistry

WIDTH = 1200
OG_HEIGHT = 630
X_HEIGHT = 600
_MAX_ART_BYTES = 5_000_000


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:24]


def _locator(url: str) -> str:
    # Reserve room for the revision and extension on filesystems with 255-byte names.
    encoded = base64.urlsafe_b64encode(url.encode()).decode().rstrip("=")
    return encoded if len(encoded) <= 180 else "~" + _digest(url)


@dataclass(frozen=True, slots=True)
class SocialCard:
    stem: str
    brand: str
    title: str
    theme: SocialTheme
    artwork: bytes | None = None

    @property
    def alt(self) -> str:
        return f"{self.brand} — {self.title}" if self.brand != self.title else self.title


def _artwork(config: DocsConfig, url: str | None) -> bytes | None:
    """Use site-owned finished artwork only, never a path supplied by a request."""
    root = config.theme_dir / "social"
    if not root.is_dir():
        return config.brand.social_artwork if config.brand else None
    path = (root / url.strip("/") / "card.png").resolve() if url else None
    if not path or not path.is_file():
        if config.brand and config.brand.social_image:
            return config.brand.social_artwork
        path = (root / "default.png").resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        return None
    url = url or "the site default"
    with path.open("rb") as stream:
        data = stream.read(_MAX_ART_BYTES + 1)
    if not data:
        raise CatalogConfigError(
            f"Empty social image for {url}. Replace {path} with a 1200 x 630 PNG."
        )
    if len(data) > _MAX_ART_BYTES:
        raise CatalogConfigError(
            f"Social image for {url} exceeds 5 MB. Compress {path} or remove it."
        )
    return data


def sample_card(config: DocsConfig, theme: SocialTheme) -> SocialCard:
    """Show the site's default card without requesting or exposing a real document."""
    return SocialCard("", config.site.name, "Getting started", theme, _artwork(config, None))


def _card(config: DocsConfig, theme: SocialTheme, path: str, title: str, key: str) -> SocialCard:
    brand = " ".join(config.site.name.split()) or "Documentation"
    title = " ".join(title.split()) or brand
    art = _artwork(config, path)
    # Version the graphic separately from the URL so previews refresh after edits.
    revision = _digest(
        "\0".join(("v2", brand, title, theme.revision, hashlib.sha256(art or b"").hexdigest()))
    )
    return SocialCard(f"{key}.{revision}", brand, title, theme, art)


def page_card(config: DocsConfig, node: DocNode, theme: SocialTheme) -> SocialCard:
    key = f"{_digest(node.edition)}.{_locator(node.url)}"
    return _card(config, theme, node.url, node.title, key)


# Shell pages have no DocNode. Only these public paths can generate a card.
# Never include a visitor's query, results, identity or author data.
_PUBLIC_TOOLS = {
    "/portal/": ("Documentation portal", ""),
    "/search": ("Search documentation", ""),
    "/develop/": ("Developer exports", ""),
    **{item.preview_href: (item.label, item.description) for item in DEVELOP_EXPORTS},
}


def tool_card(config: DocsConfig, path: str, theme: SocialTheme) -> SocialCard | None:
    if not config.extras.og_images:
        return None
    if not config.extras.develop and (path == "/develop/" or path.startswith("/develop/")):
        return None
    if path == "/search/":
        path = "/search"
    if path not in _PUBLIC_TOOLS:
        return None
    title, _ = _PUBLIC_TOOLS[path]
    return _card(config, theme, path, title, f"tool-{_digest(path)}")


def tool_description(config: DocsConfig, path: str) -> str:
    return _PUBLIC_TOOLS.get(path, ("", ""))[1] or config.site.description


def can_share(catalog: CatalogRegistry, node: DocNode) -> bool:
    return catalog.can_access_node(node) and catalog.can_access_node(
        node, permission=AccessPermission.EXPORT
    )


def resolve_card(
    config: DocsConfig, catalog: CatalogRegistry, stem: str, theme: SocialTheme
) -> SocialCard | None:
    """Resolve only known editions and exact public nodes on every request."""
    if stem.startswith("tool-"):
        for path in _PUBLIC_TOOLS:
            if not stem.startswith(f"tool-{_digest(path)}."):
                continue
            card = tool_card(config, path, theme)
            if card and card.stem == stem:
                return card
        return None
    match = re.fullmatch(
        r"([0-9a-f]{24})\.([a-zA-Z0-9_-]{1,180}|~[0-9a-f]{24})\.[0-9a-f]{24}", stem
    )
    if not match:
        return None
    edition_key, locator = match.groups()
    edition = "latest"
    if edition_key != _digest(edition):
        edition = next(
            (
                item
                for mount in catalog.mounts
                for item in catalog.edition_ids_for(mount.id)
                if _digest(item) == edition_key
            ),
            "",
        )
        if not edition:
            return None
    with catalog.use_edition(edition):
        if locator.startswith("~"):
            node = next((n for n in catalog.nodes if _locator(n.url) == locator), None)
        else:
            try:
                path = base64.urlsafe_b64decode(locator + "===").decode()
            except ValueError:
                return None
            if not path.startswith("/") or ".." in path.split("/"):
                return None
            node = catalog.get_path(path)
        if node is None or not can_share(catalog, node):
            return None
        card = page_card(config, node, theme)
        return card if card.stem == stem else None


def _font(font: bytes, size: int) -> ImageFont.FreeTypeFont:
    from PIL import ImageFont

    return ImageFont.truetype(io.BytesIO(font), size, layout_engine=ImageFont.Layout.BASIC)


def _fit(text: str, font: ImageFont.FreeTypeFont, width: int, lines: int) -> list[str]:
    """Prefer word boundaries, splitting oversized symbols and ellipsizing overflow."""
    remaining = text[:512]
    result = []
    while remaining and len(result) < lines:
        lo, hi = 1, len(remaining)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if font.getlength(remaining[:mid]) <= width:
                lo = mid
            else:
                hi = mid - 1
        if lo < len(remaining):
            lo = max(remaining.rfind(" ", 0, lo + 1), 0) or lo
        result.append(remaining[:lo])
        remaining = remaining[lo:].lstrip()
    if remaining:
        last = result[-1]
        while last and font.getlength(last + "…") > width:
            last = last[:-1]
        result[-1] = last.rstrip() + "…"
    return result


def _tint(bg: RGB, accent: RGB, fraction: float) -> tuple[int, ...]:
    return tuple(round(a + (b - a) * fraction) for a, b in zip(bg, accent, strict=True))


@lru_cache(maxsize=4)
def _background(background: RGB, accent: RGB, pattern: str) -> bytes:
    """Share only immutable, palette pixels across concurrent requests."""
    from PIL import Image, ImageDraw

    if pattern == "minimal":
        return bytes(background) * (WIDTH * OG_HEIGHT)
    if pattern == "gradient":
        # Two soft corner washes fade to the untouched background behind the text.
        w, h = WIDTH // 10, OG_HEIGHT // 10

        def wash(x: int, y: int) -> int:
            near = (x / 31) ** 2 + (y / 58) ** 2
            far = ((w - 1 - x) / 31) ** 2 + ((h - 1 - y) / 58) ** 2
            return round(128 * max(0, 1 - min(near, far)) ** 2)

        mask = Image.frombytes("L", (w, h), bytes(wash(x, y) for y in range(h) for x in range(w)))
        return Image.composite(
            Image.new("RGB", (WIDTH, OG_HEIGHT), accent),
            Image.new("RGB", (WIDTH, OG_HEIGHT), background),
            mask.resize((WIDTH, OG_HEIGHT), Image.Resampling.BICUBIC),
        ).tobytes()

    canvas = Image.new("RGB", (WIDTH * 2, OG_HEIGHT * 2), background)
    draw = ImageDraw.Draw(canvas)
    if pattern in ("grid", "dots"):
        # Mirror a fading lattice at the sides, keeping the center crop clear.
        for i in range(10):
            strength = (1 - i / 10) ** 1.5
            offset = 32 + 60 * i
            tint = _tint(background, accent, strength * (0.62 if pattern == "dots" else 0.34))
            for x in (offset, canvas.width - offset):
                if pattern == "grid":
                    draw.line((x, 0, x, canvas.height), fill=tint, width=2)
                for y in range(30, canvas.height, 60):
                    if pattern == "dots":
                        r = 2 + round(5 * strength)
                        draw.ellipse((x - r, y - r, x + r, y + r), fill=tint)
                    else:
                        draw.line((x - 30, y, x + 30, y), fill=tint, width=2)
        return canvas.resize((WIDTH, OG_HEIGHT), Image.Resampling.LANCZOS).tobytes()
    if pattern != "contours":
        raise CatalogConfigError(
            f"Unknown social preview pattern {pattern!r}. Choose a Brand Kit preset."
        )
    # Clip the contour pattern to the edges, away from the title and crop area.
    for x, y in ((-290, 20), (WIDTH + 290, OG_HEIGHT - 20)):
        for radius in range(290, 601, 18):
            tint = {344: 0.45, 398: 0.7, 452: 1}.get(radius, 0.2)
            color = _tint(background, accent, tint)
            draw.ellipse(
                ((x - radius) * 2, (y - radius) * 2, (x + radius) * 2, (y + radius) * 2),
                outline=color,
                width=5 if radius == 452 else 3,
            )
    return canvas.resize((WIDTH, OG_HEIGHT), Image.Resampling.LANCZOS).tobytes()


def _graphic(card: SocialCard) -> Image.Image:
    from PIL import Image, ImageDraw

    theme = card.theme
    if card.artwork is not None:
        try:
            with Image.open(io.BytesIO(card.artwork), formats=("PNG",)) as source:
                if source.size != (WIDTH, OG_HEIGHT) or getattr(source, "is_animated", False):
                    raise ValueError("unexpected dimensions or animation")
                result = Image.new("RGB", source.size, theme.background)
                rgba = source.convert("RGBA")
                result.paste(rgba, mask=rgba.getchannel("A"))
                return result
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            raise CatalogConfigError(
                f"Invalid social image for {card.title}. Supply a still 1200 x 630 PNG."
            ) from exc

    image = Image.frombytes(
        "RGB", (WIDTH, OG_HEIGHT), _background(theme.background, theme.accent, theme.pattern)
    )
    draw = ImageDraw.Draw(image)
    brand_font = _font(theme.sans, 34)
    # The center 600 px survive a square thumbnail cut from either wide image.
    brand = _fit(card.brand, brand_font, 560, 1)[0]
    for size in (76, 64, 54, 46, 40, 36):
        title_font = _font(theme.display, size)
        lines = _fit(card.title, title_font, 560, 4 if size < 54 else 3)
        if " ".join(lines) == card.title:
            break
    step = size + 17
    logo_space = 110 if theme.logo or theme.mark else 0
    top = (OG_HEIGHT - step * len(lines) - 100 + logo_space) // 2
    if theme.logo:
        with Image.open(io.BytesIO(theme.logo)) as logo:
            image.paste(logo, (600 - logo.width // 2, top - 66 - logo.height // 2), logo)
    elif theme.mark:
        mark_font = _font(theme.display, 68)
        draw.text(
            (600, top - 66),
            _fit(theme.mark, mark_font, 480, 1)[0],
            font=mark_font,
            fill=theme.text,
            anchor="mm",
        )
    ink = theme.accent if readable(theme.accent, theme.background) == theme.accent else theme.text
    draw.text((600, top + 18), brand, font=brand_font, fill=ink, anchor="mm")
    draw.rounded_rectangle((573, top + 65, 627, top + 70), radius=2, fill=theme.accent)
    for i, line in enumerate(lines):
        draw.text(
            (600, top + 100 + step * (i + 0.5)), line, font=title_font, fill=theme.text, anchor="mm"
        )
    return image


def render_images(card: SocialCard, formats: tuple[str, ...] = ("png", "jpg")) -> dict[str, bytes]:
    """Render both files from one canvas for export, or just the requested live variant."""
    image = _graphic(card)
    output = {}
    if "png" in formats:
        buf = io.BytesIO()
        image.save(buf, "PNG", compress_level=3)
        output["png"] = buf.getvalue()
    if "jpg" in formats:
        buf = io.BytesIO()
        inset = (OG_HEIGHT - X_HEIGHT) // 2
        image.crop((0, inset, WIDTH, OG_HEIGHT - inset)).save(
            buf, "JPEG", quality=92, subsampling=0
        )
        output["jpg"] = buf.getvalue()
    return output
