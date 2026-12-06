from __future__ import annotations

from pathlib import Path

from utils import load_json, write_json_atomic


def normalize_versions(versions: dict) -> dict:
    """统一版本记录结构，并迁移旧版顶层字体记录。"""
    package = versions.get("package", {})
    fonts = versions.get("fonts", {})

    if not isinstance(package, dict):
        package = {}

    if not isinstance(fonts, dict):
        fonts = {}

    normalized_fonts = {}

    for name, value in fonts.items():
        if isinstance(value, dict):
            version = value.get("version")
        else:
            version = value

        if version is not None:
            normalized_fonts[name] = {"version": version}

    # 兼容旧版顶层字体版本记录，仅在新结构中缺少对应字体时迁移。
    for name, value in versions.items():
        if name in ("package", "fonts"):
            continue

        if name not in normalized_fonts and isinstance(value, str):
            normalized_fonts[name] = {"version": value}

    return {
        "package": package,
        "fonts": normalized_fonts,
    }


def commit_versions(
    versions_path: str | Path,
    output_dir: str | Path,
    updates: list[dict],
) -> dict:
    """提交字体版本记录，并同步到 npm 发布目录。"""
    versions_path = Path(versions_path)
    output_dir = Path(output_dir)

    versions = normalize_versions(
        load_json(versions_path, default={})
    )

    for update in updates:
        name = update["name"]
        version = update["version"]

        versions["fonts"][name] = {
            "version": version
        }

    write_json_atomic(versions_path, versions)
    write_json_atomic(output_dir / "versions.json", versions)

    return versions


def sync_package_metadata(
    package_path: str | Path,
    output_dir: str | Path,
) -> dict:
    """同步 npm 包元数据及发布文件清单。"""
    package_path = Path(package_path)
    output_dir = Path(output_dir)

    package = load_json(package_path)

    font_dirs = sorted(
        item.name
        for item in output_dir.iterdir()
        if item.is_dir() and not item.name.startswith(".")
    ) if output_dir.exists() else []

    package["files"] = font_dirs + ["versions.json"]

    write_json_atomic(package_path, package)
    write_json_atomic(output_dir / "package.json", package)

    return package
