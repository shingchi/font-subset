import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from font_processor import FontProcessor
from utils import hash_id


def make_font(path: Path) -> None:
    builder = FontBuilder(1000, isTTF=True)
    order = [".notdef", "A", "B"]
    builder.setupGlyphOrder(order)
    glyphs = {}
    for name in order:
        pen = TTGlyphPen(None)
        glyphs[name] = pen.glyph()
    builder.setupGlyf(glyphs)
    builder.setupHorizontalMetrics({name: (500, 0) for name in order})
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupCharacterMap({65: "A", 66: "B"})
    builder.setupNameTable({
        "familyName": "Fixture", "styleName": "Regular",
        "uniqueFontIdentifier": "Fixture Regular",
        "fullName": "Fixture Regular", "psName": "Fixture-Regular",
    })
    builder.setupOS2(sTypoAscender=800, sTypoDescender=-200, usWinAscent=800, usWinDescent=200)
    builder.setupPost()
    builder.setupMaxp()
    builder.save(path)


class ProcessorTests(unittest.TestCase):
    def test_process_update_builds_and_replaces_font_dir(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.ttf"
            make_font(source)
            output = root / "fonts"
            config = {"fonts": [{
                "name": "Fixture",
                "files": [{
                    "asset_pattern": r"fixture\.ttf",
                    "font_pattern": None,
                    "variant": "Regular",
                    "weight": 400,
                }],
            }]}
            processor = FontProcessor(config, {"0": "U+0041-0042"}, output)
            asset = {"name": "fixture.ttf", "browser_download_url": "https://example.invalid/fixture.ttf"}
            with patch("font_processor.download_file", return_value=source):
                result = processor.process_update({
                    "name": "Fixture", "version": "v1", "assets": [asset],
                })
            self.assertEqual(result["version"], "v1")
            directory = output / "Fixture"
            expected = f"Fixture-Regular-{hash_id('Fixture-Regular-0')}.woff2"
            self.assertTrue((directory / expected).is_file())
            self.assertTrue((directory / "Fixture-Regular.css").is_file())
            self.assertTrue((directory / "Fixture-Regular.min.css").is_file())

    def test_failed_build_keeps_previous_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            output = root / "fonts"
            destination = output / "Fixture"
            destination.mkdir(parents=True)
            marker = destination / "keep.txt"
            marker.write_text("old", encoding="utf-8")
            processor = FontProcessor(
                {"fonts": [{"name": "Fixture", "files": [{
                    "asset_pattern": r"missing\.ttf",
                    "variant": "Regular", "weight": 400,
                }]}]},
                {"0": "U+0041"},
                output,
            )
            with self.assertRaises(RuntimeError):
                processor.process_update({
                    "name": "Fixture", "version": "v2", "assets": [],
                })
            self.assertEqual(marker.read_text(encoding="utf-8"), "old")


if __name__ == "__main__":
    unittest.main()
