from __future__ import annotations

from pathlib import Path

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable


def _glyph(name: str):
    pen = TTGlyphPen(None)
    if name not in {".notdef", "space"}:
        # Different widths/outlines make positioning and glyph-closure tests useful.
        width = 360 if name == "fi" else 500
        pen.moveTo((40, 0))
        pen.lineTo((width, 0))
        pen.lineTo((width, 700))
        pen.lineTo((40, 700))
        pen.closePath()
    return pen.glyph()


def make_font(
    path: Path,
    *,
    variable: bool = False,
    complex_shaping: bool = False,
    uvs: bool = False,
) -> Path:
    """Create a small deterministic TTF covering the compatibility matrix."""
    glyph_order = [".notdef", "space", "A", "B", "alt", "f", "i", "fi", "V"]
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap({32: "space", 65: "A", 66: "B", 102: "f", 105: "i", 86: "V"})
    fb.setupGlyf({name: _glyph(name) for name in glyph_order})
    fb.setupHorizontalMetrics({name: (600 if name != "fi" else 650, 0) for name in glyph_order})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({
        "familyName": "Compatibility Fixture",
        "styleName": "Regular",
        "uniqueFontIdentifier": "CompatibilityFixture-Regular",
        "fullName": "Compatibility Fixture Regular",
        "psName": "CompatibilityFixture-Regular",
    })
    fb.setupOS2(sTypoAscender=800, sTypoDescender=-200, usWinAscent=800, usWinDescent=200, usWeightClass=400)
    fb.setupPost()
    fb.setupMaxp()
    if variable:
        fb.setupFvar([("wght", 100, 400, 900, "Weight")], [
            {"location": {"wght": 400}, "stylename": "Regular"},
        ])
    fb.save(path)

    if uvs:
        font = TTFont(path)
        table = CmapSubtable.newSubtable(14)
        table.platformID = 0
        table.platEncID = 5
        table.language = 0xFF
        table.cmap = {}
        # A + FE00 selects B as a non-default alternate; B is deliberately
        # not reachable from the ordinary cmap for this sequence.
        table.uvsDict = {0xFE00: [(65, "alt"), (66, None)]}
        font["cmap"].tables.append(table)
        font.save(path)
        font.close()

    if complex_shaping:
        font = TTFont(path)
        addOpenTypeFeaturesFromString(font, """
            languagesystem DFLT dflt;
            languagesystem latn dflt;
            feature liga { sub f i by fi; } liga;
            feature kern { pos A V -80; } kern;
        """)
        font.save(path)
        font.close()

    return path
