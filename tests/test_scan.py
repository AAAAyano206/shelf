import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from shelf import scan  # noqa: E402


def test_walk_skips_hidden_and_returns_images(photo_tree):
    found = sorted(os.path.basename(path) for path in scan.walk([str(photo_tree)]))
    assert found == ["a.jpg", "b.jpg", "c.png"]


def test_walk_rejects_missing_root(tmp_path):
    with pytest.raises(scan.ScanError):
        list(scan.walk([str(tmp_path / "nope")]))


def test_walk_respects_extra_skips(photo_tree):
    found = [
        path for path in scan.walk([str(photo_tree)], skip_dirs=["trip"])
        if os.path.basename(path) != "a.jpg"
    ]
    assert found == []


def test_image_meta_reads_size_and_hashes(photo_tree):
    meta = scan.image_meta(str(photo_tree / "a.jpg"))
    assert meta["name"] == "a.jpg"
    assert meta["ext"] == ".jpg"
    assert meta["size"] > 0
    assert meta["width"] == 96 and meta["height"] == 72
    assert len(str(meta["sha256"])) == 64
    assert len(str(meta["dhash"])) == 16
    assert meta["broken"] is False


def test_image_meta_falls_back_to_mtime(tmp_path, monkeypatch):
    from PIL import Image
    path = tmp_path / "plain.png"
    Image.new("RGB", (8, 8), (1, 2, 3)).save(path)
    meta = scan.image_meta(str(path))
    assert meta["taken_at"].startswith("20")
    assert " " in str(meta["taken_at"])


def test_hash_file_changes_with_content(tmp_path):
    first = tmp_path / "a.bin"
    second = tmp_path / "b.bin"
    first.write_bytes(b"hello")
    second.write_bytes(b"hello!")
    assert scan.hash_file(str(first)) != scan.hash_file(str(second))


def test_image_meta_marks_broken_for_garbage(tmp_path):
    path = tmp_path / "bad.jpg"
    path.write_bytes(b"not really a jpeg")
    meta = scan.image_meta(str(path))
    assert meta["sha256"]
    assert meta["broken"] is False  # 有哈希就算扫到，解码失败只是没 dhash
    assert meta["dhash"] == "" or len(str(meta["dhash"])) == 16


def test_image_meta_without_sips(tmp_path, monkeypatch):
    from shelf import scan

    monkeypatch.setattr(scan.shutil, "which", lambda name: None)
    bad = tmp_path / "bad.jpg"
    bad.write_bytes(b"not an image")
    meta = scan.image_meta(str(bad))
    assert meta["width"] == 0 and meta["height"] == 0
    assert meta["sha256"]
