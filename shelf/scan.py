"""扫描磁盘：认图片、读 EXIF、算哈希，不碰原文件。"""

from __future__ import annotations

import datetime as dt
import hashlib
import os
import shutil
import subprocess
import tempfile
from typing import Dict, Iterable, Iterator, List, Optional

IMAGE_EXTS = {
    ".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".tif", ".tiff",
    ".gif", ".bmp", ".cr2", ".nef", ".arw", ".dng", ".raf", ".orf",
}
RAW_EXTS = {".cr2", ".nef", ".arw", ".dng", ".raf", ".orf"}
SKIP_DIRS = {
    ".git", "node_modules", "__pycache__", ".venv", "venv", ".shelf",
    ".Trash", "Library", ".cache", "dist", "build",
}
MAX_BYTES = 200 * 1024 * 1024
CHUNK = 1024 * 1024

EXIF_TAKEN = (36867, 36868, 306)  # DateTimeOriginal / DateTimeDigitized / DateTime
EXIF_MAKE = 271
EXIF_MODEL = 272


class ScanError(RuntimeError):
    """可以预期的错误。"""


def is_image(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in IMAGE_EXTS


def walk(
    roots: Iterable[str], skip_dirs: Optional[Iterable[str]] = None
) -> Iterator[str]:
    ignored = set(SKIP_DIRS)
    if skip_dirs:
        ignored.update(skip_dirs)
    for root in roots:
        root = os.path.abspath(os.path.expanduser(root))
        if not os.path.isdir(root):
            raise ScanError("不是目录：%s" % root)
        for current, dirnames, filenames in os.walk(root):
            dirnames[:] = [
                name for name in dirnames
                if name not in ignored and not name.startswith(".")
            ]
            for name in sorted(filenames):
                if name.startswith("."):
                    continue
                if is_image(name):
                    yield os.path.join(current, name)


def hash_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            block = handle.read(CHUNK)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def _normalize_taken(value: str) -> str:
    text = (value or "").strip()
    if not text:
        return ""
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y:%m:%d %H:%M", "%Y-%m-%d"):
        try:
            stamp = dt.datetime.strptime(text[:19], fmt)
        except ValueError:
            continue
        return stamp.replace(microsecond=0).isoformat(sep=" ")
    return ""


def _sips(path: str, *args: str) -> str:
    if not shutil.which("sips"):
        return ""
    try:
        result = subprocess.run(
            ["sips", *args, path], capture_output=True, text=True, timeout=60
        )
    except OSError:
        return ""
    if result.returncode != 0:
        return ""
    return result.stdout


def sips_info(path: str) -> Dict[str, object]:
    """HEIC/RAW 兜底：用 macOS 的 sips 读尺寸和创建时间。"""
    text = _sips(path, "-g", "pixelWidth", "-g", "pixelHeight", "-g", "creation")
    info: Dict[str, object] = {"width": 0, "height": 0, "taken_at": ""}
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key, value = key.strip(), value.strip()
        if key == "pixelWidth" and value.isdigit():
            info["width"] = int(value)
        elif key == "pixelHeight" and value.isdigit():
            info["height"] = int(value)
        elif key == "creation":
            info["taken_at"] = _normalize_taken(value)
    return info


def _dhash_from_sips(path: str) -> str:
    from . import phash
    from PIL import Image

    if not shutil.which("sips"):
        return ""
    with tempfile.TemporaryDirectory() as tmp:
        target = os.path.join(tmp, "thumb.png")
        try:
            result = subprocess.run(
                ["sips", "-Z", "64", "--out", target, path],
                capture_output=True, text=True, timeout=60,
            )
        except OSError:
            return ""
        if result.returncode != 0 or not os.path.exists(target):
            return ""
        try:
            with Image.open(target) as image:
                return phash.dhash(image)
        except Exception:
            return ""


def image_meta(path: str) -> Dict[str, object]:
    """读一张图的元数据；读失败就把能拿到的部分标出来。"""
    from PIL import Image

    name = os.path.basename(path)
    ext = os.path.splitext(name)[1].lower()
    stat = os.stat(path)
    record: Dict[str, object] = {
        "path": os.path.abspath(path),
        "name": name,
        "ext": ext,
        "size": int(stat.st_size),
        "mtime": float(stat.st_mtime),
        "taken_at": "",
        "width": 0,
        "height": 0,
        "camera": "",
        "sha256": "",
        "dhash": "",
        "broken": False,
    }
    if record["size"] > MAX_BYTES:
        record["broken"] = True
        return record

    try:
        record["sha256"] = hash_file(path)
    except OSError:
        record["broken"] = True
        return record

    taken = ""
    camera = ""
    try:
        with Image.open(path) as image:
            exif = image.getexif()
            for tag in EXIF_TAKEN:
                value = exif.get(tag)
                if value:
                    taken = _normalize_taken(str(value))
                    if taken:
                        break
            make = str(exif.get(EXIF_MAKE) or "").strip()
            model = str(exif.get(EXIF_MODEL) or "").strip()
            camera = " ".join(part for part in (make, model) if part)
            record["width"], record["height"] = image.size
            record["dhash"] = phash_dhash(image)
    except Exception:
        info = sips_info(path)
        record["width"] = info["width"]
        record["height"] = info["height"]
        taken = taken or str(info["taken_at"] or "")
        record["dhash"] = _dhash_from_sips(path)
    if not taken:
        taken = dt.datetime.fromtimestamp(stat.st_mtime).replace(microsecond=0).isoformat(sep=" ")
    record["taken_at"] = taken
    record["camera"] = camera
    return record


def phash_dhash(image) -> str:
    from . import phash

    try:
        return phash.dhash(image)
    except Exception:
        return ""


def scan_roots(
    roots: Iterable[str], skip_dirs: Optional[Iterable[str]] = None
) -> Iterator[Dict[str, object]]:
    for path in walk(roots, skip_dirs):
        yield image_meta(path)


def broken_files(conn) -> List[dict]:
    from . import db

    return [
        db.row_to_dict(row)
        for row in conn.execute("SELECT * FROM photos WHERE sha256 = ''").fetchall()
    ]
