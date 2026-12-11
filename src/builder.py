from __future__ import annotations

import shutil
import tempfile
from bisect import bisect_left, bisect_right
from pathlib import Path
from typing import Any

from fontTools.ttLib import TTFont

from .config import validate_font_config
from .css_generator import generate_css
from .downloader import download_font_sources
from .font_inspector import (
    format_unicode_codepoints,
    inspect_font,
    select_variation_sequences,
)
from .harfbuzz_validator import validate_shaping
from .subsetter import build_subset, parse_unicode_range, validate_range_id
from .utils import format_file_size, replace_directory_atomically, write_json_atomic
from .validator import validate_woff2
from .variable_font import get_variable_axes


class FontBuilder:
    def __init__(
        self,
        config: dict,
        ranges: dict,
        output_dir: str | Path,
        token: str | None = None,
    ):
        validate_font_config(config)

        if not isinstance(ranges, dict) or not ranges:
            raise ValueError("Unicode ranges must be a non-empty object")

        for range_id, value in ranges.items():
            if not isinstance(value, str):
                raise ValueError("Unicode range values must be strings")

            validate_range_id(range_id)
            parse_unicode_range(value)

        self.config = config
        self.ranges = ranges
        self.output_dir = Path(output_dir)
        self.token = token

    @staticmethod
    def _select_codepoints(
        available: list[int],
        intervals: list[tuple[int, int]],
    ) -> list[int]:
        selected: set[int] = set()

        for start, end in intervals:
            left = bisect_left(available, start)
            right = bisect_right(available, end)
            selected.update(available[left:right])

        return sorted(selected)

    def _build_face(
        self,
        font_name: str,
        face_config: dict,
        source_path: Path,
        stage_dir: Path,
    ) -> dict[str, Any]:
        variant = face_config.get("variant", "Regular")
        weight = int(face_config.get("weight", 400))
        style = face_config.get("style", "normal")
        family = face_config.get("family", font_name)

        source_info = inspect_font(source_path)
        source_font = TTFont(
            source_path,
            recalcBBoxes=False,
            recalcTimestamp=False,
        )

        try:
            axes = get_variable_axes(source_font)
        finally:
            source_font.close()

        capability_summary = ", ".join(source_info["capabilities"])
        script_summary = ", ".join(source_info["scripts"]) or "none"

        print(
            f"  -> {font_name}-{variant} "
            f"({'variable' if axes else weight}); "
            f"capabilities: {capability_summary}; "
            f"scripts: {script_summary}"
        )

        subset_items: list[dict] = []
        total_size = 0

        for range_id, range_text in self.ranges.items():
            codepoints = self._select_codepoints(
                source_info["codepoints"],
                parse_unicode_range(range_text),
            )

            if not codepoints:
                continue

            uvs = select_variation_sequences(
                source_info["variation_sequences"],
                set(codepoints),
            )
            selectors = set(uvs)
            subset_codepoints = sorted(set(codepoints) | selectors)

            built = build_subset(
                source_path,
                subset_codepoints,
                stage_dir,
                font_name,
                weight,
                uvs,
                range_id=range_id,
            )

            structural = validate_woff2(
                built["path"],
                codepoints,
                axes,
                source_info["tables"],
                uvs,
            )

            shaping = validate_shaping(
                source_path,
                built["path"],
                subset_codepoints,
                axes,
                uvs,
            )

            effective_range = format_unicode_codepoints(set(codepoints))
            selector_range = format_unicode_codepoints(selectors)

            if selector_range:
                effective_range += ", " + selector_range

            subset_items.append({
                "id": range_id,
                "unicode_range": effective_range,
                "configured_unicode_range": range_text,
                "variation_selectors": sorted(selectors),
                "filename": built["filename"],
                "sha256": built["sha256"],
                "size": built["size"],
                "codepoint_count": len(codepoints),
                "included_variation_selectors": len(selectors),
                "glyph_count": structural["glyph_count"],
                "shaping": shaping,
            })

            total_size += built["size"]

        if not subset_items:
            raise RuntimeError(
                f"{font_name}-{variant}: no configured Unicode ranges matched"
            )

        css, css_min = generate_css(
            family,
            style,
            weight,
            subset_items,
            axes,
        )

        (stage_dir / f"{font_name}-{variant}.css").write_text(
            css,
            encoding="utf-8",
            newline="\n",
        )
        (stage_dir / f"{font_name}-{variant}.min.css").write_text(
            css_min + "\n",
            encoding="utf-8",
            newline="\n",
        )

        print(
            f"     {len(subset_items)} subsets, "
            f"{format_file_size(total_size)}; HarfBuzz checks passed"
        )

        return {
            "variant": variant,
            "variable": bool(axes),
            "axes": axes,
            "created_subsets": len(subset_items),
            "total_size": total_size,
            "subsets": subset_items,
        }

    def process_update(self, update: dict) -> dict:
        name = update["name"]
        font_config = next(
            (
                font
                for font in self.config["fonts"]
                if font["name"] == name
            ),
            None,
        )

        if font_config is None:
            raise RuntimeError(f"No font configuration found for {name}")

        print(
            f"\n{'=' * 64}\n"
            f"Processing {name} ({update['version']})\n"
            f"{'=' * 64}"
        )

        self.output_dir.mkdir(parents=True, exist_ok=True)
        destination = self.output_dir / name

        with tempfile.TemporaryDirectory(
            prefix=f".{name}.",
            dir=self.output_dir,
        ) as temporary:
            work_dir = Path(temporary)
            stage_dir = work_dir / "stage"
            stage_dir.mkdir()

            if destination.exists():
                shutil.copytree(
                    destination,
                    stage_dir,
                    dirs_exist_ok=True,
                )

            faces = font_config["files"]

            # All configured faces are rebuilt as one font-level transaction.
            # Removing every old subset also cleans up files from the previous naming scheme.
            for old in stage_dir.glob("*.woff2"):
                old.unlink()

            for old in stage_dir.glob(f"{name}-*.css"):
                old.unlink()

            sources = download_font_sources(
                font_config,
                update.get("assets", []),
                update["version"],
                work_dir,
                self.token,
            )

            results = [
                self._build_face(name, face, source, stage_dir)
                for face, source in sources
            ]

            # Every face is complete and validated before the live directory changes.
            replace_directory_atomically(stage_dir, destination)

        return {
            "name": name,
            "version": update["version"],
            "variants": results,
        }
