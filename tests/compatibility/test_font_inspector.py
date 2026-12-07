from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.font_inspector import inspect_font
from .font_factory import make_font


class FontInspectorCompatibilityTests(unittest.TestCase):
    def test_static_variable_uvs_and_layout_capabilities_are_detected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            static = inspect_font(make_font(root / "static.ttf"))
            variable = inspect_font(make_font(root / "variable.ttf", variable=True))
            uvs = inspect_font(make_font(root / "uvs.ttf", uvs=True))
            complex_font = inspect_font(make_font(root / "complex.ttf", complex_shaping=True))

            self.assertIn("static", static["capabilities"])
            self.assertIn("variable", variable["capabilities"])
            self.assertEqual(variable["variable_axes"][0]["tag"], "wght")
            self.assertIn("uvs", uvs["capabilities"])
            self.assertIn(14, uvs["cmap_formats"])
            self.assertIn("GSUB", complex_font["capabilities"])
            self.assertIn("GPOS", complex_font["capabilities"])
            self.assertIn("latn", complex_font["scripts"])
