from __future__ import annotations

import json
import unittest
from pathlib import Path


class CompatibilityManifestTests(unittest.TestCase):
    def test_manifest_covers_all_required_font_classes(self):
        manifest_path = Path(__file__).resolve().parents[1] / "fixtures" / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        fixtures = manifest["fixtures"]
        ids = {item["id"] for item in fixtures}
        self.assertTrue({"static-basic", "variable-wght", "uvs-non-default", "gsub-gpos-latin"}.issubset(ids))
        self.assertTrue(all(item["kind"] == "synthetic" for item in fixtures))
        real = manifest["real_font_regression"]
        self.assertEqual(real["sources"], "fonts.json")
        overrides = real["font_overrides"]
        self.assertIn("SourceHanSerif", overrides)
        self.assertIn({"base": 0x90CE, "selector": 0xFE00}, overrides["SourceHanSerif"]["required_uvs"])
