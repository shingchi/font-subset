from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

from fontTools.ttLib import TTFont

if importlib.util.find_spec("uharfbuzz"):
    import uharfbuzz as hb

from src.harfbuzz_validator import validate_shaping
from src.subsetter import build_subset
from src.validator import validate_woff2
from .font_factory import make_font


def _shape(path: Path, text: str) -> tuple[int, int]:
    # Decode WOFF2 with fontTools first so the test does not depend on whether
    # this HarfBuzz build has its own WOFF2/Brotli reader enabled.
    with tempfile.TemporaryDirectory() as temporary:
        decoded = TTFont(path, recalcBBoxes=False, recalcTimestamp=False)
        sfnt = Path(temporary) / "font.ttf"

        try:
            decoded.flavor = None
            decoded.save(sfnt)
        finally:
            decoded.close()

        blob = hb.Blob.from_file_path(str(sfnt))
        face = hb.Face(blob)
        font = hb.Font(face)
        font.scale = (face.upem, face.upem)

        buffer = hb.Buffer()
        buffer.add_str(text)
        buffer.guess_segment_properties()

        hb.shape(font, buffer)

        return (
            len(buffer.glyph_infos),
            sum(position.x_advance for position in buffer.glyph_positions),
        )


@unittest.skipUnless(
    importlib.util.find_spec("uharfbuzz"),
    "uharfbuzz is required for complex shaping tests",
)
class ComplexShapingCompatibilityTests(unittest.TestCase):

    def test_gsub_ligature_and_gpos_kerning_survive_subsetting(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = make_font(
                root / "complex.ttf",
                complex_shaping=True,
            )

            # The source GSUB ligature turns two characters into one glyph.
            self.assertEqual(_shape(source, "fi")[0], 1)

            # GPOS kerning should reduce the total advance.
            self.assertLess(_shape(source, "AV")[1], 1200)

            result = build_subset(
                source,
                [65, 86, 102, 105],
                root / "out",
                "ComplexFixture",
                400,
                range_id="test",
            )

            validate_woff2(
                result["path"],
                [65, 86, 102, 105],
                [],
            )

            shaping = validate_shaping(
                source,
                result["path"],
                [65, 86, 102, 105],
                [],
            )

            self.assertGreater(shaping["shaping_checks"], 0)

            # Verify GSUB ligature still works after subsetting.
            self.assertEqual(_shape(result["path"], "fi")[0], 1)

            # Verify GPOS kerning still works after subsetting.
            self.assertLess(_shape(result["path"], "AV")[1], 1200)


class ComplexLayoutTableCompatibilityTests(unittest.TestCase):

    def test_gsub_gpos_tables_survive_woff2_subsetting(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)

            source = make_font(
                root / "layout.ttf",
                complex_shaping=True,
            )

            result = build_subset(
                source,
                [65, 86, 102, 105],
                root / "out",
                "LayoutFixture",
                400,
                range_id="test",
            )

            report = validate_woff2(
                result["path"],
                [65, 86, 102, 105],
                [],
            )

            self.assertIn("GSUB", report["tables"])
            self.assertIn("GPOS", report["tables"])

            font = TTFont(result["path"])

            try:
                self.assertIn("GSUB", font)
                self.assertIn("GPOS", font)
            finally:
                font.close()
