import unittest
import hashlib
from pathlib import Path
from src.config import validate_font_config
from src.subsetter import parse_unicode_range


class ConfigTests(unittest.TestCase):
    def test_unicode_range_contract_is_unchanged(self):
        path = Path(__file__).resolve().parents[1] / "config" / "unicode_ranges.json"
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), "c73d60147eaa5c556eb5068fa5285bff2a8a9d55e2ea366e571f348e90bc1a81")
        import json
        self.assertEqual(len(json.loads(path.read_text(encoding="utf-8"))), 101)

    def test_valid_flat_config(self):
        validate_font_config({"fonts": [{"name": "Example", "repo": "owner/repo", "files": [{"asset": "font.ttf", "variant": "Regular", "weight": 400}]}]})

    def test_variable_font_repository_path_is_valid(self):
        validate_font_config({"fonts": [{"name": "SourceHanSerif", "repo": "adobe-fonts/source-han-serif", "files": [{"path": "Variable/TTF/SourceHanSerifSC-VF.ttf", "variant": "Variable"}]}]})

    def test_exactly_one_source_is_required(self):
        item = {"name": "Example", "repo": "owner/repo", "files": [{"asset": "font.ttf", "path": "fonts/font.ttf"}]}
        with self.assertRaises(ValueError):
            validate_font_config({"fonts": [item]})

    def test_archive_requires_inner_filename(self):
        item = {"name": "Example", "repo": "owner/repo", "files": [{"archive": "fonts*.zip"}]}
        with self.assertRaises(ValueError):
            validate_font_config({"fonts": [item]})

    def test_duplicate_font_rejected(self):
        item = {"name": "Example", "repo": "owner/repo", "files": [{"asset": "font.ttf", "weight": 400}]}
        with self.assertRaises(ValueError): validate_font_config({"fonts": [item, item]})

    def test_unicode_range_hex_and_wildcard(self):
        self.assertEqual(parse_unicode_range("U+0041-005A, U+4E??"), [(0x41, 0x5A), (0x4E00, 0x4EFF)])

    def test_invalid_unicode_range_rejected(self):
        with self.assertRaises(ValueError): parse_unicode_range("U+110000")
