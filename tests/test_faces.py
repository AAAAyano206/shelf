import struct

import pytest

from shelf import faces


def vector(*values):
    return struct.pack("<%df" % len(values), *values)


def test_vector_roundtrip():
    raw = vector(0.5, 1.0, -2.0, 3.25)
    assert faces.vector_to_floats(raw) == (0.5, 1.0, -2.0, 3.25)
    assert faces.vector_to_floats(b"") == ()


def test_cosine():
    assert faces.cosine([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)
    assert faces.cosine([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)
    assert faces.cosine([], [1.0]) == 0.0


def test_cluster_splits_different_people():
    same = vector(1.0, 0.0, 0.0)
    other = vector(0.0, 1.0, 0.0)
    labels = faces.cluster([same, same, other, same])
    assert labels[0] == labels[1] == labels[3]
    assert labels[2] != labels[0]


def test_group_sorted_by_size():
    a, b = vector(1.0, 0.1), vector(0.1, 1.0)
    groups = faces.group([a, b, b, b])
    assert groups[0] == [1, 2, 3]
    assert groups[1] == [0]


def test_cluster_empty():
    assert faces.cluster([]) == []
    assert faces.group([]) == []


@pytest.mark.skipif(not faces.available(), reason="需要 macOS Vision")
def test_detect_finds_no_faces_in_card(tmp_path):
    from PIL import Image

    path = tmp_path / "plain.png"
    Image.new("RGB", (240, 160), (30, 30, 40)).save(path)
    assert faces.detect(str(path)) == []
