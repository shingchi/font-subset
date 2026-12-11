from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.config import load_and_validate_fonts, load_json
from src.utils import get_release, write_json_atomic


def _font_output_complete(
    output_dir: str | Path | None,
    font: dict,
) -> bool:
    if output_dir is None:
        return True

    directory = Path(output_dir) / font["name"]

    if not directory.is_dir():
        return False

    filename_pattern = re.compile(
        rf"{re.escape(font['name'])}-"
        rf"(?:vf|[0-9mp]+(?:-[0-9mp]+)?)-"
        rf"([0-9a-f]{{12}})"
        rf"(?:\.([A-Za-z0-9_-]+))?"
        rf"\.woff2"
    )

    for face in font.get("files", []):
        variant = face.get("variant", "Regular")

        for suffix in (".css", ".min.css"):
            css_path = directory / f"{font['name']}-{variant}{suffix}"

            if (
                not css_path.is_file()
                or css_path.stat().st_size == 0
            ):
                return False

            content = css_path.read_text(encoding="utf-8")

            urls = [
                next(group for group in match if group)
                for match in re.findall(
                    r"url\((?:\"([^\"]+)\"|'([^']+)'|([^)]+))\)",
                    content,
                )
            ]

            if not urls:
                return False

            for url in urls:
                if Path(url).name != url:
                    return False

                match = filename_pattern.fullmatch(url)

                if not match:
                    return False

                expected_hash = match.group(1)
                font_path = directory / url

                if (
                    not font_path.is_file()
                    or font_path.stat().st_size == 0
                ):
                    return False

                actual_hash = hashlib.sha256(
                    font_path.read_bytes()
                ).hexdigest()[:12]

                if actual_hash != expected_hash:
                    return False

    return True


def check_updates(
    config_path: str,
    versions_path: str,
    token: str | None = None,
    output_dir: str | Path | None = None,
    force_build: bool = False,
) -> list[dict]:
    config = load_and_validate_fonts(config_path)
    versions = load_json(versions_path, default={})

    updates, errors = [], []

    for font in config["fonts"]:
        name, repo = font["name"], font["repo"]

        try:
            release = get_release(
                repo,
                token,
                bool(font.get("pre_release", False)),
            )

            version = release.get("tag_name")

            if not version:
                raise RuntimeError("Release has no tag_name")

            complete = _font_output_complete(output_dir, font)
            changed = versions.get(name) != version

            print(
                f"[{name}] latest={version}, "
                f"current={versions.get(name, '(none)')}, "
                f"package={'complete' if complete else 'incomplete'}"
            )

            if force_build or changed or not complete:
                assets = release.get("assets") or []

                needs_release_assets = any(
                    "asset" in face or "archive" in face
                    for face in font.get("files", [])
                )

                if needs_release_assets and not assets:
                    raise RuntimeError(
                        f"Release {version} contains no downloadable assets"
                    )

                updates.append({
                    "name": name,
                    "repo": repo,
                    "version": version,
                    "rebuild_reason": (
                        "force_build"
                        if force_build
                        else "upstream_update"
                        if changed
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

        except Exception as exc:
            errors.append(f"{name} ({repo}): {exc}")
            print(f"[ERROR] {errors[-1]}", file=sys.stderr)

    if errors:
        raise RuntimeError(
            "Update check incomplete; refusing to report a clean result:\n"
            + "\n".join(errors)
        )

    return updates


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Check upstream font releases"
    )
    parser.add_argument("--config", default="fonts.json")
    parser.add_argument("--versions", default="config/versions.json")
    parser.add_argument("--output", default=".build/updates.json")
    parser.add_argument("--output-dir", default=None)
    parser.add_argument(
        "--force-build",
        action="store_true",
        help="Rebuild all configured fonts using their latest upstream releases",
    )

    args = parser.parse_args()

    updates = check_updates(
        args.config,
        args.versions,
        os.environ.get("GITHUB_TOKEN"),
        args.output_dir,
        args.force_build,
    )

    write_json_atomic(args.output, updates)

    value = "true" if updates else "false"

    if os.environ.get("GITHUB_OUTPUT"):
        with open(
            os.environ["GITHUB_OUTPUT"],
            "a",
            encoding="utf-8",
        ) as stream:
            stream.write(
                f"has_updates={value}\n"
                f"update_count={len(updates)}\n"
            )

    print(f"\n{len(updates)} font(s) need processing.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"FATAL: {exc}", file=sys.stderr)
        raise SystemExit(1)
