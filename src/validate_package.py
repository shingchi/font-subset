from __future__ import annotations

import argparse
import hashlib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.config import load_and_validate_fonts, load_json


URL_RE = re.compile(
    r"url\((?:\"([^\"]+)\"|'([^']+)'|([^)'\"]+))\)"
)

HASH_RE = re.compile(
    r"^[A-Za-z0-9_-]+-"
    r"(?:vf|[0-9mp]+(?:-[0-9mp]+)?)-"
    r"([0-9a-f]{12})"
    r"(?:\.([A-Za-z0-9_-]+))?"
    r"\.woff2$"
)


def validate_package(
    config_path: str | Path,
    output_dir: str | Path,
) -> list[str]:
    config = load_and_validate_fonts(config_path)
    root = Path(output_dir)

    errors: list[str] = []

    for font in config["fonts"]:
        name = font["name"]
        directory = root / name

        if not directory.is_dir():
            errors.append(
                f"{name}: output directory is missing"
            )
            continue

        for face in font["files"]:
            variant = face.get("variant", "Regular")

            for suffix in (".css", ".min.css"):
                css_path = directory / f"{name}-{variant}{suffix}"

                if (
                    not css_path.is_file()
                    or css_path.stat().st_size == 0
                ):
                    errors.append(
                        f"{name}-{variant}: "
                        f"{css_path.name} is missing or empty"
                    )
                    continue

                content = css_path.read_text(encoding="utf-8")

                urls = [
                    next(group for group in match if group)
                    for match in URL_RE.findall(content)
                ]

                if not urls:
                    errors.append(
                        f"{name}-{variant}: CSS contains no font URLs"
                    )

                for url in urls:
                    if (
                        Path(url).name != url
                        or not url.endswith(".woff2")
                    ):
                        errors.append(
                            f"{name}-{variant}: "
                            f"unsafe or invalid CSS URL {url!r}"
                        )
                        continue

                    font_path = directory / url

                    if (
                        not font_path.is_file()
                        or font_path.stat().st_size == 0
                    ):
                        errors.append(
                            f"{name}-{variant}: "
                            f"CSS references missing font {url}"
                        )
                        continue

                    match = HASH_RE.fullmatch(url)

                    if not match:
                        errors.append(
                            f"{name}-{variant}: "
                            f"invalid content-hash filename {url}"
                        )
                        continue

                    expected_hash = match.group(1)

                    actual_hash = hashlib.sha256(
                        font_path.read_bytes()
                    ).hexdigest()[:12]

                    if actual_hash != expected_hash:
                        errors.append(
                            f"{name}-{variant}: "
                            "filename hash does not match file content: "
                            f"{url}"
                        )

    versions_path = root / "versions.json"

    if not versions_path.is_file():
        errors.append("versions.json is missing")
    else:
        versions = load_json(versions_path)

        for font in config["fonts"]:
            if not versions.get(font["name"]):
                errors.append(
                    "versions.json: missing version for "
                    f"{font['name']}"
                )

    package_path = root / "package.json"

    if not package_path.is_file():
        errors.append("package.json is missing")
    else:
        package = load_json(package_path)

        for font in config["fonts"]:
            if font["name"] not in package.get("files", []):
                errors.append(
                    "package.json: files does not include "
                    f"{font['name']}"
                )

    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="fonts.json")
    parser.add_argument("--output", default="fonts")

    args = parser.parse_args()

    errors = validate_package(
        args.config,
        args.output,
    )

    if errors:
        print(
            "Package validation failed:",
            file=sys.stderr,
        )

        for error in errors:
            print(f"  - {error}", file=sys.stderr)

        return 1

    print(
        "Package validation passed: all configured fonts, "
        "CSS references and hash names are present."
    )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
