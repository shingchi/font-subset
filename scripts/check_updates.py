from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from utils import get_release, load_json, write_json_atomic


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


def check_updates(
    config_path: str,
    versions_path: str,
    token: str | None = None,
    output_dir: str | Path | None = None,
) -> list[dict]:
    config = load_json(config_path)
    versions = load_json(versions_path, default={})

    font_versions = versions.get("fonts", {})

    if not isinstance(font_versions, dict):
        font_versions = {}

    updates: list[dict] = []
    errors: list[str] = []

    for font in config["fonts"]:
        name = font["name"]
        repo = font["repo"]

        try:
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

            current_record = font_versions.get(name, {})

            if isinstance(current_record, dict):
                current_version = current_record.get("version")
            else:
                current_version = None

            version_changed = current_version != version

            print(
                f"[{name}] latest={version}, "
                f"current={current_version or '(none)'}, "
                f"package={'complete' if output_complete else 'incomplete'}"
            )

            # 上游版本有变化，或 npm 当前包缺少该字体/任一变体时，都必须重建。
            if version_changed or not output_complete:
                assets = release.get("assets") or []

                if not assets:
                    raise RuntimeError(
                        f"Release {version} contains no downloadable assets"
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
                    "assets": [
                        {
                            "name": asset.get("name"),
                            "browser_download_url": asset.get(
                                "browser_download_url"
                            ),
                            "size": asset.get("size"),
                            "digest": asset.get("digest"),
                        }
                        for asset in assets
                    ],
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

    args = parser.parse_args()

    updates = check_updates(
        args.config,
        args.versions,
        os.environ.get("GITHUB_TOKEN"),
        args.output_dir,
    )

    write_json_atomic(args.output, updates)

    has_updates = "true" if updates else "false"

    output_file = os.environ.get("GITHUB_OUTPUT")

    if output_file:
        with open(output_file, "a", encoding="utf-8") as stream:
            stream.write(f"has_updates={has_updates}\n")
            stream.write(f"update_count={len(updates)}\n")

    print(f"\n{len(updates)} font(s) need processing.")

    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"FATAL: {error}", file=sys.stderr)
        raise SystemExit(1)
