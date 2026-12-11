import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.check_updates import _font_output_complete, check_updates


class UpdateCompletenessTests(unittest.TestCase):

    def _write_font_output(
        self,
        root: Path,
        filename: str,
        variant: str = "Regular",
        payload: bytes = b"fake but nonempty woff2 fixture",
    ) -> None:
        directory = root / "Example"
        directory.mkdir(parents=True, exist_ok=True)

        (directory / filename).write_bytes(payload)

        css = f'@font-face{{src:url("{filename}");}}'

        (directory / f"Example-{variant}.css").write_text(
            css,
            encoding="utf-8",
        )

        (directory / f"Example-{variant}.min.css").write_text(
            css,
            encoding="utf-8",
        )

    def test_new_content_hash_format_is_complete(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            payload = b"fake but nonempty woff2 fixture"
            digest = hashlib.sha256(payload).hexdigest()
            filename = f"Example-400-{digest[:12]}.test.woff2"

            self._write_font_output(
                root,
                filename,
                payload=payload,
            )

            font = {
                "name": "Example",
                "files": [{"variant": "Regular"}],
            }

            self.assertTrue(
                _font_output_complete(root, font)
            )

    def test_static_filename_without_range_id_is_complete(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            payload = b"static woff2 fixture"
            digest = hashlib.sha256(payload).hexdigest()
            filename = f"Example-400-{digest[:12]}.woff2"

            self._write_font_output(
                root,
                filename,
                payload=payload,
            )

            font = {
                "name": "Example",
                "files": [{"variant": "Regular"}],
            }

            self.assertTrue(
                _font_output_complete(root, font)
            )

    def test_static_filename_with_numeric_range_id_is_complete(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            payload = b"static numeric range fixture"
            digest = hashlib.sha256(payload).hexdigest()
            filename = f"Example-400-{digest[:12]}.4.woff2"

            self._write_font_output(
                root,
                filename,
                payload=payload,
            )

            font = {
                "name": "Example",
                "files": [{"variant": "Regular"}],
            }

            self.assertTrue(
                _font_output_complete(root, font)
            )

    def test_static_filename_with_named_range_id_is_complete(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            payload = b"static named range fixture"
            digest = hashlib.sha256(payload).hexdigest()
            filename = (
                f"Example-400-{digest[:12]}.latin-ext.woff2"
            )

            self._write_font_output(
                root,
                filename,
                payload=payload,
            )

            font = {
                "name": "Example",
                "files": [{"variant": "Regular"}],
            }

            self.assertTrue(
                _font_output_complete(root, font)
            )

    def test_variable_vf_filename_is_complete(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            payload = b"variable woff2 fixture"
            digest = hashlib.sha256(payload).hexdigest()
            filename = f"Example-vf-{digest[:12]}.test.woff2"

            self._write_font_output(
                root,
                filename,
                variant="Variable",
                payload=payload,
            )

            font = {
                "name": "Example",
                "files": [{"variant": "Variable"}],
            }

            self.assertTrue(
                _font_output_complete(root, font)
            )

    def test_variable_vf_filename_without_range_id_is_complete(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            payload = b"variable no range fixture"
            digest = hashlib.sha256(payload).hexdigest()
            filename = f"Example-vf-{digest[:12]}.woff2"

            self._write_font_output(
                root,
                filename,
                variant="Variable",
                payload=payload,
            )

            font = {
                "name": "Example",
                "files": [{"variant": "Variable"}],
            }

            self.assertTrue(
                _font_output_complete(root, font)
            )

    def test_variable_vf_filename_with_named_range_id_is_complete(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            payload = b"variable named range fixture"
            digest = hashlib.sha256(payload).hexdigest()
            filename = (
                f"Example-vf-{digest[:12]}.cyrillic.woff2"
            )

            self._write_font_output(
                root,
                filename,
                variant="Variable",
                payload=payload,
            )

            font = {
                "name": "Example",
                "files": [{"variant": "Variable"}],
            }

            self.assertTrue(
                _font_output_complete(root, font)
            )

    def test_repository_path_source_does_not_require_release_assets(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config_path = root / "fonts.json"
            versions_path = root / "versions.json"

            config_path.write_text(
                '{"fonts":[{"name":"SourceHanSerif","repo":"adobe-fonts/source-han-serif",'
                '"files":[{"path":"Variable/TTF/SourceHanSerifSC-VF.ttf","variant":"Variable"}]}]}',
                encoding="utf-8",
            )

            versions_path.write_text(
                "{}",
                encoding="utf-8",
            )

            release = {
                "tag_name": "2.003R",
                "assets": [],
                "html_url": (
                    "https://github.com/adobe-fonts/source-han-serif/"
                    "releases/tag/2.003R"
                ),
            }

            with patch(
                "src.check_updates.get_release",
                return_value=release,
            ):
                updates = check_updates(
                    str(config_path),
                    str(versions_path),
                )

            self.assertEqual(
                updates[0]["version"],
                "2.003R",
            )
            self.assertEqual(
                updates[0]["assets"],
                [],
            )

    def test_old_range_id_filename_forces_rebuild(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            directory = root / "Example"
            directory.mkdir()

            payload = b"old file"
            digest = hashlib.sha256(payload).hexdigest()

            # Old format: Range ID appeared before the hash.
            filename = (
                f"Example-Regular-4-{digest[:12]}.woff2"
            )

            (directory / filename).write_bytes(payload)

            css = f'@font-face{{src:url("{filename}");}}'

            (directory / "Example-Regular.css").write_text(
                css,
                encoding="utf-8",
            )

            (directory / "Example-Regular.min.css").write_text(
                css,
                encoding="utf-8",
            )

            font = {
                "name": "Example",
                "files": [{"variant": "Regular"}],
            }

            self.assertFalse(
                _font_output_complete(root, font)
            )

    def test_force_build_includes_all_fonts(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config_path = root / "fonts.json"
            versions_path = root / "versions.json"

            fonts = [
                {
                    "name": "FontA",
                    "repo": "owner/font-a",
                    "files": [
                        {
                            "path": "font.ttf",
                            "variant": "Regular",
                        }
                    ],
                },
                {
                    "name": "FontB",
                    "repo": "owner/font-b",
                    "files": [
                        {
                            "path": "font.ttf",
                            "variant": "Variable",
                        }
                    ],
                },
            ]

            config_path.write_text(
                json.dumps({"fonts": fonts}),
                encoding="utf-8",
            )

            versions_path.write_text(
                json.dumps({
                    "FontA": "v1.0",
                    "FontB": "v2.0",
                }),
                encoding="utf-8",
            )

            releases = {
                "owner/font-a": {
                    "tag_name": "v1.0",
                    "assets": [],
                    "html_url": "https://example.com/font-a",
                },
                "owner/font-b": {
                    "tag_name": "v2.0",
                    "assets": [],
                    "html_url": "https://example.com/font-b",
                },
            }

            with patch(
                "src.check_updates.get_release",
                side_effect=lambda repo, *args: releases[repo],
            ):
                updates = check_updates(
                    str(config_path),
                    str(versions_path),
                    force_build=True,
                )

            self.assertEqual(
                {item["name"] for item in updates},
                {"FontA", "FontB"},
            )

            self.assertTrue(
                all(
                    item["rebuild_reason"] == "force_build"
                    for item in updates
                )
            )

    def test_force_build_rebuilds_complete_fonts(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config_path = root / "fonts.json"
            versions_path = root / "versions.json"
            output_dir = root / "fonts"

            font_dir = output_dir / "FontA"
            font_dir.mkdir(parents=True)

            payload = b"complete font fixture"
            digest = hashlib.sha256(payload).hexdigest()
            filename = f"FontA-400-{digest[:12]}.test.woff2"

            (font_dir / filename).write_bytes(payload)

            css = f'@font-face{{src:url("{filename}");}}'

            (font_dir / "FontA-Regular.css").write_text(
                css,
                encoding="utf-8",
            )

            (font_dir / "FontA-Regular.min.css").write_text(
                css,
                encoding="utf-8",
            )

            fonts = [
                {
                    "name": "FontA",
                    "repo": "owner/font-a",
                    "files": [
                        {
                            "path": "font.ttf",
                            "variant": "Regular",
                        }
                    ],
                }
            ]

            config_path.write_text(
                json.dumps({"fonts": fonts}),
                encoding="utf-8",
            )

            versions_path.write_text(
                json.dumps({"FontA": "v1.0"}),
                encoding="utf-8",
            )

            release = {
                "tag_name": "v1.0",
                "assets": [],
                "html_url": "https://example.com/font-a",
            }

            with patch(
                "src.check_updates.get_release",
                return_value=release,
            ):
                updates = check_updates(
                    str(config_path),
                    str(versions_path),
                    output_dir=output_dir,
                    force_build=True,
                )

            self.assertEqual(len(updates), 1)
            self.assertEqual(updates[0]["name"], "FontA")
            self.assertEqual(
                updates[0]["rebuild_reason"],
                "force_build",
            )

    def test_unchanged_complete_fonts_are_skipped(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config_path = root / "fonts.json"
            versions_path = root / "versions.json"
            output_dir = root / "fonts"

            fonts = [
                {
                    "name": "FontA",
                    "repo": "owner/font-a",
                    "files": [
                        {
                            "path": "font.ttf",
                            "variant": "Regular",
                        }
                    ],
                }
            ]

            config_path.write_text(
                json.dumps({"fonts": fonts}),
                encoding="utf-8",
            )

            versions_path.write_text(
                json.dumps({"FontA": "v1.0"}),
                encoding="utf-8",
            )

            font_dir = output_dir / "FontA"
            font_dir.mkdir(parents=True)

            payload = b"complete font fixture"
            digest = hashlib.sha256(payload).hexdigest()
            filename = f"FontA-400-{digest[:12]}.test.woff2"

            (font_dir / filename).write_bytes(payload)

            css = f'@font-face{{src:url("{filename}");}}'

            (font_dir / "FontA-Regular.css").write_text(
                css,
                encoding="utf-8",
            )

            (font_dir / "FontA-Regular.min.css").write_text(
                css,
                encoding="utf-8",
            )

            release = {
                "tag_name": "v1.0",
                "assets": [],
                "html_url": "https://example.com/font-a",
            }

            with patch(
                "src.check_updates.get_release",
                return_value=release,
            ):
                updates = check_updates(
                    str(config_path),
                    str(versions_path),
                    output_dir=output_dir,
                )

            self.assertEqual(updates, [])


if __name__ == "__main__":
    unittest.main()
