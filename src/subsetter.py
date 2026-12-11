from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

from fontTools import subset
from fontTools.ttLib import TTFont

from .variable_font import get_variable_axes, verify_axes


def parse_unicode_range(value: str) -> list[tuple[int, int]]:
    """Parse CSS unicode-range components into inclusive intervals."""
    intervals: list[tuple[int, int]] = []

    for part in value.split(","):
        part = part.strip()

        match = re.fullmatch(
            r"U\+([0-9A-Fa-f?]{1,6})(?:-([0-9A-Fa-f]{1,6}))?",
            part,
        )

        if not match:
            raise ValueError(
                f"Invalid unicode-range component: {part!r}"
            )

        first, last = match.groups()

        if "?" in first:
            # Wildcards must be trailing question marks.
            # Examples:
            # U+4E??  -> U+4E00-U+4EFF
            # U+1F6?? -> U+1F600-U+1F6FF
            # U+????  -> U+0000-U+FFFF
            #
            # A wildcard component cannot also specify an explicit end.
            if (
                last is not None
                or not re.fullmatch(r"[0-9A-Fa-f]*\?+", first)
            ):
                raise ValueError(
                    f"Invalid wildcard range: {part!r}"
                )

            low = int(first.replace("?", "0"), 16)
            high = int(first.replace("?", "F"), 16)

        else:
            low = int(first, 16)
            high = int(last, 16) if last else low

        if low > high or high > 0x10FFFF:
            raise ValueError(
                f"Invalid Unicode range bounds: {part!r}"
            )

        intervals.append((low, high))

    return intervals


def validate_range_id(range_id: str) -> str:
    """Validate a Unicode range ID for use in filenames."""
    if not isinstance(range_id, str):
        raise ValueError("Unicode range ID must be a string")

    if re.fullmatch(r"[A-Za-z0-9_-]+", range_id):
        return range_id

    raise ValueError(
        f"Invalid Unicode range ID: {range_id!r}"
    )


def _subset_options() -> subset.Options:
    options = subset.Options()
    options.flavor = "woff2"

    # Keep fontTools' script-aware default feature set.
    # '*' can cause unnecessary glyph closure and larger subsets
    # without improving normal browser shaping.
    options.name_IDs = "*"
    options.name_languages = "*"
    options.glyph_names = True
    options.legacy_kern = True
    options.symbol_cmap = False

    # Variation selectors live in cmap format 14 rather than
    # ordinary cmap; they are explicitly checked after subsetting,
    # so suppress their expected "missing Unicode" warnings
    # from fontTools' generic cmap closure.
    options.ignore_missing_unicodes = True

    options.notdef_glyph = True
    options.notdef_outline = True
    options.recalc_bounds = True
    options.recalc_timestamp = False
    options.canonical_order = True

    return options


