from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path

from fontTools.ttLib import TTFont

from .config import load_and_validate_fonts, load_json
from .downloader import download_font_sources
from .font_inspector import inspect_font, select_variation_sequences
from .harfbuzz_validator import validate_shaping
from .subsetter import build_subset
from .utils import get_release, get_release_by_tag, write_json_atomic
from .validator import validate_woff2
from .variable_font import get_variable_axes


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()

    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)

    return digest.hexdigest()


def _load_cached_sources(
    cache_dir: Path,
) -> list[tuple[dict, Path]] | None:
    metadata_path = cache_dir / "sources.json"

    if not metadata_path.is_file():
        return None

    try:
        metadata = json.loads(
            metadata_path.read_text(encoding="utf-8")
        )

        resolved = []

        for item in metadata["sources"]:
            path = cache_dir / item["path"]

            if not path.is_file() or _sha256(path) != item["sha256"]:
                return None

            resolved.append((item["face"], path))

        return resolved if resolved else None

    except (OSError, ValueError, KeyError, TypeError):
        return None


def _download_fixture_sources(
    font_config: dict,
    tag: str,
    cache_dir: Path,
    token: str | None,
) -> list[tuple[dict, Path]]:
    cached = _load_cached_sources(cache_dir)

    if cached is not None:
        print(f"[CACHE] {font_config['name']}@{tag}")
        return cached

    release = get_release_by_tag(
        font_config["repo"],
        tag,
        token,
    )

    with tempfile.TemporaryDirectory(
        prefix="font-compat-download-"
    ) as temporary:
        downloaded = download_font_sources(
            font_config,
            release.get("assets", []),
            tag,
            Path(temporary),
            token,
        )

        sources_dir = cache_dir / "sources"
        sources_dir.mkdir(parents=True, exist_ok=True)

        records = []

        for index, (face, source) in enumerate(downloaded):
            relative = (
                Path("sources") / f"{index:02d}-{source.name}"
            )
            destination = cache_dir / relative

            shutil.copy2(source, destination)

            records.append({
                "face": face,
                "path": relative.as_posix(),
                "sha256": _sha256(destination),
            })

        write_json_atomic(
            cache_dir / "sources.json",
            {
                "tag": tag,
                "sources": records,
            },
        )

    resolved = _load_cached_sources(cache_dir)

    if resolved is None:
        raise RuntimeError(
            f"Could not cache fixture sources for "
            f"{font_config['name']}@{tag}"
        )

    return resolved


def _validate_real_fixture(
    font_config: dict,
    fixture: dict,
    cache_root: Path,
    token: str | None,
) -> dict:
    name = font_config["name"]
    tag = fixture["baseline_tag"]

    cache_dir = cache_root / name / tag

    sources = _download_fixture_sources(
        font_config,
        tag,
        cache_dir,
        token,
    )

    configured_codepoints = fixture.get("required_codepoints")

    required_uvs = [
        (int(item["base"]), int(item["selector"]))
        for item in fixture.get("required_uvs", [])
    ]

    results = []

    for face, source_path in sources:
        info = inspect_font(source_path)

        expected_class = fixture.get("class")
        has_axes = bool(info["variable_axes"])

        if expected_class == "variable" and not has_axes:
            raise ValueError(
                f"{name}: expected a variable font, "
                "but no fvar axes were found"
            )

        if expected_class == "static" and has_axes:
            raise ValueError(
                f"{name}: expected a static font, "
                "but fvar axes were found"
            )

        expected_capabilities = set(
            fixture.get("capabilities", [])
        )

        if "fvar" in expected_capabilities and not has_axes:
            raise ValueError(
                f"{name}: expected fvar axes are missing"
            )

        if (
            "uvs" in expected_capabilities
            and not info["variation_sequences"]
        ):
            raise ValueError(
                f"{name}: expected cmap format 14 UVS mappings "
                "are missing"
            )

        if (
            "cmap-format-14" in expected_capabilities
            and 14 not in info["cmap_formats"]
        ):
            raise ValueError(
                f"{name}: expected cmap format 14 is missing"
            )

        for layout_table in ("GSUB", "GPOS"):
            if (
                layout_table in expected_capabilities
                and layout_table not in info["capabilities"]
            ):
                raise ValueError(
                    f"{name}: expected {layout_table} table "
                    "is missing"
                )

        available = set(info["codepoints"])

        if configured_codepoints is None:
            preferred = [
                0x4E00,
                0x4E2D,
                0x6587,
                0x0041,
                0x0061,
                0x0030,
            ]

            required_codepoints = [
                value
                for value in preferred
                if value in available
            ][:3]

            if not required_codepoints:
                required_codepoints = sorted(available)[:3]

            if not required_codepoints:
                raise ValueError(
                    f"{name}-{face.get('variant', 'Regular')}: "
                    "no usable cmap codepoints"
                )

        else:
            required_codepoints = sorted(
                set(int(value) for value in configured_codepoints)
            )

        missing = sorted(
            set(required_codepoints) - available
        )

        if missing:
            raise ValueError(
                f"{name}-{face.get('variant', 'Regular')}: "
                f"fixture codepoints missing: {missing}"
            )

        # Automatically exercise representative UVS sequences
        # for newly added fonts.
        if not required_uvs and info["variation_sequences"]:
            for selector, mappings in sorted(
                info["variation_sequences"].items()
            ):
                if mappings:
                    required_uvs.append(
                        (int(mappings[0][0]), int(selector))
                    )

                if len(required_uvs) >= 3:
                    break

        required_codepoints = sorted(
            set(required_codepoints)
            | {base for base, _ in required_uvs}
        )

        missing = sorted(
            set(required_codepoints) - available
        )

        if missing:
            raise ValueError(
                f"{name}-{face.get('variant', 'Regular')}: "
                f"UVS base codepoints missing: {missing}"
            )

        selected_uvs = select_variation_sequences(
            info["variation_sequences"],
            set(required_codepoints),
        )

        for base, selector in required_uvs:
            mappings = selected_uvs.get(selector, [])

            if not any(
                mapped_base == base
                for mapped_base, _ in mappings
            ):
                raise ValueError(
                    f"{name}: required UVS "
                    f"U+{base:04X} U+{selector:04X} is absent"
                )

        axes_font = TTFont(
            source_path,
            recalcBBoxes=False,
            recalcTimestamp=False,
        )

        try:
            axes = get_variable_axes(axes_font)
        finally:
            axes_font.close()

        with tempfile.TemporaryDirectory(
            prefix=f"font-compat-{name}-"
        ) as temporary:
            output_dir = Path(temporary) / "out"

            subset_codepoints = sorted(
                set(required_codepoints) | set(selected_uvs)
            )

            weight = int(face.get("weight", 400))

            built = build_subset(
                source_path,
                subset_codepoints,
                output_dir,
                name,
                weight,
                selected_uvs,
                range_id="test",
            )

            structural = validate_woff2(
                built["path"],
                required_codepoints,
                axes,
                info["tables"],
                selected_uvs,
            )

            shaping = validate_shaping(
                source_path,
                built["path"],
                subset_codepoints,
                axes,
                selected_uvs,
            )

            results.append({
                "variant": face.get("variant", "Regular"),
                "capabilities": info["capabilities"],
                "scripts": info["scripts"],
                "glyph_count": structural["glyph_count"],
                "shaping_checks": shaping["shaping_checks"],
                "filename": built["filename"],
            })

            print(
                f"[REAL FONT OK] "
                f"{name}-{face.get('variant', 'Regular')}@{tag}: "
                f"{', '.join(info['capabilities'])}; "
                f"{shaping['shaping_checks']} HarfBuzz checks"
            )

    return {
        "name": name,
        "tag": tag,
        "faces": results,
    }


