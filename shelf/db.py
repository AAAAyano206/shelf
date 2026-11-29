"""SQLite 库：一张 photos 表管住所有照片的元数据。"""

from __future__ import annotations

import datetime as dt
import os
import sqlite3
from typing import Dict, Iterable, List, Optional, Sequence

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS photos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    path TEXT NOT NULL UNIQUE,
    root TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL,
    ext TEXT NOT NULL,
    size INTEGER NOT NULL DEFAULT 0,
    mtime REAL NOT NULL DEFAULT 0,
    taken_at TEXT NOT NULL DEFAULT '',
    width INTEGER NOT NULL DEFAULT 0,
    height INTEGER NOT NULL DEFAULT 0,
    camera TEXT NOT NULL DEFAULT '',
    sha256 TEXT NOT NULL DEFAULT '',
    dhash TEXT NOT NULL DEFAULT '',
    thumb TEXT NOT NULL DEFAULT '',
    face_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_photos_sha ON photos(sha256);
CREATE INDEX IF NOT EXISTS idx_photos_dhash ON photos(dhash);
CREATE INDEX IF NOT EXISTS idx_photos_taken ON photos(taken_at);
CREATE INDEX IF NOT EXISTS idx_photos_root ON photos(root);

CREATE TABLE IF NOT EXISTS faces (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    photo_id INTEGER NOT NULL,
    cluster_id INTEGER,
    x REAL NOT NULL DEFAULT 0,
    y REAL NOT NULL DEFAULT 0,
    w REAL NOT NULL DEFAULT 0,
    h REAL NOT NULL DEFAULT 0,
    vector BLOB,
    quality REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_faces_photo ON faces(photo_id);
CREATE INDEX IF NOT EXISTS idx_faces_cluster ON faces(cluster_id);

CREATE TABLE IF NOT EXISTS clusters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    label TEXT NOT NULL DEFAULT '',
    cover_photo INTEGER,
    face_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS albums (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'manual',
    query TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS album_items (
    album_id INTEGER NOT NULL,
    photo_id INTEGER NOT NULL,
    position INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (album_id, photo_id)
);

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

DEFAULTS = {
    "path": "",
    "root": "",
    "name": "",
    "ext": "",
    "size": 0,
    "mtime": 0.0,
    "taken_at": "",
    "width": 0,
    "height": 0,
    "camera": "",
    "sha256": "",
    "dhash": "",
    "thumb": "",
    "face_count": 0,
}

COLUMNS = (
    "path", "root", "name", "ext", "size", "mtime", "taken_at", "width", "height",
    "camera", "sha256", "dhash", "thumb", "face_count", "created_at",
)


class ShelfError(RuntimeError):
    """可以预期的错误。"""


def now_iso() -> str:
    return dt.datetime.now().replace(microsecond=0).isoformat(sep=" ")


def default_home() -> str:
    return os.environ.get("SHELF_HOME") or os.path.join(os.path.expanduser("~"), ".shelf")


def default_db() -> str:
    return os.path.join(default_home(), "library.db")


def default_thumbs() -> str:
    return os.path.join(default_home(), "thumbs")


def connect(path: Optional[str] = None) -> sqlite3.Connection:
    target = path or default_db()
    if target != ":memory:":
        parent = os.path.dirname(os.path.abspath(target))
        if parent:
            os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(target)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    create(conn)
    return conn


def create(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.execute(
        "INSERT OR IGNORE INTO meta (key, value) VALUES ('schema_version', ?)",
        (str(SCHEMA_VERSION),),
    )
    conn.commit()


def row_to_dict(row: sqlite3.Row) -> Dict[str, object]:
    return {key: row[key] for key in row.keys()}


def upsert(conn: sqlite3.Connection, record: Dict[str, object]) -> int:
    existing = conn.execute(
        "SELECT * FROM photos WHERE path = ?", (record.get("path"),)
    ).fetchone()
    data = dict(DEFAULTS)
    if existing:
        data.update({key: existing[key] for key in existing.keys()})
    data.update(record)
    data["name"] = data.get("name") or os.path.basename(str(data["path"]))
    data["created_at"] = data.get("created_at") or now_iso()
    values = [data[column] for column in COLUMNS]
    if existing:
        assignments = ", ".join("%s = ?" % column for column in COLUMNS[1:])
        conn.execute(
            "UPDATE photos SET %s WHERE id = ?" % assignments,
            values[1:] + [existing["id"]],
        )
        return int(existing["id"])
    placeholders = ", ".join("?" for _ in COLUMNS)
    cursor = conn.execute(
        "INSERT INTO photos (%s) VALUES (%s)" % (", ".join(COLUMNS), placeholders), values
    )
    return int(cursor.lastrowid)


def get(conn: sqlite3.Connection, photo_id: int) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM photos WHERE id = ?", (photo_id,)).fetchone()


def find_path(conn: sqlite3.Connection, path: str) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM photos WHERE path = ?", (path,)).fetchone()


def iter_photos(conn: sqlite3.Connection, root: Optional[str] = None) -> Iterable[sqlite3.Row]:
    if root:
        return conn.execute(
            "SELECT * FROM photos WHERE root = ? ORDER BY taken_at, id", (root,)
        )
    return conn.execute("SELECT * FROM photos ORDER BY taken_at, id")


def stats(conn: sqlite3.Connection) -> Dict[str, object]:
    total = conn.execute("SELECT COUNT(*) AS n FROM photos").fetchone()["n"]
    size = conn.execute("SELECT COALESCE(SUM(size), 0) AS n FROM photos").fetchone()["n"]
    with_hash = conn.execute(
        "SELECT COUNT(*) AS n FROM photos WHERE sha256 != ''"
    ).fetchone()["n"]
    with_thumb = conn.execute(
        "SELECT COUNT(*) AS n FROM photos WHERE thumb != ''"
    ).fetchone()["n"]
    roots = conn.execute(
        "SELECT root, COUNT(*) AS n FROM photos GROUP BY root ORDER BY n DESC"
    ).fetchall()
    return {
        "photos": int(total),
        "bytes": int(size),
        "hashed": int(with_hash),
        "thumbed": int(with_thumb),
        "roots": [(row["root"], int(row["n"])) for row in roots],
    }


def set_thumb(conn: sqlite3.Connection, photo_id: int, thumb: str) -> None:
    conn.execute("UPDATE photos SET thumb = ? WHERE id = ?", (thumb, photo_id))


def set_faces(conn: sqlite3.Connection, photo_id: int, count: int) -> None:
    conn.execute("UPDATE photos SET face_count = ? WHERE id = ?", (count, photo_id))


def records_with_hashes(conn: sqlite3.Connection) -> List[sqlite3.Row]:
    return conn.execute(
        "SELECT id, path, size, sha256, dhash FROM photos WHERE sha256 != '' OR dhash != ''"
    ).fetchall()


def meta_get(conn: sqlite3.Connection, key: str, default: str = "") -> str:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def meta_set(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO meta (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, str(value)),
    )


def roots(conn: sqlite3.Connection) -> List[str]:
    return [row["root"] for row in conn.execute(
        "SELECT DISTINCT root FROM photos WHERE root != '' ORDER BY root"
    ).fetchall()]


def delete_missing(conn: sqlite3.Connection) -> int:
    removed = 0
    for row in conn.execute("SELECT id, path FROM photos").fetchall():
        if not os.path.exists(row["path"]):
            conn.execute("DELETE FROM photos WHERE id = ?", (row["id"],))
            removed += 1
    return removed


def timeline(conn: sqlite3.Connection, limit: int = 200, offset: int = 0) -> List[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM photos ORDER BY taken_at DESC, id DESC LIMIT ? OFFSET ?",
        (limit, offset),
    ).fetchall()


def search(
    conn: sqlite3.Connection,
    text: str = "",
    year: str = "",
    camera: str = "",
    limit: int = 200,
) -> List[sqlite3.Row]:
    clauses: List[str] = []
    params: List[object] = []
    if text:
        clauses.append("(name LIKE ? OR path LIKE ?)")
        params.extend(["%%%s%%" % text, "%%%s%%" % text])
    if year:
        clauses.append("taken_at LIKE ?")
        params.append("%s-%%" % year)
    if camera:
        clauses.append("camera LIKE ?")
        params.append("%%%s%%" % camera)
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    params.append(limit)
    return conn.execute(
        "SELECT * FROM photos %s ORDER BY taken_at DESC, id DESC LIMIT ?" % where, params
    ).fetchall()


def bulk_insert(conn: sqlite3.Connection, records: Sequence[Dict[str, object]]) -> int:
    for record in records:
        upsert(conn, record)
    return len(records)


def clear_faces(conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM faces")
    conn.execute("DELETE FROM clusters")
    conn.execute("UPDATE photos SET face_count = 0")


def add_face(
    conn: sqlite3.Connection,
    photo_id: int,
    x: float,
    y: float,
    w: float,
    h: float,
    vector: bytes = b"",
    cluster_id: Optional[int] = None,
) -> int:
    cursor = conn.execute(
        "INSERT INTO faces (photo_id, cluster_id, x, y, w, h, vector, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (photo_id, cluster_id, x, y, w, h, sqlite3.Binary(vector or b""), now_iso()),
    )
    return int(cursor.lastrowid)


def face_rows(conn: sqlite3.Connection) -> List[sqlite3.Row]:
    return conn.execute("SELECT * FROM faces ORDER BY id").fetchall()


def set_face_cluster(conn: sqlite3.Connection, face_id: int, cluster_id: int) -> None:
    conn.execute("UPDATE faces SET cluster_id = ? WHERE id = ?", (cluster_id, face_id))


def add_cluster(
    conn: sqlite3.Connection, label: str, cover_photo: Optional[int], face_count: int
) -> int:
    cursor = conn.execute(
        "INSERT INTO clusters (label, cover_photo, face_count, created_at) VALUES (?, ?, ?, ?)",
        (label, cover_photo, face_count, now_iso()),
    )
    return int(cursor.lastrowid)


def persons(conn: sqlite3.Connection) -> List[sqlite3.Row]:
    return conn.execute(
        "SELECT c.id, c.label, c.face_count, c.cover_photo, p.name, p.thumb, p.path "
        "FROM clusters c LEFT JOIN photos p ON p.id = c.cover_photo "
        "ORDER BY c.face_count DESC, c.id"
    ).fetchall()
