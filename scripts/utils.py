"""共享工具：配置、HTTP、Unicode、CSS 与文件系统操作。"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import time
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

ROOT = Path(__file__).resolve().parents[1]
USER_AGENT = "font-subset/2.x (+https://github.com/shingchi/font-subset)"


def load_json(path: str | Path, default: Any = None) -> Any:
    path = Path(path)
    if not path.exists():
        if default is not None:
            return default
        raise FileNotFoundError(path)
    with path.open("r", encoding="utf-8") as stream:
        return json.load(stream)


def write_json_atomic(path: str | Path, data: Any) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        os.replace(temporary, path)
    except Exception:
        Path(temporary).unlink(missing_ok=True)
        raise


def make_session(token: str | None = None) -> requests.Session:
    retry = Retry(
        total=4, connect=4, read=4, status=4,
        backoff_factor=1,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset(("GET", "HEAD")),
        respect_retry_after_header=True,
    )
    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=retry))
    session.headers.update({
        "User-Agent": USER_AGENT,
        "Accept": "application/vnd.github+json",
    })
    if token:
        session.headers["Authorization"] = f"Bearer {token}"
    return session


def parse_unicode_range(value: str) -> list[tuple[int, int]]:
    """解析原配置中的 U+xxxx、U+xxxx-yyyy 和逗号分隔写法。"""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Unicode range must be a non-empty string")
    result: list[tuple[int, int]] = []
    for part in value.strip().split(","):
        part = part.strip()
        if part.upper().startswith("U+"):
            part = part[2:]
        match = re.fullmatch(r"([0-9a-fA-F]{1,6})(?:-([0-9a-fA-F]{1,6}))?", part)
        if not match:
            raise ValueError(f"Invalid Unicode range: {part!r}")
        start = int(match.group(1), 16)
        end = int(match.group(2), 16) if match.group(2) else start
        if start > end or end > 0x10FFFF:
            raise ValueError(f"Out-of-range Unicode interval: {part!r}")
        result.append((start, end))
    return result


def hash_id(id_value: str | int, length: int = 32, salt: str = "font-subset") -> str:
    """兼容旧版文件名：SHA256(f'{id_value}{salt}') 的前 32 位。"""
    return hashlib.sha256(f"{id_value}{salt}".encode("utf-8")).hexdigest()[:length]


def get_release(repo: str, token: str | None = None, prerelease: bool = False) -> dict:
    session = make_session(token)
    if prerelease:
        url = f"https://api.github.com/repos/{repo}/releases"
        response = session.get(url, params={"per_page": 100}, timeout=(10, 60))
        response.raise_for_status()
        releases = response.json()
        candidates = [item for item in releases if item.get("prerelease") and not item.get("draft")]
        if not candidates:
            raise RuntimeError(f"{repo} has no published prerelease")
        return candidates[0]
    url = f"https://api.github.com/repos/{repo}/releases/latest"
    response = session.get(url, timeout=(10, 60))
    response.raise_for_status()
    return response.json()


def find_asset_by_pattern(assets: list[dict], pattern: str) -> dict | None:
    regex = re.compile(pattern, re.IGNORECASE)
    matches = [asset for asset in assets if regex.search(asset.get("name", ""))]
    if not matches:
        return None
    if len(matches) > 1:
        names = ", ".join(item.get("name", "?") for item in matches)
        raise RuntimeError(f"Asset pattern {pattern!r} is ambiguous: {names}")
    return matches[0]


def download_file(url: str, destination: str | Path, token: str | None = None, expected_digest: str | None = None) -> Path:
    """下载到临时文件，校验长度后再原子落盘。"""
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    session = make_session(token)
    headers = {}
    # GitHub release asset 的 browser_download_url 不需要额外认证头。
    fd, temporary = tempfile.mkstemp(prefix=f".{destination.name}.", dir=destination.parent)
    os.close(fd)
    temp_path = Path(temporary)
    try:
        with session.get(url, stream=True, timeout=(15, 180), headers=headers) as response:
            response.raise_for_status()
            expected = int(response.headers.get("Content-Length", "0") or 0)
            received = 0
            with temp_path.open("wb") as output:
                for chunk in response.iter_content(chunk_size=1024 * 256):
                    if chunk:
                        output.write(chunk)
                        received += len(chunk)
            if expected and received != expected:
                raise IOError(f"Incomplete download: expected {expected} bytes, got {received}")
        if received == 0:
            raise IOError("Downloaded file is empty")
        if expected_digest:
            algorithm, separator, expected = expected_digest.partition(":")
            if not separator or algorithm.lower() != "sha256":
                raise ValueError(f"Unsupported asset digest: {expected_digest}")
            digest = hashlib.sha256()
            with temp_path.open("rb") as downloaded:
                for chunk in iter(lambda: downloaded.read(1024 * 1024), b""):
                    digest.update(chunk)
            if digest.hexdigest().lower() != expected.lower():
                raise IOError(f"SHA-256 mismatch for {destination.name}")
        os.replace(temp_path, destination)
        return destination
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise


def extract_font_from_archive(
    archive_path: str | Path, output_dir: str | Path, pattern: str,
    extraction_cache: dict | None = None,
) -> Path | None:
    """安全提取 ZIP 内匹配的 TTF/OTF，拒绝路径穿越。"""
    archive_path, output_dir = Path(archive_path), Path(output_dir)
    cache_key = (str(archive_path.resolve()), pattern)
    if extraction_cache is not None and cache_key in extraction_cache:
        cached = Path(extraction_cache[cache_key])
        if cached.is_file():
            return cached

    regex = re.compile(pattern, re.IGNORECASE)
    with zipfile.ZipFile(archive_path) as archive:
        matches = [
            item for item in archive.infolist()
            if not item.is_dir()
            and item.filename.lower().endswith((".ttf", ".otf"))
            and regex.search(item.filename)
        ]
        if not matches:
            return None
        if len(matches) > 1:
            raise RuntimeError(
                f"Font pattern {pattern!r} matched multiple archive entries: "
                + ", ".join(item.filename for item in matches)
            )
        item = matches[0]
        member = PurePosixPath(item.filename)
        if member.is_absolute() or ".." in member.parts:
            raise RuntimeError(f"Unsafe ZIP member path: {item.filename}")
        output_dir.mkdir(parents=True, exist_ok=True)
        destination = output_dir.joinpath(*member.parts)
        destination.parent.mkdir(parents=True, exist_ok=True)
        with archive.open(item) as source, destination.open("wb") as target:
            shutil.copyfileobj(source, target)
    if extraction_cache is not None:
        extraction_cache[cache_key] = str(destination)
    return destination


def generate_css(font_name: str, variant: str, weight: int, subsets: list[dict]) -> tuple[str, str]:
    normal: list[str] = []
    minified: list[str] = []
    for item in subsets:
        unicode_range = item["unicode_range"]
        filename = item["filename"]
        normal.append(
            f"/* {item['id']} */\n"
            "@font-face {\n"
            f"  font-family: '{font_name}';\n"
            "  font-style: normal;\n"
            f"  font-weight: {weight};\n"
            "  font-display: swap;\n"
            f"  src: url('{filename}') format('woff2');\n"
            f"  unicode-range: {unicode_range};\n"
            "}"
        )
        minified.append(
            f"@font-face{{font-family:'{font_name}';font-style:normal;"
            f"font-weight:{weight};font-display:swap;src:url('{filename}') format('woff2');"
            f"unicode-range:{unicode_range.replace(' ', '')}}}"
        )
    return "\n\n".join(normal) + ("\n" if normal else ""), "".join(minified)


def format_file_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


def replace_directory_atomically(staged: Path, destination: Path) -> None:
    """同一文件系统内替换目录；替换失败时恢复旧目录。"""
    backup = destination.with_name(f".{destination.name}.backup")
    if backup.exists():
        shutil.rmtree(backup)
    had_destination = destination.exists()
    try:
        if had_destination:
            os.replace(destination, backup)
        os.replace(staged, destination)
    except Exception:
        if destination.exists():
            shutil.rmtree(destination)
        if had_destination and backup.exists():
            os.replace(backup, destination)
        raise
    else:
        if backup.exists():
            shutil.rmtree(backup)
