import unittest
from types import SimpleNamespace
from src.variable_font import get_variable_axes, get_axis_coordinates, verify_axes
from src.font_inspector import select_variation_sequences, format_unicode_codepoints


class VariableFontTests(unittest.TestCase):
    def test_axis_reading(self):
        font = {"fvar": SimpleNamespace(axes=[SimpleNamespace(axisTag="wght", minValue=100, defaultValue=400, maxValue=900)])}
        axes = get_variable_axes(font)
        self.assertEqual(axes, [{"tag": "wght", "min": 100.0, "default": 400.0, "max": 900.0}])
        self.assertEqual(get_axis_coordinates(axes, "max"), {"wght": 900.0})

    def test_static_font(self):
        self.assertEqual(get_variable_axes({}), [])

    def test_uvs_mapping_selection_and_css_range(self):
        mappings = {0xFE0F: [(0x2764, None), (0x2600, "sun.uvs")], 0xFE0E: [(0x2764, None)]}
        selected = select_variation_sequences(mappings, {0x2764})
        self.assertEqual(selected, {0xFE0F: [(0x2764, None)], 0xFE0E: [(0x2764, None)]})
        self.assertEqual(format_unicode_codepoints(set(selected)), "U+FE0E-FE0F")

    def test_axis_mismatch(self):
        with self.assertRaises(ValueError): verify_axes([{"tag":"wght","min":100,"default":400,"max":900}], [], "test.woff2")
