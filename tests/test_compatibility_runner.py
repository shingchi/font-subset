from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.run_compatibility import _build_real_font_fixtures, _validate_real_fixture
from tests.compatibility.font_factory import make_font


class CompatibilityRunnerTests(unittest.TestCase):
    def test_cached_real_font_fixture_runs_structural_and_shaping_checks(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            cache = root / "cache" / "Fixture" / "v1.0"
            source = make_font(root / "fixture.ttf")
            cached_source = cache / "sources" / "00-fixture.ttf"
            cached_source.parent.mkdir(parents=True)
            cached_source.write_bytes(source.read_bytes())
            digest = hashlib.sha256(cached_source.read_bytes()).hexdigest()
            (cache / "sources.json").write_text(json.dumps({
                "tag": "v1.0",
                "sources": [{
                    "face": {"variant": "Regular", "weight": 400},
                    "path": "sources/00-fixture.ttf",
                    "sha256": digest,
                }],
            }), encoding="utf-8")

            fixture = {
                "name": "Fixture",
                "baseline_tag": "v1.0",
                "class": "static",
                "capabilities": ["cmap"],
                "required_codepoints": [65, 66],
                "required_uvs": [],
            }
            with patch("src.run_compatibility.validate_shaping", return_value={"shaping_checks": 3}):
                result = _validate_real_fixture({"name": "Fixture"}, fixture, root / "cache", None)

            self.assertEqual(result["tag"], "v1.0")
            self.assertEqual(result["faces"][0]["shaping_checks"], 3)
    def test_real_font_list_is_derived_from_fonts_config(self):
        configs = [
            {"name": "Existing", "repo": "owner/existing", "files": [{}]},
            {"name": "WenYuanSerif", "repo": "owner/wenyuan", "files": [{}]},
        ]
        with patch("src.run_compatibility.get_release", return_value={"tag_name": "v3.2"}) as get_release:
            fixtures = _build_real_font_fixtures(
                configs,
                {"Existing": {"baseline_tag": "v1.0", "required_uvs": [{"base": 37070, "selector": 65024}]}},
                {"Existing": "v1.0"},
                None,
            )
        self.assertEqual([item["name"] for item in fixtures], ["Existing", "WenYuanSerif"])
        self.assertEqual(fixtures[1]["baseline_tag"], "v3.2")
        self.assertEqual(fixtures[0]["required_uvs"][0]["base"], 37070)
        get_release.assert_called_once_with("owner/wenyuan", None, False)

