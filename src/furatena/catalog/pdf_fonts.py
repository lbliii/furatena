"""Resolve just the selected kit faces and scope ReportLab registration to one export."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from io import BytesIO
from threading import RLock
from typing import TYPE_CHECKING, Any

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

if TYPE_CHECKING:
    from furatena.catalog.brand import Brand

# ReportLab registers by both alias and internal PostScript name. Neither
# the registry nor TTFont's per-document subset state is safe to share.
_FONT_LOCK = RLock()


@dataclass(frozen=True, slots=True)
class PrintFonts:
    body: str = "Helvetica"
    headings: str = "Helvetica-Bold"


def _quadratic_outlines(font: Any) -> None:
    """Convert a static OpenType CFF face to ReportLab's TrueType outline format."""
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.cu2quPen import Cu2QuPen
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    glyphs = font.getGlyphSet()
    outlines = {}
    for name in font.getGlyphOrder():
        pen = TTGlyphPen(glyphs)
        glyphs[name].draw(Cu2QuPen(pen, font["head"].unitsPerEm / 1000, reverse_direction=True))
        outlines[name] = pen.glyph()
    for tag in ("CFF ", "CFF2", "VORG"):
        if tag in font:
            del font[tag]
    font.sfntVersion = "\x00\x01\x00\x00"
    builder = FontBuilder(font=font)
    builder.isTTF = True
    builder.setupGlyf(outlines)
    builder.setupMaxp()
    font["maxp"].maxZones = 1


def _face(family: str, data: bytes, weight: int) -> TTFont:
    from fontTools.ttLib import TTFont as WebFont
    from fontTools.ttLib import woff2
    from fontTools.varLib.instancer import instantiateVariableFont

    from furatena.catalog.brand import validate_asset

    validate_asset("face.woff2", data, font=True)
    if not woff2.haveBrotli:
        raise ValueError(
            f"PDF export cannot embed {family}. Install 'furatena[woff2]' "
            "or select a built-in font in the Brand Kit."
        )
    try:
        with WebFont(BytesIO(data), recalcTimestamp=False) as font:
            if getattr(font["OS/2"], "fsType", 2) & 0x0302:
                raise PermissionError
            if "fvar" in font:
                axes = {
                    a.axisTag: min(a.maxValue, max(a.minValue, weight))
                    if a.axisTag == "wght"
                    else a.defaultValue
                    for a in font["fvar"].axes
                }
                instantiateVariableFont(font, axes, inplace=True)
            if "glyf" not in font:
                _quadratic_outlines(font)
            # Strip web container metadata. Use digest names to isolate two
            # sites supplying different faces with the same internal name.
            font.flavor = None
            stream = BytesIO()
            font.save(stream)
            stream.seek(0)
            digest = hashlib.sha256(stream.getbuffer()).hexdigest()
            face = TTFont("Kit" + digest, stream)
            safe_name = re.sub(rb"[^a-zA-Z0-9_-]", b"", face.face.name)[:40]
            face.face.name = (safe_name or b"Kit") + b"-" + digest[:16].encode()
            return face
    except PermissionError as exc:
        raise ValueError(
            f"PDF export cannot subset {family}. Select a font licensed for PDF embedding and subsetting."
        ) from exc
    except Exception as exc:
        # Both decoders can raise format-specific or low-level parsing errors.
        raise ValueError(
            f"PDF export cannot decode {family}. Replace the kit asset with a valid WOFF2 outline font."
        ) from exc


@contextmanager
def print_fonts(brand: Brand | None) -> Iterator[PrintFonts]:
    if not brand:
        yield PrintFonts()
        return
    files = dict(brand.fonts)
    assets = dict(brand.assets)
    with _FONT_LOCK, ExitStack() as cleanup:
        registered = set()
        selected: dict[tuple[str, int], str] = {}

        def resolve(family: str, weight: int) -> str:
            if family not in files:
                serif = family in ("Georgia", "Times New Roman")
                if weight == 700:
                    return "Times-Bold" if serif else "Helvetica-Bold"
                return "Times-Roman" if serif else "Helvetica"
            source = files[family].rsplit("/", 1)[1]
            if (source, weight) in selected:
                return selected[source, weight]
            face = _face(family, assets[source], weight)
            selected[source, weight] = face.fontName
            if face.fontName not in registered:
                pdfmetrics.registerFont(face)
                cleanup.callback(face.unregister)
                registered.add(face.fontName)
            return face.fontName

        body = resolve(brand.body, 400)
        headings = resolve(brand.headings, 700)
        if brand.body in files:
            bold = resolve(brand.body, 700)
            pdfmetrics.registerFontFamily(
                body, normal=body, bold=bold, italic=body, boldItalic=bold
            )
        yield PrintFonts(body, headings)
