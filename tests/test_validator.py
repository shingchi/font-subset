import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from src.validator import validate_woff2, _validate_uvs_mappings
from src.validate_package import validate_package


class ValidatorTests(unittest.TestCase):

    def test_uvs_validation_accepts_woff2_renamed_non_default_glyph(self):
        class Format14:
            format = 14
            uvsDict = {
                0xFE00: [(0x90CE, "glyph00042")]
            }

        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "subset.woff2"

            _validate_uvs_mappings(
                path,
                {
                    0xFE00: [
                        (0x90CE, "source-original-glyph-name")
                    ]
                },
                [Format14()],
                {"glyph00042"},
            )

    def test_uvs_validation_decompiles_lazy_format14_table(self):
        class LazyFormat14:
            format = 14
            data = b"raw-format14-data"

            def decompile(self, data, tt_font):
                self.uvsDict = {
                    0xFE00: [(0x90CE, "subset-glyph")]
                }
                self.data = None

        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "subset.woff2"
            table = LazyFormat14()

            _validate_uvs_mappings(
                path,
                {
                    0xFE00: [
                        (0x90CE, "source-glyph")
                    ]
                },
                [table],
                {"subset-glyph"},
            )

            self.assertIsNone(table.data)

    def test_uvs_validation_rejects_missing_base_sequence(self):
        class Format14:
            format = 14
            uvsDict = {
                0xFE00: [(0x4E00, None)]
            }

        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "subset.woff2"

            with self.assertRaisesRegex(
                ValueError,
                r"U\+90CE U\+FE00",
            ):
                _validate_uvs_mappings(
                    path,
                    {
                        0xFE00: [
                            (0x90CE, None)
                        ]
                    },
                    [Format14()],
                    {"uni4E00"},
                )

    def test_missing_file_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ValueError):
                validate_woff2(
                    Path(temp) / "missing.woff2",
                    [65],
                    [],
                )

    def test_package_accepts_filename_with_and_without_range_id(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            output = root / "fonts"
            directory = output / "Demo"
            directory.mkdir(parents=True)

            config = root / "fonts.json"

            config.write_text(
                json.dumps({
                    "fonts": [
                        {
                            "name": "Demo",
                            "repo": "owner/repo",
                            "files": [
                                {
                                    "asset": "font.ttf",
                                    "variant": "Regular",
                                    "weight": 400,
                                }
                            ],
                        }
                    ]
                }),
                encoding="utf-8",
            )

            payload_without_id = b"woff2 without range id"
            digest_without_id = hashlib.sha256(
                payload_without_id
            ).hexdigest()

            filename_without_id = (
                f"Demo-400-{digest_without_id[:12]}.woff2"
            )

            (directory / filename_without_id).write_bytes(
                payload_without_id
            )

            payload_with_id = b"woff2 with range id"
            digest_with_id = hashlib.sha256(
                payload_with_id
            ).hexdigest()

            filename_with_id = (
                f"Demo-400-{digest_with_id[:12]}.4.woff2"
            )

            (directory / filename_with_id).write_bytes(
                payload_with_id
            )

            css = (
                "@font-face{"
                f'src:url("{filename_without_id}");'
                "}"
                "@font-face{"
                f'src:url("{filename_with_id}");'
                "}"
            )

            (directory / "Demo-Regular.css").write_text(
                css,
                encoding="utf-8",
            )

            (directory / "Demo-Regular.min.css").write_text(
                css,
                encoding="utf-8",
            )

            (output / "versions.json").write_text(
                '{"Demo":"v1"}',
                encoding="utf-8",
            )

            (output / "package.json").write_text(
                '{"name":"@test/font","files":["Demo","versions.json"]}',
                encoding="utf-8",
            )

            self.assertEqual(
                validate_package(config, output),
                [],
            )

    def test_package_rejects_filename_with_incorrect_hash(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            output = root / "fonts"
            directory = output / "Demo"
            directory.mkdir(parents=True)

            config = root / "fonts.json"

            config.write_text(
                json.dumps({
                    "fonts": [
                        {
                            "name": "Demo",
                            "repo": "owner/repo",
                            "files": [
                                {
                                    "asset": "font.ttf",
                                    "variant": "Regular",
                                    "weight": 400,
                                }
                            ],
                        }
                    ]
                }),
                encoding="utf-8",
            )

            payload = b"test woff2 bytes"

            # The hash in the filename intentionally does not match
            # the actual WOFF2 content.
            filename = (
                "Demo-400-000000000000.latin-ext.woff2"
            )

            (directory / filename).write_bytes(payload)

            css = f'@font-face{{src:url("{filename}");}}'

            (directory / "Demo-Regular.css").write_text(
                css,
                encoding="utf-8",
            )

            (directory / "Demo-Regular.min.css").write_text(
                css,
                encoding="utf-8",
            )

            (output / "versions.json").write_text(
                '{"Demo":"v1"}',
                encoding="utf-8",
            )

            (output / "package.json").write_text(
                '{"name":"@test/font","files":["Demo","versions.json"]}',
                encoding="utf-8",
            )

            errors = validate_package(config, output)

            self.assertTrue(
                any(
                    "filename hash does not match" in error
                    for error in errors
                )
            )


if __name__ == "__main__":
    unittest.main()
