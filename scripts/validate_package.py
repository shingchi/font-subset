from __future__ import annotations

import argparse
import sys
from pathlib import Path

from utils import load_json


def validate_package(
    config_path: str | Path,
    output_dir: str | Path,
) -> list[str]:
    config = load_json(config_path)
    output_dir = Path(output_dir)
    errors: list[str] = []

    # 验证字体文件及配置变体。
    for font in config["fonts"]:
        name = font["name"]
        directory = output_dir / name

        if not directory.is_dir():
            errors.append(f"{name}: output directory is missing")
            continue

        for variant in font["files"]:
            variant_name = variant["variant"]

            css = directory / f"{name}-{variant_name}.css"
            css_min = directory / f"{name}-{variant_name}.min.css"

            subsets = list(
                directory.glob(
                    f"{name}-{variant_name}-*.woff2"
                )
            )

            if not css.is_file() or css.stat().st_size == 0:
                errors.append(
                    f"{name}-{variant_name}: CSS is missing or empty"
                )

            if not css_min.is_file() or css_min.stat().st_size == 0:
                errors.append(
                    f"{name}-{variant_name}: "
                    "minified CSS is missing or empty"
                )

            if not subsets:
                errors.append(
                    f"{name}-{variant_name}: no WOFF2 subsets found"
                )
            elif any(
                item.stat().st_size == 0
                for item in subsets
            ):
                errors.append(
                    f"{name}-{variant_name}: "
                    "an empty WOFF2 file exists"
                )

    # 验证新版 versions.json 结构。
    versions_path = output_dir / "versions.json"

    if not versions_path.is_file():
        errors.append("versions.json is missing")
    else:
        versions = load_json(versions_path)

        if not isinstance(versions, dict):
            errors.append("versions.json: root must be an object")
            return errors

        # 只允许 package 和 fonts 两个顶层字段。
        expected_keys = {"package", "fonts"}

        unexpected_keys = set(versions) - expected_keys

        if unexpected_keys:
            errors.append(
                "versions.json: unexpected top-level fields: "
                + ", ".join(sorted(unexpected_keys))
            )

        package = versions.get("package")

        if not isinstance(package, dict):
            errors.append(
                "versions.json: package must be an object"
            )
        else:
            if not package.get("name"):
                errors.append(
                    "versions.json: missing package name"
                )

            if not package.get("version"):
                errors.append(
                    "versions.json: missing package version"
                )

        font_versions = versions.get("fonts")

        if not isinstance(font_versions, dict):
            errors.append(
                "versions.json: fonts must be an object"
            )
        else:
            for font in config["fonts"]:
                name = font["name"]
                record = font_versions.get(name)

                if not isinstance(record, dict):
                    errors.append(
                        f"versions.json: missing version record for {name}"
                    )
                    continue

                version = record.get("version")

                if (
                    not isinstance(version, str)
                    or not version.strip()
                ):
                    errors.append(
                        f"versions.json: missing version for {name}"
                    )

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate complete npm font package"
    )

    parser.add_argument(
        "--config",
        default="config/fonts.json",
    )

    parser.add_argument(
        "--output",
        default="fonts",
    )

    args = parser.parse_args()

    try:
        errors = validate_package(
            args.config,
            args.output,
        )
    except Exception as error:
        print(
            f"Package validation error: {error}",
            file=sys.stderr,
        )
        return 1

    if errors:
        print(
            "Package validation failed:",
            file=sys.stderr,
        )

        for error in errors:
            print(f"  - {error}", file=sys.stderr)

        return 1

    print(
        "Package validation passed: "
        "all configured fonts, variants and version records are valid."
    )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
