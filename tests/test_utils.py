import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

from src.utils import (
    download_file,
    extract_font_from_archive,
    replace_directory_atomically,
    write_json_atomic,
    get_release_by_tag,
)


class UtilityTests(unittest.TestCase):
    def test_download_rejects_non_http_url(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ValueError): download_file("file:///etc/passwd", Path(temp) / "font.ttf")

    def test_safe_zip_font_extraction(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); archive = root / "fonts.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("nested/demo.ttf", b"font-bytes")
            extracted = extract_font_from_archive(archive, root / "out", r"demo\.ttf")
            self.assertIsNotNone(extracted)
            self.assertEqual(extracted.read_bytes(), b"font-bytes")

    def test_zip_path_traversal_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); archive = root / "bad.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("../evil.ttf", b"bad")
            with self.assertRaises(RuntimeError):
                extract_font_from_archive(archive, root / "out", r"evil\.ttf")


    @patch("src.utils.make_session")
    def test_get_release_by_tag_uses_exact_tag(self, make_session):
        session = Mock()
        response = Mock()
        response.json.return_value = {"tag_name": "2.003R", "assets": []}
        session.get.return_value = response
        make_session.return_value = session

        release = get_release_by_tag("adobe-fonts/source-han-serif", "2.003R")

        self.assertEqual(release["tag_name"], "2.003R")
        self.assertIn("/releases/tags/2.003R", session.get.call_args.args[0])
        response.raise_for_status.assert_called_once()
        session.close.assert_called_once()

    def test_atomic_json_write_and_directory_replace(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            json_path = root / "state.json"
            write_json_atomic(json_path, {"version": "v2"})
            self.assertEqual(json.loads(json_path.read_text()), {"version": "v2"})
            old = root / "old"; old.mkdir(); (old / "old.txt").write_text("old")
            staged = root / "staged"; staged.mkdir(); (staged / "new.txt").write_text("new")
            replace_directory_atomically(staged, old)
            self.assertFalse((old / "old.txt").exists())
            self.assertEqual((old / "new.txt").read_text(), "new")

if __name__ == "__main__": unittest.main()
