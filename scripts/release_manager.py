"""版本状态与 npm 发布目录元数据管理。"""
from __future__ import annotations

import json
from pathlib import Path

from utils import load_json, write_json_atomic


def commit_versions(versions_path: str | Path, output_dir: str | Path, updates: list[dict]) -> dict:
    versions_path, output_dir = Path(versions_path), Path(output_dir)
    versions = load_json(versions_path, default={})
    for update in updates:
        versions[update["name"]] = update["version"]
    write_json_atomic(versions_path, versions)
    write_json_atomic(output_dir / "versions.json", versions)
    return versions


def sync_package_metadata(package_path: str | Path, output_dir: str | Path) -> dict:
    package_path, output_dir = Path(package_path), Path(output_dir)
    package = load_json(package_path)
    font_dirs = sorted(
        item.name for item in output_dir.iterdir()
        if item.is_dir() and not item.name.startswith(".")
    ) if output_dir.exists() else []
    package["files"] = font_dirs + ["versions.json"]
    # Keep repository metadata and the publish-root metadata in sync.
    write_json_atomic(package_path, package)
    write_json_atomic(output_dir / "package.json", package)
    return package
