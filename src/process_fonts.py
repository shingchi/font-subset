#!/usr/bin/env python3
from __future__ import annotations
import argparse, os, sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.builder import FontBuilder
from src.config import load_and_validate_fonts, load_json
from src.utils import write_json_atomic


def main() -> int:
    parser = argparse.ArgumentParser(description="Build and validate font subsets")
    parser.add_argument("--config", default="fonts.json")
    parser.add_argument("--ranges", default="config/unicode_ranges.json")
    parser.add_argument("--updates", default=".build/updates.json")
    parser.add_argument("--output", default="fonts")
    parser.add_argument("--versions", default="config/versions.json")
    parser.add_argument("--package", default="package.json")
    parser.add_argument("--threads", type=int, default=2)
    args = parser.parse_args()
    if args.threads < 1: parser.error("--threads must be at least 1")
    updates = load_json(args.updates)
    if not isinstance(updates, list): raise ValueError("updates file must contain a JSON array")
    if not updates: print("No font updates to process."); return 0
    names = [item.get("name") for item in updates]
    if None in names or len(names) != len(set(names)): raise ValueError("updates contains missing or duplicate font names")
    config = load_and_validate_fonts(args.config)
    ranges = load_json(args.ranges)
    builder = FontBuilder(config, ranges, args.output, os.environ.get("GITHUB_TOKEN"))
    failures, results = [], []
    with ThreadPoolExecutor(max_workers=min(args.threads, len(updates))) as pool:
        futures = {pool.submit(builder.process_update, item): item for item in updates}
        for future in as_completed(futures):
            item = futures[future]
            try:
                result = future.result(); results.append(result); print(f"[OK] {item['name']} -> {item['version']}")
            except Exception as exc:
                failures.append((item.get("name", "?"), exc)); print(f"[FAILED] {item.get('name', '?')}: {exc}", file=sys.stderr)
    if failures:
        detail = "\n".join(f"- {name}: {error}" for name, error in failures)
        raise RuntimeError("One or more font builds failed. versions.json was NOT advanced.\n" + detail)
    versions = load_json(args.versions, default={})
    for item in updates: versions[item["name"]] = item["version"]
    write_json_atomic(args.versions, versions)
    output = Path(args.output); output.mkdir(parents=True, exist_ok=True)
    write_json_atomic(output / "versions.json", versions)
    package = load_json(args.package)
    font_dirs = sorted(p.name for p in output.iterdir() if p.is_dir() and not p.name.startswith("."))
    package["files"] = font_dirs + ["versions.json"]
    write_json_atomic(args.package, package)
    write_json_atomic(output / "package.json", package)
    write_json_atomic(Path(".build/build-report.json"), {"schema_version": 1, "results": results})
    print(f"\nSuccessfully processed {len(results)} font(s).")
    return 0

if __name__ == "__main__":
    try: raise SystemExit(main())
    except Exception as exc: print(f"FATAL: {exc}", file=sys.stderr); raise SystemExit(1)
