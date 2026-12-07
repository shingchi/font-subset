import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.downloader import download_font_sources


class DownloaderTests(unittest.TestCase):
    def test_repository_path_uses_release_tag_and_downloads_single_file(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)

            def fake_download(url, destination, **kwargs):
                self.assertEqual(
                    url,
                    "https://raw.githubusercontent.com/adobe-fonts/source-han-serif/2.003R/Variable/TTF/SourceHanSerifSC-VF.ttf",
                )
                path = Path(destination)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"font")
                return path

            config = {
                "name": "SourceHanSerif",
                "repo": "adobe-fonts/source-han-serif",
                "files": [{"path": "Variable/TTF/SourceHanSerifSC-VF.ttf", "variant": "Variable"}],
            }
            with patch("src.downloader.download_file", side_effect=fake_download):
                result = download_font_sources(config, [], "2.003R", root)
            self.assertEqual(len(result), 1)
            self.assertEqual(result[0][0]["variant"], "Variable")
            self.assertEqual(result[0][1].read_bytes(), b"font")

    def test_release_asset_supports_glob_and_exact_inner_file(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive = root / "bundle.zip"
            archive.write_bytes(b"zip-placeholder")
            font = root / "font.ttf"
            font.write_bytes(b"font")
            config = {
                "name": "Demo",
                "repo": "owner/repo",
                "files": [{"archive": "Demo-*.zip", "file": "Demo-Regular.ttf"}],
            }
            assets = [{"name": "Demo-v1.zip", "browser_download_url": "https://example.test/Demo-v1.zip"}]
            with patch("src.downloader.download_file", return_value=archive), patch(
                "src.downloader.extract_font_from_archive", return_value=font
            ) as extract:
                result = download_font_sources(config, assets, "v1", root)
            self.assertEqual(result[0][1], font)
            self.assertEqual(extract.call_args.args[2], r"Demo\-Regular\.ttf")


if __name__ == "__main__":
    unittest.main()
