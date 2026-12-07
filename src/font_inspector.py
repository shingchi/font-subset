from __future__ import annotations

from pathlib import Path
from fontTools.ttLib import TTFont

from .variable_font import get_variable_axes


def inspect_font(path: str | Path) -> dict:
    font = TTFont(path, recalcBBoxes=False, recalcTimestamp=False)
    try:
        cmap = font.getBestCmap() or {}
        if not cmap:
            raise ValueError(f"Font has no usable Unicode cmap: {path}")
        variation_sequences: dict[int, list[tuple[int, str | None]]] = {}
        if "cmap" in font:
            for table in font["cmap"].tables:
                if table.format != 14 or not hasattr(table, "uvsDict"):
                    continue
                for selector, mappings in table.uvsDict.items():
                    target = variation_sequences.setdefault(int(selector), [])
                    target.extend((int(base), glyph) for base, glyph in mappings)
        for selector in variation_sequences:
            variation_sequences[selector] = sorted(set(variation_sequences[selector]), key=lambda item: (item[0], item[1] or ""))
        tables = set(font.keys())
        axes = get_variable_axes(font)
        cmap_formats = sorted({int(table.format) for table in font["cmap"].tables})
        scripts: set[str] = set()
        for layout_tag in ("GSUB", "GPOS"):
            if layout_tag not in font:
                continue
            script_list = getattr(font[layout_tag].table, "ScriptList", None)
            for record in getattr(script_list, "ScriptRecord", []) or []:
                scripts.add(str(record.ScriptTag))
        capabilities = ["variable" if axes else "static"]
        if variation_sequences:
            capabilities.append("uvs")
        if "GSUB" in tables:
            capabilities.append("GSUB")
        if "GPOS" in tables:
            capabilities.append("GPOS")
        return {
            "glyph_count": len(font.getGlyphOrder()),
            "codepoints": sorted(cmap),
            "tables": sorted(tables),
            "cmap_formats": cmap_formats,
            "units_per_em": int(font["head"].unitsPerEm),
            "variation_sequences": variation_sequences,
            "variable_axes": axes,
            "capabilities": capabilities,
            "scripts": sorted(scripts),
        }
    finally:
        font.close()


def select_variation_sequences(variation_sequences: dict[int, list[tuple[int, str | None]]],
                               codepoints: set[int]) -> dict[int, list[tuple[int, str | None]]]:
    """Keep UVS mappings whose base character belongs to the current subset."""
    return {
        selector: [(base, glyph) for base, glyph in mappings if base in codepoints]
        for selector, mappings in variation_sequences.items()
        if any(base in codepoints for base, _ in mappings)
    }


def format_unicode_codepoints(codepoints: set[int]) -> str:
    """Format a small set of codepoints as compact CSS unicode-range tokens."""
    if not codepoints:
        return ""
    values = sorted(codepoints)
    ranges: list[tuple[int, int]] = []
    start = previous = values[0]
    for value in values[1:]:
        if value == previous + 1:
            previous = value
            continue
        ranges.append((start, previous))
        start = previous = value
    ranges.append((start, previous))
    return ", ".join(
        f"U+{start:04X}" if start == end else f"U+{start:04X}-{end:04X}"
        for start, end in ranges
    )
