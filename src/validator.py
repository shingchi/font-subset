from __future__ import annotations

import hashlib
from pathlib import Path
from fontTools.ttLib import TTFont

from .variable_font import get_variable_axes, verify_axes


def _validate_uvs_mappings(path: Path, expected_variation_sequences: dict[int, list[tuple[int, str | None]]],
                          actual_tables, glyph_order: set[str]) -> None:
    """Validate UVS semantics without relying on glyph names surviving WOFF2.

    WOFF2 round-trips may normalize the post table and consequently expose
    different glyph names for the same glyph IDs. For UVS, the stable
    structural contract is the selector/base pair and whether the mapping is
    default or non-default. HarfBuzz separately verifies the shaped result.
    """
    actual_uvs: dict[int, dict[int, str | None]] = {}
    for cmap_table in actual_tables:
        if cmap_table.format != 14:
            continue
        # cmap format 14 stores raw bytes until explicitly decompiled; unlike
        # ordinary cmap subtables, merely accessing an attribute does not
        # materialize uvsDict.
        if not hasattr(cmap_table, "uvsDict") and getattr(cmap_table, "data", None):
            cmap_table.decompile(None, None)
        for selector, mappings in getattr(cmap_table, "uvsDict", {}).items():
            target = actual_uvs.setdefault(int(selector), {})
            target.update({int(base): glyph for base, glyph in mappings})

    for selector, mappings in expected_variation_sequences.items():
        actual = actual_uvs.get(int(selector), {})
        for base, expected_glyph in mappings:
            base = int(base)
            if base not in actual:
                raise ValueError(
                    f"{path.name}: lost Unicode variation sequence "
                    f"U+{base:04X} U+{int(selector):04X}; "
                    f"format-14 bases for selector: "
                    f"{', '.join(f'U+{item:04X}' for item in sorted(actual)[:12]) or '(none)'}"
                )
            actual_glyph = actual[base]
            if expected_glyph is None and actual_glyph is not None:
                raise ValueError(
                    f"{path.name}: UVS U+{base:04X} U+{int(selector):04X} "
                    "changed from a default mapping to a non-default mapping"
                )
            if expected_glyph is not None:
                if actual_glyph is None:
                    raise ValueError(
                        f"{path.name}: UVS U+{base:04X} U+{int(selector):04X} "
                        "changed from a non-default mapping to a default mapping"
                    )
                if actual_glyph not in glyph_order:
                    raise ValueError(
                        f"{path.name}: UVS U+{base:04X} U+{int(selector):04X} "
                        f"references missing glyph {actual_glyph!r}"
                    )


def validate_woff2(path: str | Path, expected_codepoints: list[int], source_axes: list[dict], source_tables: list[str] | None = None,
                    expected_variation_sequences: dict[int, list[tuple[int, str | None]]] | None = None) -> dict:
    path = Path(path)
    if not path.is_file() or path.stat().st_size < 4:
        raise ValueError(f"WOFF2 is missing or empty: {path}")
    with path.open("rb") as stream:
        signature = stream.read(4)
    if signature != b"wOF2":
        raise ValueError(f"Generated file is not a WOFF2 resource: {path}")
    font = TTFont(path, recalcBBoxes=False, recalcTimestamp=False)
    try:
        cmap = font.getBestCmap() or {}
        requested = set(expected_codepoints)
        missing = sorted(requested - set(cmap))
        extra = sorted(set(cmap) - requested)
        if missing:
            raise ValueError(f"{path.name}: missing {len(missing)} requested codepoints; first: {missing[:8]}")
        if extra:
            raise ValueError(f"{path.name}: contains {len(extra)} unrequested cmap entries; first: {extra[:8]}")
        verify_axes(source_axes, get_variable_axes(font), path.name)
        expected_variation_sequences = expected_variation_sequences or {}
        if expected_variation_sequences:
            _validate_uvs_mappings(
                path, expected_variation_sequences, font["cmap"].tables,
                set(font.getGlyphOrder()),
            )
        tables = set(font.keys())
        if not {"head", "maxp", "cmap"}.issubset(tables):
            raise ValueError(f"{path.name}: missing required OpenType tables")
        if source_tables is not None:
            variation_tables = {"fvar", "avar", "gvar", "cvar", "HVAR", "VVAR", "MVAR", "STAT", "CFF2", "COLR", "VARC"}
            required = set(source_tables) & variation_tables
            lost = sorted(required - tables)
            if lost:
                raise ValueError(f"{path.name}: lost variable-font tables: {lost}")
        return {
            "glyph_count": len(font.getGlyphOrder()),
            "cmap_count": len(cmap),
            "tables": sorted(tables),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
    finally:
        font.close()
