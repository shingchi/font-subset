from __future__ import annotations

import copy
import re
import shutil
import tempfile
from bisect import bisect_left, bisect_right
from pathlib import Path
from typing import Any

from fontTools import subset
from fontTools.ttLib import TTFont

from utils import (
    download_file,
    extract_font_from_archive,
    find_asset_by_pattern,
    format_file_size,
    generate_css,
    parse_unicode_range,
    replace_directory_atomically,
)


class FontProcessor:
    def __init__(
        self,
        config: dict,
        ranges: dict,
        output_dir: str | Path,
        token: str | None = None,
        package_name: str = "@shingchil/webfont",
    ):
        self.config = config
        self.ranges = ranges
        self.output_dir = Path(output_dir)
        self.token = token
        self.package_name = package_name

    @staticmethod
    def _font_options() -> subset.Options:
        options = subset.Options()
        options.flavor = "woff2"
        options.layout_features = "*"
        options.name_IDs = "*"
        options.name_languages = "*"
        options.glyph_names = True
        options.legacy_kern = True
        options.symbol_cmap = True
        options.notdef_outline = True
        options.recalc_bounds = True
        options.recalc_timestamp = True
        options.canonical_order = True
        return options

    @staticmethod
    def _select_codepoints(
        cmap: list[int],
        intervals: list[tuple[int, int]],
    ) -> list[int]:
        """在排序后的 cmap 中二分定位范围，避免扫描整个 Unicode 区间。"""
        selected: set[int] = set()

        for start, end in intervals:
            left = bisect_left(cmap, start)
            right = bisect_right(cmap, end)
            selected.update(cmap[left:right])

        return sorted(selected)

    def _build_variant(
        self,
        font_name: str,
        variant_config: dict,
        source_font: Path,
        stage_dir: Path,
    ) -> dict[str, Any]:
        variant = variant_config["variant"]
        weight = int(variant_config["weight"])

        print(f"  -> {font_name}-{variant} ({weight})")

        base_font = TTFont(
            source_font,
            recalcBBoxes=False,
            recalcTimestamp=False,
        )

        try:
            best_cmap = base_font.getBestCmap()

            if not best_cmap:
                raise RuntimeError(
                    f"{source_font.name}: no usable Unicode cmap"
                )

            available = sorted(best_cmap.keys())
            subset_items: list[dict] = []
            total_size = 0
            used_filenames: set[str] = set()

            for range_id, range_text in self.ranges.items():
                intervals = parse_unicode_range(range_text)
                codepoints = self._select_codepoints(
                    available,
                    intervals,
                )

                if not codepoints:
                    continue

                # 使用 Unicode range ID 作为文件名后缀，去掉数字 ID 的方括号。
                range_name = str(range_id).strip("[]")
                filename = (
                    f"{font_name}-{variant}-{range_name}.woff2"
                )

                # 防止不同 range ID 生成相同文件名。
                if filename in used_filenames:
                    raise RuntimeError(
                        f"Duplicate Unicode range filename: {filename}"
                    )

                used_filenames.add(filename)
                output_path = stage_dir / filename

                working_font = copy.deepcopy(base_font)

                try:
                    subsetter = subset.Subsetter(
                        options=self._font_options()
                    )
                    subsetter.populate(unicodes=codepoints)
                    subsetter.subset(working_font)

                    working_font.flavor = "woff2"
                    working_font.save(output_path)

                finally:
                    working_font.close()

                size = output_path.stat().st_size

                if size <= 0:
                    raise RuntimeError(
                        f"Generated empty subset: {filename}"
                    )

                subset_items.append({
                    "id": str(range_id),
                    "unicode_range": range_text,
                    "filename": filename,
                    "size": size,
                })

                total_size += size

            if not subset_items:
                raise RuntimeError(
                    f"{font_name}-{variant}: "
                    "no configured Unicode ranges matched"
                )

            css, css_min = generate_css(
                font_name,
                variant,
                weight,
                subset_items,
            )

            (
                stage_dir / f"{font_name}-{variant}.css"
            ).write_text(
                css,
                encoding="utf-8",
            )

            (
                stage_dir / f"{font_name}-{variant}.min.css"
            ).write_text(
                css_min,
                encoding="utf-8",
            )

            print(
                f"     {len(subset_items)} subsets, "
                f"{format_file_size(total_size)}"
            )

            return {
                "variant": variant,
                "created_subsets": len(subset_items),
                "total_size": total_size,
                "subsets": subset_items,
            }

        finally:
            base_font.close()

    def _download_variant_sources(
        self,
        font_config: dict,
        assets: list[dict],
        work_dir: Path,
    ) -> list[tuple[dict, Path]]:
        download_cache: dict[str, Path] = {}
        extraction_cache: dict = {}
        resolved: list[tuple[dict, Path]] = []

        for file_config in font_config["files"]:
            asset_pattern = file_config.get("asset_pattern")

            if not asset_pattern:
                raise ValueError(
                    f"{font_config['name']}: "
                    "file config missing asset_pattern"
                )

            asset = find_asset_by_pattern(
                assets,
                asset_pattern,
            )

            if asset is None:
                raise RuntimeError(
                    f"{font_config['name']}: "
                    f"no release asset matched {asset_pattern!r}"
                )

            url = asset.get("browser_download_url")
            asset_name = asset.get("name")

            if not url or not asset_name:
                raise RuntimeError(
                    f"Invalid GitHub release asset: {asset!r}"
                )

            if url not in download_cache:
                download_cache[url] = download_file(
                    url,
                    work_dir / Path(asset_name).name,
                    token=self.token,
                    expected_digest=asset.get("digest"),
                )

            downloaded = download_cache[url]
            suffix = downloaded.suffix.lower()

            if suffix == ".zip":
                pattern = (
                    file_config.get("font_pattern")
                    or rf".*{re.escape(font_config['name'])}.*"
                )

                source = extract_font_from_archive(
                    downloaded,
                    work_dir / "extracted",
                    pattern,
                    extraction_cache,
                )

                if source is None:
                    raise RuntimeError(
                        f"{font_config['name']}: "
                        f"ZIP {asset_name} has no font "
                        f"matching {pattern!r}"
                    )

            elif suffix in (".ttf", ".otf"):
                source = downloaded

            else:
                raise RuntimeError(
                    f"Unsupported release asset format: {asset_name}"
                )

            if not source.is_file() or source.stat().st_size == 0:
                raise RuntimeError(
                    f"Font source is missing or empty: {source}"
                )

            resolved.append((file_config, source))

        return resolved

    def process_update(self, update: dict) -> dict:
        name = update["name"]

        font_config = next(
            (
                item
                for item in self.config["fonts"]
                if item["name"] == name
            ),
            None,
        )

        if font_config is None:
            raise RuntimeError(
                f"No font configuration found for {name}"
            )

        print(
            f"\n{'=' * 64}\n"
            f"Processing {name} ({update['version']})\n"
            f"{'=' * 64}"
        )

        self.output_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        destination = self.output_dir / name

        # 构建整个字体目录的临时副本，保留其他版本/变体，
        # 再一次性替换。
        with tempfile.TemporaryDirectory(
            prefix=f".{name}.",
            dir=self.output_dir,
        ) as temporary:

            work_dir = Path(temporary)
            stage_dir = work_dir / "stage"
            stage_dir.mkdir()

            if destination.exists():
                shutil.copytree(
                    destination,
                    stage_dir,
                    dirs_exist_ok=True,
                )

            # 只移除本次更新涉及的变体文件；
            # 其他变体和字体资源原样保留。
            variants = {
                item["variant"]
                for item in font_config["files"]
            }

            for variant in variants:
                for old in stage_dir.glob(
                    f"{name}-{variant}-*.woff2"
                ):
                    old.unlink()

                (
                    stage_dir / f"{name}-{variant}.css"
                ).unlink(missing_ok=True)

                (
                    stage_dir / f"{name}-{variant}.min.css"
                ).unlink(missing_ok=True)

            sources = self._download_variant_sources(
                font_config,
                update["assets"],
                work_dir,
            )

            results = []

            for file_config, source_font in sources:
                results.append(
                    self._build_variant(
                        name,
                        file_config,
                        source_font,
                        stage_dir,
                    )
                )

            # 所有变体全部成功后，才替换正式目录。
            replace_directory_atomically(
                stage_dir,
                destination,
            )

        return {
            "name": name,
            "version": update["version"],
            "variants": results,
        }
