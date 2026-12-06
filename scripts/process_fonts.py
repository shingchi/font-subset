#!/usr/bin/env python3
"""按字体并行处理更新；仅在全部更新成功后提交版本号。"""
from __future__ import annotations

import argparse
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from font_processor import FontProcessor
from release_manager import commit_versions, sync_package_metadata
from utils import load_json


def main() -> int:
    parser = argparse.ArgumentParser(description="Process font release updates")
    parser.add_argument("--config", default="config/fonts.json")
    parser.add_argument("--ranges", default="config/unicode_ranges.json")
    parser.add_argument("--updates", default="data/updates.json")
    parser.add_argument("--output", default="fonts")
    parser.add_argument("--versions", default="data/versions.json")
    parser.add_argument("--package", default="package.json")
    parser.add_argument("--threads", type=int, default=2)
    args = parser.parse_args()

    if args.threads < 1:
        parser.error("--threads must be at least 1")

    updates = load_json(args.updates)
    if not isinstance(updates, list):
        raise ValueError("updates file must contain a JSON array")
    if not updates:
        print("No font updates to process.")
        return 0

    names = [item.get("name") for item in updates]
    if None in names or len(names) != len(set(names)):
        raise ValueError("updates contains missing or duplicate font names")

    config = load_json(args.config)
    ranges = load_json(args.ranges)
    processor = FontProcessor(
        config=config,
        ranges=ranges,
        output_dir=args.output,
        token=os.environ.get("GITHUB_TOKEN"),
        package_name=load_json(args.package)["name"],
    )

    failures: list[tuple[str, Exception]] = []
    results = []
    workers = min(args.threads, len(updates))
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {executor.submit(processor.process_update, item): item for item in updates}
        for future in as_completed(futures):
            update = futures[future]
            try:
                results.append(future.result())
                print(f"[OK] {update['name']} -> {update['version']}")
            except Exception as error:
                failures.append((update.get("name", "?"), error))
                print(f"[FAILED] {update.get('name', '?')}: {error}", file=sys.stderr)

    if failures:
        details = "\n".join(f"- {name}: {error}" for name, error in failures)
        raise RuntimeError(
            "One or more font builds failed. versions.json was NOT advanced.\n" + details
        )

    # Only after every requested font was built and atomically installed.
    sync_package_metadata(args.package, args.output)
    commit_versions(args.versions, args.output, updates)
    print(f"\nSuccessfully processed {len(results)} font(s).")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"FATAL: {error}", file=sys.stderr)
        raise SystemExit(1)
