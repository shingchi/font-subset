import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from utils import hash_id, parse_unicode_range, generate_css
from validate_package import validate_package
from check_updates import _font_output_complete


class UtilityTests(unittest.TestCase):
    def test_unicode_ranges(self):
        self.assertEqual(parse_unicode_range("U+0-FF"), [(0, 255)])
        self.assertEqual(parse_unicode_range("U+4E00-9FFF, U+3000"), [(0x4E00, 0x9FFF), (0x3000, 0x3000)])

    def test_reject_invalid_range(self):
        with self.assertRaises(ValueError):
            parse_unicode_range("U+9FFF-4E00")

    def test_hash_compatibility(self):
        self.assertEqual(hash_id("LxgwWenkaiGB-Regular-0"), "57d18d76f80e50f7723caaa8c16b949f"[:32])

    def test_package_validation_requires_all_font_variants(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            config = base / "fonts.json"
            config.write_text(
                '{"fonts":[{"name":"Demo","files":[{"variant":"Regular"}]}]}',
                encoding="utf-8",
            )
            self.assertTrue(validate_package(config, base / "output"))
            font_dir = base / "output" / "Demo"
            font_dir.mkdir(parents=True)
            (font_dir / "Demo-Regular.css").write_text("a", encoding="utf-8")
            (font_dir / "Demo-Regular.min.css").write_text("a", encoding="utf-8")
            (font_dir / "Demo-Regular-abc.woff2").write_bytes(b"font")
            (base / "output" / "versions.json").write_text(
                '{"Demo":"v1"}', encoding="utf-8"
            )
            self.assertEqual(validate_package(config, base / "output"), [])

    def test_incomplete_npm_font_is_detected_for_rebuild(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            font = {"name": "Demo", "files": [{"variant": "Regular"}, {"variant": "Bold"}]}
            directory = root / "Demo"
            directory.mkdir()
            (directory / "Demo-Regular.css").write_text("a", encoding="utf-8")
            (directory / "Demo-Regular.min.css").write_text("a", encoding="utf-8")
            (directory / "Demo-Regular-abc.woff2").write_bytes(b"font")
            self.assertFalse(_font_output_complete(root, font))
            (directory / "Demo-Bold.css").write_text("a", encoding="utf-8")
            (directory / "Demo-Bold.min.css").write_text("a", encoding="utf-8")
            (directory / "Demo-Bold-def.woff2").write_bytes(b"font")
            self.assertTrue(_font_output_complete(root, font))

    def test_css_outputs_same_faces(self):
        normal, mini = generate_css("Example", "Regular", 400, [{
            "id": "0", "filename": "subset.woff2", "unicode_range": "U+0000-00FF",
        }])
        self.assertIn("subset.woff2", normal)
        self.assertIn("subset.woff2", mini)
        self.assertIn("unicode-range", normal)
        self.assertIn("unicode-range", mini)


if __name__ == "__main__":
    unittest.main()
