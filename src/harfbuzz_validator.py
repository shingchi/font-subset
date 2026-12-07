from __future__ import annotations

from pathlib import Path
import tempfile
import unicodedata

from fontTools.ttLib import TTFont

try:
    import uharfbuzz as hb
except ImportError:  # Build execution fails closed; kept lazy-friendly for unit-test discovery.
    hb = None



def _make_font(path: Path, variations: dict[str, float] | None = None):
    blob = hb.Blob.from_file_path(str(path))
    face = hb.Face(blob)
    font = hb.Font(face)
    font.scale = (face.upem, face.upem)
    if variations:
        font.set_variations(variations)
    return font


def _shape(font, text: str, *, direction: str | None = None, script: str | None = None, language: str | None = None):
    buffer = hb.Buffer()
    buffer.add_str(text)
    buffer.guess_segment_properties()
    if direction:
        buffer.direction = direction
    if script:
        buffer.script = script
    if language:
        buffer.language = language
    hb.shape(font, buffer)
    shaped = []
    for info, pos in zip(buffer.glyph_infos, buffer.glyph_positions):
        # Glyph IDs are renumbered during subsetting, so comparing gid/name
        # between source and subset is invalid. Compare stable shaping data
        # and each glyph's extents instead.
        extents = font.get_glyph_extents(info.codepoint)
        outline_metrics = None if extents is None else (
            extents.x_bearing, extents.y_bearing, extents.width, extents.height
        )
        shaped.append((
            info.cluster, pos.x_advance, pos.y_advance,
            pos.x_offset, pos.y_offset, outline_metrics,
        ))
    return tuple(shaped)


def _samples(codepoints: list[int], limit: int = 96) -> list[str]:
    # Standalone default-ignorable format controls (ZWSP, ZWNJ, ZWJ, etc.)
    # are not visible glyph samples. HarfBuzz may emit an empty buffer for
    # these after subsetting even when the source emits a zero-advance .notdef
    # placeholder. Do not invent joiner contexts from arbitrary neighboring
    # codepoints; script-specific joiner sequences need explicit fixtures.
    ordered = sorted(
        cp for cp in set(codepoints)
        if unicodedata.category(chr(cp)) != "Cf"
        and not (0xFE00 <= cp <= 0xFE0F or 0xE0100 <= cp <= 0xE01EF)
    )
    if not ordered:
        return []
    if len(ordered) > limit:
        step = (len(ordered) - 1) / (limit - 1)
        selected = sorted({ordered[round(i * step)] for i in range(limit)})
    else:
        selected = ordered
    samples = [chr(cp) for cp in selected]
    # Build contiguous runs from the complete cmap, not from the sparse sample.
    # Include windows from the beginning/middle/end of long runs.
    runs: list[list[int]] = []
    for cp in ordered:
        if not runs or cp != runs[-1][-1] + 1:
            runs.append([cp])
        else:
            runs[-1].append(cp)
    for run in runs:
        if len(run) >= 2:
            starts = {0, max(0, (len(run) - 4) // 2), max(0, len(run) - 4)}
            for start in sorted(starts):
                window = run[start:start + 4]
                if len(window) >= 2:
                    samples.append("".join(map(chr, window)))
    available = set(ordered)
    for text in ("office", "affinity", "AVATAR", "AV", "To", "fi", "سلام", "नमस्ते"):
        if all(ord(char) in available for char in text):
            samples.append(text)
    return list(dict.fromkeys(samples))


def validate_shaping(source_path: str | Path, subset_path: str | Path, codepoints: list[int], axes: list[dict],
                     variation_sequences: dict[int, list[tuple[int, str | None]]] | None = None) -> dict:
    if hb is None:
        raise RuntimeError("uharfbuzz is required for shaping validation; install requirements.txt")
    source_path, subset_path = Path(source_path), Path(subset_path)
    source_font = _make_font(source_path)
    # Decode the produced WOFF2 with fontTools and feed its SFNT representation
    # to HarfBuzz. This avoids depending on whether the HarfBuzz build has WOFF2
    # decompression enabled, while still validating the exact tables in the output.
    with tempfile.TemporaryDirectory(prefix="font-subset-hb-") as temporary:
        decoded = TTFont(subset_path, recalcBBoxes=False, recalcTimestamp=False)
        sfnt_suffix = ".otf" if decoded.sfntVersion == "OTTO" else ".ttf"
        sfnt_path = Path(temporary) / f"subset{sfnt_suffix}"
        try:
            decoded.flavor = None
            decoded.save(sfnt_path)
        finally:
            decoded.close()
        subset_font = _make_font(sfnt_path)
        coordinates = [{axis["tag"]: axis["default"] for axis in axes}]
        # Exercise each axis endpoint independently; avoids an exponential Cartesian product.
        for axis in axes:
            for value in (axis["min"], axis["max"]):
                coordinates.append({item["tag"]: (value if item["tag"] == axis["tag"] else item["default"]) for item in axes})
        samples = _samples(codepoints)
        for selector, mappings in (variation_sequences or {}).items():
            samples.extend(chr(base) + chr(selector) for base, _ in mappings)
        samples = list(dict.fromkeys(samples))
        checks = 0
        for variation in coordinates:
            if variation:
                source_font.set_variations(variation)
                subset_font.set_variations(variation)
            for text in samples:
                expected = _shape(source_font, text)
                actual = _shape(subset_font, text)
                if expected != actual:
                    raise ValueError(
                        f"HarfBuzz shaping mismatch for {subset_path.name}, text={text!r}, "
                        f"variations={variation}; source={expected[:8]!r}, subset={actual[:8]!r}"
                    )
                checks += 1
        return {"samples": len(samples), "variation_coordinates": len(coordinates), "shaping_checks": checks}
