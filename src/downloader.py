from __future__ import annotations

import fnmatch
import re
from pathlib import Path
from urllib.parse import quote

from .utils import download_file, extract_font_from_archive


def _find_release_asset(assets: list[dict], pattern: str, font_name: str) -> dict:
    matches = [
        asset for asset in assets
        if fnmatch.fnmatchcase(asset.get("name", "").lower(), pattern.lower())
    ]
    if not matches:
        raise RuntimeError(f"{font_name}: no release asset matched {pattern!r}")
    if len(matches) > 1:
        names = ", ".join(item.get("name", "?") for item in matches)
        raise RuntimeError(f"{font_name}: asset pattern {pattern!r} is ambiguous: {names}")
    return matches[0]


def download_font_sources(
    font_config: dict,
    assets: list[dict],
    version: str,
    work_dir: Path,
    token: str | None = None,
) -> list[tuple[dict, Path]]:
    """Resolve release assets, archives, and versioned repository paths."""
    download_cache: dict[str, Path] = {}
    extraction_cache: dict = {}
    resolved: list[tuple[dict, Path]] = []
    repo = font_config["repo"]

    for face in font_config["files"]:
        if "path" in face:
            relative_path = face["path"]
            url = (
                f"https://raw.githubusercontent.com/{repo}/"
                f"{quote(version, safe='')}/{quote(relative_path, safe='/')}"
            )
            filename = Path(relative_path).name
            if url not in download_cache:
                download_cache[url] = download_file(
                    url, work_dir / "sources" / filename, token=token
                )
            source = download_cache[url]

        else:
            source_key = "asset" if "asset" in face else "archive"
            pattern = face[source_key]
            asset = _find_release_asset(assets, pattern, font_config["name"])
            url, asset_name = asset.get("browser_download_url"), asset.get("name")
            if not url or not asset_name:
                raise RuntimeError(f"Invalid GitHub release asset: {asset!r}")

            if url not in download_cache:
                download_cache[url] = download_file(
                    url,
                    work_dir / "downloads" / Path(asset_name).name,
                    token=token,
                    expected_digest=asset.get("digest"),
                )
            downloaded = download_cache[url]

            if source_key == "asset":
                source = downloaded
            else:
                source = extract_font_from_archive(
                    downloaded,
                    work_dir / "extracted",
                    # The config stores an exact member filename, not a regex.
                    re.escape(face["file"]),
                    extraction_cache,
                )
                if source is None:
                    raise RuntimeError(
                        f"{font_config['name']}: archive {asset_name} has no file {face['file']!r}"
                    )

        if source.suffix.lower() not in {".ttf", ".otf"}:
            raise RuntimeError(f"Unsupported font source format: {source.name}")
        if not source.is_file() or source.stat().st_size == 0:
            raise RuntimeError(f"Font source is missing or empty: {source}")
        resolved.append((face, source))

    return resolved
