import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.builder import FontBuilder


class BuilderAtomicityTests(unittest.TestCase):
    def test_failed_download_keeps_existing_font_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            destination = root / "fonts" / "Example"
            destination.mkdir(parents=True)
            sentinel = destination / "previous-release.css"
            sentinel.write_text("old release", encoding="utf-8")
            config = {"fonts": [{"name": "Example", "repo": "owner/repo", "files": [{"asset": "font.ttf", "variant": "Regular", "weight": 400}]}]}
            builder = FontBuilder(config, {"1": "U+0041-005A"}, root / "fonts")
            with patch("src.builder.download_font_sources", side_effect=RuntimeError("download failed")):
                with self.assertRaisesRegex(RuntimeError, "download failed"):
                    builder.process_update({"name": "Example", "version": "v2", "assets": []})
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "old release")

if __name__ == "__main__": unittest.main()
