import tempfile
import unittest
from pathlib import Path
from src.validator import validate_woff2, _validate_uvs_mappings
from src.validate_package import validate_package
import hashlib
import json


class ValidatorTests(unittest.TestCase):
    def test_uvs_validation_accepts_woff2_renamed_non_default_glyph(self):
        class Format14:
            format = 14
            uvsDict = {0xFE00: [(0x90CE, "glyph00042")]}

        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "subset.woff2"
            _validate_uvs_mappings(
                path, {0xFE00: [(0x90CE, "source-original-glyph-name")]},
                [Format14()], {"glyph00042"},
            )

    def test_uvs_validation_decompiles_lazy_format14_table(self):
        class LazyFormat14:
            format = 14
            data = b"raw-format14-data"

            def decompile(self, data, tt_font):
                self.uvsDict = {0xFE00: [(0x90CE, "subset-glyph")]}
                self.data = None

        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "subset.woff2"
            table = LazyFormat14()
            _validate_uvs_mappings(
                path, {0xFE00: [(0x90CE, "source-glyph")]},
                [table], {"subset-glyph"},
            )
            self.assertIsNone(table.data)

    def test_uvs_validation_rejects_missing_base_sequence(self):
        class Format14:
            format = 14
            uvsDict = {0xFE00: [(0x4E00, None)]}

        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "subset.woff2"
            with self.assertRaisesRegex(ValueError, r"U\+90CE U\+FE00"):
                _validate_uvs_mappings(
                    path, {0xFE00: [(0x90CE, None)]}, [Format14()], {"uni4E00"}
                )

    def test_missing_file_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ValueError): validate_woff2(Path(temp) / "missing.woff2", [65], [])

    def test_package_css_references_and_hash_are_validated(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); output = root / "fonts"; directory = output / "Demo"
            directory.mkdir(parents=True)
            config = root / "fonts.json"
            config.write_text(json.dumps({"fonts": [{"name": "Demo", "repo": "owner/repo", "files": [{"asset": "font.ttf", "variant": "Regular", "weight": 400}]}]}))
            payload = b"test woff2 bytes"
            digest = hashlib.sha256(payload).hexdigest()
            filename = f"Demo-400-{digest[:12]}.woff2"
            (directory / filename).write_bytes(payload)
            css = f'@font-face{{src:url("{filename}");}}'
            (directory / "Demo-Regular.css").write_text(css)
            (directory / "Demo-Regular.min.css").write_text(css)
            (output / "versions.json").write_text('{"Demo":"v1"}')
            (output / "package.json").write_text('{"name":"@test/font","files":["Demo","versions.json"]}')
            self.assertEqual(validate_package(config, output), [])

if __name__ == "__main__": unittest.main()
