import tempfile
import unittest
from pathlib import Path
from src.css_generator import generate_css


class CssGeneratorTests(unittest.TestCase):
    def test_static_face(self):
        with tempfile.TemporaryDirectory() as temp:
            css, mini = generate_css("Example Family", "normal", 400,
                [{"filename": "Example-Regular-012345abcdef.woff2", "unicode_range": "U+0041-005A"}], [])
        self.assertIn('font-weight: 400;', css)
        self.assertIn('unicode-range: U+0041-005A;', css)
        self.assertIn("Example-Regular-012345abcdef.woff2", mini)

    def test_italic_and_slant_axes_are_separate_descriptors(self):
        with tempfile.TemporaryDirectory() as temp:
            css, _ = generate_css("Example", "normal", 400,
                [{"filename": "Example-100-900-012345abcdef.woff2", "unicode_range": "U+0000-00FF"}],
                [{"tag": "ital", "min": 0, "default": 0, "max": 1},
                 {"tag": "slnt", "min": -12, "default": 0, "max": 0}])
        self.assertIn("font-style: normal italic;", css)
        self.assertIn("font-style: oblique 0deg 12deg;", css)

    def test_variable_face_axes(self):
        with tempfile.TemporaryDirectory() as temp:
            css, _ = generate_css("Example", "normal", 400,
                [{"filename": "Example-Variable-012345abcdef.woff2", "unicode_range": "U+0000-00FF"}],
                [{"tag": "wght", "min": 100, "default": 400, "max": 900},
                 {"tag": "wdth", "min": 75, "default": 100, "max": 125}])
        self.assertIn("font-weight: 100 900;", css)
        self.assertIn("font-stretch: 75% 125%;", css)
