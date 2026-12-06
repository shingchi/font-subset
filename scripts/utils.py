from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote, urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


ROOT = Path(__file__).resolve().parents[1]
USER_AGENT = "font-subset/2.x (+https://github.com/shingchi/font-subset)"

HTTP_TIMEOUT = (15, 180)
DOWNLOAD_CHUNK_SIZE = 256 * 1024
HASH_CHUNK_SIZE = 1024 * 1024

# 防止异常资源耗尽磁盘空间。
MAX_DOWNLOAD_SIZE = 1024 * 1024 * 1024  # 1 GB
MAX_FONT_SIZE = 256 * 1024 * 1024       # 256 MB
MAX_ZIP_ENTRIES = 10000

METADATA_NAMES = {
    ".ds_store",
    "thumbs.db",
    "desktop.ini",
}


def load_json(path: str | Path, default: Any = None) -> Any:
    """读取 JSON 文件。"""
    path = Path(path)

    if not path.exists():
        if default is not None:
            return default
        raise FileNotFoundError(path)

    with path.open("r", encoding="utf-8") as stream:
        return json.load(stream)


def write_json_atomic(path: str | Path, data: Any) -> None:
    """原子写入 JSON，避免写入中断导致文件损坏。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    fd, temporary = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
    )

    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write("\n")

        os.replace(temporary, path)

    except Exception:
        Path(temporary).unlink(missing_ok=True)
        raise


def make_session(token: str | None = None) -> requests.Session:
    """创建带重试机制的 HTTP Session。"""
    retry = Retry(
        total=4,
        connect=4,
        read=4,
        status=4,
        backoff_factor=1,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset(("GET", "HEAD")),
        respect_retry_after_header=True,
    )

    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=retry))
    session.mount("http://", HTTPAdapter(max_retries=retry))

    session.headers.update({
        "User-Agent": USER_AGENT,
        "Accept": "application/vnd.github+json",
    })

    if token:
        session.headers["Authorization"] = f"Bearer {token}"

    return session


def parse_unicode_range(value: str) -> list[tuple[int, int]]:
    """解析 U+xxxx、U+xxxx-yyyy 和逗号分隔的 Unicode 范围。"""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Unicode range must be a non-empty string")

    result: list[tuple[int, int]] = []

    for part in value.strip().split(","):
        part = part.strip()

        if part.upper().startswith("U+"):
            part = part[2:]

        match = re.fullmatch(
            r"([0-9a-fA-F]{1,6})(?:-([0-9a-fA-F]{1,6}))?",
            part,
        )

        if not match:
            raise ValueError(f"Invalid Unicode range: {part!r}")

        start = int(match.group(1), 16)
        end = int(match.group(2), 16) if match.group(2) else start

        if start > end or end > 0x10FFFF:
            raise ValueError(f"Out-of-range Unicode interval: {part!r}")

        result.append((start, end))

    return result


def hash_id(
    id_value: str | int,
    length: int = 32,
    salt: str = "font-subset",
) -> str:
    """兼容旧版文件名：SHA256(f'{id_value}{salt}') 的前 32 位。"""
    return hashlib.sha256(
        f"{id_value}{salt}".encode("utf-8")
    ).hexdigest()[:length]


def get_release(
    repo: str,
    token: str | None = None,
    prerelease: bool = False,
) -> dict:
    """获取 GitHub 最新正式版或最新已发布预发布版本。"""
    session = make_session(token)

    base_url = f"https://api.github.com/repos/{repo}/releases"

    if not prerelease:
        try:
            response = session.get(
                f"{base_url}/latest",
                timeout=(10, 60),
            )
            response.raise_for_status()

            release = response.json()

            if not isinstance(release, dict):
                raise RuntimeError(
                    f"Invalid release response from {repo}"
                )

            if release.get("draft"):
                raise RuntimeError(
                    f"{repo} returned a draft release"
                )

            return release

        finally:
            session.close()

    releases: list[dict] = []
    page = 1

    try:
        while True:
            response = session.get(
                base_url,
                params={
                    "per_page": 100,
                    "page": page,
                },
                timeout=(10, 60),
            )
            response.raise_for_status()

            batch = response.json()

            if not isinstance(batch, list):
                raise RuntimeError(
                    f"Invalid release list response from {repo}"
                )

            if not batch:
                break

            releases.extend(batch)

            if len(batch) < 100:
                break

            page += 1

        candidates = [
            item for item in releases
            if item.get("prerelease") and not item.get("draft")
        ]

        if not candidates:
            raise RuntimeError(
                f"{repo} has no published prerelease"
            )

        return candidates[0]

    finally:
        session.close()


def get_release_by_tag(
    repo: str,
    tag: str,
    token: str | None = None,
) -> dict:
    """获取指定 Tag 对应的 GitHub Release。"""
    if not isinstance(tag, str) or not tag.strip():
        raise ValueError(
            f"Invalid release tag for {repo}: {tag!r}"
        )

    session = make_session(token)

    try:
        url = (
            f"https://api.github.com/repos/{repo}/releases/tags/"
            f"{quote(tag, safe='')}"
        )

        response = session.get(url, timeout=(10, 60))
        response.raise_for_status()

        release = response.json()

        if not isinstance(release, dict):
            raise RuntimeError(
                f"Invalid release response from {repo} for tag {tag}"
            )

        if release.get("draft"):
            raise RuntimeError(
                f"{repo} tag {tag} points to a draft release"
            )

        if release.get("tag_name") != tag:
            raise RuntimeError(
                f"Release tag mismatch for {repo}: "
                f"expected {tag!r}, "
                f"got {release.get('tag_name')!r}"
            )

        return release

    finally:
        session.close()


def find_asset_by_pattern(
    assets: list[dict],
    pattern: str,
) -> dict | None:
    """使用完整文件名匹配唯一 Release 资源。"""
    regex = re.compile(pattern, re.IGNORECASE)

    matches = [
        asset
        for asset in assets
        if regex.fullmatch(asset.get("name", ""))
    ]

    if not matches:
        return None

    if len(matches) > 1:
        names = ", ".join(
            item.get("name", "?") for item in matches
        )

        raise RuntimeError(
            f"Asset pattern {pattern!r} is ambiguous: {names}"
        )

    return matches[0]


def _is_safe_download_url(url: str) -> bool:
    """只允许 HTTP(S) 下载地址。"""
    parsed = urlparse(url)

    return (
        parsed.scheme in {"http", "https"}
        and bool(parsed.netloc)
    )


def download_file(
    url: str,
    destination: str | Path,
    token: str | None = None,
    expected_digest: str | None = None,
) -> Path:
    """下载文件，检查长度和 SHA-256 后原子落盘。"""
    if not _is_safe_download_url(url):
        raise ValueError(f"Invalid download URL: {url}")

    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)

    session = make_session(token)

    fd, temporary = tempfile.mkstemp(
        prefix=f".{destination.name}.",
        suffix=".download",
        dir=destination.parent,
    )

    os.close(fd)
    temp_path = Path(temporary)

    try:
        # 不允许将 GitHub Token 发送给重定向后的第三方域名。
        with session.get(
            url,
            stream=True,
            timeout=HTTP_TIMEOUT,
            allow_redirects=True,
        ) as response:
            response.raise_for_status()

            final_host = urlparse(response.url).hostname
            original_host = urlparse(url).hostname

            if (
                token
                and final_host
                and original_host
                and final_host.lower() != original_host.lower()
            ):
                # requests 会在跨域重定向时移除 Authorization。
                pass

            content_length = response.headers.get("Content-Length")

            expected_size = (
                int(content_length)
                if content_length and content_length.isdigit()
                else None
            )

            if (
                expected_size is not None
                and expected_size > MAX_DOWNLOAD_SIZE
            ):
                raise IOError(
                    f"Download exceeds size limit: {expected_size} bytes"
                )

            received = 0

            with temp_path.open("wb") as output:
                for chunk in response.iter_content(
                    chunk_size=DOWNLOAD_CHUNK_SIZE
                ):
                    if not chunk:
                        continue

                    received += len(chunk)

                    if received > MAX_DOWNLOAD_SIZE:
                        raise IOError(
                            "Download exceeds maximum allowed size"
                        )

                    output.write(chunk)

            if expected_size is not None and received != expected_size:
                raise IOError(
                    f"Incomplete download: expected {expected_size} "
                    f"bytes, got {received}"
                )

        if received == 0:
            raise IOError("Downloaded file is empty")

        if expected_digest:
            algorithm, separator, expected_hash = (
                expected_digest.partition(":")
            )

            if not separator or algorithm.lower() != "sha256":
                raise ValueError(
                    f"Unsupported asset digest: {expected_digest}"
                )

            digest = hashlib.sha256()

            with temp_path.open("rb") as downloaded:
                for chunk in iter(
                    lambda: downloaded.read(HASH_CHUNK_SIZE),
                    b"",
                ):
                    digest.update(chunk)

            if digest.hexdigest().lower() != expected_hash.lower():
                raise IOError(
                    f"SHA-256 mismatch for {destination.name}"
                )

        os.replace(temp_path, destination)
        return destination

    except Exception:
        temp_path.unlink(missing_ok=True)
        raise

    finally:
        session.close()


def _is_metadata_member(member: PurePosixPath) -> bool:
    """识别 macOS、Windows 等系统生成的 ZIP 元数据。"""
    for part in member.parts:
        lower = part.lower()

        if part in {"__MACOSX", "__pycache__"}:
            return True

        if part.startswith("._"):
            return True

        if lower in METADATA_NAMES:
            return True

    return False


def _is_zip_symlink(item: zipfile.ZipInfo) -> bool:
    """检查 ZIP 成员是否为符号链接。"""
    mode = item.external_attr >> 16

    return stat.S_ISLNK(mode)


def extract_font_from_archive(
    archive_path: str | Path,
    output_dir: str | Path,
    pattern: str,
    extraction_cache: dict | None = None,
) -> Path | None:
    """安全提取 ZIP 内匹配的 TTF/OTF 字体。"""
    archive_path = Path(archive_path)
    output_dir = Path(output_dir)

    cache_key = (
        str(archive_path.resolve()),
        archive_path.stat().st_size,
        archive_path.stat().st_mtime_ns,
        pattern,
    )

    if extraction_cache is not None:
        cached = extraction_cache.get(cache_key)

        if cached:
            cached_path = Path(cached)

            if cached_path.is_file():
                return cached_path

    regex = re.compile(pattern, re.IGNORECASE)

    with zipfile.ZipFile(archive_path) as archive:
        entries = archive.infolist()

        if len(entries) > MAX_ZIP_ENTRIES:
            raise RuntimeError(
                f"ZIP contains too many entries: {len(entries)}"
            )

        matches: list[zipfile.ZipInfo] = []

        for item in entries:
            if item.is_dir():
                continue

            # 检查路径，统一处理 Windows 风格分隔符。
            normalized_name = item.filename.replace("\\", "/")
            member = PurePosixPath(normalized_name)

            if member.is_absolute() or ".." in member.parts:
                raise RuntimeError(
                    f"Unsafe ZIP member path: {item.filename}"
                )

            if _is_metadata_member(member):
                continue

            if _is_zip_symlink(item):
                raise RuntimeError(
                    f"ZIP symlink is not allowed: {item.filename}"
                )

            if member.suffix.lower() not in {".ttf", ".otf"}:
                continue

            # 使用完整路径中的文件名匹配。
            if regex.fullmatch(member.name):
                if item.file_size > MAX_FONT_SIZE:
                    raise RuntimeError(
                        f"Font file exceeds size limit: {item.filename}"
                    )

                matches.append(item)

        if not matches:
            return None

        if len(matches) > 1:
            names = ", ".join(
                item.filename for item in matches
            )

            raise RuntimeError(
                f"Font pattern {pattern!r} matched multiple "
                f"archive entries: {names}"
            )

        item = matches[0]

        normalized_name = item.filename.replace("\\", "/")
        member = PurePosixPath(normalized_name)

        output_dir.mkdir(parents=True, exist_ok=True)

        destination = output_dir.joinpath(*member.parts)
        destination.parent.mkdir(parents=True, exist_ok=True)

        fd, temporary = tempfile.mkstemp(
            prefix=f".{destination.name}.",
            suffix=".tmp",
            dir=destination.parent,
        )

        os.close(fd)
        temp_path = Path(temporary)

        try:
            written = 0

            with archive.open(item) as source, temp_path.open("wb") as target:
                while True:
                    chunk = source.read(DOWNLOAD_CHUNK_SIZE)

                    if not chunk:
                        break

                    written += len(chunk)

                    if written > MAX_FONT_SIZE:
                        raise RuntimeError(
                            f"Extracted font exceeds size limit: "
                            f"{item.filename}"
                        )

                    target.write(chunk)

            if written != item.file_size:
                raise IOError(
                    f"Incomplete extraction: {item.filename}"
                )

            os.replace(temp_path, destination)

        except Exception:
            temp_path.unlink(missing_ok=True)
            raise

    if extraction_cache is not None:
        extraction_cache[cache_key] = str(destination)

    return destination


def generate_css(
    font_name: str,
    variant: str,
    weight: int,
    subsets: list[dict],
) -> tuple[str, str]:
    """生成普通 CSS 和压缩 CSS。"""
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
            f"@font-face{{font-family:'{font_name}';"
            f"font-style:normal;font-weight:{weight};"
            f"font-display:swap;src:url('{filename}') format('woff2');"
            f"unicode-range:{unicode_range.replace(' ', '')}}}"
        )

    normal_css = "\n\n".join(normal)

    if normal_css:
        normal_css += "\n"

    return normal_css, "".join(minified)


def format_file_size(size: int) -> str:
    """格式化文件大小。"""
    value = float(size)

    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.1f} {unit}"

        value /= 1024

    return f"{value:.1f} GB"


def replace_directory_atomically(
    staged: Path,
    destination: Path,
) -> None:
    """原子替换目录，失败时恢复旧目录并保留备份。"""
    staged = Path(staged)
    destination = Path(destination)

    if not staged.is_dir():
        raise NotADirectoryError(staged)

    destination.parent.mkdir(parents=True, exist_ok=True)

    backup = Path(
        tempfile.mkdtemp(
            prefix=f".{destination.name}.backup-",
            dir=destination.parent,
        )
    )

    backup.rmdir()

    had_destination = destination.exists()

    try:
        if had_destination:
            os.replace(destination, backup)

        os.replace(staged, destination)

    except Exception as original_error:
        try:
            if destination.exists():
                if destination.is_dir():
                    shutil.rmtree(destination)
                else:
                    destination.unlink()

            if had_destination and backup.exists():
                os.replace(backup, destination)

        except Exception as rollback_error:
            raise RuntimeError(
                f"Directory replacement failed: {original_error}. "
                f"Rollback also failed: {rollback_error}. "
                f"Backup preserved at: {backup}"
            ) from original_error

        raise

    else:
        if backup.exists():
            if backup.is_dir():
                shutil.rmtree(backup)
            else:
                backup.unlink()