def build_subset(
    source_path: str | Path,
    codepoints: list[int],
    output_dir: str | Path,
    font_name: str,
    weight: int,
    variation_sequences: dict[
        int,
        list[tuple[int, str | None]],
    ] | None = None,
    *,
    range_id: str | None = None,
) -> dict[str, Any]:
    source_path = Path(source_path)
    output_dir = Path(output_dir)

    # Range ID is optional.
    # None means that no ID suffix is added to the filename.
    filename_range_id = (
        validate_range_id(range_id)
        if range_id is not None
        else None
    )

    if not codepoints:
        raise ValueError(
            "Cannot build an empty Unicode subset"
        )

    source = TTFont(
        source_path,
        recalcBBoxes=False,
        recalcTimestamp=False,
    )

    try:
        source_axes = get_variable_axes(source)
        source_cmap = source.getBestCmap() or {}

        variation_sequences = variation_sequences or {}
        selectors = set(variation_sequences)

        missing = sorted(
            set(codepoints) - selectors - set(source_cmap)
        )

        if missing:
            raise ValueError(
                "Requested codepoints are missing from source font: "
                f"{missing[:8]}"
            )

        worker = TTFont(
            source_path,
            recalcBBoxes=False,
            recalcTimestamp=False,
        )

        try:
            sub = subset.Subsetter(
                options=_subset_options()
            )

            base_codepoints = sorted(
                set(codepoints) - selectors
            )

            # UVS non-default mappings can point to a glyph that
            # is not reachable through the base character's
            # ordinary cmap entry.
            #
            # Explicitly include those glyphs before subsetting,
            # then restore the requested format-14 mappings below.
            uvs_glyphs = sorted({
                glyph
                for mappings in variation_sequences.values()
                for _, glyph in mappings
                if glyph is not None
            })

            sub.populate(
                unicodes=base_codepoints,
                glyphs=uvs_glyphs,
            )

            sub.subset(worker)

            verify_axes(
                source_axes,
                get_variable_axes(worker),
                source_path.name,
            )

            # fontTools' generic subsetter may drop format-14
            # entries even when the base codepoint remains.
            #
            # Rebuild format 14 from the exact requested UVS
            # mappings; all non-default target glyphs were
            # explicitly included above.
            if variation_sequences:
                from fontTools.ttLib.tables._c_m_a_p import (
                    CmapSubtable,
                )

                format14 = next(
                    (
                        table
                        for table in worker["cmap"].tables
                        if table.format == 14
                    ),
                    None,
                )

                if format14 is None:
                    format14 = CmapSubtable.newSubtable(14)
                    format14.platformID = 0
                    format14.platEncID = 5
                    format14.language = 0xFF
                    format14.cmap = {}

                    worker["cmap"].tables.append(format14)

                # Force lazy decompilation first: it initializes
                # both uvsDict and the compatibility cmap attribute.
                #
                # A format-14 table with raw data otherwise bypasses
                # compile() and returns its original bytes, ignoring
                # a replaced uvsDict.
                if getattr(format14, "data", None):
                    format14.decompile(None, None)
                else:
                    format14.cmap = getattr(
                        format14,
                        "cmap",
                        {},
                    )

                    if not hasattr(format14, "uvsDict"):
                        format14.uvsDict = {}

                format14.data = None

                glyph_order = set(worker.getGlyphOrder())

                restored: dict[
                    int,
                    list[tuple[int, str | None]],
                ] = {}

                for selector, mappings in variation_sequences.items():
                    kept = []

                    for base, glyph in mappings:
                        if (
                            glyph is not None
                            and glyph not in glyph_order
                        ):
                            raise ValueError(
                                f"UVS target glyph {glyph!r} "
                                f"was not retained for "
                                f"U+{base:04X} U+{selector:04X}"
                            )

                        kept.append((int(base), glyph))

                    if kept:
                        restored[int(selector)] = kept

                format14.uvsDict = restored

            # fontTools may retain cmap aliases pulled in through
            # glyph/layout closure. A range file must expose only
            # the codepoints requested for that slice; glyph closure
            # remains intact in the glyph tables.
            allowed_cmap = set(codepoints) - selectors

            if "cmap" in worker:
                for table in worker["cmap"].tables:
                    if table.format == 14:
                        continue

                    if hasattr(table, "cmap"):
                        table.cmap = {
                            codepoint: glyph_name
                            for codepoint, glyph_name
                            in table.cmap.items()
                            if codepoint in allowed_cmap
                        }

            output_dir.mkdir(
                parents=True,
                exist_ok=True,
            )

            temp_path = (
                output_dir / ".subset.tmp.woff2"
            )

            worker.flavor = "woff2"
            worker.save(temp_path)

        finally:
            worker.close()

    finally:
        source.close()

    payload = temp_path.read_bytes()

    if not payload:
        temp_path.unlink(missing_ok=True)

        raise RuntimeError(
            "fontTools generated an empty WOFF2 file"
        )

    digest = hashlib.sha256(payload).hexdigest()

    weight_label = (
        "vf"
        if source_axes
        else str(weight)
    )

    range_suffix = (
        f".{filename_range_id}"
        if filename_range_id is not None
        else ""
    )

    filename = (
        f"{font_name}-{weight_label}-{digest[:12]}"
        f"{range_suffix}.woff2"
    )

    final_path = output_dir / filename

    if final_path.exists():
        if (
            hashlib.sha256(final_path.read_bytes()).hexdigest()
            != digest
        ):
            raise RuntimeError(
                f"SHA-256 filename collision: {filename}"
            )

        temp_path.unlink()

    else:
        temp_path.replace(final_path)

    return {
        "filename": filename,
        "path": final_path,
        "sha256": digest,
        "size": final_path.stat().st_size,
        "codepoints": sorted(set(codepoints)),
        "axes": source_axes,
        "variation_sequences": variation_sequences,
    }
