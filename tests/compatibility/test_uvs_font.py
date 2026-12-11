from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

from src.font_inspector import inspect_font, select_variation_sequences
from src.harfbuzz_validator import validate_shaping
from src.subsetter import build_subset
from src.validator import validate_woff2
from .font_factory import make_font


class UVSFontCompatibilityTests(unittest.TestCase):

    def test_default_and_non_default_uvs_mappings_are_preserved(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)

            source = make_font(
                root / "uvs.ttf",
                uvs=True,
            )

            info = inspect_font(source)

            selected = select_variation_sequences(
                info["variation_sequences"],
                {65, 66},
            )

            self.assertEqual(
                selected,
                {0xFE00: [(65, "alt"), (66, None)]},
            )

            result = build_subset(
                source,
                [65, 66, 0xFE00],
                root / "out",
                "UVSFixture",
                400,
                selected,
                range_id="test",
            )

            report = validate_woff2(
                result["path"],
                [65, 66],
                [],
                info["tables"],
                selected,
            )

            self.assertEqual(report["cmap_count"], 2)
            self.assertIn("cmap", report["tables"])

            if importlib.util.find_spec("uharfbuzz"):
                shaping = validate_shaping(
                    source,
                    result["path"],
                    [65, 66, 0xFE00],
                    [],
                    selected,
                )

                self.assertGreater(shaping["shaping_checks"], 0)
