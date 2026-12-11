from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

from fontTools.ttLib import TTFont

from src.font_inspector import inspect_font
from src.harfbuzz_validator import validate_shaping
from src.subsetter import build_subset
from src.validator import validate_woff2
from src.variable_font import get_axis_coordinates, get_variable_axes

from .font_factory import make_font


class VariableFontCompatibilityTests(unittest.TestCase):

    def test_variable_axes_survive_woff2_round_trip(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)

            source = make_font(
                root / "variable.ttf",
                variable=True,
            )

            info = inspect_font(source)

            font = TTFont(source)

            try:
                axes = get_variable_axes(font)
            finally:
                font.close()

            self.assertEqual(
                get_axis_coordinates(axes, "min"),
                {"wght": 100.0},
            )

            self.assertEqual(
                get_axis_coordinates(axes, "max"),
                {"wght": 900.0},
            )

            result = build_subset(
                source,
                [65, 66],
                root / "out",
                "VariableFixture",
                400,
                range_id="test",
            )

            self.assertRegex(
                result["filename"],
                r"^VariableFixture-vf-[0-9a-f]{12}\.test\.woff2$",
            )

            validate_woff2(
                result["path"],
                [65, 66],
                axes,
                info["tables"],
            )

            if importlib.util.find_spec("uharfbuzz"):
                shaping = validate_shaping(
                    source,
                    result["path"],
                    [65, 66],
                    axes,
                )

                self.assertGreater(shaping["shaping_checks"], 0)
