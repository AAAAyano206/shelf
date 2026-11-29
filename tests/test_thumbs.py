import os

from PIL import Image

from shelf import thumbs


def make_image(path, size=(640, 480)):
    Image.new("RGB", size, (120, 160, 200)).save(path)
    return path


def test_thumb_without_sips(tmp_path, monkeypatch):
    monkeypatch.setattr(thumbs.shutil, "which", lambda name: None)
    src = make_image(tmp_path / "photo.png")
    target = thumbs.make_thumb(str(src), "b" * 64, str(tmp_path), size=64)
    assert target and os.path.exists(target)
    assert os.path.getsize(target) > 0
    with Image.open(target) as img:
        assert max(img.size) <= 64


def test_thumb_cached(tmp_path):
    src = make_image(tmp_path / "photo.png")
    first = thumbs.make_thumb(str(src), "c" * 64, str(tmp_path), size=64)
    mtime = os.path.getmtime(first)
    second = thumbs.make_thumb(str(src), "c" * 64, str(tmp_path), size=64)
    assert first == second
    assert os.path.getmtime(second) == mtime
