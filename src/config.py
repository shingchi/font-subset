from __future__ import annotations

import fnmatch
import re
from pathlib import Path, PurePosixPath

from .utils import load_json


def validate_font_config(config: dict) -> None:
    """Validate the declarative font-source configuration."""
    if not isinstance(config, dict) or not isinstance(config.get("fonts"), list):
        raise ValueError("fonts.json must contain a 'fonts' array")

    names: set[str] = set()
    for font in config["fonts"]:
        if not isinstance(font, dict):
            raise ValueError("Each font entry must be an object")

        name, repo, files = font.get("name"), font.get("repo"), font.get("files")
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            raise ValueError(f"Invalid font name: {name!r}")
        if name in names:
            raise ValueError(f"Duplicate font name: {name}")
        names.add(name)

        if not isinstance(repo, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
            raise ValueError(f"{name}: repo must be owner/repository")
        if not isinstance(files, list) or not files:
            raise ValueError(f"{name}: files must be a non-empty array")

        variants: set[str] = set()
        for item in files:
            if not isinstance(item, dict):
                raise ValueError(f"{name}: each files entry must be an object")

            sources = [key for key in ("asset", "archive", "path") if key in item]
            if len(sources) != 1:
                raise ValueError(f"{name}: each file must define exactly one of asset, archive, or path")

            source_type = sources[0]
            source = item[source_type]
            if not isinstance(source, str) or not source.strip():
                raise ValueError(f"{name}: {source_type} must be a non-empty string")

            if source_type == "path":
                path = PurePosixPath(source)
                if path.is_absolute() or ".." in path.parts or "\\" in source:
                    raise ValueError(f"{name}: unsafe repository path {source!r}")
            elif source_type in {"asset", "archive"}:
                if "/" in source or "\\" in source:
                    raise ValueError(f"{name}: {source_type} must be a filename pattern")
                if source_type == "archive":
                    inner_file = item.get("file")
                    if not isinstance(inner_file, str) or not inner_file.strip():
                        raise ValueError(f"{name}: archive sources require a file filename")
                    if "/" in inner_file or "\\" in inner_file:
                        raise ValueError(f"{name}: file must be a filename, not a path")
                elif "file" in item:
                    raise ValueError(f"{name}: file is only valid with archive")

            variant = item.get("variant", "Regular")
            if not isinstance(variant, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", variant):
                raise ValueError(f"{name}: invalid variant {variant!r}")
            if variant in variants:
                raise ValueError(f"{name}: duplicate variant {variant}")
            variants.add(variant)

            weight = item.get("weight", 400)
            if isinstance(weight, bool) or not isinstance(weight, int) or not 1 <= weight <= 1000:
                raise ValueError(f"{name}-{variant}: weight must be an integer from 1 to 1000")

            style = item.get("style", "normal")
            if not isinstance(style, str) or style not in {"normal", "italic", "oblique"}:
                raise ValueError(f"{name}-{variant}: invalid style {style!r}")


def load_and_validate_fonts(path: str | Path) -> dict:
    config = load_json(path)
    validate_font_config(config)
    return config
