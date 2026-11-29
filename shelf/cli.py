"""shelf 命令行：扫描、去重、缩略图、时间线。"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import List, Optional

from . import __version__, db, phash, scan, thumbs


class CliError(RuntimeError):
    """命令行可预期的错误。"""


def human_size(value: float) -> str:
    units = ["B", "KB", "MB", "GB", "TB"]
    size = float(value)
    for unit in units:
        if size < 1024 or unit == units[-1]:
            return "%.1f %s" % (size, unit) if unit != "B" else "%d B" % size
        size /= 1024.0
    return "%.1f TB" % size


def _open(args: argparse.Namespace):
    return db.connect(args.db)


def cmd_init(args: argparse.Namespace) -> int:
    conn = _open(args)
    db.meta_set(conn, "created_at", db.now_iso())
    conn.commit()
    home = db.default_home()
    os.makedirs(db.default_thumbs(), exist_ok=True)
    print("库准备好了：%s" % (args.db or db.default_db()))
    print("缩略图目录：%s" % db.default_thumbs())
    print("下一步：shelf scan ~/Pictures")
    return 0


def cmd_scan(args: argparse.Namespace) -> int:
    conn = _open(args)
    roots = args.roots or db.roots(conn)
    if not roots:
        raise CliError("给一个目录：shelf scan ~/Pictures")
    seen = added = updated = broken = 0
    for path in scan.walk(roots, args.skip):
        seen += 1
        try:
            record = scan.image_meta(path)
        except scan.ScanError as error:
            print("跳过：%s（%s）" % (path, error), file=sys.stderr)
            continue
        record["root"] = os.path.abspath(os.path.expanduser(
            next((r for r in roots if os.path.abspath(os.path.expanduser(r)) in path), roots[0])
        ))
        existing = db.find_path(conn, str(record["path"]))
        if existing and int(existing["size"]) == record["size"] and abs(
            float(existing["mtime"]) - float(record["mtime"])
        ) < 1e-6:
            if args.verbose:
                print("没变：%s" % record["path"])
            continue
        if existing:
            updated += 1
        else:
            added += 1
        if record["broken"]:
            broken += 1
        db.upsert(conn, record)
        if args.verbose:
            print("+ %s" % record["path"])
        if seen % 200 == 0:
            conn.commit()
    conn.commit()
    info = db.stats(conn)
    print(
        "扫完啦：看到 %d 张，新增 %d，更新 %d，坏图 %d；库里共 %d 张 / %s"
        % (seen, added, updated, broken, info["photos"], human_size(info["bytes"]))
    )
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    conn = _open(args)
    info = db.stats(conn)
    if args.json:
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0
    print("🖼  照片 %d 张 · %s" % (info["photos"], human_size(info["bytes"])))
    print("    已算哈希 %d · 有缩略图 %d" % (info["hashed"], info["thumbed"]))
    for root, count in info["roots"]:
        print("    %-50s %d 张" % (root, count))
    return 0


def _groups(conn) -> List[dict]:
    records = db.records_with_hashes(conn)
    entries = [db.row_to_dict(row) for row in records]
    return phash.group_entries(entries)


def cmd_dupes(args: argparse.Namespace) -> int:
    conn = _open(args)
    groups = _groups(conn)
    if args.json:
        print(json.dumps(groups, ensure_ascii=False, indent=2))
        return 0
    total_waste = 0
    for index, group in enumerate(groups, start=1):
        rows = [db.get(conn, photo_id) for photo_id in group["ids"]]
        rows = [row for row in rows if row]
        if len(rows) < 2:
            continue
        sizes = sorted((int(row["size"]) for row in rows), reverse=True)
        waste = sum(sizes[1:])
        total_waste += waste
        print("#%d  %s · %d 张 · 可省 %s" % (
            index, "完全相同" if group["kind"] == "exact" else "看起来一样",
            len(rows), human_size(waste),
        ))
        for row in rows:
            print("    %10s  %s" % (human_size(int(row["size"])), row["path"]))
    if not groups:
        print("没有重复照片，挺干净的喵。")
    else:
        print("\n合计 %d 组 · 最多可省 %s" % (len(groups), human_size(total_waste)))
    return 0


def cmd_thumbs(args: argparse.Namespace) -> int:
    conn = _open(args)
    home = db.default_home()
    done = failed = 0
    for row in conn.execute("SELECT * FROM photos ORDER BY id").fetchall():
        if not row["sha256"]:
            continue
        if row["thumb"] and not args.force and os.path.exists(row["thumb"]):
            continue
        target = thumbs.make_thumb(row["path"], row["sha256"], home, args.size, args.force)
        if target:
            db.set_thumb(conn, int(row["id"]), target)
            done += 1
        else:
            failed += 1
            if args.verbose:
                print("缩略图失败：%s" % row["path"], file=sys.stderr)
        if done % 100 == 0 and done:
            conn.commit()
    conn.commit()
    print("缩略图完成 %d 张，失败 %d 张（%dpx）" % (done, failed, args.size))
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    conn = _open(args)
    rows = db.search(conn, args.text or "", args.year or "", args.camera or "", args.limit)
    if args.json:
        print(json.dumps([db.row_to_dict(row) for row in rows], ensure_ascii=False, indent=2))
        return 0
    if not rows:
        print("没有匹配的照片。")
        return 0
    for row in rows:
        print("%s  %-40s %s" % (row["taken_at"] or "未知时间", row["name"], human_size(int(row["size"]))))
    print("\n共 %d 张" % len(rows))
    return 0


def cmd_timeline(args: argparse.Namespace) -> int:
    conn = _open(args)
    rows = db.timeline(conn, args.limit, args.offset)
    current = None
    for row in rows:
        month = (row["taken_at"] or "")[:7] or "未知时间"
        if month != current:
            current = month
            print("\n%s" % month)
        print("  %s  %s" % ((row["taken_at"] or "")[5:16], row["name"]))
    print("\n共 %d 张" % len(rows))
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    conn = _open(args)
    rows = [db.row_to_dict(row) for row in db.iter_photos(conn)]
    with open(args.output, "w", encoding="utf-8") as handle:
        json.dump(rows, handle, ensure_ascii=False, indent=2)
    print("导出 %d 条到 %s" % (len(rows), args.output))
    return 0


def cmd_faces(args: argparse.Namespace) -> int:
    from . import faces as faces_mod

    conn = _open(args)
    if not faces_mod.available():
        print(
            "人脸功能需要 macOS + Vision：pip install 'shelf[faces]'",
            file=sys.stderr,
        )
        return 2
    rows = conn.execute("SELECT id, path FROM photos ORDER BY id").fetchall()
    db.clear_faces(conn)
    collected = []
    total = 0
    for row in rows:
        try:
            found = faces_mod.detect(row["path"], max_faces=args.max_faces)
        except Exception as exc:  # 单张失败不拖垮整次扫描
            if args.verbose:
                print("人脸检测失败：%s（%s）" % (row["path"], exc), file=sys.stderr)
            continue
        for face in found:
            face_id = db.add_face(
                conn,
                int(row["id"]),
                float(face["x"]),
                float(face["y"]),
                float(face["w"]),
                float(face["h"]),
                bytes(face.get("vector") or b""),
            )
            if face.get("vector"):
                collected.append((face_id, int(row["id"]), bytes(face["vector"])))
        db.set_faces(conn, int(row["id"]), len(found))
        total += len(found)
    groups = faces_mod.group([vector for _, _, vector in collected], threshold=args.threshold)
    for index, members in enumerate(groups, start=1):
        cover = collected[members[0]][1]
        cluster_id = db.add_cluster(conn, "人物 %d" % index, cover, len(members))
        for member in members:
            db.set_face_cluster(conn, collected[member][0], cluster_id)
    conn.commit()
    print(
        "人脸完成：%d 张照片里有 %d 张脸，聚出 %d 个人（阈值 %.2f）"
        % (len(rows), total, len(groups), args.threshold)
    )
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    from . import server

    _open(args).close()
    return server.serve(args.db or db.default_db(), args.host, args.port, open_browser=not args.no_open)


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--db", default=None, help="库文件（默认 ~/.shelf/library.db）")
    common.add_argument("--no-color", action="store_true", help="不输出颜色")

    parser = argparse.ArgumentParser(prog="shelf", description="照片库管家")
    parser.add_argument("--version", action="version", version="shelf %s" % __version__)
    sub = parser.add_subparsers(dest="command")

    p = sub.add_parser("init", parents=[common], help="建库和缩略图目录")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("scan", parents=[common], help="扫描目录，读元数据并算哈希")
    p.add_argument("roots", nargs="*", help="要扫的目录（不给就用库里已有的根）")
    p.add_argument("--skip", action="append", default=[], help="额外跳过的目录名")
    p.add_argument("-v", "--verbose", action="store_true")
    p.set_defaults(func=cmd_scan)

    p = sub.add_parser("stats", parents=[common], help="库的统计")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_stats)

    p = sub.add_parser("dupes", parents=[common], help="找重复/相似照片")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_dupes)

    p = sub.add_parser("thumbs", parents=[common], help="生成缩略图缓存")
    p.add_argument("--size", type=int, default=512)
    p.add_argument("--force", action="store_true")
    p.add_argument("-v", "--verbose", action="store_true")
    p.set_defaults(func=cmd_thumbs)

    p = sub.add_parser("search", parents=[common], help="按文件名/年份/相机搜")
    p.add_argument("-q", "--text", default="")
    p.add_argument("--year", default="")
    p.add_argument("--camera", default="")
    p.add_argument("-n", "--limit", type=int, default=50)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("timeline", parents=[common], help="按时间线列出来")
    p.add_argument("-n", "--limit", type=int, default=100)
    p.add_argument("--offset", type=int, default=0)
    p.set_defaults(func=cmd_timeline)

    p = sub.add_parser("export", parents=[common], help="导出元数据 JSON")
    p.add_argument("-o", "--output", required=True)
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("faces", parents=[common], help="检测人脸并按人聚类（需要 Vision）")
    p.add_argument("--threshold", type=float, default=0.45, help="同一个人判定阈值")
    p.add_argument("--max-faces", type=int, default=8)
    p.add_argument("-v", "--verbose", action="store_true")
    p.set_defaults(func=cmd_faces)

    p = sub.add_parser("serve", parents=[common], help="起本地 Web 相册")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-open", action="store_true")
    p.set_defaults(func=cmd_serve)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 0
    try:
        return int(args.func(args))
    except (CliError, db.ShelfError, scan.ScanError) as error:
        print("出错：%s" % error, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\n停下了喵。", file=sys.stderr)
        return 130
