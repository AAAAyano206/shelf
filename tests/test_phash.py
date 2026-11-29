import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import Image  # noqa: E402

from shelf import phash  # noqa: E402


def test_dhash_stable_for_same_image(photo_tree):
    first = Image.open(photo_tree / "a.jpg")
    second = Image.open(photo_tree / "a.jpg")
    assert phash.dhash(first) == phash.dhash(second)
    assert len(phash.dhash(first)) == 16


def test_hamming_counts_bits():
    assert phash.hamming(0, 0) == 0
    assert phash.hamming(0b1011, 0b0010) == 2


def test_similar_images_are_close(duplicate_tree):
    one = phash.dhash(Image.open(duplicate_tree / "one.jpg"))
    near = phash.dhash(Image.open(duplicate_tree / "one-near.jpg"))
    other = phash.dhash(Image.open(duplicate_tree / "other.jpg"))
    assert phash.hamming(phash.to_int(one), phash.to_int(near)) <= 6
    assert phash.hamming(phash.to_int(one), phash.to_int(other)) > 10


def test_group_entries_marks_exact_and_similar(duplicate_tree):
    entries = []
    for index, name in enumerate(["one.jpg", "one-copy.jpg", "other.jpg"]):
        digest = phash.dhash(Image.open(duplicate_tree / name))
        size = os.path.getsize(duplicate_tree / name)
        entries.append({
            "id": index + 1,
            "dhash": digest,
            "sha256": "same" if name.startswith("one") and name != "one-near.jpg" else "s%d" % index,
            "size": size,
        })
    groups = phash.group_entries(entries)
    assert len(groups) == 1
    assert groups[0]["ids"] == [1, 2]


def test_empty_entries():
    assert phash.group_entries([]) == []
