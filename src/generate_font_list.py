#!/usr/bin/env python3
from __future__ import annotations
import argparse, sys
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.utils import write_json_atomic


def scan_fonts_directory(fonts_dir: str | Path) -> list[dict]:
    root = Path(fonts_dir)
    result = []
    if not root.exists(): return result
    for directory in sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")):
        faces = []
        for css in sorted(directory.glob("*.css")):
            if css.name.endswith(".min.css"): continue
            variant = css.stem.removeprefix(directory.name + "-")
            import re
            content = css.read_text(encoding="utf-8")
            urls = [next(group for group in match if group) for match in re.findall(r"url\((?:\"([^\"]+)\"|'([^']+)'|([^)]+))\)", content)]
            files = [directory / url for url in urls if (directory / url).is_file()]
            faces.append({"variant": variant, "css_file": css.name, "subsets": [{"filename": p.name, "size": p.stat().st_size} for p in files]})
        if faces:
            all_files = [s for f in faces for s in f["subsets"]]
            result.append({"name": directory.name, "variants": faces, "total_size": sum(x["size"] for x in all_files), "total_files": len(all_files)})
    return result


def main() -> None:
    parser = argparse.ArgumentParser(); parser.add_argument("--fonts-dir", default="fonts"); parser.add_argument("--output", default="fonts/index.json"); args = parser.parse_args()
    fonts = scan_fonts_directory(args.fonts_dir)
    write_json_atomic(args.output, {"generated_at": datetime.now(timezone.utc).isoformat(), "total_fonts": len(fonts), "fonts": fonts})
    print(f"Generated {args.output}: {len(fonts)} fonts")

if __name__ == "__main__": main()
