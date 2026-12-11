from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.subsetter import build_subset
from src.validator import validate_woff2
from .font_factory import make_font


class StaticFontCompatibilityTests(unittest.TestCase):

    def test_static_font_round_trip_and_exact_cmap(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)

            source = make_font(root / "static.ttf")

            result = build_subset(
                source,
                [65, 66],
                root / "out",
                "StaticFixture",
                400,
                range_id="test",
            )

            self.assertRegex(
                result["filename"],
                r"^StaticFixture-400-[0-9a-f]{12}\.test\.woff2$",
            )

            report = validate_woff2(
                result["path"],
                [65, 66],
                [],
            )

            self.assertEqual(report["cmap_count"], 2)
            self.assertGreater(report["glyph_count"], 2)
