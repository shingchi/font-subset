import tempfile
import unittest
import importlib.util
from unittest.mock import patch
from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen

from src.subsetter import build_subset
from src.validator import validate_woff2
from src.harfbuzz_validator import validate_shaping, _samples


def make_test_font(path: Path, variable: bool = False) -> None:
    fb = FontBuilder(1000, isTTF=True)
    glyph_order = [".notdef", "space", "A", "B"]
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap({32: "space", 65: "A", 66: "B"})

    glyphs = {}

    for name in glyph_order:
        pen = TTGlyphPen(None)

        if name not in {".notdef", "space"}:
            pen.moveTo((100, 0))
            pen.lineTo((500, 0))
            pen.lineTo((500, 700))
            pen.lineTo((100, 700))
            pen.closePath()

        glyphs[name] = pen.glyph()

    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics({
        name: (600, 0)
        for name in glyph_order
    })
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({
        "familyName": "Test Font",
        "styleName": "Regular",
        "uniqueFontIdentifier": "TestFont-Regular",
        "fullName": "Test Font Regular",
        "psName": "TestFont-Regular",
    })
    fb.setupOS2(
        sTypoAscender=800,
        sTypoDescender=-200,
        usWinAscent=800,
        usWinDescent=200,
        usWeightClass=400,
    )
    fb.setupPost()
    fb.setupMaxp()

    if variable:
        fb.setupFvar(
            [("wght", 100, 400, 900, "Weight")],
            [
                {
                    "location": {"wght": 400},
                    "stylename": "Regular",
                }
            ],
        )

    fb.save(path)


