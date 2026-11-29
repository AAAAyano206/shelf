"""本地 Web 相册：只读、绑 127.0.0.1、不依赖前端框架。"""

from __future__ import annotations

import json
import mimetypes
import os
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, List, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlparse

from . import __version__, db, phash

PAGE = """<!doctype html>
<html lang="zh">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>shelf · 照片库</title>
<style>
  :root { --bg:#0d0f14; --card:#161a22; --line:#232936; --text:#e8ecf4; --muted:#8b95a8; --accent:#e9b96e; }
  * { box-sizing: border-box; }
  body { margin:0; background:var(--bg); color:var(--text); font:14px/1.5 -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif; }
  header { position:sticky; top:0; z-index:5; display:flex; gap:12px; align-items:center;
           padding:14px 22px; background:rgba(13,15,20,.88); backdrop-filter:blur(12px); border-bottom:1px solid var(--line); }
  header h1 { font-size:15px; letter-spacing:2px; margin:0; font-weight:600; color:var(--accent); }
  header .count { color:var(--muted); font-size:12px; }
  input[type=search] { margin-left:auto; width:240px; padding:7px 12px; border-radius:9px;
           border:1px solid var(--line); background:var(--card); color:var(--text); outline:none; }
  input[type=search]:focus { border-color:var(--accent); }
  .tab { padding:6px 12px; border-radius:8px; border:1px solid var(--line); color:var(--muted); cursor:pointer; background:none; font-size:12px; }
  .tab.on { color:#101217; background:var(--accent); border-color:var(--accent); }
  main { padding:18px 22px 60px; }
  h2.month { font-size:13px; color:var(--muted); font-weight:500; letter-spacing:1px; margin:22px 2px 10px; }
  .grid { display:grid; grid-template-columns:repeat(auto-fill, minmax(148px, 1fr)); gap:8px; }
  .cell { position:relative; aspect-ratio:1; overflow:hidden; border-radius:10px; background:var(--card); cursor:zoom-in; }
  .cell img { width:100%; height:100%; object-fit:cover; display:block; transition:transform .25s; }
  .cell:hover img { transform:scale(1.05); }
  .cell .meta { position:absolute; inset:auto 0 0 0; padding:4px 8px; font-size:11px; color:#cfd6e4;
                background:linear-gradient(transparent, rgba(0,0,0,.66)); opacity:0; transition:opacity .2s; }
  .cell:hover .meta, .cell .meta.on { opacity:1; }
  .empty { color:var(--muted); padding:60px 0; text-align:center; }
  #lightbox { position:fixed; inset:0; display:none; place-items:center; background:rgba(6,8,12,.94); z-index:20; }
  #lightbox.on { display:grid; }
  #lightbox img { max-width:92vw; max-height:86vh; border-radius:8px; }
  #lightbox .info { position:absolute; bottom:18px; color:var(--muted); font-size:12px; }
  #lightbox .close { position:absolute; top:16px; right:22px; font-size:26px; color:var(--muted); cursor:pointer; }
  .dupgroup { margin:0 0 26px; }
  .dupgroup .head { color:var(--muted); font-size:12px; margin-bottom:8px; }
  .dupgroup .grid { grid-template-columns:repeat(auto-fill, minmax(120px, 1fr)); }
  footer { color:var(--muted); font-size:11px; padding:20px 22px; border-top:1px solid var(--line); }
</style>
</head>
<body>
<header>
  <h1>SHELF</h1>
  <span class="count" id="count">载入中…</span>
  <button class="tab on" id="tab-timeline">时间线</button>
  <button class="tab" id="tab-dupes">重复</button>
  <button class="tab" id="tab-persons">人物</button>
  <input type="search" id="q" placeholder="搜文件名，回车">
</header>
<main id="main"></main>
<div id="lightbox"><span class="close">&times;</span><img alt=""><div class="info"></div></div>
<footer>shelf __VERSION__ · 只读本地库 · 点图看大图，Esc 关闭</footer>
<script>
const state = { offset:0, limit:120, mode:"timeline", q:"", done:false };
const main = document.getElementById("main");
const countEl = document.getElementById("count");
const lightbox = document.getElementById("lightbox");

function esc(s){ return String(s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;","\\"":"&quot;"}[c])); }
function openBox(id){
  fetch("/api/photo/" + id).then(r => r.json()).then(p => {
    lightbox.querySelector("img").src = "/full/" + id;
    lightbox.querySelector(".info").textContent = p.name + " · " + (p.taken_at || "未知时间") +
      (p.camera ? " · " + p.camera : "") + " · " + (p.width + "×" + p.height);
    lightbox.classList.add("on");
  });
}
lightbox.addEventListener("click", e => { if (e.target === lightbox || e.target.className === "close") lightbox.classList.remove("on"); });
document.addEventListener("keydown", e => { if (e.key === "Escape") lightbox.classList.remove("on"); });

function cell(p){
  const el = document.createElement("div");
  el.className = "cell";
  el.innerHTML = '<img loading="lazy" src="/thumb/' + p.id + '" alt="">' +
                 '<div class="meta">' + esc((p.taken_at || "").slice(0,10)) + '</div>';
  el.addEventListener("click", () => openBox(p.id));
  return el;
}

function monthRow(month){ const h = document.createElement("h2"); h.className = "month"; h.textContent = month; return h; }

function loadTimeline(reset){
  if (reset){ main.innerHTML = ""; state.offset = 0; state.done = false; }
  if (state.done) return;
  const url = "/api/photos?offset=" + state.offset + "&limit=" + state.limit + "&q=" + encodeURIComponent(state.q);
  fetch(url).then(r => r.json()).then(data => {
    countEl.textContent = data.total + " 张照片";
    if (!data.photos.length && reset) main.innerHTML = '<div class="empty">库里还没有照片，先跑 <code>shelf scan ~/Pictures</code> 喵。</div>';
    let month = null, grid = null;
    for (const p of data.photos){
      const m = (p.taken_at || "未知时间").slice(0,7);
      if (m !== month){ month = m; main.appendChild(monthRow(m)); grid = document.createElement("div"); grid.className = "grid"; main.appendChild(grid); }
      grid.appendChild(cell(p));
    }
    state.offset += data.photos.length;
    state.done = data.photos.length < data.limit;
  });
}

function loadDupes(){
  main.innerHTML = '<div class="empty">算重复中…</div>';
  fetch("/api/dupes").then(r => r.json()).then(groups => {
    main.innerHTML = "";
    countEl.textContent = groups.length + " 组重复";
    if (!groups.length){ main.innerHTML = '<div class="empty">没有重复照片，挺干净的喵。</div>'; return; }
    groups.forEach((g, i) => {
      const box = document.createElement("div"); box.className = "dupgroup";
      box.innerHTML = '<div class="head">#' + (i+1) + ' · ' + (g.kind === "exact" ? "完全相同" : "看起来一样") + ' · ' + g.photos.length + ' 张</div>';
      const grid = document.createElement("div"); grid.className = "grid";
      g.photos.forEach(p => grid.appendChild(cell(p)));
      box.appendChild(grid); main.appendChild(box);
    });
  });
}

function loadPersons(){
  main.innerHTML = '<div class="empty">读人脸聚类…</div>';
  fetch("/api/persons").then(r => r.json()).then(people => {
    main.innerHTML = "";
    countEl.textContent = people.length + " 个人物";
    if (!people.length){ main.innerHTML = '<div class="empty">还没有人物，先跑 <code>shelf faces</code> 喵。</div>'; return; }
    const grid = document.createElement("div"); grid.className = "grid";
    people.forEach(p => {
      const el = document.createElement("div"); el.className = "cell";
      el.innerHTML = '<img loading="lazy" src="/thumb/' + (p.cover_photo || 0) + '" alt="">' +
                     '<div class="meta on">' + esc(p.label) + ' · ' + p.face_count + ' 张</div>';
      el.addEventListener("click", () => { if (p.cover_photo) openBox(p.cover_photo); });
      grid.appendChild(el);
    });
    main.appendChild(grid);
  });
}

document.getElementById("tab-timeline").onclick = () => { state.mode = "timeline"; toggleTabs(); loadTimeline(true); };
document.getElementById("tab-dupes").onclick = () => { state.mode = "dupes"; toggleTabs(); loadDupes(); };
document.getElementById("tab-persons").onclick = () => { state.mode = "persons"; toggleTabs(); loadPersons(); };
function toggleTabs(){
  document.getElementById("tab-timeline").classList.toggle("on", state.mode === "timeline");
  document.getElementById("tab-dupes").classList.toggle("on", state.mode === "dupes");
  document.getElementById("tab-persons").classList.toggle("on", state.mode === "persons");
}
document.getElementById("q").addEventListener("keydown", e => {
  if (e.key !== "Enter") return;
  state.q = e.target.value.trim(); state.mode = "timeline"; toggleTabs(); loadTimeline(true);
});
window.addEventListener("scroll", () => {
  if (state.mode !== "timeline") return;
  if (window.innerHeight + window.scrollY > document.body.offsetHeight - 600) loadTimeline(false);
});
loadTimeline(true);
</script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    server_version = "shelf/" + __version__
    db_path = db.default_db()

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        if os.environ.get("SHELF_DEBUG"):
            super().log_message(format, *args)

    def _send(self, status: int, body: bytes, content_type: str = "text/plain; charset=utf-8") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, payload: object, status: int = 200) -> None:
        self._send(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def _photo(self, photo_id: int, conn):
        return db.get(conn, photo_id)

    def do_GET(self) -> None:  # noqa: N802
        conn = db.connect(self.db_path)
        try:
            self._handle(conn)
        finally:
            conn.close()

    def _handle(self, conn) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        try:
            if path == "/":
                self._send(200, PAGE.replace("__VERSION__", __version__).encode("utf-8"),
                           "text/html; charset=utf-8")
            elif path == "/api/photos":
                self._api_photos(conn, query)
            elif path.startswith("/api/photo/"):
                row = self._photo(int(path.rsplit("/", 1)[-1]), conn)
                self._json(db.row_to_dict(row) if row else {}, 200 if row else 404)
            elif path == "/api/dupes":
                self._api_dupes(conn)
            elif path == "/api/persons":
                self._json([dict(row) for row in db.persons(conn)])
            elif path == "/api/stats":
                self._json(db.stats(conn))
            elif path.startswith("/thumb/"):
                self._thumb(int(path.rsplit("/", 1)[-1]), conn)
            elif path.startswith("/full/"):
                self._file(int(path.rsplit("/", 1)[-1]), conn)
            else:
                self._send(404, b"not found")
        except (ValueError, KeyError):
            self._send(400, b"bad request")

    def _api_photos(self, conn, query: Dict[str, List[str]]) -> None:
        offset = int(query.get("offset", ["0"])[0])
        limit = min(int(query.get("limit", ["120"])[0]), 500)
        text = query.get("q", [""])[0].strip()
        total = int(conn.execute(
            "SELECT COUNT(*) AS n FROM photos" + (" WHERE name LIKE ?" if text else ""),
            (("%" + text + "%",) if text else ()),
        ).fetchone()["n"])
        if text:
            rows = conn.execute(
                "SELECT * FROM photos WHERE name LIKE ? ORDER BY taken_at DESC, id DESC LIMIT ? OFFSET ?",
                ("%" + text + "%", limit, offset),
            ).fetchall()
        else:
            rows = db.timeline(conn, limit, offset)
        self._json({
            "total": total,
            "photos": [
                {"id": row["id"], "name": row["name"], "taken_at": row["taken_at"],
                 "width": row["width"], "height": row["height"], "camera": row["camera"]}
                for row in rows
            ],
        })

    def _api_dupes(self, conn) -> None:
        entries = [db.row_to_dict(row) for row in db.records_with_hashes(conn)]
        groups = phash.group_entries(entries)
        payload = []
        for group in groups:
            photos = []
            for photo_id in group["ids"]:
                row = self._photo(photo_id, conn)
                if row:
                    photos.append({
                        "id": row["id"], "name": row["name"], "taken_at": row["taken_at"],
                        "size": row["size"], "path": row["path"],
                    })
            if len(photos) > 1:
                payload.append({"kind": group["kind"], "photos": photos})
        self._json(payload)

    def _thumb(self, photo_id: int, conn) -> None:
        row = self._photo(photo_id, conn)
        candidates = [row["thumb"]] if row and row["thumb"] else []
        candidates.append(os.path.join(db.default_home(), "thumbs", str(photo_id) + ".jpg"))
        for candidate in candidates:
            if candidate and os.path.exists(candidate):
                with open(candidate, "rb") as handle:
                    self._send(200, handle.read(), "image/jpeg")
                return
        if row and os.path.exists(row["path"]):
            with open(row["path"], "rb") as handle:
                data = handle.read()
            guessed = mimetypes.guess_type(row["path"])[0] or "application/octet-stream"
            self._send(200, data, guessed)
            return
        self._send(404, b"no thumb")

    def _file(self, photo_id: int, conn) -> None:
        row = self._photo(photo_id, conn)
        if not row or not os.path.exists(row["path"]):
            self._send(404, b"missing")
            return
        guessed = mimetypes.guess_type(row["path"])[0] or "application/octet-stream"
        with open(row["path"], "rb") as handle:
            self._send(200, handle.read(), guessed)


def serve(db_path: str, host: str = "127.0.0.1", port: int = 8765, open_browser: bool = True) -> int:
    handler = type("ShelfHandler", (Handler,), {"db_path": db_path})
    httpd = ThreadingHTTPServer((host, port), handler)
    url = "http://%s:%d/" % (host, httpd.server_address[1])
    print("shelf 相册起来了：%s" % url)
    print("Ctrl+C 收工")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n关掉了喵。")
    finally:
        httpd.server_close()
    return 0
