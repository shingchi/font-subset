from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from utils import (
    get_release,
    get_release_by_tag,
    load_json,
    write_json_atomic,
)


def _font_output_complete(
    output_dir: str | Path | None,
    font: dict,
) -> bool:
    """判断 npm 恢复目录中某款字体的全部配置变体是否齐全。"""
    if output_dir is None:
        return True

    directory = Path(output_dir) / font["name"]

    if not directory.is_dir():
        return False

    for variant in font.get("files", []):
        name = font["name"]
        variant_name = variant["variant"]

        normal_css = directory / f"{name}-{variant_name}.css"
        min_css = directory / f"{name}-{variant_name}.min.css"
        subsets = list(
            directory.glob(f"{name}-{variant_name}-*.woff2")
        )

        if not normal_css.is_file() or normal_css.stat().st_size == 0:
            return False

        if not min_css.is_file() or min_css.stat().st_size == 0:
            return False

        if not subsets or any(
            item.stat().st_size == 0 for item in subsets
        ):
            return False

    return True


def _get_current_font_version(
    font_versions: dict,
    name: str,
) -> str:
    """读取并验证 versions.json 中记录的字体上游版本。"""
    current_record = font_versions.get(name)

    if isinstance(current_record, dict):
        version = current_record.get("version")
    elif isinstance(current_record, str):
        # 兼容旧版直接使用字符串保存字体版本的结构。
        version = current_record
    else:
        version = None

    if not isinstance(version, str) or not version.strip():
        raise RuntimeError(
            f"Missing current upstream version for {name} "
            "in versions.json"
        )

    return version


def _serialize_assets(
    release: dict,
    name: str,
    version: str,
) -> list[dict]:
    """提取 Release 下载资源，并检查资源信息。"""
    assets = release.get("assets") or []

    if not assets:
        raise RuntimeError(
            f"Release {version} for {name} contains no downloadable assets"
        )

    serialized = []

    for asset in assets:
        asset_name = asset.get("name")
        download_url = asset.get("browser_download_url")

        if not asset_name or not download_url:
            continue

        serialized.append({
            "name": asset_name,
            "browser_download_url": download_url,
            "size": asset.get("size"),
            "digest": asset.get("digest"),
        })

    if not serialized:
        raise RuntimeError(
            f"Release {version} for {name} has no usable download assets"
        )

    return serialized


def check_updates(
    config_path: str,
    versions_path: str,
    token: str | None = None,
    output_dir: str | Path | None = None,
    rebuild_all: bool = False,
) -> list[dict]:
    config = load_json(config_path)
    versions = load_json(versions_path, default={})

    if not isinstance(config, dict):
        raise RuntimeError("Invalid font configuration")

    if not isinstance(config.get("fonts"), list):
        raise RuntimeError("Font configuration must contain a fonts array")

    if not isinstance(versions, dict):
        raise RuntimeError("Invalid versions.json structure")

    font_versions = versions.get("fonts", {})

    if not isinstance(font_versions, dict):
        font_versions = {}

    updates: list[dict] = []
    errors: list[str] = []

    for font in config["fonts"]:
        name = font["name"]
        repo = font["repo"]

        try:
            if rebuild_all:
                # 迁移模式严格使用 versions.json 中的当前版本。
                # 不查询 latest，避免迁移时意外升级上游字体。
                version = _get_current_font_version(
                    font_versions,
                    name,
                )

                release = get_release_by_tag(
                    repo,
                    version,
                    token,
                )

                release_tag = release.get("tag_name")

                if release_tag != version:
                    raise RuntimeError(
                        f"Release tag mismatch: expected {version!r}, "
                        f"got {release_tag!r}"
                    )

                assets = _serialize_assets(
                    release,
                    name,
                    version,
                )

                updates.append({
                    "name": name,
                    "repo": repo,
                    "version": version,
                    "rebuild_reason": "filename_migration",
                    "release_url": release.get("html_url", ""),
                    "assets": assets,
                })

                print(
                    f"[{name}] migration rebuild requested; "
                    f"keeping upstream version={version}"
                )

                continue

            # 日常模式：继续检查上游最新 Release。
            release = get_release(
                repo,
                token,
                bool(font.get("pre_release", False)),
            )

            version = release.get("tag_name")

            if not version:
                raise RuntimeError("Release has no tag_name")

            output_complete = _font_output_complete(
                output_dir,
                font,
            )

            current_version = _get_current_font_version(
                font_versions,
                name,
            ) if name in font_versions else None

            version_changed = current_version != version

            print(
                f"[{name}] latest={version}, "
                f"current={current_version or '(none)'}, "
                f"package={'complete' if output_complete else 'incomplete'}"
            )

            # 上游版本有变化，或 npm 当前包缺少该字体/任一变体时，都必须重建。
            if version_changed or not output_complete:
                assets = _serialize_assets(
                    release,
                    name,
                    version,
                )

                updates.append({
                    "name": name,
                    "repo": repo,
                    "version": version,
                    "rebuild_reason": (
                        "upstream_update"
                        if version_changed
                        else "missing_package_files"
                    ),
                    "release_url": release.get("html_url", ""),
                    "assets": assets,
                })

        except Exception as error:
            message = f"{name} ({repo}): {error}"
            errors.append(message)
            print(f"[ERROR] {message}", file=sys.stderr)

    if errors:
        raise RuntimeError(
            "Update check incomplete; refusing to report a clean result:\n"
            + "\n".join(errors)
        )

    if rebuild_all:
        expected_names = {
            font["name"] for font in config["fonts"]
        }
        rebuilt_names = {
            item["name"] for item in updates
        }

        missing_names = expected_names - rebuilt_names

        if missing_names:
            raise RuntimeError(
                "Full rebuild is incomplete; missing fonts: "
                + ", ".join(sorted(missing_names))
            )

    return updates


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Check font release updates"
    )

    parser.add_argument(
        "--config",
        default="config/fonts.json",
    )

    parser.add_argument(
        "--versions",
        default="data/versions.json",
    )

    parser.add_argument(
        "--output",
        default="data/updates.json",
    )

    parser.add_argument(
        "--output-dir",
        default=None,
        help=(
            "Restored npm package directory; missing font outputs "
            "are rebuilt even if upstream is unchanged."
        ),
    )

    parser.add_argument(
        "--rebuild-all",
        action="store_true",
        help=(
            "Rebuild every configured font using its currently recorded "
            "upstream release tag without upgrading font versions."
        ),
    )

    args = parser.parse_args()

    updates = check_updates(
        args.config,
        args.versions,
        os.environ.get("GITHUB_TOKEN"),
        args.output_dir,
        args.rebuild_all,
    )

    write_json_atomic(args.output, updates)

    has_updates = "true" if updates else "false"

    output_file = os.environ.get("GITHUB_OUTPUT")

    if output_file:
        with open(output_file, "a", encoding="utf-8") as stream:
            stream.write(f"has_updates={has_updates}\n")
            stream.write(f"update_count={len(updates)}\n")

    print(f"\n{len(updates)} font(s) need processing.")

    if args.rebuild_all:
        print("Full filename migration rebuild was requested.")

    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"FATAL: {error}", file=sys.stderr)
        raise SystemExit(1)
