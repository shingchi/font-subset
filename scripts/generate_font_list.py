#!/usr/bin/env python3
"""可选工具：扫描 fonts/ 并输出索引 JSON。"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path

from utils import write_json_atomic


def scan_fonts_directory(fonts_dir: str | Path) -> list[dict]:
    root = Path(fonts_dir)
    if not root.exists():
        return []
    result = []
    for directory in sorted(path for path in root.iterdir() if path.is_dir() and not path.name.startswith(".")):
        variants: dict[str, dict] = {}
        for font_file in sorted(directory.glob("*.woff2")):
            # 文件名：font-variant-<32位哈希>.woff2，variant 从配置友好命名中提取。
            stem = font_file.stem
            matched = None
            for css in directory.glob("*.css"):
                suffix = css.name.removesuffix(".css")
                prefix = suffix + "-"
                if stem.startswith(prefix):
                    matched = suffix.removeprefix(directory.name + "-")
                    break
            if matched is None:
                continue
            item = variants.setdefault(matched, {
                "variant": matched,
                "css_file": f"{directory.name}-{matched}.css",
                "subsets": [],
            })
            item["subsets"].append({
                "filename": font_file.name,
                "size": font_file.stat().st_size,
            })
        if variants:
            files = [subset for variant in variants.values() for subset in variant["subsets"]]
            result.append({
                "name": directory.name,
                "variants": list(variants.values()),
                "total_size": sum(item["size"] for item in files),
                "total_files": len(files),
            })
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fonts-dir", default="fonts")
    parser.add_argument("--output", default="fonts/index.json")
    args = parser.parse_args()
    fonts = scan_fonts_directory(args.fonts_dir)
    write_json_atomic(args.output, {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_fonts": len(fonts),
        "fonts": fonts,
    })
    print(f"Generated {args.output}: {len(fonts)} fonts")


if __name__ == "__main__":
    main()
