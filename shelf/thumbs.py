"""缩略图缓存：优先用 macOS 的 sips（HEIC/RAW 也认），Pillow 兜底。"""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import Optional


def thumb_path(home: str, sha256: str, size: int = 512) -> str:
    key = (sha256 or "unknown")[:16]
    return os.path.join(home, "thumbs", key[:2], "%s-%d.jpg" % (key, size))


def _sips(src: str, target: str, size: int) -> bool:
    if not shutil.which("sips"):
        return False
    try:
        result = subprocess.run(
            ["sips", "-Z", str(size), "-s", "format", "jpeg", "--out", target, src],
            capture_output=True, text=True, timeout=120,
        )
    except OSError:
        return False
    return result.returncode == 0 and os.path.exists(target)


def _pillow(src: str, target: str, size: int) -> bool:
    from PIL import Image, ImageOps

    try:
        with Image.open(src) as image:
            image = ImageOps.exif_transpose(image)
            image.thumbnail((size, size), Image.LANCZOS)
            image.convert("RGB").save(target, "JPEG", quality=86, optimize=True)
        return True
    except Exception:
        return False


def make_thumb(src: str, sha256: str, home: str, size: int = 512, force: bool = False) -> Optional[str]:
    target = thumb_path(home, sha256, size)
    if not force and os.path.exists(target) and os.path.getsize(target) > 0:
        return target
    os.makedirs(os.path.dirname(target), exist_ok=True)
    if _sips(src, target, size) or _pillow(src, target, size):
        return target
    if os.path.exists(target):
        try:
            os.unlink(target)
        except OSError:
            pass
    return None
