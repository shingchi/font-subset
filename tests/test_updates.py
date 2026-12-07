import hashlib
import tempfile
import unittest
from pathlib import Path

from src.check_updates import _font_output_complete, check_updates


class UpdateCompletenessTests(unittest.TestCase):
    def test_new_content_hash_format_is_complete(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); directory = root / "Example"; directory.mkdir()
            payload = b"fake but nonempty woff2 fixture"
            digest = hashlib.sha256(payload).hexdigest()
            filename = f"Example-400-{digest[:12]}.woff2"
            (directory / filename).write_bytes(payload)
            css = f'@font-face{{src:url("{filename}");}}'
            (directory / "Example-Regular.css").write_text(css)
            (directory / "Example-Regular.min.css").write_text(css)
            font = {"name": "Example", "files": [{"variant": "Regular"}]}
            self.assertTrue(_font_output_complete(root, font))

    def test_variable_vf_filename_is_complete(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); directory = root / "Example"; directory.mkdir()
            payload = b"variable woff2 fixture"
            digest = hashlib.sha256(payload).hexdigest()
            filename = f"Example-vf-{digest[:12]}.woff2"
            (directory / filename).write_bytes(payload)
            css = f'@font-face{{src:url("{filename}");}}'
            (directory / "Example-Variable.css").write_text(css)
            (directory / "Example-Variable.min.css").write_text(css)
            font = {"name": "Example", "files": [{"variant": "Variable"}]}
            self.assertTrue(_font_output_complete(root, font))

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
            versions_path.write_text('{}', encoding="utf-8")
            release = {"tag_name": "2.003R", "assets": [], "html_url": "https://github.com/adobe-fonts/source-han-serif/releases/tag/2.003R"}
            from unittest.mock import patch
            with patch("src.check_updates.get_release", return_value=release):
                updates = check_updates(str(config_path), str(versions_path))
            self.assertEqual(updates[0]["version"], "2.003R")
            self.assertEqual(updates[0]["assets"], [])

    def test_old_range_id_filename_forces_rebuild(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); directory = root / "Example"; directory.mkdir()
            payload = b"old file"
            digest = hashlib.sha256(payload).hexdigest()
            filename = f"Example-Regular-4-{digest[:12]}.woff2"
            (directory / filename).write_bytes(payload)
            css = f'@font-face{{src:url("{filename}");}}'
            (directory / "Example-Regular.css").write_text(css)
            (directory / "Example-Regular.min.css").write_text(css)
            font = {"name": "Example", "files": [{"variant": "Regular"}]}
            self.assertFalse(_font_output_complete(root, font))

if __name__ == "__main__": unittest.main()