def _build_real_font_fixtures(
    font_configs: list[dict],
    overrides: dict,
    versions: dict,
    token: str | None,
) -> list[dict]:
    """Build the regression list from fonts.json, applying only optional overrides."""
    fixtures = []

    for font_config in font_configs:
        name = font_config["name"]

        fixture = dict(overrides.get(name, {}))

        tag = fixture.get("baseline_tag") or versions.get(name)

        if not tag:
            release = get_release(
                font_config["repo"],
                token,
                bool(font_config.get("pre_release", False)),
            )

            tag = release.get("tag_name")

        if not tag:
            raise ValueError(
                f"{name}: could not resolve a regression "
                "baseline release tag"
            )

        fixture.update({
            "name": name,
            "baseline_tag": tag,
        })

        fixtures.append(fixture)

    return fixtures


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run pinned real-font compatibility regressions"
    )

    parser.add_argument("--config", default="fonts.json")
    parser.add_argument(
        "--manifest",
        default="tests/fixtures/manifest.json",
    )
    parser.add_argument(
        "--cache",
        default=".build/compatibility-fixtures",
    )
    parser.add_argument(
        "--report",
        default=".build/compatibility-report.json",
    )

    args = parser.parse_args()

    config = load_and_validate_fonts(args.config)
    manifest = load_json(args.manifest)

    regression = manifest.get("real_font_regression", {})

    # fonts.json is the sole authoritative list;
    # manifest stores exceptions only.
    overrides = regression.get("font_overrides", {})

    # Accept the previous schema during migration,
    # but never use it as the font list.
    for legacy in regression.get("font_matrix", []):
        overrides.setdefault(
            legacy["name"],
            {
                key: value
                for key, value in legacy.items()
                if key != "name"
            },
        )

    versions = load_json(
        "config/versions.json",
        default={},
    )

    token = os.environ.get("GITHUB_TOKEN")
    cache_root = Path(args.cache)

    fixtures = _build_real_font_fixtures(
        config["fonts"],
        overrides,
        versions,
        token,
    )

    results = []
    failures = []

    for fixture in fixtures:
        name = fixture["name"]

        font_config = next(
            item
            for item in config["fonts"]
            if item["name"] == name
        )

        try:
            results.append(
                _validate_real_fixture(
                    font_config,
                    fixture,
                    cache_root,
                    token,
                )
            )

        except Exception as exc:
            failures.append(f"{name}: {exc}")
            print(f"[REAL FONT FAILED] {name}: {exc}")

    write_json_atomic(
        args.report,
        {
            "schema_version": 1,
            "results": results,
            "failures": failures,
        },
    )

    if failures:
        raise RuntimeError(
            "Real-font compatibility regression failed:\n"
            + "\n".join(failures)
        )

    print(
        f"\nReal-font compatibility passed for {len(results)} fonts."
    )

    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"FATAL: {exc}")
        raise SystemExit(1)