class SubsetterTests(unittest.TestCase):

    def test_variable_font_uses_vf_filename(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "variable.ttf"
            make_test_font(source, variable=True)

            result = build_subset(
                source,
                [65],
                root / "out",
                "Example",
                400,
                range_id="cyrillic",
            )

            self.assertRegex(
                result["filename"],
                r"^Example-vf-[0-9a-f]{12}\.cyrillic\.woff2$",
            )

            report = validate_woff2(
                result["path"],
                [65],
                result["axes"],
            )

            self.assertEqual(report["cmap_count"], 1)

    def test_build_validate_and_shape_woff2(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source.ttf"
            make_test_font(source)

            result = build_subset(
                source,
                [65, 66],
                root / "out",
                "Example",
                400,
                range_id="4",
            )

            self.assertRegex(
                result["filename"],
                r"^Example-400-[0-9a-f]{12}\.4\.woff2$",
            )

            report = validate_woff2(
                result["path"],
                [65, 66],
                [],
            )

            self.assertEqual(report["cmap_count"], 2)

            # Unrequested source cmap entries must not leak into a generated slice.
            second = build_subset(
                source,
                [65],
                root / "single",
                "Example",
                400,
                range_id="4",
            )

            single_report = validate_woff2(
                second["path"],
                [65],
                [],
            )

            self.assertEqual(single_report["cmap_count"], 1)

            second = build_subset(
                source,
                [65, 66],
                root / "again",
                "Example",
                400,
                range_id="4",
            )

            self.assertEqual(
                result["filename"],
                second["filename"],
            )

            if importlib.util.find_spec("uharfbuzz"):
                shaping = validate_shaping(
                    source,
                    result["path"],
                    [65, 66],
                    [],
                )

                self.assertGreater(
                    shaping["shaping_checks"],
                    0,
                )

    def test_range_id_is_optional(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source.ttf"
            make_test_font(source)

            result = build_subset(
                source,
                [65],
                root / "out",
                "Example",
                400,
            )

            self.assertRegex(
                result["filename"],
                r"^Example-400-[0-9a-f]{12}\.woff2$",
            )

    def test_none_range_id_omits_filename_suffix(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source.ttf"
            make_test_font(source)

            result = build_subset(
                source,
                [65],
                root / "out",
                "Example",
                400,
                range_id=None,
            )

            self.assertRegex(
                result["filename"],
                r"^Example-400-[0-9a-f]{12}\.woff2$",
            )

    def test_requested_unicode_variation_sequence_is_preserved(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "uvs.ttf"
            make_test_font(source)

            from fontTools.ttLib import TTFont
            from fontTools.ttLib.tables._c_m_a_p import CmapSubtable

            font = TTFont(source)
            table = CmapSubtable.newSubtable(14)
            table.platformID = 0
            table.platEncID = 5
            table.language = 0xFF
            table.cmap = {}

            # A + FE00 selects the alternate B glyph (non-default UVS).
            table.uvsDict = {
                0xFE00: [(65, "B")]
            }

            font["cmap"].tables.append(table)
            font.save(source)
            font.close()

            expected_uvs = {
                0xFE00: [(65, "B")]
            }

            result = build_subset(
                source,
                [65, 0xFE00],
                root / "out",
                "UVSTest",
                400,
                expected_uvs,
                range_id="cyrillic",
            )

            report = validate_woff2(
                result["path"],
                [65],
                [],
                expected_variation_sequences=expected_uvs,
            )

            self.assertEqual(report["cmap_count"], 1)

    def test_existing_format14_raw_data_is_recompiled_after_uvs_replacement(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "uvs-raw.ttf"
            make_test_font(source)

            from fontTools.ttLib import TTFont
            from fontTools.ttLib.tables._c_m_a_p import CmapSubtable

            font = TTFont(source)

            # Keep only U+0041 in the ordinary cmap; the UVS alternate glyph
            # remains reachable exclusively through format 14.
            for cmap_table in font["cmap"].tables:
                if cmap_table.format != 14:
                    cmap_table.cmap.pop(66, None)

            table = CmapSubtable.newSubtable(14)
            table.platformID = 0
            table.platEncID = 5
            table.language = 0xFF
            table.cmap = {}
            table.uvsDict = {
                0xFE00: [(65, "B")]
            }

            font["cmap"].tables.append(table)
            font.save(source)
            font.close()

            # Simulate the fontTools path where the original format-14 table
            # survives subset() with its lazily loaded raw payload intact.
            with patch(
                "src.subsetter.subset.Subsetter.subset",
                autospec=True,
            ):
                result = build_subset(
                    source,
                    [65, 0xFE00],
                    root / "out",
                    "UVSRawTest",
                    400,
                    {0xFE00: [(65, "B")]},
                    range_id="cyrillic",
                )

            report = validate_woff2(
                result["path"],
                [65],
                [],
                expected_variation_sequences={
                    0xFE00: [(65, "B")]
                },
            )

            self.assertEqual(report["cmap_count"], 1)

    def test_default_ignorable_controls_are_not_standalone_shaping_samples(self):
        samples = _samples([
            0x200B,
            0x200C,
            0x200D,
            0x41,
            0x42,
        ])

        self.assertNotIn("\u200b", samples)
        self.assertNotIn("\u200c", samples)
        self.assertNotIn("\u200d", samples)
        self.assertIn("A", samples)

    def test_range_id_is_used_unchanged_in_filename(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source.ttf"
            make_test_font(source)

            cases = {
                "4": ".4.woff2",
                "21": ".21.woff2",
                "cyrillic": ".cyrillic.woff2",
                "vietnamese": ".vietnamese.woff2",
                "latin-ext": ".latin-ext.woff2",
                "latin": ".latin.woff2",
            }

            for range_id, suffix in cases.items():
                with self.subTest(range_id=range_id):
                    result = build_subset(
                        source,
                        [65],
                        root / range_id.replace("/", "_"),
                        "Example",
                        400,
                        range_id=range_id,
                    )

                    self.assertTrue(
                        result["filename"].endswith(suffix)
                    )

    def test_different_range_ids_produce_different_filenames(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source.ttf"
            make_test_font(source)

            numeric = build_subset(
                source,
                [65],
                root / "numeric",
                "Example",
                400,
                range_id="4",
            )

            named = build_subset(
                source,
                [65],
                root / "named",
                "Example",
                400,
                range_id="cyrillic",
            )

            self.assertEqual(
                numeric["sha256"],
                named["sha256"],
            )

            self.assertNotEqual(
                numeric["filename"],
                named["filename"],
            )

    def test_invalid_range_id_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source.ttf"
            make_test_font(source)

            for range_id in (
                "",
                "[4]",
                "[21]",
                "[4",
                "4]",
                "latin.ext",
                "../latin",
                "latin ext",
            ):
                with self.subTest(range_id=range_id):
                    with self.assertRaises(ValueError):
                        build_subset(
                            source,
                            [65],
                            root / "out",
                            "Example",
                            400,
                            range_id=range_id,
                        )


if __name__ == "__main__":
    unittest.main()
