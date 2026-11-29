import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from shelf import cli, db  # noqa: E402


@pytest.fixture
def env(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("SHELF_HOME", str(home))
    database = tmp_path / "lib.db"
    return {"db": str(database), "tmp": tmp_path}


def run(args):
    return cli.main(args)


def test_init_and_stats(env, capsys):
    assert run(["init", "--db", env["db"]]) == 0
    assert "库准备好了" in capsys.readouterr().out
    assert run(["stats", "--db", env["db"], "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["photos"] == 0


def test_scan_stats_and_search(env, photo_tree, capsys):
    assert run(["scan", "--db", env["db"], str(photo_tree)]) == 0
    out = capsys.readouterr().out
    assert "新增 3" in out

    assert run(["stats", "--db", env["db"], "--json"]) == 0
    info = json.loads(capsys.readouterr().out)
    assert info["photos"] == 3
    assert info["hashed"] == 3

    assert run(["search", "--db", env["db"], "-q", "c.png"]) == 0
    out = capsys.readouterr().out
    assert "c.png" in out and "共 1 张" in out

    assert run(["timeline", "--db", env["db"], "-n", "10"]) == 0
    assert "共 3 张" in capsys.readouterr().out


def test_scan_is_incremental(env, photo_tree, capsys):
    run(["scan", "--db", env["db"], str(photo_tree)])
    capsys.readouterr()
    run(["scan", "--db", env["db"], str(photo_tree)])
    out = capsys.readouterr().out
    assert "新增 0" in out


def test_dupes_finds_copies(env, duplicate_tree, capsys):
    run(["scan", "--db", env["db"], str(duplicate_tree)])
    capsys.readouterr()
    assert run(["dupes", "--db", env["db"]]) == 0
    out = capsys.readouterr().out
    assert "组" in out
    assert "one.jpg" in out and "one-copy.jpg" in out
    assert "other.jpg" not in out


def test_thumbs_writes_cache(env, photo_tree, capsys, monkeypatch):
    run(["scan", "--db", env["db"], str(photo_tree)])
    capsys.readouterr()
    assert run(["thumbs", "--db", env["db"], "--size", "96"]) == 0
    out = capsys.readouterr().out
    assert "缩略图完成" in out
    conn = db.connect(env["db"])
    row = conn.execute("SELECT * FROM photos WHERE name = 'a.jpg'").fetchone()
    assert row["thumb"] and os.path.exists(row["thumb"])
    assert os.path.getsize(row["thumb"]) > 0


def test_export_json(env, photo_tree, capsys, tmp_path):
    run(["scan", "--db", env["db"], str(photo_tree)])
    target = tmp_path / "out.json"
    assert run(["export", "--db", env["db"], "-o", str(target)]) == 0
    payload = json.loads(target.read_text(encoding="utf-8"))
    assert len(payload) == 3
    assert payload[0]["path"].endswith((".jpg", ".png"))


def test_scan_without_roots_or_known_root(env, capsys):
    assert run(["scan", "--db", env["db"]]) == 2
    assert "给一个目录" in capsys.readouterr().err


def test_bad_directory(env, tmp_path, capsys):
    assert run(["scan", "--db", env["db"], str(tmp_path / "missing")]) == 2
    assert "出错" in capsys.readouterr().err
