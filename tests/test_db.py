import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from shelf import db  # noqa: E402


def record(path, **extra):
    base = {"path": path, "size": 10, "mtime": 1.0, "sha256": "a" * 64, "dhash": "0" * 16}
    base.update(extra)
    return base


def test_upsert_and_find():
    conn = db.connect(":memory:")
    photo_id = db.upsert(conn, record("/photos/a.jpg", taken_at="2024-01-02 03:04:05"))
    assert photo_id == 1
    again = db.upsert(conn, record("/photos/a.jpg", size=20))
    assert again == 1
    row = db.find_path(conn, "/photos/a.jpg")
    assert row["size"] == 20
    assert row["name"] == "a.jpg"
    assert row["taken_at"] == "2024-01-02 03:04:05"


def test_stats_counts():
    conn = db.connect(":memory:")
    db.upsert(conn, record("/p/a.jpg", root="/p", size=100))
    db.upsert(conn, record("/p/b.jpg", root="/p", size=200, sha256=""))
    info = db.stats(conn)
    assert info["photos"] == 2
    assert info["bytes"] == 300
    assert info["hashed"] == 1
    assert info["roots"] == [("/p", 2)]


def test_search_and_timeline():
    conn = db.connect(":memory:")
    db.upsert(conn, record("/p/cat.jpg", taken_at="2023-05-01 10:00:00", camera="Apple iPhone"))
    db.upsert(conn, record("/p/dog.jpg", taken_at="2024-05-01 10:00:00"))
    assert [row["name"] for row in db.search(conn, text="cat")] == ["cat.jpg"]
    assert [row["name"] for row in db.search(conn, year="2024")] == ["dog.jpg"]
    assert [row["name"] for row in db.search(conn, camera="iPhone")] == ["cat.jpg"]
    assert [row["name"] for row in db.timeline(conn, 1)] == ["dog.jpg"]


def test_delete_missing(tmp_path):
    conn = db.connect(":memory:")
    alive = tmp_path / "alive.jpg"
    alive.write_bytes(b"x")
    db.upsert(conn, record(str(alive)))
    db.upsert(conn, record(str(tmp_path / "gone.jpg")))
    assert db.delete_missing(conn) == 1
    assert db.stats(conn)["photos"] == 1


def test_meta_roundtrip():
    conn = db.connect(":memory:")
    db.meta_set(conn, "hello", "world")
    assert db.meta_get(conn, "hello") == "world"
    assert db.meta_get(conn, "nope", "fallback") == "fallback"


def test_connect_creates_parent_dir(tmp_path):
    target = tmp_path / "nested" / "lib.db"
    conn = db.connect(str(target))
    assert os.path.exists(target)
    conn.close()


def test_faces_and_persons():
    conn = db.connect(":memory:")
    photo_id = db.upsert(conn, record("/p/face.jpg"))
    face_id = db.add_face(conn, photo_id, 0.1, 0.2, 0.3, 0.4, b"\x00\x00\x80?")
    db.set_faces(conn, photo_id, 1)
    cluster_id = db.add_cluster(conn, "人物 1", photo_id, 1)
    db.set_face_cluster(conn, face_id, cluster_id)
    people = db.persons(conn)
    assert len(people) == 1
    assert people[0]["label"] == "人物 1"
    assert people[0]["face_count"] == 1
    assert people[0]["cover_photo"] == photo_id
    db.clear_faces(conn)
    assert db.persons(conn) == []
    assert db.get(conn, photo_id)["face_count"] == 0
